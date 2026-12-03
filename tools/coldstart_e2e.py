"""End-to-end cold-start study run on dev stations (#139, #141).

Usage: python -m tools.coldstart_e2e --config configs/coldstart/e2e-dev-v1.json --out <runs root>

Writes a new run directory (never overwrites) with the manifest, cohort counts, station-level
MAE for every method row, lambda selection and summary tables. Final stations are never scored.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ev_coldstart import data as D
from ev_coldstart import evaluate as E
from ev_coldstart import replay as R

LOGGER = logging.getLogger("coldstart")
ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 22), b""):
            digest.update(block)
    return digest.hexdigest()


def code_version() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--", "ev_coldstart", "tools")),
    }


def load_panel(dataset: str, files: list[str], data_root: Path) -> tuple[D.Panel, dict]:
    paths = [data_root / f for f in files]
    panel = D.concat_panels([D.read_hourly_csv(p, dataset) for p in paths])
    return panel, {f: sha256_file(p) for f, p in zip(files, paths)}


def city_calendars(panel: D.Panel, days: int) -> np.ndarray:
    tables = {c: D.calendar_table(c, panel.start, days) for c in sorted(set(panel.cities))}
    return np.stack([tables[c] for c in panel.cities])


def k_inputs(
    flat: np.ndarray, calendars: np.ndarray, t0: int, k: int, eval_days: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Series scaled by the k prefix days (eq. 2), its calendar and the scale, from T0-k."""
    lo, hi = (t0 - k) * D.HOURS, (t0 + eval_days) * D.HOURS
    scale = R.mean_abs_scale(flat[:, lo : t0 * D.HOURS])
    return flat[:, lo:hi] / scale[:, None], calendars[:, lo:hi], scale


def source_inputs(
    flat: np.ndarray, calendars: np.ndarray, source_mask: np.ndarray, t0: int
) -> tuple[np.ndarray, np.ndarray]:
    """Pre-T0 source series, each scaled by its own mean |y|, and their calendars."""
    values = flat[source_mask, : t0 * D.HOURS]
    return values / R.mean_abs_scale(values)[:, None], calendars[source_mask, : t0 * D.HOURS]


def cohort(
    panel: D.Panel, salt: str, forced: set[str], dev_subset: int
) -> tuple[dict, np.ndarray, np.ndarray]:
    reasons = D.exclusion_reasons(panel)
    p95_zero = D.p95_is_zero_before_t0(panel)
    roles = D.assign_roles(panel.keys, salt, forced)
    keep = reasons == ""
    counts: dict = {"exclusions": {}, "roles": {}, "p95_zero_before_t0_among_kept": {}}
    for city in sorted(set(panel.cities)):
        in_city = panel.cities == city
        counts["exclusions"][city] = {
            r: int(((reasons == r) & in_city).sum()) for r in D.EXCLUSION_ORDER
        }
        counts["exclusions"][city]["kept"] = int((keep & in_city).sum())
        counts["roles"][city] = {
            r: int(((roles == r) & keep & in_city).sum()) for r in ("source", "dev", "final")
        }
        counts["p95_zero_before_t0_among_kept"][city] = int((p95_zero & keep & in_city).sum())
    dev = np.flatnonzero(keep & (roles == "dev"))
    order = sorted(dev, key=lambda i: D.unit_hash(panel.keys[i], salt + "|dev-subset"))
    subset = np.zeros(len(roles), dtype=bool)
    subset[order[:dev_subset]] = True
    counts["dev_subset"] = int(subset.sum())
    return counts, keep & (roles == "source"), subset


