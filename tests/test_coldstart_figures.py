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


def lambda_record(seed: int, k: int, lam_star: float) -> dict:
    """A dev bracketing record with retention distance r falling as lambda grows."""
    r = {f"L2SP_{lam:g}": 0.1 / (1 + lam) for lam in (0.01, 1, 100)}
    return {"seed": seed, "k": k, "lambda_star": lam_star, "retention_r": {"M7": 0.1, **r}}


def write_run(root: Path, stations: int, role: str = "dev", seed: int = 0) -> Path:
    """One run folder (station_mae.csv + manifest.json) over the synthetic hourly fixture."""
    import pandas as pd

    csv = root / "hourly.csv"
    if not csv.exists():
        write_fixture(csv, stations=stations)
    forced = root / "forced.json"
    forced.write_text(json.dumps({"stations": []}))
    rng = np.random.default_rng(0)
    rows = [
        {
            "dataset": "urbanev",
            "city": "SZH",
            "station": f"urbanev|SZH|{s}",
            "seed": seed,
            "k": k,
            "method": method,
            "mae": scale * float(np.exp(rng.normal(0, 0.1))),
        }
        for s in range(stations)
        for k in (2, 7)
        for method, scale in METHODS.items()
    ]
    run = root / f"{role}-test-s{seed}"
    run.mkdir()
    pd.DataFrame(rows).to_csv(run / "station_mae.csv", index=False)
    config = {
        "salt": "test",
        "forced_source_file": str(forced),
        "seeds": [seed],
        "k_grid": [2, 7],
        "datasets": {"urbanev": {"files": [str(csv)]}},
    }
    if role == "dev":  # per-seed bracketing lambda* with retention r
        records = [lambda_record(seed, k, 10.0 ** (seed + k % 3)) for k in (2, 7)]
    else:  # final: the locked dev lambda*, no retention records
        records = [{"seed": seed, "k": k, "lambda_star": 10.0} for k in (2, 7)]
    manifest = {
        "run_id": run.name,
        "role": role,
        "acceptance_scope": "test",
        "config": config,
        "datasets": {"urbanev": {"counts": {}, "lambda": records}},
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
            runs = [write_run(root, stations=8, seed=s) for s in (0, 1, 2)]
            analysis = root / "analysis"
            analysis.mkdir()
            station = A.station_table(runs)
            main = A.main_table(station)
            main.to_csv(analysis / "main_table.csv", index=False)
            A.contrasts(station).to_csv(analysis / "contrasts.csv", index=False)
            A.lambda_curve(main).to_csv(analysis / "lambda_curve.csv", index=False)
            ids = " + ".join(run.name for run in runs)
            (analysis / "report.md").write_text(f"# Analysis of {ids}\n")
            out = root / "figures"
            code = F.main(
                ["--analysis", str(analysis), "--out", str(out), "--data-root", "/", "--rq3-k", "7"]
            )
            self.assertEqual(code, 0)
            expected = {
                "rq1_rel_mae_vs_k",
                "rq2_rel_mae_vs_lambda",
                "rq2_lambda_star",
                "contrasts_rq1",
                "contrasts_rq2",
                "rq3_urbanev_k7",
            }
            for name in expected:
                for ext in ("png", "pdf"):
                    path = out / f"{name}.{ext}"
                    self.assertTrue(path.exists() and path.stat().st_size > 0, path)

    def test_lambda_records_dev_and_final(self) -> None:
        from tools import coldstart_figures as F

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dev = [write_run(root, stations=4, seed=s) for s in (0, 1, 2)]
            stars, retention = F.lambda_records(dev)
            self.assertEqual(len(stars), 6)
            self.assertEqual(set(retention.lam), {0.01, 1.0, 100.0})  # M7 is not an L2-SP row
            median = F.geometric_median(stars)
            # k=2: seeds give 10^2, 10^3, 10^4 -> geometric median 10^3.
            self.assertAlmostEqual(median[("urbanev", 2)], 1000.0)
            final = [write_run(root, stations=4, role="final", seed=s) for s in (0, 1)]
            stars, retention = F.lambda_records(final)
            self.assertTrue(retention.empty)
            np.testing.assert_allclose(F.geometric_median(stars), 10.0)
            out = root / "figures"
            out.mkdir()
            paths = F.lambda_star_plot(stars, out)
            self.assertTrue(all(p.exists() and p.stat().st_size > 0 for p in paths))


if __name__ == "__main__":
    unittest.main()
