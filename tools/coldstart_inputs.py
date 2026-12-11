"""Inputs a cold-start run takes from earlier artifacts (#139, #141).

Tuned training settings (tools/coldstart_select_settings.py) are merged per dataset, and dev
lambda*(k) is pooled over dev run manifests for M8prime and for the locked final config.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def resolve(path: str) -> Path:
    """A repository-relative path, or an absolute one unchanged."""
    candidate = Path(path)
    return candidate if candidate.is_absolute() else ROOT / candidate


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 22), b""):
            digest.update(block)
    return digest.hexdigest()


def read_cohort(cfg: dict, dataset: str, input_hashes: dict) -> dict[str, str] | None:
    if not cfg.get("cohort_file"):
        return None
    path = resolve(cfg["cohort_file"])
    manifest = json.loads(path.read_bytes())
    if manifest["salt"] != cfg["salt"] or manifest["forced_source_sha256"] != sha256_file(
        resolve(cfg["forced_source_file"])
    ):
        raise ValueError(f"{path}: frozen cohort has a different salt or forced-source list")
    entry = manifest["datasets"][dataset]
    if entry["input_sha256"] != input_hashes:
        raise ValueError(f"{path}: frozen cohort has different hourly inputs for {dataset}")
    return entry["stations"]


PRETRAIN_PREFIX = "pretrain."


def split_params(params: dict) -> tuple[dict, dict]:
    """Split suggested values into TrainSettings fields and pretrain.<key> overrides."""
    train = {k: v for k, v in params.items() if not k.startswith(PRETRAIN_PREFIX)}
    pretrain = {
        k.removeprefix(PRETRAIN_PREFIX): v
        for k, v in params.items()
        if k.startswith(PRETRAIN_PREFIX)
    }
    return train, pretrain


def lambda_from_manifests(paths: list[Path]) -> dict:
    """Dev lambda*(k) per dataset pooled over dev runs: geometric median over their seeds."""
    by_k: dict[str, dict[int, dict[int, float]]] = {}
    run_ids = []
    for path in paths:
        manifest = json.loads(path.read_text())
        if manifest.get("role", "dev") != "dev":
            raise ValueError(f"{path} is not a dev run; lambda* is only taken from dev")
        run_ids.append(manifest.get("run_id"))
        for dataset, result in manifest["datasets"].items():
            for record in result["lambda"]:
                seeds = by_k.setdefault(dataset, {}).setdefault(int(record["k"]), {})
                if int(record["seed"]) in seeds:
                    raise ValueError(f"{dataset} k={record['k']} seed {record['seed']} twice")
                seeds[int(record["seed"])] = float(record["lambda_star"])
    table = {
        d: {k: float(np.exp(np.median(np.log(list(v.values()))))) for k, v in t.items()}
        for d, t in by_k.items()
    }
    return {
        "paths": [str(p) for p in paths],
        "sha256": {str(p): sha256_file(p) for p in paths},
        "run_ids": run_ids,
        "lambda_star": table,
    }


def same_code(a: dict, b: dict) -> bool:
    """Same ev_coldstart/ and tools/ trees (or commit, for older runs) and the same dirty flag."""
    return a.get("trees", a["commit"]) == b.get("trees", b["commit"]) and a["dirty"] == b["dirty"]


def m9_sources(runs: list[Path], config_sha256: str, k_grid: list[int]) -> dict:
    """lambda*(k) of one (dataset, seed) from partial dev runs (--k-list) for a later M9 run.

    The runs must share the config bytes and code (same_code), and together cover every k of the
    k_grid exactly once; each run's lambda records must match its own k list.
    """
    manifests = [json.loads((run / "manifest.json").read_text()) for run in runs]
    lambda_star: dict[int, float] = {}
    for run, m in zip(runs, manifests):
        if m.get("role", "dev") != "dev" or not m.get("partial_k") or m.get("m9_from"):
            raise ValueError(f"{run} is not a partial dev run (--k-list)")
        if m["config_sha256"] != config_sha256:
            raise ValueError(f"{run} used another config (sha256 {m['config_sha256']})")
        if not same_code(m["code_version"], manifests[0]["code_version"]):
            raise ValueError(f"{run} used other code than {runs[0]}")
        if len(m["config"]["datasets"]) != 1 or len(m["config"]["seeds"]) != 1:
            raise ValueError(f"{run} must hold one dataset and one seed")
        (dataset,), (seed,) = m["config"]["datasets"], m["config"]["seeds"]
        if (dataset, seed) != (
            *manifests[0]["config"]["datasets"],
            *manifests[0]["config"]["seeds"],
        ):
            raise ValueError(f"{run} is not the same (dataset, seed) as {runs[0]}")
        records = {int(r["k"]): float(r["lambda_star"]) for r in m["datasets"][dataset]["lambda"]}
        ks = m["cli_overrides"]["k_list"]
        if sorted(records) != sorted(ks):
            raise ValueError(f"{run} has lambda* for k={sorted(records)}, ran k={ks}")
        if set(ks) & set(lambda_star):
            raise ValueError(f"k={sorted(set(ks) & set(lambda_star))} appears in two runs")
        lambda_star.update(records)
    if sorted(lambda_star) != sorted(k_grid):
        raise ValueError(f"runs cover k={sorted(lambda_star)}, the k_grid is {sorted(k_grid)}")
    return {
        "dataset": dataset,
        "seed": seed,
        "lambda_star": lambda_star,
        "code_version": manifests[0]["code_version"],
        "run_ids": [m["run_id"] for m in manifests],
        "manifest_sha256": {
            m["run_id"]: sha256_file(r / "manifest.json") for r, m in zip(runs, manifests)
        },
    }


def cross_dataset_lambda(source: dict, dataset: str, k_grid: list[int]) -> dict[int, float]:
    """M8': lambda*(k) of the one other dataset in source, not re-tuned on this dataset."""
    others = [d for d in source["lambda_star"] if d != dataset]
    if len(others) != 1:
        raise ValueError(f"--lambda-from needs exactly one dataset other than {dataset}: {others}")
    table = source["lambda_star"][others[0]]
    missing = [k for k in k_grid if k not in table]
    if missing:
        raise ValueError(f"--lambda-from has no lambda* for k={missing} of {others[0]}")
    return {k: table[k] for k in k_grid}