def run_dataset(
    cfg: dict, dataset: str, run_dir: Path, data_root: Path, device: str, chronos
) -> dict:
    spec = cfg["datasets"][dataset]
    panel, input_hashes = load_panel(dataset, spec["files"], data_root)
    forced = set(json.loads((ROOT / cfg["forced_source_file"]).read_text())["stations"])
    counts, source_mask, eval_mask = cohort(panel, cfg["salt"], forced, cfg["dev_subset"])
    LOGGER.info("%s cohort %s", dataset, json.dumps(counts))
    days = D.DATASETS[dataset]["days"]
    t0 = panel.t0_index
    eval_days = days - t0
    calendars = city_calendars(panel, days).reshape(len(panel.keys), days * D.HOURS, -1)
    flat = panel.values.reshape(len(panel.keys), -1)
    settings = R.TrainSettings(**cfg["train"])

    src_series, src_cal = source_inputs(flat, calendars, source_mask, t0)

    ev = panel.subset(eval_mask)
    ev_cal = calendars[eval_mask]
    ev_flat = flat[eval_mask]
    mask = E.scoring_mask(ev.values, t0, eval_days)
    rows = []
    lambda_table = []
    pretrain_log = {}
    for seed in cfg["seeds"]:
        source, losses = R.pretrain_source(
            src_series,
            src_cal,
            settings,
            cfg["pretrain"]["steps"],
            cfg["pretrain"]["batch"],
            seed,
            device,
        )
        pretrain_log[seed] = losses
        stage_one: dict[int, dict[str, np.ndarray]] = {}
        for k in cfg["k_grid"]:
            series, cal, scale = k_inputs(ev_flat, ev_cal, t0, k, eval_days)
            preds = R.replay_naive(ev.values, t0, k, eval_days)
            if chronos is not None and seed == cfg["seeds"][0]:
                chronos_started = time.time()
                preds["M11"] = R.replay_chronos(
                    chronos, ev.values, t0, k, eval_days, cfg["chronos"]["batch"]
                )
                LOGGER.info("%s k %d chronos %.0fs", dataset, k, time.time() - chronos_started)
            variants = [R.Variant("M5", "source", trains=False), R.Variant("M7", "source", 0.0)]
            variants += [R.Variant(f"L2SP_{lam:g}", "source", lam) for lam in cfg["lambda_grid"]]
            if k >= 2:
                variants.append(R.Variant("M3", "random", 0.0))
            started = time.time()
            preds.update(
                R.replay_neural(
                    variants, series, cal, scale, k, eval_days, source, settings, seed, device
                )
            )
            LOGGER.info("%s seed %d k %d neural %.0fs", dataset, seed, k, time.time() - started)
            stage_one[k] = {
                name: E.station_mae(p, ev.values, mask, t0) for name, p in preds.items()
            }

        lam_star = {}
        for k, maes in stage_one.items():
            grid = {lam: np.log(maes[f"L2SP_{lam:g}"] / maes["M1"]) for lam in cfg["lambda_grid"]}
            chosen, best = E.one_se_lambda(grid)
            lam_star[k] = chosen
            maes["M8"] = maes[f"L2SP_{chosen:g}"]
            lambda_table.append(
                {
                    "dataset": dataset,
                    "seed": seed,
                    "k": k,
                    "lambda_star": chosen,
                    "lambda_best": best,
                }
            )
        schedule = tuple((float(np.log(k)), float(np.log(lam_star[k]))) for k in sorted(lam_star))
        for k in cfg["k_grid"]:
            series, cal, scale = k_inputs(ev_flat, ev_cal, t0, k, eval_days)
            m9 = R.replay_neural(
                [R.Variant("M9", "source", schedule=schedule)],
                series,
                cal,
                scale,
                k,
                eval_days,
                source,
                settings,
                seed,
                device,
            )
            stage_one[k]["M9"] = E.station_mae(m9["M9"], ev.values, mask, t0)
            for name, mae in stage_one[k].items():
                for i, key in enumerate(ev.keys):
                    rows.append(
                        {
                            "dataset": dataset,
                            "city": ev.cities[i],
                            "station": key,
                            "seed": seed,
                            "k": k,
                            "method": name,
                            "mae": float(mae[i]),
                        }
                    )

    return {
        "counts": counts,
        "input_sha256": input_hashes,
        "rows": rows,
        "lambda": lambda_table,
        "pretrain_loss": pretrain_log,
    }


def summarise(rows: list[dict]) -> list[dict]:
    import pandas as pd

    frame = pd.DataFrame(rows)
    station = frame.groupby(["dataset", "k", "method", "station"], as_index=False)["mae"].mean()
    base = station[station.method == "M1"][["dataset", "k", "station", "mae"]].rename(
        columns={"mae": "m1"}
    )
    station = station.merge(base, on=["dataset", "k", "station"])
    station["log_rel"] = np.log(station["mae"] / station["m1"])
    out = []
    for (dataset, k, method), g in station.groupby(["dataset", "k", "method"]):
        out.append(
            {
                "dataset": dataset,
                "k": int(k),
                "method": method,
                "stations": len(g),
                "gm_rel_mae": float(np.exp(g.log_rel.mean())),
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument(
        "--out", required=True, help="Root folder; a new run directory is created inside"
    )
    parser.add_argument("--data-root", default=str(ROOT))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--no-chronos", action="store_true")
    parser.add_argument("--seeds", type=int, nargs="+", help="Override config seeds (recorded)")
    parser.add_argument("--datasets", nargs="+", help="Run only these datasets (recorded)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    cfg = json.loads(Path(args.config).read_text())
    overrides = {}
    if args.seeds:
        cfg["seeds"] = overrides["seeds"] = args.seeds
    if args.datasets:
        cfg["datasets"] = {d: cfg["datasets"][d] for d in args.datasets}
        overrides["datasets"] = args.datasets
    version = code_version()
    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    seeds = "-".join(str(x) for x in cfg["seeds"])
    run_id = f"coldstart-{stamp}-{version['commit'][:7]}-s{seeds}"
    run_dir = Path(args.out) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    started = time.time()

    chronos = None
    if not args.no_chronos and cfg.get("chronos"):
        from chronos import Chronos2Pipeline

        chronos = Chronos2Pipeline.from_pretrained(cfg["chronos"]["model"], device_map=args.device)

    import torch

    results = {
        d: run_dataset(cfg, d, run_dir, Path(args.data_root), args.device, chronos)
        for d in cfg["datasets"]
    }
    rows = [r for res in results.values() for r in res["rows"]]
    import pandas as pd

    pd.DataFrame(rows).to_csv(run_dir / "station_mae.csv", index=False)
    summary = summarise(rows)
    pd.DataFrame(summary).to_csv(run_dir / "summary_gm_rel_mae.csv", index=False)
    manifest = {
        "run_id": run_id,
        "issue": [139, 141],
        "acceptance_scope": "Dev-subset end-to-end run with provisional (untuned) training settings; not a final result.",
        "config": cfg,
        "cli_overrides": overrides,
        "config_sha256": hashlib.sha256(Path(args.config).read_bytes()).hexdigest(),
        "code_version": version,
        "runtime": {
            "python": sys.version,
            "platform": platform.platform(),
            "torch": torch.__version__,
            "device": args.device,
            "gpu": torch.cuda.get_device_name(args.device)
            if args.device.startswith("cuda")
            else None,
            "seconds": round(time.time() - started, 1),
        },
        "datasets": {
            d: {k: res[k] for k in ("counts", "input_sha256", "lambda", "pretrain_loss")}
            for d, res in results.items()
        },
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    print(
        pd.DataFrame(summary)
        .pivot_table(index=["dataset", "k"], columns="method", values="gm_rel_mae")
        .round(3)
        .to_string()
    )
    print(f"run directory: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
