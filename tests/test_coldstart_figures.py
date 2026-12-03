"""CPU test: build every cold-start figure from a tiny synthetic analysis folder (no downloads)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_coldstart_e2e import write_fixture

HAS_DEPS = all(importlib.util.find_spec(m) for m in ("matplotlib", "pandas", "scipy"))

METHODS = {"M1": 1.0, "M2": 1.1, "M3": 0.9, "M5": 0.85, "M7": 0.8, "M8": 0.78, "M9": 0.79}
METHODS |= {"M11": 0.7, "L2SP_0.01": 0.8, "L2SP_1": 0.82, "L2SP_100": 0.85}


def write_run(root: Path, stations: int) -> Path:
    """One run folder (station_mae.csv + manifest.json) over the synthetic hourly fixture."""
    import pandas as pd

    csv = root / "hourly.csv"
    write_fixture(csv, stations=stations)
    forced = root / "forced.json"
    forced.write_text(json.dumps({"stations": []}))
    rng = np.random.default_rng(0)
    rows = [
        {
            "dataset": "urbanev",
            "city": "SZH",
            "station": f"urbanev|SZH|{s}",
            "seed": 0,
            "k": k,
            "method": method,
            "mae": scale * float(np.exp(rng.normal(0, 0.1))),
        }
        for s in range(stations)
        for k in (2, 7)
        for method, scale in METHODS.items()
    ]
    run = root / "coldstart-test-s0"
    run.mkdir()
    pd.DataFrame(rows).to_csv(run / "station_mae.csv", index=False)
    config = {
        "salt": "test",
        "forced_source_file": str(forced),
        "seeds": [0],
        "k_grid": [2, 7],
        "datasets": {"urbanev": {"files": [str(csv)]}},
    }
    manifest = {
        "run_id": run.name,
        "acceptance_scope": "test",
        "config": config,
        "datasets": {"urbanev": {"counts": {}, "lambda": []}},
        "runtime": {"device": "cpu"},
    }
    (run / "manifest.json").write_text(json.dumps(manifest))
    return run


@unittest.skipUnless(HAS_DEPS, "matplotlib, pandas or scipy not installed")
class FigureTests(unittest.TestCase):
    def test_all_figures_from_synthetic_analysis(self) -> None:
        from tools import coldstart_analyze as A
        from tools import coldstart_figures as F

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = write_run(root, stations=8)
            analysis = root / "analysis"
            analysis.mkdir()
            station = A.station_table([run])
            main = A.main_table(station)
            main.to_csv(analysis / "main_table.csv", index=False)
            A.contrasts(station).to_csv(analysis / "contrasts.csv", index=False)
            A.lambda_curve(main).to_csv(analysis / "lambda_curve.csv", index=False)
            (analysis / "report.md").write_text(f"# Analysis of {run.name}\n")
            out = root / "figures"
            code = F.main(
                ["--analysis", str(analysis), "--out", str(out), "--data-root", "/", "--rq3-k", "7"]
            )
            self.assertEqual(code, 0)
            expected = {
                "rq1_rel_mae_vs_k",
                "rq2_rel_mae_vs_lambda",
                "contrasts_rq1",
                "contrasts_rq2",
                "rq3_urbanev_k7",
            }
            for name in expected:
                for ext in ("png", "pdf"):
                    path = out / f"{name}.{ext}"
                    self.assertTrue(path.exists() and path.stat().st_size > 0, path)


if __name__ == "__main__":
    unittest.main()