def dataset_settings(cfg: dict, dataset: str) -> dict:
    """Global train/pretrain < train_from[dataset] < datasets.<name> overrides (recorded).

    A train_from entry is either the older flat {"train", "pretrain"} (every neural row shares
    it) or {"source_rows": {...}, "M3": {...}} from tools/coldstart_select_settings.py. Then
    "train"/"pretrain" come from source_rows and row_train["M3"] holds M3's own settings, merged
    in the same order. row_train is empty when every neural row shares "train".
    """
    tuned: dict = {}
    row_tuned: dict = {}
    record: dict = {"train_from": None}
    if cfg.get("train_from"):
        path = resolve(cfg["train_from"])
        if not path.exists():
            raise FileNotFoundError(
                f"train_from {cfg['train_from']} does not exist; "
                "create it with tools/coldstart_select_settings.py first"
            )
        tuned = json.loads(path.read_text())["datasets"].get(dataset, {})
        if not tuned:
            raise ValueError(f"train_from {cfg['train_from']} has no settings for {dataset}")
        record["train_from"] = {"path": cfg["train_from"], "sha256": sha256_file(path)}
        if "source_rows" in tuned:
            row_tuned = {row: entry for row, entry in tuned.items() if row != "source_rows"}
            tuned = tuned["source_rows"]
    spec = cfg["datasets"][dataset]
    record["train"] = {**cfg["train"], **tuned.get("train", {}), **spec.get("train", {})}
    record["pretrain"] = {
        **cfg["pretrain"],
        **tuned.get("pretrain", {}),
        **spec.get("pretrain", {}),
    }
    record["row_train"] = {
        row: {**cfg["train"], **entry["train"], **spec.get("train", {})}
        for row, entry in row_tuned.items()
    }
    record["row_settings_from"] = {
        row: {key: entry.get(key) for key in ("run_id", "objective", "manifest_sha256")}
        for row, entry in row_tuned.items()
    }
    return record
