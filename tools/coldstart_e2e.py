"""End-to-end cold-start study run on dev stations, or the single locked final run (#139, #141).

Usage: python -m tools.coldstart_e2e --config configs/coldstart/e2e-dev-v1.json --out <runs root>

Writes a new run directory (never overwrites) with the manifest, cohort counts, station-level
MAE for every method row, lambda selection and summary tables. In the default dev role only dev
stations are scored (the first "dev_subset" by a salted hash, capped at the dev pool).

Training settings: the global "train" is overlaid by datasets.<name>.train from the "train_from"
tuned-settings file (tools/coldstart_select_settings.py), then by an inline datasets.<name>.train;
"pretrain" merges the same way. The resolved settings are recorded per dataset.
pretrain.source_scope "city" trains one source model per city, each for pretrain.epochs passes
over its own pre-T0 windows, and every target uses only its city's model; "dataset" (the
default, dev-v1..v3) trains one model on all source stations for pretrain.steps. A tuned-settings
file with per-row entries ({"source_rows", "M3"}) gives M3 its own settings (#139 rule 4): M3 is
then replayed alone with them (row_train.M3 in the manifest), every other neural row with
"train". Without per-row entries all neural rows share "train" and are batched as before.

--role final refuses to run unless the config is locked and matches its lock file
(tools/coldstart_lock.py). It scores all final stations and never dev ones, uses the locked dev
lambda*(k) for M8, M9 and M8prime, adds the oracle reference row M10 (never used to choose
anything) and writes run IDs prefixed "final-".

Lambda selection uses the fixed "lambda_grid" unless the config has "lambda_search" with mode
"bracket" (#139 eq. 9-11, 13): {"mode": "bracket", "start": [-4, 2], "max_extra_decades": 2,
"points_per_decade": 4}. --lambda-from <manifest.json> adds row M8prime with the other dataset's
lambda*(k) from that run, not re-tuned here.

Split jobs (same semantics, shorter runs): --k-list runs only these k of the k_grid ("partial_k"
in the manifest). A partial dev run has no M9; --m9-from <partial run dirs> later replays only M9
for one (dataset, seed) from their lambda*(k). A partial final run keeps M9 (locked lambda*).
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
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ev_coldstart import data as D
from ev_coldstart import evaluate as E
from ev_coldstart import replay as R
from tools import coldstart_lock as L
from tools.coldstart_chronos_cache import cached_forecast, chronos_key
from tools.coldstart_inputs import (  # noqa: F401 (re-exported for callers)
    cross_dataset_lambda,
    dataset_settings,
    lambda_from_manifests,
    m9_sources,
    read_cohort,
    same_code,
    sha256_file,
)

LOGGER = logging.getLogger("coldstart")
ROOT = Path(__file__).resolve().parents[1]


def code_version() -> dict:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--", "ev_coldstart", "tools")),
        # Code identity independent of unrelated commits (docs, notebooks): checked by --m9-from.
        "trees": {d: git("rev-parse", f"HEAD:{d}") for d in ("ev_coldstart", "tools")},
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
    panel: D.Panel,
    salt: str,
    forced: set[str],
    dev_subset: int,
    role: str = "dev",
    frozen: dict[str, str] | None = None,
) -> tuple[dict, np.ndarray, np.ndarray]:
    """Counts, source mask and the scored mask: a hashed dev subset (dev) or all final stations."""
    reasons, roles = D.cohort_membership(panel, salt, forced, frozen)
    p95_zero = D.p95_is_zero_before_t0(panel)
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
    if role == "final":
        scored = keep & (roles == "final")
        counts["scored_role"] = "final"
        counts["final_scored"] = int(scored.sum())
        return counts, keep & (roles == "source"), scored
    if role != "dev":
        raise ValueError(f"unknown role {role!r}")
    dev = np.flatnonzero(keep & (roles == "dev"))
    order = sorted(dev, key=lambda i: D.unit_hash(panel.keys[i], salt + "|dev-subset"))
    subset = np.zeros(len(roles), dtype=bool)
    subset[order[:dev_subset]] = True
    counts["scored_role"] = "dev"
    counts["dev_pool"] = len(dev)
    counts["dev_subset_requested"] = int(dev_subset)
    counts["dev_subset"] = int(subset.sum())  # capped at the dev pool
    return counts, keep & (roles == "source"), subset


def l2sp_name(lam: float) -> str:
    return f"L2SP_{lam:g}"


def select_by_bracket(
    search: dict,
    maes: dict[str, np.ndarray],
    retention: dict[str, float],
    replay: Callable[[list[R.Variant]], None],
    selection: np.ndarray | None = None,
) -> dict:
    """Choose lambda* for one (seed, k) by #139 eq. 9-11; report r per lambda (eq. 13).

    maes holds station MAE for M1, M5 and M7; replay(variants) adds rows to maes and retention.
    Each lambda is replayed at most once: rows already in maes are reused. selection (a station
    mask) restricts the choice to those stations; every station is still replayed and scored.
    """

    def chosen(values: np.ndarray) -> np.ndarray:
        return values if selection is None else values[selection]

    def ensure(exponents: list[float]) -> list[str]:
        names = [l2sp_name(10.0**e) for e in exponents]
        todo = {n: R.Variant(n, "source", 10.0**e) for n, e in zip(names, exponents)}
        missing = [v for n, v in todo.items() if n not in maes]
        if missing:
            replay(missing)
        return names

    def probe(decades: list[int]) -> dict[int, np.ndarray]:
        names = ensure([float(j) for j in decades])
        return {j: chosen(maes[n]) for j, n in zip(decades, names)}

    record = E.bracket_decades(
        probe,
        chosen(maes["M7"]),
        chosen(maes["M5"]),
        tuple(search["start"]),
        search["max_extra_decades"],
    )
    if not record["gate2_pass"]:
        LOGGER.warning("Gate 2 failed: lambda bracket endpoint not reached %s", record)
    exponents = E.log_grid(record["j_lo"], record["j_hi"], search.get("points_per_decade", 4))
    names = ensure(exponents)
    grid = {10.0**e: np.log(chosen(maes[n]) / chosen(maes["M1"])) for e, n in zip(exponents, names)}
    chosen, best = E.one_se_lambda(grid)
    probed = [l2sp_name(10.0**j) for j in record["probed_decades"]]
    return {
        "lambda_star": chosen,
        "lambda_best": best,
        **record,
        "grid": sorted(grid),
        "retention_r": {
            n: retention[n] for n in ["M7", "M5", *sorted(set(probed + names))] if n in retention
        },
    }


def lambda_selection(cfg: dict, dataset: str, cities: np.ndarray) -> np.ndarray | None:
    """Stations that choose lambda*: all, or all outside datasets.<d>.lambda_selection_exclude_cities.

    CHARGED excludes SZH, which overlaps UrbanEV (scope of 2026-10-17): its lambda* then comes
    from the other five cities, and SZH is scored with it as a separately reported city.
    """
    excluded = cfg["datasets"][dataset].get("lambda_selection_exclude_cities", [])
    if not excluded:
        return None
    selection = ~np.isin(cities, excluded)
    if not selection.any():
        raise ValueError(
            f"{dataset}: no stations left to choose lambda* after excluding {excluded}"
        )
    return selection


def m10_reference(
    cfg: dict,
    dataset: str,
    seed: int,
    k: int,
    maes: dict[str, np.ndarray],
    lam_star: float,
    selection: np.ndarray | None = None,
) -> dict:
    """Add the oracle row M10 to maes (final only) and return its lambda record.

    M10 is the evaluated candidate (final lambda_grid plus the locked dev lambda*, i.e. M8) with
    the lowest final mean log relative MAE for this (seed, k): a declared ceiling, never a choice.
    """
    candidates = [l2sp_name(lam) for lam in cfg["lambda_grid"]] + ["M8"]
    keep = slice(None) if selection is None else selection
    best, scores = E.oracle_choice({n: maes[n][keep] for n in candidates}, maes["M1"][keep])
    maes["M10"] = maes[best]
    return {
        "dataset": dataset,
        "seed": seed,
        "k": k,
        "lambda_star": lam_star,
        "lambda_star_source": "dev, locked in the final config",
        "m10_reference_row": best,
        "m10_mean_log_rel": scores,
    }


def m9_schedule(
    k_grid: list[int], lam_star: dict[int, float]
) -> tuple[tuple[float, float], ...] | None:
    """M9's (log k, log lambda*(k)) points, or None unless lambda* covers the whole k_grid.

    A partial dev run (--k-list) knows lambda* for its own k only; --m9-from adds M9 later.
    """
    if set(lam_star) != set(k_grid):
        return None
    return tuple((float(np.log(k)), float(np.log(lam_star[k]))) for k in sorted(lam_star))


def own_row_settings(resolved: dict) -> R.TrainSettings | None:
    """M3's own tuned settings (#139 rule 4), or None when it shares the source-row "train"."""
    unknown = set(resolved["row_train"]) - {"M3"}
    if unknown:
        raise ValueError(f"per-row settings are only supported for M3, not {sorted(unknown)}")
    if "M3" not in resolved["row_train"]:
        return None
    return R.TrainSettings(**resolved["row_train"]["M3"])


