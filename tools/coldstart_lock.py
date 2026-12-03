"""Freeze the single final cold-start run (#139 §5 rule 5, §8; #141).

Usage:
  python -m tools.coldstart_lock fill-lambda --config configs/coldstart/e2e-final-v1.json \
      --manifests <dev run>/manifest.json [...]
  python -m tools.coldstart_lock lock --config configs/coldstart/e2e-final-v1.json

fill-lambda writes dev lambda*(k) per dataset (geometric median over the dev seed runs) into an
unlocked final config. lock writes configs/coldstart/locks/<config-stem>.lock.json for a config
with "locked": true; it records the SHA-256 of the config bytes, of the committed analysis plan,
of tools/coldstart_analyze.py and of every file the config references. It never overwrites a lock.
verify_lock() is the guard that tools/coldstart_e2e.py --role final runs before any work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from tools.coldstart_inputs import ROOT, lambda_from_manifests, resolve

DEFAULT_PLAN = "docs/data/COLDSTART_ANALYSIS_PLAN.md"
ANALYSIS_CODE = "tools/coldstart_analyze.py"
PLACEHOLDER = "TODO"


class LockError(RuntimeError):
    """The final run is not allowed: the lock is missing, stale or the config is incomplete."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def refuse_repeat_final(out: Path, config_sha256: str, cfg: dict) -> None:
    """The final run happens once: refuse a (dataset, seed) already in a final run under out.

    Only run directories under the same --out root are visible; jobs split across machines must
    use one shared root (for example the Drive folder) or be checked when results are combined.
    """
    wanted = {(d, s) for d in cfg["datasets"] for s in cfg["seeds"]}
    for manifest_path in sorted(out.glob("final-*/manifest.json")):
        done = json.loads(manifest_path.read_text())
        if done.get("config_sha256") != config_sha256:
            continue
        ran = {(d, s) for d in done["config"]["datasets"] for s in done["config"]["seeds"]}
        if wanted & ran:
            raise LockError(f"final already ran {sorted(wanted & ran)} in {manifest_path.parent}")


def lock_path(config: Path) -> Path:
    return config.parent / "locks" / f"{config.stem}.lock.json"


def referenced_files(cfg: dict) -> list[str]:
    return [cfg["forced_source_file"], *([cfg["train_from"]] if cfg.get("train_from") else [])]


def _placeholders(value, where: str = "") -> list[str]:
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _placeholders(v, f"{where}.{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _placeholders(v, f"{where}[{i}]")]
    return [where.lstrip(".")] if isinstance(value, str) and PLACEHOLDER in value else []


def final_config_problems(cfg: dict) -> list[str]:
    """Everything that stops a config from being a complete, frozen final config."""
    problems = []
    if cfg.get("locked") is not True:
        problems.append('config does not have "locked": true')
    if "lambda_search" in cfg:
        problems.append("final configs must not search lambda (dev only); remove lambda_search")
    grid = cfg.get("lambda_grid")
    if not isinstance(grid, list) or not grid:
        problems.append("lambda_grid (the evaluated final grid for M10) is empty")
    elif not all(isinstance(x, (int, float)) and x > 0 for x in grid):
        problems.append("lambda_grid must hold positive numbers")
    dev_lambda = cfg.get("dev_lambda_star")
    table = dev_lambda.get("lambda_star", {}) if isinstance(dev_lambda, dict) else {}
    for dataset in cfg.get("datasets", {}):
        missing = [k for k in cfg.get("k_grid", []) if str(k) not in table.get(dataset, {})]
        if missing:
            problems.append(f"dev_lambda_star has no lambda* for {dataset} k={missing}")
    problems += [f"placeholder left at {p}" for p in _placeholders(cfg)]
    problems += [f"missing file {f}" for f in referenced_files(cfg) if not resolve(f).exists()]
    return problems


def committed_unchanged(path: Path) -> bool:
    """True when path is tracked by git and identical to HEAD."""

    def git(*args: str) -> int:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True).returncode

    try:
        rel = str(path.resolve().relative_to(ROOT.resolve()))
    except ValueError:  # outside the repository, so not committed here
        return False
    return (
        git("ls-files", "--error-unmatch", rel) == 0
        and git("diff", "--quiet", "HEAD", "--", rel) == 0
    )


