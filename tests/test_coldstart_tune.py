"""Smoke test for the TPE tuning CLI on synthetic data (no downloads, CPU only, a few seconds)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class TuneSmoke(unittest.TestCase):
    def test_tiny_study(self) -> None:
        import pandas as pd

        from ev_coldstart import data as D
        from tools import coldstart_e2e, coldstart_tune

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=30)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 2,
                "tune": {"subset": 3, "k_list": [1, 2, 7]},
                "search": {"lr": {"log": [1e-3, 1e-2]}, "hidden": {"choices": [4, 8]}},
                "train": {
                    "hidden": 8,
                    "head": 8,
                    "lr": 0.01,
                    "batch_windows": 4,
                    "initial_steps": 2,
                    "daily_steps": 1,
                    "chunk_size": 4,
                },
                "pretrain": {"steps": 2, "batch": 8},
                "datasets": {"urbanev": {"files": [str(csv)]}},
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            argv = ["--config", str(config), "--out", str(root / "runs"), "--data-root", "/"]
            argv += ["--device", "cpu", "--dataset", "urbanev", "--row", "M7"]
            self.assertEqual(coldstart_tune.main([*argv, "--trials", "3", "--seed", "0"]), 0)

            run = next((root / "runs").iterdir())
            manifest = json.loads((run / "manifest.json").read_text())
            trials = pd.read_csv(run / "trials.csv")
            self.assertEqual(len(trials), 3)
            self.assertEqual(manifest["budget"], {"row": "M7", "trials": 3, "completed": 3})
            self.assertIn("lr", manifest["best"]["params"])
            self.assertTrue(manifest["code_version"]["commit"])
            # One pretraining per (hidden, head); later trials with that pair reuse the cache.
            entries = manifest["pretrain"]["entries"]
            self.assertEqual(len(entries), trials["params_hidden"].nunique())
            self.assertEqual(int((~trials["user_attrs_pretrain_cached"]).sum()), len(entries))

            panel = D.read_hourly_csv(csv, "urbanev")
            _, _, eval_mask = coldstart_e2e.cohort(panel, "test", set(), cfg["dev_subset"])
            eval_keys = {key for key, m in zip(panel.keys, eval_mask) if m}
            tuning = set(manifest["tuning_stations"])
            self.assertTrue(tuning)
            self.assertFalse(tuning & eval_keys)

            # A random-init row never pretrains and drops k=1 (as coldstart_e2e does for M3).
            argv[3] = str(root / "runs_m3")
            argv[-1] = "M3"
            self.assertEqual(coldstart_tune.main([*argv, "--trials", "2", "--seed", "1"]), 0)
            m3 = json.loads(
                next((root / "runs_m3").iterdir()).joinpath("manifest.json").read_text()
            )
            self.assertEqual(m3["pretrain"]["entries"], {})
            self.assertEqual(m3["k_list"], [2, 7])

            # M3 on a non-GRU backbone: its shape-only anchor must use that backbone too.
            argv[3] = str(root / "runs_m3_dlinear")
            argv += ["--backbone", "dlinear"]
            self.assertEqual(coldstart_tune.main([*argv, "--trials", "1", "--seed", "1"]), 0)


if __name__ == "__main__":
    unittest.main()
