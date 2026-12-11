"""Save the station roles and exclusions from a prepared-data snapshot (#141)."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from ev_coldstart import data as D
from tools.coldstart_e2e import load_panel
from tools.coldstart_inputs import ROOT, resolve, sha256_file


def build_cohort(cfg: dict, data_root: Path) -> dict:
    forced_source_file = resolve(cfg["forced_source_file"])
    forced = set(json.loads(forced_source_file.read_bytes())["stations"])
    datasets = {}
    for dataset, spec in cfg["datasets"].items():
        panel, hashes = load_panel(dataset, spec["files"], data_root)
        reasons = D.exclusion_reasons(panel, exact_duplicates=True)
        roles = D.assign_roles(panel.keys, cfg["salt"], forced)
        stations = {
            key: str(reason or role) for key, reason, role in zip(panel.keys, reasons, roles)
        }
        counts = Counter((str(city), stations[key]) for city, key in zip(panel.cities, panel.keys))
        datasets[dataset] = {
            "input_sha256": hashes,
            "city_counts": {
                city: {
                    status: count
                    for (group, status), count in sorted(counts.items())
                    if group == city
                }
                for city in sorted(set(panel.cities))
            },
            "stations": stations,
        }
    return {
        "schema": "coldstart-cohort-v1",
        "duplicate_rule": "exact-values-and-validity-mask",
        "salt": cfg["salt"],
        "forced_source_sha256": sha256_file(forced_source_file),
        "datasets": datasets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--data-root", default=ROOT, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    cfg = json.loads(args.config.read_bytes())
    result = build_cohort(cfg, args.data_root)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    for dataset, entry in result["datasets"].items():
        print(dataset, dict(sorted(Counter(entry["stations"].values()).items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