def replay_random_row(
    variant: R.Variant,
    settings: R.TrainSettings,
    series: np.ndarray,
    calendar: np.ndarray,
    scale: np.ndarray,
    k: int,
    eval_days: int,
    seed: int,
    device: str,
) -> np.ndarray:
    """Replay a random-init row alone with its own settings, as tools/coldstart_tune.py does.

    Its lambda is 0 and it never starts from the source model, so the anchor passed to
    replay_neural is a shape-only random init that matches the row's own hidden/head/backbone.
    """
    import torch

    from ev_coldstart.model import init_params

    generator = torch.Generator().manual_seed(seed)
    shapes = init_params(
        1, settings.hidden, settings.head, generator, device, backbone=settings.backbone
    )
    out = R.replay_neural(
        [variant], series, calendar, scale, k, eval_days, shapes, settings, seed, device
    )
    return out[variant.name]


def run_dataset(
    cfg: dict,
    dataset: str,
    run_dir: Path,
    data_root: Path,
    device: str,
    chronos,
    cross_lambda: dict[int, float] | None = None,
    final_lambda: dict[int, float] | None = None,
    chronos_cache: Path | None = None,
    k_list: list[int] | None = None,
    m9_lambda: dict[int, float] | None = None,
) -> dict:
    """final_lambda (locked dev lambda*(k)) switches to the final role: all final stations.

    M11 (Chronos-2, seed-independent) is forecast once per k, with the first seed; chronos_cache
    lets separate jobs share those forecasts (tools/coldstart_chronos_cache.py).

    k_list runs stage one for these k only; a partial dev run then has no M9 (it needs lambda*
    for the whole k_grid). m9_lambda (one seed's lambda*(k) from partial runs) replays only M9.
    """
    spec = cfg["datasets"][dataset]
    search = None if final_lambda is not None else cfg.get("lambda_search")
    if search is not None and search.get("mode") != "bracket":
        raise ValueError(f"unknown lambda_search mode: {search.get('mode')}")
    panel, input_hashes = load_panel(dataset, spec["files"], data_root)
    forced = set(json.loads(L.resolve(cfg["forced_source_file"]).read_text())["stations"])
    role = "dev" if final_lambda is None else "final"
    counts, source_mask, eval_mask = cohort(
        panel,
        cfg["salt"],
        forced,
        cfg.get("dev_subset", 0),
        role,
        read_cohort(cfg, dataset, input_hashes),
    )
    LOGGER.info("%s cohort %s", dataset, json.dumps(counts))
    days = D.DATASETS[dataset]["days"]
    t0 = panel.t0_index
    eval_days = days - t0
    calendars = city_calendars(panel, days).reshape(len(panel.keys), days * D.HOURS, -1)
    flat = panel.values.reshape(len(panel.keys), -1)
    resolved = dataset_settings(cfg, dataset)
    settings = R.TrainSettings(**resolved["train"])
    pretrain = resolved["pretrain"]
    # Tuning pretrains with its base lr (tools/coldstart_tune.py); "pretrain.lr" reproduces that.
    pre_settings = R.TrainSettings(**{**resolved["train"], "lr": pretrain.get("lr", settings.lr)})
    m3_settings = own_row_settings(resolved)
    resolved["m3_settings"] = "train" if m3_settings is None else "row_train.M3"

    src_series, src_cal = source_inputs(flat, calendars, source_mask, t0)
    scope = pretrain.get("source_scope", "dataset")
    src_groups = R.source_groups(panel.cities[source_mask], scope)

    ev = panel.subset(eval_mask)
    ev_cal = calendars[eval_mask]
    ev_flat = flat[eval_mask]
    mask = E.scoring_mask(ev.values, t0, eval_days)
    ev_groups = R.source_groups(ev.cities, scope)
    selection = lambda_selection(cfg, dataset, ev.cities)
    rows = []
    lambda_table = []
    pretrain_log = {}
    chronos_log = []
    for seed in cfg["seeds"]:
        source, names, pretrain_log[seed] = R.pretrain_sources(
            src_series, src_cal, src_groups, pre_settings, pretrain, seed, device
        )
        source_index = R.source_rows(ev_groups, names)
        stage_one: dict[int, dict[str, np.ndarray]] = {}
        lam_star: dict[int, float] = {}
        for k in [] if m9_lambda is not None else k_list or cfg["k_grid"]:
            series, cal, scale = k_inputs(ev_flat, ev_cal, t0, k, eval_days)
            preds = R.replay_naive(ev.values, t0, k, eval_days)
            if chronos is not None and seed == cfg["seeds"][0]:
                chronos_started = time.time()
                batch = cfg["chronos"]["batch"]
                key = chronos_key(ev.values, t0, k, eval_days, cfg["chronos"]["model"], batch)
                preds["M11"], record = cached_forecast(
                    chronos_cache,
                    dataset,
                    key,
                    (len(ev.values), eval_days, D.HOURS),
                    lambda: R.replay_chronos(chronos, ev.values, t0, k, eval_days, batch),
                )
                chronos_log.append({"k": k, **record})
                LOGGER.info("%s k %d chronos %.0fs", dataset, k, time.time() - chronos_started)
            variants = [R.Variant("M5", "source", trains=False), R.Variant("M7", "source", 0.0)]
            if search is None:
                variants += [R.Variant(l2sp_name(lam), "source", lam) for lam in cfg["lambda_grid"]]
            if final_lambda is not None:
                variants.append(R.Variant("M8", "source", final_lambda[k]))
            if k >= 2 and m3_settings is None:  # M3 shares the source-row settings
                variants.append(R.Variant("M3", "random", 0.0))
            if cross_lambda is not None:
                variants.append(R.Variant("M8prime", "source", cross_lambda[k]))
            maes = {name: E.station_mae(p, ev.values, mask, t0) for name, p in preds.items()}
            retention: dict[str, float] = {}

            def replay(batch: list[R.Variant]) -> None:
                """Replay neural variants for this (seed, k); add station MAE and mean r."""
                started = time.time()
                distances: dict[str, np.ndarray] = {}
                out = R.replay_neural(
                    batch,
                    series,
                    cal,
                    scale,
                    k,
                    eval_days,
                    source,
                    settings,
                    seed,
                    device,
                    distances,
                    source_index,
                )
                maes.update({n: E.station_mae(p, ev.values, mask, t0) for n, p in out.items()})
                retention.update({n: float(d.mean()) for n, d in distances.items()})
                LOGGER.info(
                    "%s seed %d k %d %d variants %.0fs",
                    dataset,
                    seed,
                    k,
                    len(batch),
                    time.time() - started,
                )

            replay(variants)
            if k >= 2 and m3_settings is not None:
                m3 = replay_random_row(
                    R.Variant("M3", "random", 0.0),
                    m3_settings,
                    series,
                    cal,
                    scale,
                    k,
                    eval_days,
                    seed,
                    device,
                )
                maes["M3"] = E.station_mae(m3, ev.values, mask, t0)
            stage_one[k] = maes
            if final_lambda is not None:
                lam_star[k] = final_lambda[k]
                lambda_table.append(
                    m10_reference(cfg, dataset, seed, k, maes, final_lambda[k], selection)
                )
            elif search is not None:
                record = select_by_bracket(search, maes, retention, replay, selection)
                lam_star[k] = record["lambda_star"]
                maes["M8"] = maes[l2sp_name(lam_star[k])]
                lambda_table.append({"dataset": dataset, "seed": seed, "k": k, **record})

        for k, maes in stage_one.items():
            if k in lam_star:  # already chosen by bracketing
                continue
            keep = slice(None) if selection is None else selection
            grid = {
                lam: np.log(maes[f"L2SP_{lam:g}"][keep] / maes["M1"][keep])
                for lam in cfg["lambda_grid"]
            }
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
        if m9_lambda is not None:
            lam_star = m9_lambda
        elif final_lambda is not None:
            lam_star = {k: final_lambda[k] for k in cfg["k_grid"]}
        schedule = m9_schedule(cfg["k_grid"], lam_star)
        for k in k_list or cfg["k_grid"]:
            maes = stage_one.setdefault(k, {})
            if schedule is not None:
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
                    source_index=source_index,
                )
                maes["M9"] = E.station_mae(m9["M9"], ev.values, mask, t0)
            for name, mae in maes.items():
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
        "settings": resolved,
        "input_sha256": input_hashes,
        "rows": rows,
        "lambda": lambda_table,
        "pretrain_loss": pretrain_log,
        "chronos": chronos_log,
    }