def build_lock(config: Path, plan: str = DEFAULT_PLAN) -> dict:
    cfg = json.loads(config.read_bytes())
    problems = final_config_problems(cfg)
    plan_path = resolve(plan)
    if not plan_path.exists():
        problems.append(f"analysis plan {plan} does not exist")
    elif not committed_unchanged(plan_path):
        problems.append(f"analysis plan {plan} is not committed or differs from HEAD")
    if problems:
        raise LockError("; ".join(problems))
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    return {
        "config": config.name,
        "config_sha256": sha256_bytes(config.read_bytes()),
        "analysis_plan": plan,
        "analysis_plan_sha256": sha256_bytes(plan_path.read_bytes()),
        "analysis_code": ANALYSIS_CODE,
        "analysis_code_sha256": sha256_bytes(resolve(ANALYSIS_CODE).read_bytes()),
        "referenced_sha256": {
            f: sha256_bytes(resolve(f).read_bytes()) for f in referenced_files(cfg)
        },
        "locked_at_commit": commit,
        "created_utc": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
    }


def write_lock(config: Path, plan: str = DEFAULT_PLAN) -> Path:
    path = lock_path(config)
    if path.exists():
        raise LockError(f"{path} already exists; a lock is never overwritten")
    record = build_lock(config, plan)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1) + "\n")
    return path


def verify_lock(config: Path) -> dict:
    """Raise LockError unless config, analysis plan, analysis code and inputs match the lock."""
    path = lock_path(config)
    if not path.exists():
        raise LockError(f"no lock file {path}; run tools/coldstart_lock.py lock first")
    lock = json.loads(path.read_text())
    cfg = json.loads(config.read_bytes())
    problems = final_config_problems(cfg)
    if sha256_bytes(config.read_bytes()) != lock["config_sha256"]:
        problems.append("config bytes do not match config_sha256 in the lock")
    plan = resolve(lock["analysis_plan"])
    if not plan.exists() or sha256_bytes(plan.read_bytes()) != lock["analysis_plan_sha256"]:
        problems.append(f"analysis plan {lock['analysis_plan']} does not match the lock")
    elif not committed_unchanged(plan):
        problems.append(f"analysis plan {lock['analysis_plan']} is not committed at HEAD")
    code = resolve(lock["analysis_code"])
    if sha256_bytes(code.read_bytes()) != lock["analysis_code_sha256"]:
        problems.append(f"{lock['analysis_code']} changed after locking")
    for name, digest in lock["referenced_sha256"].items():
        if not resolve(name).exists() or sha256_bytes(resolve(name).read_bytes()) != digest:
            problems.append(f"referenced file {name} does not match the lock")
    if problems:
        raise LockError("; ".join(problems))
    return {"path": str(path), **lock}


def fill_dev_lambda(config: Path, manifests: list[Path]) -> dict:
    """Write dev lambda*(k) into an unlocked final config (refuses a locked one)."""
    cfg = json.loads(config.read_text())
    if cfg.get("locked"):
        raise LockError("config is locked; dev lambda* can only be filled before locking")
    pooled = lambda_from_manifests(manifests)
    cfg["dev_lambda_star"] = {
        "rule": "geometric median of dev lambda*(k) over dev seed runs (#139 eq. 11)",
        "source_runs": pooled["run_ids"],
        "manifest_sha256": pooled["sha256"],
        "lambda_star": {
            d: {str(k): lam for k, lam in sorted(t.items())}
            for d, t in pooled["lambda_star"].items()
        },
    }
    config.write_text(json.dumps(cfg, indent=2) + "\n")
    return cfg["dev_lambda_star"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fill = sub.add_parser("fill-lambda", help="write dev lambda*(k) into an unlocked config")
    fill.add_argument("--config", required=True)
    fill.add_argument("--manifests", nargs="+", required=True, help="dev run manifest.json files")
    lock = sub.add_parser("lock", help="create the lock file for a locked final config")
    lock.add_argument("--config", required=True)
    lock.add_argument("--plan", default=DEFAULT_PLAN, help="committed analysis plan (repo path)")
    args = parser.parse_args(argv)
    try:
        if args.command == "fill-lambda":
            table = fill_dev_lambda(Path(args.config), [Path(m) for m in args.manifests])
            print(json.dumps(table, indent=1))
        else:
            print(f"lock written: {write_lock(Path(args.config), args.plan)}")
    except LockError as error:
        print(f"refused: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
