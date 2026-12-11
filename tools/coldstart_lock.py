"""Freeze the single final cold-start run (#139 §5 rule 5, §8; #141).

Usage:
  python -m tools.coldstart_lock fill-lambda --config configs/coldstart/e2e-final-v1.json \
      --manifests <dev run>/manifest.json [...]
  python -m tools.coldstart_lock propose-grid --config configs/coldstart/e2e-final-v1.json \
      --manifests <dev run>/manifest.json [...] [--write]
  python -m tools.coldstart_lock lock --config configs/coldstart/e2e-final-v1.json

fill-lambda writes dev lambda*(k) per dataset (geometric median over the dev seed runs) into an
unlocked final config. propose-grid prints the fixed final lambda_grid derived from the dev
bracketing records (see propose_lambda_grid) and writes it into an unlocked config with --write.
lock writes configs/coldstart/locks/<config-stem>.lock.json for a config
with "locked": true; it records the SHA-256 of the config bytes, of the committed analysis plan,
of tools/coldstart_analyze.py and of every file the config references. It never overwrites a lock.
verify_lock() is the guard that tools/coldstart_e2e.py --role final runs before any work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from tools.coldstart_inputs import ROOT, lambda_from_manifests, read_cohort, resolve, sha256_file

DEFAULT_PLAN = "docs/data/COLDSTART_ANALYSIS_PLAN.md"
ANALYSIS_CODE = "tools/coldstart_analyze.py"
PLACEHOLDER = "TODO"


class LockError(RuntimeError):
    """The final run is not allowed: the lock is missing, stale or the config is incomplete."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def refuse_repeat_final(
    out: Path, config_sha256: str, cfg: dict, k_list: list[int] | None = None
) -> None:
    """The final run happens once: refuse a (dataset, seed, k) already in a final run under out.

    k_list is this job's --k-list (default: the whole k_grid); a partial final run (its
    cli_overrides.k_list) only claims its own k. Only run directories under the same --out root
    are visible; jobs split across machines must use one shared root (for example the Drive
    folder) or be checked when results are combined.
    """

    def cells(datasets, seeds, ks) -> set:
        return {(d, s, int(k)) for d in datasets for s in seeds for k in ks}

    wanted = cells(cfg["datasets"], cfg["seeds"], k_list or cfg["k_grid"])
    for manifest_path in sorted(out.glob("final-*/manifest.json")):
        done = json.loads(manifest_path.read_text())
        if done.get("config_sha256") != config_sha256:
            continue
        ks = done.get("cli_overrides", {}).get("k_list") or done["config"]["k_grid"]
        ran = cells(done["config"]["datasets"], done["config"]["seeds"], ks)
        if wanted & ran:
            raise LockError(f"final already ran {sorted(wanted & ran)} in {manifest_path.parent}")


def lock_path(config: Path) -> Path:
    return config.parent / "locks" / f"{config.stem}.lock.json"


def referenced_files(cfg: dict) -> list[str]:
    return [cfg[key] for key in ("forced_source_file", "train_from", "cohort_file") if cfg.get(key)]


def execution_hashes() -> dict[str, str]:
    """Fingerprint the executed cold-start Python files across Windows and Linux checkouts."""
    paths = sorted((ROOT / "ev_coldstart").glob("*.py"))
    paths += sorted((ROOT / "tools").glob("coldstart_*.py"))
    return {
        path.relative_to(ROOT).as_posix(): sha256_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        for path in paths
    }


def input_hashes(cfg: dict, data_root: Path) -> dict[str, str]:
    names = sorted({name for spec in cfg["datasets"].values() for name in spec["files"]})
    try:
        return {name: sha256_file(data_root / name) for name in names}
    except OSError as error:
        raise LockError(f"could not read a configured hourly input: {error}") from error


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


def build_lock(config: Path, plan: str = DEFAULT_PLAN, data_root: Path = ROOT) -> dict:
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
        "execution_sha256": execution_hashes(),
        "input_sha256": input_hashes(cfg, data_root),
        "coverage": {
            "datasets": sorted(cfg["datasets"]),
            "seeds": cfg["seeds"],
            "k_grid": cfg["k_grid"],
        },
        "referenced_sha256": {
            f: sha256_bytes(resolve(f).read_bytes()) for f in referenced_files(cfg)
        },
        "locked_at_commit": commit,
        "created_utc": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
    }


