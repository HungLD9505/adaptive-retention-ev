"""Chronos-2 (M11) forecast cache shared across jobs (synthetic, CPU only, fake pipeline)."""

from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture


class CacheUnitTests(unittest.TestCase):
    def test_key_depends_on_every_input(self) -> None:
        from tools.coldstart_chronos_cache import chronos_key

        values = np.arange(48, dtype=float).reshape(1, 2, 24)
        base = chronos_key(values, 1, 1, 1, "m", 10)
        self.assertEqual(base, chronos_key(values.copy(), 1, 1, 1, "m", 10))
        changed = values.copy()
        changed[0, 0, 0] = np.nan
        others = [
            chronos_key(changed, 1, 1, 1, "m", 10),
            chronos_key(values.astype(np.float32), 1, 1, 1, "m", 10),
            chronos_key(values, 2, 1, 1, "m", 10),
            chronos_key(values, 1, 2, 1, "m", 10),
            chronos_key(values, 1, 1, 2, "m", 10),
            chronos_key(values, 1, 1, 1, "other", 10),
            chronos_key(values, 1, 1, 1, "m", 20),
        ]
        self.assertEqual(len({base, *others}), 1 + len(others))

    def test_store_then_hit_without_recompute(self) -> None:
        from tools.coldstart_chronos_cache import cached_forecast

        calls = []

        def compute() -> np.ndarray:
            calls.append(1)
            return np.full((2, 3, 24), 1.5, dtype=np.float32)

        first, record = cached_forecast(None, "d", "abc", (2, 3, 24), compute)
        self.assertEqual(record, {"key": "abc", "cache": "off"})
        with tempfile.TemporaryDirectory() as tmp:
            stored, record = cached_forecast(Path(tmp), "d", "abc", (2, 3, 24), compute)
            self.assertEqual(record["cache"], "stored")
            hit, record = cached_forecast(Path(tmp), "d", "abc", (2, 3, 24), compute)
            self.assertEqual(record["cache"], "hit")
            self.assertEqual(len(calls), 2)  # the hit did not recompute
            self.assertEqual(hit.dtype, np.float32)
            np.testing.assert_array_equal(hit, first)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["d_abc.npy"])
            with self.assertRaises(ValueError):  # a wrong shape is an error, never reused
                cached_forecast(Path(tmp), "d", "abc", (2, 4, 24), compute)


class FakePipeline:
    """Deterministic stand-in for Chronos2Pipeline: the median repeats the last context day."""

    calls = 0

    @classmethod
    def from_pretrained(cls, model: str, device_map: str) -> FakePipeline:
        return cls()

    def predict_quantiles(self, contexts, prediction_length, quantile_levels, batch_size):
        import torch

        FakePipeline.calls += 1
        median = [torch.nan_to_num(c[-prediction_length:]).reshape(1, -1) for c in contexts]
        return None, median


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class SharedCacheSmoke(unittest.TestCase):
    def test_jobs_share_forecasts_and_rows_match(self) -> None:
        import pandas as pd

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
                "seeds": [0, 1],
                "k_grid": [1, 2],
                "lambda_grid": [1],
                "train": {
                    "hidden": 8,
                    "head": 8,
                    "lr": 0.01,
                    "batch_windows": 8,
                    "initial_steps": 2,
                    "daily_steps": 1,
                    "chunk_size": 4,
                },
                "pretrain": {"steps": 2, "batch": 16},
                "chronos": {"model": "fake", "batch": 4},
                "datasets": {"urbanev": {"files": [str(csv)]}},
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            # patch.dict(sys.modules) would also drop torch submodules loaded during the run
            if "chronos" in sys.modules:
                self.addCleanup(sys.modules.__setitem__, "chronos", sys.modules["chronos"])
            else:
                self.addCleanup(sys.modules.pop, "chronos", None)
            sys.modules["chronos"] = types.SimpleNamespace(Chronos2Pipeline=FakePipeline)

            def run(out: str, *extra: str) -> tuple[pd.DataFrame, dict]:
                argv = ["--config", str(config), "--out", str(root / out), "--data-root", "/"]
                self.assertEqual(coldstart_e2e.main([*argv, "--device", "cpu", *extra]), 0)
                run_dir = next((root / out).iterdir())
                manifest = json.loads((run_dir / "manifest.json").read_text())
                table = pd.read_csv(run_dir / "station_mae.csv")
                return table[table.method == "M11"], manifest

            plain, manifest = run("plain")
            self.assertEqual(FakePipeline.calls, 2)  # once per k, not per seed
            self.assertEqual(set(plain.seed), {0})
            self.assertEqual(
                {r["cache"] for r in manifest["datasets"]["urbanev"]["chronos"]}, {"off"}
            )

            cache = str(root / "cache")
            stored, manifest = run("job1", "--seeds", "0", "--chronos-cache", cache)
            self.assertEqual(manifest["chronos_cache"], cache)
            self.assertEqual(FakePipeline.calls, 4)
            hit, manifest = run("job2", "--seeds", "1", "--chronos-cache", cache)
            self.assertEqual(FakePipeline.calls, 4)  # the second job only read the cache
            records = manifest["datasets"]["urbanev"]["chronos"]
            self.assertEqual([(r["k"], r["cache"]) for r in records], [(1, "hit"), (2, "hit")])
            columns = ["station", "k", "mae"]
            for other in (stored, hit):
                pd.testing.assert_frame_equal(
                    plain[columns].reset_index(drop=True), other[columns].reset_index(drop=True)
                )


if __name__ == "__main__":
    unittest.main()