def summarise(rows: list[dict]) -> list[dict]:
    import pandas as pd

    frame = pd.DataFrame(rows)
    if "M1" not in set(frame.get("method", [])):  # an M9-only run has no baseline rows
        return []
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


def acceptance_scope(role: str, cfg: dict, m9_from: dict | None = None) -> str:
    if m9_from:
        return f"Row M9 only, from lambda*(k) of partial dev runs {', '.join(m9_from['run_ids'])}."
    if role == "final":
        return (
            "Single final run on all final stations with a locked config and analysis plan; "
            "M10 is an oracle reference ceiling, not a method."
        )
    settings = (
        f"tuned settings from {cfg['train_from']}"
        if cfg.get("train_from")
        else ("provisional (untuned) training settings")
    )
    return f"Dev end-to-end run with {settings}; dev stations only, not a final result."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument(
        "--out", required=True, help="Root folder; a new run directory is created inside"
    )
    parser.add_argument("--data-root", default=str(ROOT))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--no-chronos", action="store_true")
    parser.add_argument(
        "--chronos-cache", help="Folder of M11 forecasts shared by jobs, keyed by an input hash"
    )
    parser.add_argument("--seeds", type=int, nargs="+", help="Override config seeds (recorded)")
    parser.add_argument("--window-sampling", choices=[R.WINDOW_SAMPLING], help="Opt in on dev")
    parser.add_argument("--datasets", nargs="+", help="Run only these datasets (recorded)")
    parser.add_argument(
        "--lambda-from",
        nargs="+",
        help="manifest.json of the other dataset's dev runs (seeds pooled); adds row M8prime",
    )
    parser.add_argument(
        "--role",
        choices=("dev", "final"),
        default="dev",
        help="final: locked config only, all final stations, adds the M10 oracle reference",
    )
    parser.add_argument("--k-list", type=int, nargs="+", help="Run only these k (recorded)")
    parser.add_argument(
        "--m9-from", nargs="+", help="Partial dev run dirs of one (dataset, seed): replay only M9"
    )
    args = parser.parse_args(argv)
    if args.m9_from and (args.k_list or args.seeds or args.datasets or args.lambda_from):
        parser.error("--m9-from takes dataset, seed and k from its source runs")
    if args.m9_from and args.role == "final":
        parser.error("partial final runs already include M9; --m9-from is for dev runs")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    lock = None
    if args.role == "final":
        if args.window_sampling:
            parser.error("--role final must use the window sampling scheme from the lock")
        if args.lambda_from or args.no_chronos:
            parser.error("--role final takes lambda* from the locked config and needs Chronos")
        try:
            lock = L.verify_lock(Path(args.config), Path(args.data_root))
        except L.LockError as error:
            print(f"refused: final run not allowed: {error}")
            return 1
    cfg = json.loads(Path(args.config).read_text())
    config_sha256 = hashlib.sha256(Path(args.config).read_bytes()).hexdigest()
    overrides: dict = {}
    if args.window_sampling:
        cfg["train"]["window_sampling"] = overrides["window_sampling"] = args.window_sampling
    if args.k_list:
        if not set(args.k_list) <= set(cfg["k_grid"]) or len(set(args.k_list)) < len(args.k_list):
            parser.error(f"--k-list must list distinct k of the k_grid {cfg['k_grid']}")
        overrides["k_list"] = sorted(args.k_list)
    m9_from = None
    if args.m9_from:
        try:
            m9_from = m9_sources([Path(p) for p in args.m9_from], config_sha256, cfg["k_grid"])
        except ValueError as error:
            print(f"refused: {error}")
            return 1
        if not same_code(m9_from["code_version"], code_version()):
            print(f"refused: M9 must use the source runs' code {m9_from['code_version']}")
            return 1
        args.seeds, args.datasets = [m9_from["seed"]], [m9_from["dataset"]]
        overrides["m9_from"] = m9_from["run_ids"]
    if args.seeds:
        if lock and not set(args.seeds) <= set(cfg["seeds"]):
            parser.error(f"--seeds must be a subset of the locked seeds {cfg['seeds']}")
        cfg["seeds"] = overrides["seeds"] = args.seeds
    if args.datasets:
        cfg["datasets"] = {d: cfg["datasets"][d] for d in args.datasets}
        overrides["datasets"] = args.datasets
    lambda_from, cross_lambda = None, {d: None for d in cfg["datasets"]}
    final_lambda = {d: None for d in cfg["datasets"]}
    if lock:
        table = cfg["dev_lambda_star"]["lambda_star"]
        lambda_from = {
            "lambda_star": {d: {int(k): v for k, v in t.items()} for d, t in table.items()}
        }
        final_lambda = {d: lambda_from["lambda_star"][d] for d in cfg["datasets"]}
    elif args.lambda_from:
        lambda_from = lambda_from_manifests([Path(p) for p in args.lambda_from])
    if lambda_from:
        cross_lambda = {
            d: cross_dataset_lambda(lambda_from, d, cfg["k_grid"]) for d in cfg["datasets"]
        }
        lambda_from["used"] = cross_lambda
    if lock:
        try:
            L.refuse_repeat_final(Path(args.out), lock["config_sha256"], cfg, args.k_list)
        except L.LockError as error:
            print(f"refused: {error}")
            return 1
    version = code_version()
    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    seeds = "-".join(str(x) for x in cfg["seeds"])
    prefix = "final" if lock else "coldstart"
    run_id = f"{prefix}-{stamp}-{version['commit'][:7]}-s{seeds}"
    if args.k_list:
        run_id += "-k" + "-".join(str(k) for k in overrides["k_list"])
    if m9_from:
        run_id += "-m9"
    run_dir = Path(args.out) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    started = time.time()

    chronos = None
    if not args.no_chronos and cfg.get("chronos") and not m9_from:
        from chronos import Chronos2Pipeline

        chronos = Chronos2Pipeline.from_pretrained(cfg["chronos"]["model"], device_map=args.device)

    import torch

    results = {
        d: run_dataset(
            cfg,
            d,
            run_dir,
            Path(args.data_root),
            args.device,
            chronos,
            cross_lambda[d],
            final_lambda[d],
            Path(args.chronos_cache) if args.chronos_cache else None,
            overrides.get("k_list"),
            m9_from["lambda_star"] if m9_from else None,
        )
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
        "role": args.role,
        "acceptance_scope": acceptance_scope(args.role, cfg, m9_from),
        "partial_k": bool(args.k_list),
        "m9_from": m9_from,
        "lock": lock,
        "config": cfg,
        "cli_overrides": overrides,
        "lambda_from": lambda_from,
        "chronos_cache": args.chronos_cache,
        "config_sha256": config_sha256,
        "station_mae_sha256": sha256_file(run_dir / "station_mae.csv"),
        "window_sampling": cfg["train"].get("window_sampling", R.LEGACY_WINDOW_SAMPLING),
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
            d: {
                k: res[k]
                for k in (
                    "counts",
                    "settings",
                    "input_sha256",
                    "lambda",
                    "pretrain_loss",
                    "chronos",
                )
            }
            for d, res in results.items()
        },
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    if summary:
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