def write_lock(config: Path, plan: str = DEFAULT_PLAN, data_root: Path = ROOT) -> Path:
    path = lock_path(config)
    if path.exists():
        raise LockError(f"{path} already exists; a lock is never overwritten")
    record = build_lock(config, plan, data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1) + "\n")
    return path


def verify_lock(config: Path, data_root: Path = ROOT) -> dict:
    """Raise LockError unless config, analysis plan, analysis code and inputs match the lock."""
    path = lock_path(config)
    if not path.exists():
        raise LockError(f"no lock file {path}; run tools/coldstart_lock.py lock first")
    lock = json.loads(path.read_text())
    cfg = json.loads(config.read_bytes())
    problems = final_config_problems(cfg)
    if cfg.get("cohort_file"):
        for tracked in (config, path, *(resolve(f) for f in referenced_files(cfg))):
            if not committed_unchanged(tracked):
                problems.append(f"{tracked} must be committed for Final")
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
    if lock.get("execution_sha256") != execution_hashes():
        problems.append("cold-start execution code does not match the lock")
    if not problems and lock.get("input_sha256") != input_hashes(cfg, data_root):
        problems.append("hourly inputs do not match the lock")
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
    verify_dev_sources(cfg, manifests)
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


def verify_dev_sources(cfg: dict, paths: list[Path]) -> None:
    """Accept λ only from matched-window dev runs with complete 0–2 seed coverage whose source
    scope (one model per dataset or per city) is the one the Final config declares."""
    from ev_coldstart.replay import WINDOW_SAMPLING

    expected = {(d, s, k) for d in cfg["datasets"] for s in (0, 1, 2) for k in cfg["k_grid"]}
    seen: set[tuple[str, int, int]] = set()
    inputs: dict[str, dict] = {}
    config_sha = None
    for path in paths:
        m = json.loads(path.read_bytes())
        if (
            m.get("role") != "dev"
            or m.get("lock") is not None
            or m.get("window_sampling") != WINDOW_SAMPLING
        ):
            raise LockError(f"{path}: expected a matched-window dev manifest")
        scope = cfg.get("pretrain", {}).get("source_scope", "dataset")
        dev_scopes = {
            info.get("settings", {}).get("pretrain", {}).get("source_scope", "dataset")
            for info in m["datasets"].values()
        }
        if dev_scopes != {scope}:
            raise LockError(f"{path}: dev source scope {sorted(dev_scopes)} is not {scope!r}")
        if m.get("code_version", {}).get("dirty") is not False or not m.get("config_sha256"):
            raise LockError(f"{path}: expected committed dev code and a config hash")
        config_sha = config_sha or m["config_sha256"]
        if m["config_sha256"] != config_sha:
            raise LockError(f"{path}: dev configs differ")
        if cfg.get("cohort_file"):
            verify_dev_scores(cfg, path, m)
        for dataset, info in m["datasets"].items():
            if (
                not info.get("input_sha256")
                or inputs.setdefault(dataset, info["input_sha256"]) != info["input_sha256"]
            ):
                raise LockError(f"{path}: dev hourly inputs differ for {dataset}")
            for row in info["lambda"]:
                cell = (dataset, int(row["seed"]), int(row["k"]))
                if cell not in expected or cell in seen:
                    raise LockError(f"{path}: unexpected or duplicate dev cell {cell}")
                lam = float(row["lambda_star"])
                if not math.isfinite(lam) or lam <= 0:
                    raise LockError(f"{path}: invalid λ* for {cell}")
                seen.add(cell)
    if seen != expected:
        raise LockError(f"Missing dev λ cells: {sorted(expected - seen)}")


