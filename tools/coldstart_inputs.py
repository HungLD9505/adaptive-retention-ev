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
    """Global train/pretrain < train_from[dataset] < datasets.<name> overrides (recorded)."""
    tuned: dict = {}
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
    spec = cfg["datasets"][dataset]
    record["train"] = {**cfg["train"], **tuned.get("train", {}), **spec.get("train", {})}
    record["pretrain"] = {
        **cfg["pretrain"],
        **tuned.get("pretrain", {}),
        **spec.get("pretrain", {}),
    }
    return record
