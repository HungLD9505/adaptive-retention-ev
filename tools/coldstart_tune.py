"""TPE tuning of training settings for one method row on dev tuning stations (#139, #141).

Usage: python -m tools.coldstart_tune --config configs/coldstart/tune-dev-v1.json --out <root>
       --dataset urbanev --row M7 --trials 30 --seed 0

The tuning stations are dev stations outside the coldstart_e2e evaluation subset, chosen by a
salted hash, so tuning and evaluation never share a station. The objective is the mean
per-station log(MAE / MAE_M1) over the configured k list (lower is better). Each row must get
the same --trials budget (#139 rule 4); the caller ensures this and the manifest records it.
Search keys are TrainSettings fields, or "pretrain.<key>" (for example pretrain.epochs) to
search the source pretraining as well; pretraining is cached per (hidden, head, pretrain keys).
Writes a new run directory (never overwrites) with manifest.json and trials.csv.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import logging
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ev_coldstart import data as D
from ev_coldstart import evaluate as E
from ev_coldstart import replay as R
from tools import coldstart_e2e as C
from tools.coldstart_inputs import split_params

LOGGER = logging.getLogger("coldstart.tune")
ROOT = C.ROOT
TUNE_SALT_SUFFIX = "|tune-subset"
FIXED_ROWS = {
    "M3": R.Variant("M3", "random", 0.0),
    "M5": R.Variant("M5", "source", trains=False),
    "M7": R.Variant("M7", "source", 0.0),
}


def row_variant(row: str) -> R.Variant:
    """M3, M5, M7 or L2SP_<lambda> (a fixed-lambda source row)."""
    if row in FIXED_ROWS:
        return FIXED_ROWS[row]
    if row.startswith("L2SP_"):
        return R.Variant(row, "source", float(row.removeprefix("L2SP_")))
    raise ValueError(f"unsupported row {row!r}; use M3, M5, M7 or L2SP_<lambda>")


def tuning_mask(panel: D.Panel, salt: str, forced: set[str], dev_subset: int, size: int):
    """Kept dev stations outside the e2e evaluation subset, first `size` by a salted hash."""
    _, _, eval_mask = C.cohort(panel, salt, forced, dev_subset)
    counts, source_mask, all_dev = C.cohort(panel, salt, forced, len(panel.keys))
    pool = np.flatnonzero(all_dev & ~eval_mask)
    order = sorted(pool, key=lambda i: D.unit_hash(panel.keys[i], salt + TUNE_SALT_SUFFIX))
    mask = np.zeros(len(panel.keys), dtype=bool)
    mask[order[:size]] = True
    return counts, source_mask, eval_mask, mask


def suggest(trial, space: dict) -> dict:
    params = {}
    for name, spec in space.items():
        if "choices" in spec:
            params[name] = trial.suggest_categorical(name, spec["choices"])
        elif "log" in spec:
            params[name] = trial.suggest_float(name, *spec["log"], log=True)
        else:
            params[name] = trial.suggest_float(name, *spec["range"])
    return params


def run_study(cfg: dict, args: argparse.Namespace) -> dict:
    import optuna
    import torch

    from ev_coldstart.model import init_params

    spec = cfg["datasets"][args.dataset]
    panel, input_hashes = C.load_panel(args.dataset, spec["files"], Path(args.data_root))
    forced = set(json.loads((ROOT / cfg["forced_source_file"]).read_text())["stations"])
    counts, source_mask, eval_mask, tune = tuning_mask(
        panel, cfg["salt"], forced, cfg["dev_subset"], cfg["tune"]["subset"]
    )
    if not tune.any():
        raise ValueError("no dev stations left for tuning outside the evaluation subset")
    variant = row_variant(args.row)
    ks = [k for k in cfg["tune"]["k_list"] if variant.init == "source" or k >= 2]
    t0, days = panel.t0_index, D.DATASETS[args.dataset]["days"]
    eval_days = days - t0
    calendars = C.city_calendars(panel, days).reshape(len(panel.keys), days * D.HOURS, -1)
    flat = panel.values.reshape(len(panel.keys), -1)
    base = R.TrainSettings(**cfg["train"])
    train_keys, _ = split_params(dict.fromkeys(cfg["search"]))
    unknown = set(train_keys) - {f.name for f in dataclasses.fields(R.TrainSettings)}
    if unknown:
        raise ValueError(f"search keys are not TrainSettings fields: {sorted(unknown)}")

    tn = panel.subset(tune)
    tn_flat, tn_cal = flat[tune], calendars[tune]
    mask = E.scoring_mask(tn.values, t0, eval_days)
    naive = {k: R.replay_naive(tn.values, t0, k, eval_days)["M1"] for k in ks}
    m1 = {k: E.station_mae(naive[k], tn.values, mask, t0) for k in ks}
    pretrain_cache: dict[tuple, tuple[R.Params, np.ndarray | None]] = {}
    pretrain_log: dict[str, dict] = {}

    def source_for(settings: R.TrainSettings, overrides: dict):
        key = (settings.hidden, settings.head, *sorted(overrides.items()))
        if variant.init != "source":  # M3 never reads these weights (lambda 0); shapes only
            generator = torch.Generator().manual_seed(args.seed)
            return (
                init_params(
                    1, settings.hidden, settings.head, generator, args.device, settings.backbone
                ),
                None,
            ), False
        if key in pretrain_cache:
            return pretrain_cache[key], True
        # Pretraining keeps the base lr, so the cache key is (hidden, head, pretrain keys).
        pre = dataclasses.replace(base, hidden=settings.hidden, head=settings.head)
        pretrain = {**cfg["pretrain"], **overrides}
        scope = pretrain.get("source_scope", "dataset")
        series, cal = C.source_inputs(flat, calendars, source_mask, t0)
        groups = R.source_groups(panel.cities[source_mask], scope)
        started = time.time()
        params, names, log = R.pretrain_sources(
            series, cal, groups, pre, pretrain, args.seed, args.device
        )
        index = R.source_rows(R.source_groups(tn.cities, scope), names)
        pretrain_cache[key] = (params, index)
        pretrain_log["x".join(str(part) for part in key)] = {
            "lr": pre.lr,
            "pretrain": pretrain,
            "seconds": round(time.time() - started, 1),
            "groups": log,
        }
        return pretrain_cache[key], False

    def objective(trial) -> float:
        train, overrides = split_params(suggest(trial, cfg["search"]))
        settings = dataclasses.replace(base, **train)
        (source, source_index), cached = source_for(settings, overrides)
        trial.set_user_attr("pretrain_cached", cached)
        per_k = []
        for k in ks:
            series, cal, scale = C.k_inputs(tn_flat, tn_cal, t0, k, eval_days)
            preds = R.replay_neural(
                [variant],
                series,
                cal,
                scale,
                k,
                eval_days,
                source,
                settings,
                args.seed,
                args.device,
                source_index=source_index,
            )
            mae = E.station_mae(preds[variant.name], tn.values, mask, t0)
            per_k.append(float(np.mean(np.log(mae / m1[k]))))
            trial.set_user_attr(f"log_rel_k{k}", per_k[-1])
        return float(np.mean(per_k))

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    sampler = optuna.samplers.TPESampler(seed=args.seed)
    study = optuna.create_study(direction="minimize", sampler=sampler)
    study.optimize(objective, n_trials=args.trials)
    return {
        "study": study,
        "counts": counts,
        "input_sha256": input_hashes,
        "k_list": ks,
        "tuning_stations": list(tn.keys),
        "eval_subset_size": int(eval_mask.sum()),
        "pretrain": {"cache_key": ["hidden", "head", "pretrain keys"], "entries": pretrain_log},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True, help="Root folder; a new run directory is made")
    parser.add_argument("--data-root", default=str(ROOT))
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--row", required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--backbone", help="Override train.backbone (recorded in the manifest)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    cfg = json.loads(Path(args.config).read_text())
    if args.backbone:
        cfg["train"] = {**cfg["train"], "backbone": args.backbone}
    version = C.code_version()
    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    backbone = cfg["train"].get("backbone", "gru")
    run_id = (
        f"tune-{args.dataset}-{args.row}-{backbone}-{stamp}-{version['commit'][:7]}-s{args.seed}"
    )
    run_dir = Path(args.out) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    started = time.time()
    result = run_study(cfg, args)
    study = result.pop("study")

    import pandas as pd
    import torch

    trials = study.trials_dataframe(attrs=("number", "value", "params", "user_attrs", "state"))
    trials["state"] = trials["state"].astype(str)
    trials.to_csv(run_dir / "trials.csv", index=False)
    manifest = {
        "run_id": run_id,
        "issue": [139, 141],
        "acceptance_scope": "TPE tuning of training settings on dev tuning stations only; "
        "selects settings for a later run, not a result.",
        "config": cfg,
        "config_sha256": hashlib.sha256(Path(args.config).read_bytes()).hexdigest(),
        "cli": {k: v for k, v in vars(args).items() if k not in ("config", "out")},
        "code_version": version,
        "runtime": {
            "python": sys.version,
            "platform": platform.platform(),
            "torch": torch.__version__,
            "optuna": __import__("optuna").__version__,
            "device": args.device,
            "seconds": round(time.time() - started, 1),
        },
        "sampler": {"name": "TPESampler", "seed": args.seed},
        "budget": {"row": args.row, "trials": args.trials, "completed": len(trials)},
        "objective": "mean over k of mean per-station log(MAE / MAE_M1); minimise",
        "tuning_salt": cfg["salt"] + TUNE_SALT_SUFFIX,
        "best": {"value": study.best_value, "params": study.best_params},
        "trials": json.loads(trials.to_json(orient="records")),
        **result,
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str))
    print(pd.DataFrame(manifest["trials"]).to_string())
    print(f"best {study.best_value:.4f} {study.best_params}\nrun directory: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