def _dev_score_groups(path: Path, manifest: dict, dataset: str) -> set[tuple[int, int, str]]:
    """Reconstruct the score matrix from the effective run config and λ records."""
    cfg = manifest["config"]
    info = manifest["datasets"][dataset]
    seeds = cfg["seeds"]
    ks = manifest["cli_overrides"].get("k_list", cfg["k_grid"])
    cells = {(seed, k) for seed in seeds for k in ks}
    covered_ks, configured_ks = set(ks), set(cfg["k_grid"])
    if not cells or len(cells) != len(seeds) * len(ks) or not covered_ks <= configured_ks:
        raise LockError(f"{path}: invalid dev seed/k coverage for {dataset}")
    if manifest.get("m9_from"):
        if (
            info["lambda"]
            or len(seeds) != 1
            or manifest.get("partial_k")
            or "k_list" in manifest["cli_overrides"]
        ):
            raise LockError(f"{path}: invalid M9-only dev manifest for {dataset}")
        return {(seed, k, "M9") for seed, k in cells}

    records = {(row["seed"], row["k"]): row for row in info["lambda"]}
    if set(records) != cells or len(records) != len(info["lambda"]):
        raise LockError(
            f"{path}: dev λ records differ from the declared seed/k cells for {dataset}"
        )
    expected = set()
    for (seed, k), row in records.items():
        methods = {"M1", "M2", "M5", "M7", "M8"}
        if k >= 2:
            methods.add("M3")
        if covered_ks == configured_ks:
            methods.add("M9")
        if cfg.get("chronos") and seed == seeds[0]:
            methods.add("M11")
        if manifest.get("lambda_from"):
            methods.add("M8prime")
        grid = row["grid"] if cfg.get("lambda_search") else cfg["lambda_grid"]
        if row["lambda_star"] not in grid or not all(math.isfinite(x) and x > 0 for x in grid):
            raise LockError(f"{path}: invalid dev λ grid for {dataset} seed {seed} k={k}")
        methods.update(f"L2SP_{lam:g}" for lam in grid)
        methods.update(f"L2SP_{10.0**decade:g}" for decade in row.get("probed_decades", []))
        expected.update((seed, k, method) for method in methods)
    return expected


def verify_dev_scores(cfg: dict, manifest_path: Path, manifest: dict) -> None:
    """Verify score integrity, method coverage and the exact dev station roster."""
    import numpy as np
    import pandas as pd

    path = manifest_path.with_name("station_mae.csv")
    if not path.is_file() or manifest.get("station_mae_sha256") != sha256_file(path):
        raise LockError(f"{path}: dev station scores do not match the manifest")
    run_config = manifest["config"]
    if (
        set(run_config["datasets"]) != set(manifest["datasets"])
        or not set(run_config["datasets"]) <= set(cfg["datasets"])
        or set(run_config["k_grid"]) != set(cfg["k_grid"])
        or not set(run_config["seeds"]) <= {0, 1, 2}
    ):
        raise LockError(
            f"{path}: dev score coverage differs from the expected datasets, seeds or k"
        )
    scores = pd.read_csv(path)
    keys = ["dataset", "seed", "k", "method", "station"]
    if (
        scores.duplicated(keys).any()
        or not np.isfinite(scores["mae"]).all()
        or (scores["mae"] < 0).any()
        or set(scores["dataset"]) != set(manifest["datasets"])
    ):
        raise LockError(f"{path}: invalid or duplicate dev scores")
    for dataset, info in manifest["datasets"].items():
        cohort = read_cohort(cfg, dataset, info["input_sha256"])
        expected = {station for station, role in cohort.items() if role == "dev"}
        table = scores[scores["dataset"] == dataset]
        groups = table.groupby(["seed", "k", "method"], dropna=False)
        if set(groups.groups) != _dev_score_groups(path, manifest, dataset):
            raise LockError(f"{path}: missing or unexpected dev score groups for {dataset}")
        for _, group in groups:
            if set(group["station"]) != expected:
                raise LockError(f"{path}: scores do not cover the full {dataset} dev cohort")


GRID_RULE = (
    "integer decades 10^j for every j between the smallest dev j_lo and the largest dev j_hi "
    "of each dataset (union over datasets, over all dev seed runs and k), plus the rounded "
    "decade (half up) of every dev lambda* (#139 section 8)"
)


