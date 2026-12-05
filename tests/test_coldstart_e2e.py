"""Smoke and unit tests for the cold-start pipeline on synthetic data (no downloads, CPU only)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

try:
    import torch  # noqa: F401

    HAS_TORCH = True
except ImportError:  # CI without the model requirements
    HAS_TORCH = False


def write_fixture(path: Path, stations: int, seed: int = 0) -> None:
    rng = np.random.default_rng(seed)
    start = datetime(2022, 9, 1)
    lines = [
        "dataset_id,city_id,entity_id,timestamp,energy_kwh,file_valid_mask,valid_sample_count,expected_sample_count,qc_flags"
    ]
    profile = np.sin(np.arange(24) / 24 * 2 * np.pi) + 1.2
    for s in range(stations):
        level = rng.uniform(1, 50)
        for h in range(181 * 24):
            ts = (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
            value = max(0.0, level * profile[h % 24] + rng.normal(0, 1))
            valid = 0 if rng.random() < 0.02 else 1
            lines.append(f"urbanev,SZH,{s},{ts},{value:.4f},{valid},12,12,")
    # one exact duplicate of station 0 and one all-zero station
    for name, source in (("dup", "0"), ("zero", None)):
        for h in range(181 * 24):
            ts = (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
            lines.append(f"urbanev,SZH,{name},{ts},0.0,1,12,12,")
    path.write_text("\n".join(lines) + "\n")


class DataTests(unittest.TestCase):
    def test_exclusions_and_roles(self) -> None:
        from ev_coldstart import data as D

        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "hourly.csv"
            write_fixture(csv, stations=6)
            panel = D.read_hourly_csv(csv, "urbanev")
            self.assertEqual(panel.values.shape, (8, 181, 24))
            self.assertEqual(panel.t0_index, 91)
            reasons = dict(zip(panel.entities, D.exclusion_reasons(panel)))
            self.assertEqual(reasons["zero"], "constant")
            self.assertEqual(reasons["dup"], "constant")
            self.assertEqual(sum(r == "" for r in reasons.values()), 6)
            roles = D.assign_roles(panel.keys, "salt", {panel.keys[0]})
            self.assertEqual(roles[0], "source")

    def test_calendar_and_scale(self) -> None:
        from ev_coldstart import data as D
        from ev_coldstart.replay import mean_abs_scale

        table = D.calendar_table("SZH", datetime(2022, 9, 1).date(), 181)
        self.assertEqual(table.shape, (181 * 24, 32))
        self.assertTrue(np.all(table.sum(axis=1) >= 2))
        self.assertEqual(table[:, 31].sum() % 24, 0)
        scale = mean_abs_scale(np.array([[0.0, 0.0], [2.0, np.nan], [np.nan, np.nan]]))
        np.testing.assert_allclose(scale, [1.0, 2.0, 1.0])

    def test_one_se_rule_and_hl(self) -> None:
        from ev_coldstart.evaluate import hodges_lehmann, one_se_lambda

        grid = {
            0.1: np.array([0.0, 0.1, -0.1]),
            1.0: np.array([0.01, 0.1, -0.08]),
            10.0: np.array([0.5, 0.6, 0.4]),
        }
        chosen, best = one_se_lambda(grid)
        self.assertEqual(best, 0.1)
        self.assertEqual(chosen, 1.0)
        # Exact Wilcoxon table: n=10, alpha=0.05 two-sided -> C_alpha = 9.
        n10 = hodges_lehmann(np.linspace(-1, 1, 10))
        walsh = np.sort(
            [
                (a + b) / 2
                for i, a in enumerate(np.linspace(-1, 1, 10))
                for b in np.linspace(-1, 1, 10)[i:]
            ]
        )
        self.assertAlmostEqual(np.log1p(n10["ci_percent"][0] / 100), walsh[8])
        result = hodges_lehmann(np.array([-0.2, -0.1, -0.3, 0.05, -0.15, -0.25, -0.1, -0.05]))
        self.assertLess(result["hl_log"], 0)


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class EndToEndSmoke(unittest.TestCase):
    def test_tiny_run(self) -> None:
        from tools import coldstart_e2e

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=12)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 3,
                "seeds": [0],
                "k_grid": [1, 2, 7],
                "lambda_grid": [0.01, 1],
                "train": {
                    "hidden": 8,
                    "head": 8,
                    "lr": 0.01,
                    "batch_windows": 8,
                    "initial_steps": 2,
                    "daily_steps": 1,
                    "chunk_size": 4,
                },
                "pretrain": {"steps": 3, "batch": 16},
                "datasets": {"urbanev": {"files": [str(csv)]}},
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            code = coldstart_e2e.main(
                [
                    "--config",
                    str(config),
                    "--out",
                    str(root / "runs"),
                    "--data-root",
                    "/",
                    "--device",
                    "cpu",
                ]
            )
            self.assertEqual(code, 0)
            run = next((root / "runs").iterdir())
            manifest = json.loads((run / "manifest.json").read_text())
            self.assertIn("counts", manifest["datasets"]["urbanev"])
            import pandas as pd

            table = pd.read_csv(run / "station_mae.csv")
            methods = set(table.method)
            self.assertTrue({"M1", "M2", "M3", "M5", "M7", "M8", "M9"} <= methods)
            self.assertFalse(((table.method == "M3") & (table.k == 1)).any())

            from tools import coldstart_analyze

            code = coldstart_analyze.main(["--run", str(run), "--data-root", "/"])
            self.assertEqual(code, 0)
            for name in ("main_table", "contrasts", "gates", "lambda_curve", "rq3", "report"):
                suffix = ".md" if name == "report" else ".csv"
                self.assertTrue((run / "analysis" / f"{name}{suffix}").exists(), name)


if __name__ == "__main__":
    unittest.main()


class AnalysisTests(unittest.TestCase):
    def test_contrasts_gates_and_rq3(self) -> None:
        import pandas as pd

        from tools import coldstart_analyze as A

        rng = np.random.default_rng(1)
        rows = []
        for s in range(30):
            base = rng.uniform(1, 10)
            maes = {
                "M1": base,
                "M2": base * 0.95,
                "M3": base * 0.9,
                "M5": base * 0.85,
                "M7": base * 0.8,
                "M8": base * 0.78,
                "M9": base * 0.79,
                "M11": base * 0.88,
                "L2SP_0.0001": base * 0.8,
                "L2SP_100": base * 0.85,
            }
            for method, mae in maes.items():
                noise = float(np.exp(rng.normal(0, 0.05)))
                rows.append(
                    {
                        "dataset": "urbanev",
                        "city": "SZH",
                        "station": f"u|SZH|{s}",
                        "k": 7,
                        "method": method,
                        "mae": mae * noise,
                    }
                )
        station = pd.DataFrame(rows)
        con = A.contrasts(station)
        m7_m3 = con[con.contrast == "M7 vs M3"].iloc[0]
        self.assertLess(m7_m3.effect_pct, 0)
        self.assertLess(m7_m3.p_holm, 0.05)
        gate = A.gates(station, [0.0001, 100]).iloc[0]
        self.assertTrue(bool(gate.G1_pass))
        self.assertTrue(bool(gate.G2_low_pass) and bool(gate.G2_high_pass))
        for column in ("G2_low_end_ci_low_pct", "G2_high_end_ci_high_pct"):
            self.assertIsInstance(float(gate[column]), float)
        for column in ("ci_low_pct", "sign_ci_high_pct", "wilcoxon_p_holm", "symmetry_p"):
            self.assertTrue(np.isfinite(m7_m3[column]), column)
        self.assertEqual(m7_m3.ci_method, "exact")
        self.assertIn("symmetry_rejected", A.symmetry_summary(con))
        features = pd.DataFrame(
            {
                "dataset": "urbanev",
                "station": [f"u|SZH|{s}" for s in range(30)],
                "k": 7,
                "mean": rng.uniform(1, 9, 30),
                "cv": rng.uniform(0, 1, 30),
                "zero_share": rng.uniform(0, 1, 30),
                "profile_corr": rng.uniform(0, 1, 30),
            }
        )
        table = A.rq3(station, features)
        self.assertEqual(set(table.feature), set(A.FEATURES))


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class CombineRunsSmoke(unittest.TestCase):
    def test_two_seed_runs_combine(self) -> None:
        from tools import coldstart_analyze, coldstart_e2e

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=12)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 3,
                "seeds": [0],
                "k_grid": [2, 7],
                "lambda_grid": [0.01, 1],
                "train": {
                    "hidden": 8,
                    "head": 8,
                    "lr": 0.01,
                    "batch_windows": 8,
                    "initial_steps": 2,
                    "daily_steps": 1,
                    "chunk_size": 4,
                },
                "pretrain": {"steps": 3, "batch": 16},
                "datasets": {"urbanev": {"files": [str(csv)]}},
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            for seed in ("0", "1"):
                coldstart_e2e.main(
                    [
                        "--config",
                        str(config),
                        "--out",
                        str(root / "runs"),
                        "--data-root",
                        "/",
                        "--device",
                        "cpu",
                        "--seeds",
                        seed,
                    ]
                )
            runs = sorted(str(p) for p in (root / "runs").iterdir())
            self.assertEqual(len(runs), 2)
            out = root / "combined"
            code = coldstart_analyze.main(["--run", *runs, "--out", str(out), "--data-root", "/"])
            self.assertEqual(code, 0)
            self.assertIn("+", (out / "report.md").read_text().splitlines()[0])
