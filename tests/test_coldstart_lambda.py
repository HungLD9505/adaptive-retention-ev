"""Lambda bracketing, log grid and the cross-dataset M8prime row (#139 eq. 9-13), CPU only."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture

STATIONS = 30
FREE = np.random.default_rng(0).uniform(1, 10, STATIONS)
FROZEN = FREE * 1.3
NOISE = np.exp(np.tile([0.01, -0.01], STATIONS // 2))  # symmetric: HL CI contains 0


def table_probe(free_until: int, frozen_from: int, calls: list[list[int]]):
    """Synthetic per-station MAE: ~M7 for j <= free_until, ~M5 for j >= frozen_from."""

    def probe(decades: list[int]) -> dict[int, np.ndarray]:
        calls.append(list(decades))
        out = {}
        for j in decades:
            factor = 1.0 if j <= free_until else 1.3 if j >= frozen_from else 1.15
            out[j] = FREE * factor * NOISE
        return out

    return probe


class BracketTests(unittest.TestCase):
    def bracket(self, free_until: int, frozen_from: int) -> tuple[dict, list[list[int]]]:
        from ev_coldstart.evaluate import bracket_decades

        calls: list[list[int]] = []
        probe = table_probe(free_until, frozen_from, calls)
        return bracket_decades(probe, FREE, FROZEN, (-4, 2), 2), calls

    def test_endpoints_inside_start_range(self) -> None:
        record, calls = self.bracket(free_until=-2, frozen_from=1)
        self.assertEqual((record["j_lo"], record["j_hi"]), (-2, 1))
        self.assertTrue(record["gate2_pass"])
        self.assertEqual(calls, [list(range(-4, 3))])

    def test_range_extended_on_both_sides(self) -> None:
        record, calls = self.bracket(free_until=-6, frozen_from=4)
        self.assertEqual((record["j_lo"], record["j_hi"]), (-6, 4))
        self.assertTrue(record["gate2_pass"])
        self.assertEqual(calls[1:], [[-5, 3], [-6, 4]])
        self.assertEqual(record["probed_decades"], list(range(-6, 5)))

    def test_endpoint_not_reached_fails_gate(self) -> None:
        record, calls = self.bracket(free_until=-5, frozen_from=6)
        self.assertTrue(record["low_reached"])
        self.assertFalse(record["high_reached"])
        self.assertFalse(record["gate2_pass"])
        self.assertEqual(calls[1:], [[-5, 3], [4]])  # low side stops once found
        self.assertEqual((record["j_lo"], record["j_hi"]), (-5, 4))  # outermost probed

    def test_log_grid(self) -> None:
        from ev_coldstart.evaluate import log_grid

        grid = log_grid(-2, 1, 4)
        self.assertEqual(len(grid), 13)
        self.assertEqual((grid[0], grid[4], grid[-1]), (-2.0, -1.0, 1.0))
        np.testing.assert_allclose(np.diff(grid), 0.25)
        self.assertEqual(log_grid(1, 1, 4), [1.0])
        self.assertEqual(log_grid(1, -1, 1), [-1.0, 0.0, 1.0])  # overlapping bracket


class CrossDatasetLambdaTests(unittest.TestCase):
    def write_manifest(self, path: Path) -> None:
        records = [
            {"k": 2, "seed": 0, "lambda_star": 0.01},
            {"k": 2, "seed": 1, "lambda_star": 1.0},
            {"k": 7, "seed": 0, "lambda_star": 10.0},
        ]
        path.write_text(
            json.dumps({"run_id": "other", "datasets": {"charged": {"lambda": records}}})
        )

    def test_geometric_median_and_errors(self) -> None:
        from tools.coldstart_e2e import cross_dataset_lambda, lambda_from_manifests

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            self.write_manifest(path)
            source = lambda_from_manifests([path])
            with self.assertRaises(ValueError):  # the same seed twice
                lambda_from_manifests([path, path])
            final = Path(tmp) / "final.json"
            final.write_text(json.dumps({"role": "final", "datasets": {}}))
            with self.assertRaises(ValueError):  # lambda* is never taken from a final run
                lambda_from_manifests([final])
        used = cross_dataset_lambda(source, "urbanev", [2, 7])
        self.assertAlmostEqual(used[2], 0.1)
        self.assertAlmostEqual(used[7], 10.0)
        with self.assertRaises(ValueError):
            cross_dataset_lambda(source, "urbanev", [2, 14])
        with self.assertRaises(ValueError):
            cross_dataset_lambda(source, "charged", [2])  # no other dataset


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class BracketEndToEndSmoke(unittest.TestCase):
    def test_bracket_run_with_m8prime(self) -> None:
        import pandas as pd

        from tools import coldstart_analyze, coldstart_e2e

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=12)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            other = root / "other_manifest.json"
            CrossDatasetLambdaTests().write_manifest(other)
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 3,
                "seeds": [0],
                "k_grid": [2, 7],
                "lambda_search": {
                    "mode": "bracket",
                    "start": [-1, 1],
                    "max_extra_decades": 1,
                    "points_per_decade": 2,
                },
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
            args = ["--config", str(config), "--out", str(root / "runs"), "--data-root", "/"]
            args += ["--device", "cpu", "--lambda-from", str(other)]
            self.assertEqual(coldstart_e2e.main(args), 0)
            run = next((root / "runs").iterdir())
            manifest = json.loads((run / "manifest.json").read_text())
            self.assertEqual(manifest["lambda_from"]["run_ids"], ["other"])
            records = manifest["datasets"]["urbanev"]["lambda"]
            self.assertEqual([r["k"] for r in records], [2, 7])
            for record in records:
                self.assertIn(record["lambda_star"], record["grid"])
                self.assertEqual(record["retention_r"]["M5"], 0.0)
                self.assertGreater(record["retention_r"]["M7"], 0.0)
            table = pd.read_csv(run / "station_mae.csv")
            self.assertTrue({"M5", "M7", "M8", "M8prime", "M9"} <= set(table.method))
            # Each lambda is replayed once per (seed, k): one L2SP row per station.
            l2sp = table[table.method.str.startswith("L2SP_")]
            self.assertFalse(l2sp.duplicated(["k", "method", "station"]).any())
            self.assertEqual(coldstart_analyze.main(["--run", str(run), "--data-root", "/"]), 0)


if __name__ == "__main__":
    unittest.main()