def propose_lambda_grid(manifests: list[Path]) -> dict:
    """The fixed final lambda_grid from dev-v3 bracketing records, one point per decade.

    Per dataset the span runs from the smallest j_lo to the largest j_hi over all its dev seed
    runs and k (an overlapping bracket, j_lo > j_hi, counts by its sorted ends). The grid is the
    union of these spans over datasets plus floor(log10(lambda*) + 0.5) of every dev record, so each
    locked dev lambda* has an evaluated neighbour within half a decade.
    """
    decades: set[int] = set()
    spans: dict[str, list[int]] = {}
    run_ids = []
    for path in manifests:
        manifest = json.loads(path.read_text())
        if manifest.get("role", "dev") != "dev":
            raise LockError(f"{path} is not a dev run; the final grid comes from dev only")
        run_ids.append(manifest.get("run_id"))
        for dataset, result in manifest["datasets"].items():
            for record in result["lambda"]:
                if "j_lo" not in record or "j_hi" not in record:
                    raise LockError(f"{path} {dataset} k={record['k']} has no bracket (j_lo/j_hi)")
                low, high = sorted((int(record["j_lo"]), int(record["j_hi"])))
                span = spans.setdefault(dataset, [low, high])
                span[:] = [min(span[0], low), max(span[1], high)]
                decades.add(math.floor(round(math.log10(float(record["lambda_star"])), 9) + 0.5))
    if not spans:
        raise LockError("no dev lambda records in the given manifests")
    for low, high in spans.values():
        decades.update(range(low, high + 1))
    return {
        "rule": GRID_RULE,
        "decades_by_dataset": {d: {"j_min": lo, "j_max": hi} for d, (lo, hi) in spans.items()},
        "source_runs": run_ids,
        "manifest_sha256": {str(p): sha256_bytes(p.read_bytes()) for p in manifests},
        "lambda_grid": [10.0**j for j in sorted(decades)],
    }


def write_lambda_grid(config: Path, proposal: dict) -> None:
    """Write lambda_grid and its provenance into an unlocked final config."""
    cfg = json.loads(config.read_text())
    if cfg.get("locked"):
        raise LockError("config is locked; lambda_grid can only be written before locking")
    cfg["lambda_grid"] = proposal["lambda_grid"]
    cfg["lambda_grid_source"] = {k: v for k, v in proposal.items() if k != "lambda_grid"}
    config.write_text(json.dumps(cfg, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fill = sub.add_parser("fill-lambda", help="write dev lambda*(k) into an unlocked config")
    fill.add_argument("--config", required=True)
    fill.add_argument("--manifests", nargs="+", required=True, help="dev run manifest.json files")
    grid = sub.add_parser("propose-grid", help="propose the fixed final lambda_grid from dev")
    grid.add_argument("--config", required=True)
    grid.add_argument("--manifests", nargs="+", required=True, help="dev run manifest.json files")
    grid.add_argument("--write", action="store_true", help="write it into the unlocked config")
    lock = sub.add_parser("lock", help="create the lock file for a locked final config")
    lock.add_argument("--config", required=True)
    lock.add_argument("--plan", default=DEFAULT_PLAN, help="committed analysis plan (repo path)")
    lock.add_argument("--data-root", type=Path, default=ROOT, help="root of prepared hourly data")
    args = parser.parse_args(argv)
    try:
        if args.command == "fill-lambda":
            table = fill_dev_lambda(Path(args.config), [Path(m) for m in args.manifests])
            print(json.dumps(table, indent=1))
        elif args.command == "propose-grid":
            manifests = [Path(m) for m in args.manifests]
            cfg = json.loads(Path(args.config).read_bytes())
            verify_dev_sources(cfg, manifests)
            proposal = propose_lambda_grid(manifests)
            print(json.dumps(proposal, indent=1))
            if args.write:
                write_lambda_grid(Path(args.config), proposal)
                print(f"lambda_grid written to {args.config}")
        else:
            print(f"lock written: {write_lock(Path(args.config), args.plan, args.data_root)}")
    except LockError as error:
        print(f"refused: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
