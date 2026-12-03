"""Choose per-dataset training settings from TPE tuning runs (#139 eq. 4 and rule 4, #141).

Usage: python -m tools.coldstart_select_settings --runs '<root>/tune-*' --tag v1 [--row M7]
       [--tolerance 0.0] [--out configs/coldstart/tuned-settings-v1.json]

Reads the manifest.json of every tune run directory matched by --runs (tools/coldstart_tune.py).
For each dataset it compares the backbones tuned for --row by their best objective (mean
per-station log(MAE / MAE_M1) over the tuning k list; lower is better). Backbones whose objective
is within --tolerance of the best count as tied, and the simplest of them wins in the order
dlinear < gru < lstm. The margin to the runner-up and the provenance of every candidate are
recorded. The settings file is created once and never overwritten.
"""

from __future__ import annotations

import argparse
import glob
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.coldstart_inputs import ROOT, sha256_file

SIMPLICITY = ("dlinear", "gru", "lstm")
TIE_RULE = (
    "Backbones whose best objective is within the tolerance of the lowest are tied; the "
    "simplest tied backbone is chosen in the order dlinear < gru < lstm."
)
# Fields that must agree between candidates of one dataset, or objectives are not comparable.
COMPARABLE = ("tuning_salt", "k_list", "tuning_stations", "search", "trials")


def completed_trials(manifest: dict) -> int:
    return sum(1 for t in manifest.get("trials", []) if "COMPLETE" in str(t.get("state", "")))


def candidate(run_dir: Path) -> dict:
    path = run_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    return {
        "run_id": manifest["run_id"],
        "dataset": manifest["cli"]["dataset"],
        "row": manifest["cli"]["row"],
        "backbone": manifest["config"]["train"].get("backbone", "gru"),
        "objective": float(manifest["best"]["value"]),
        "best_params": manifest["best"]["params"],
        "base_train": manifest["config"]["train"],
        "trials": int(manifest["budget"]["trials"]),
        "trials_completed": completed_trials(manifest),
        "tuning_salt": manifest.get("tuning_salt"),
        "k_list": manifest.get("k_list"),
        "tuning_stations": sorted(manifest.get("tuning_stations", [])),
        "search": manifest["config"].get("search"),
        "config_sha256": manifest.get("config_sha256"),
        "manifest_sha256": sha256_file(path),
    }


def choose(candidates: list[dict], tolerance: float) -> dict:
    """Backbone for one dataset: lowest objective, ties within tolerance go to the simplest."""
    by_backbone: dict[str, dict] = {}
    for c in candidates:
        if c["backbone"] in by_backbone:
            raise ValueError(
                f"{c['dataset']} {c['backbone']} has several tune runs "
                f"({by_backbone[c['backbone']]['run_id']}, {c['run_id']}); pass only one"
            )
        if c["backbone"] not in SIMPLICITY:
            raise ValueError(f"unknown backbone {c['backbone']!r}")
        by_backbone[c["backbone"]] = c
    for field in COMPARABLE:
        values = {json.dumps(c[field], sort_keys=True) for c in candidates}
        if len(values) > 1:
            raise ValueError(f"{candidates[0]['dataset']}: candidates differ in {field}")
    ranked = sorted(candidates, key=lambda c: c["objective"])
    best = ranked[0]["objective"]
    tied = [c for c in ranked if c["objective"] <= best + tolerance]
    chosen = min(tied, key=lambda c: SIMPLICITY.index(c["backbone"]))
    others = [c for c in ranked if c is not chosen]
    runner_up = others[0] if others else None
    return {
        "backbone": chosen["backbone"],
        "train": {**chosen["base_train"], **chosen["best_params"], "backbone": chosen["backbone"]},
        # Tuning pretrains with the base lr and tunes lr for target adaptation only.
        "pretrain": {"lr": chosen["base_train"]["lr"]},
        "objective": chosen["objective"],
        "lowest_objective": best,
        "tied_within_tolerance": [c["backbone"] for c in tied],
        "runner_up": None
        if runner_up is None
        else {"backbone": runner_up["backbone"], "objective": runner_up["objective"]},
        "margin_to_runner_up": None
        if runner_up is None
        else runner_up["objective"] - chosen["objective"],
        "candidates": [
            {k: c[k] for k in ("run_id", "backbone", "objective", "trials", "trials_completed")}
            | {"config_sha256": c["config_sha256"], "manifest_sha256": c["manifest_sha256"]}
            for c in ranked
        ],
    }


def select(run_dirs: list[Path], row: str, tolerance: float) -> dict:
    found = [candidate(d) for d in run_dirs]
    used = [c for c in found if c["row"] == row]
    if not used:
        raise ValueError(f"no tune runs for row {row}")
    datasets: dict[str, list[dict]] = {}
    for c in used:
        datasets.setdefault(c["dataset"], []).append(c)
    return {
        "datasets": {d: choose(cs, tolerance) for d, cs in sorted(datasets.items())},
        "ignored_runs": sorted(c["run_id"] for c in found if c["row"] != row),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", required=True, help="Tune run dirs or glob patterns")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--row", default="M7")
    parser.add_argument("--tolerance", type=float, default=0.0, help="In objective (log) units")
    parser.add_argument("--out", help="Default configs/coldstart/tuned-settings-<tag>.json")
    args = parser.parse_args(argv)

    run_dirs = sorted({Path(p) for pattern in args.runs for p in glob.glob(pattern)})
    run_dirs = [d for d in run_dirs if (d / "manifest.json").exists()]
    if not run_dirs:
        print("refused: no tune run directories with manifest.json matched")
        return 1
    out = Path(args.out) if args.out else ROOT / f"configs/coldstart/tuned-settings-{args.tag}.json"
    if out.exists():
        print(f"refused: {out} exists; settings files are never overwritten")
        return 1
    try:
        result = select(run_dirs, args.row, args.tolerance)
    except ValueError as error:
        print(f"refused: {error}")
        return 1
    record = {
        "tag": args.tag,
        "issue": [139, 141],
        "created_utc": f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
        "acceptance_scope": "Training settings chosen on dev tuning stations only; not a result.",
        "row": args.row,
        "objective": "mean over k of mean per-station log(MAE / MAE_M1); lower is better",
        "tolerance": args.tolerance,
        "rule": TIE_RULE,
        "margin_definition": "runner-up objective minus chosen objective; negative when the tie "
        "rule chose a simpler backbone over a slightly better one",
        **result,
    }
    out.write_text(json.dumps(record, indent=1) + "\n")
    for dataset, info in record["datasets"].items():
        print(
            f"{dataset}: {info['backbone']} objective {info['objective']:.4f} "
            f"margin {info['margin_to_runner_up']} tied {info['tied_within_tolerance']}"
        )
    print(f"settings written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
