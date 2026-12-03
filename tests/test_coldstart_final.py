"""Final-run guard, lock file, per-dataset settings and dev-subset cap (synthetic, CPU only)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture

TRAIN = {
    "hidden": 8,
    "head": 8,
    "lr": 0.01,
    "batch_windows": 8,
    "initial_steps": 2,
    "daily_steps": 1,
    "chunk_size": 4,
}


def final_config(csv: Path, forced: Path) -> dict:
    return {
        "locked": True,
        "salt": "a",
        "forced_source_file": str(forced),
        "seeds": [0],
        "k_grid": [2, 7],
        "lambda_grid": [0.01, 1],
        "dev_lambda_star": {
            "lambda_star": {
                "urbanev": {"2": 0.1, "7": 1.0},
                "charged": {"2": 10.0, "7": 0.01},
            }
        },
        "train": TRAIN,
        "pretrain": {"steps": 3, "batch": 16},
        "datasets": {"urbanev": {"files": [str(csv)]}},
    }


class SettingsAndCohortTests(unittest.TestCase):
    def test_train_from_merge_order_and_missing_file(self) -> None:
        from tools.coldstart_inputs import dataset_settings

        with tempfile.TemporaryDirectory() as tmp:
            tuned = Path(tmp) / "tuned.json"
            tuned.write_text(
                json.dumps(
                    {
                        "datasets": {
                            "urbanev": {
                                "train": {"lr": 0.005, "hidden": 32, "backbone": "dlinear"},
                                "pretrain": {"lr": 0.001},
                            }
                        }
                    }
                )
            )
            cfg = {
                "train_from": str(tuned),
                "train": TRAIN,
                "pretrain": {"steps": 3, "batch": 16},
                "datasets": {"urbanev": {"files": [], "train": {"hidden": 16}}},
            }
            resolved = dataset_settings(cfg, "urbanev")
            self.assertEqual(resolved["train"]["lr"], 0.005)  # tuned over global
            self.assertEqual(resolved["train"]["hidden"], 16)  # inline over tuned
            self.assertEqual(resolved["train"]["backbone"], "dlinear")
            self.assertEqual(resolved["pretrain"], {"steps": 3, "batch": 16, "lr": 0.001})
            self.assertEqual(len(resolved["train_from"]["sha256"]), 64)
            # Old configs without train_from keep the global settings.
            old = dataset_settings({**cfg, "train_from": None}, "urbanev")
            self.assertEqual(old["train"]["lr"], 0.01)
            tuned.unlink()
            with self.assertRaises(FileNotFoundError):
                dataset_settings(cfg, "urbanev")

    def test_dev_subset_caps_at_pool_and_final_role(self) -> None:
        from ev_coldstart import data as D
        from tools.coldstart_e2e import cohort

        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp) / "hourly.csv"
            write_fixture(csv, stations=14)
            panel = D.read_hourly_csv(csv, "urbanev")
        counts, _, dev = cohort(panel, "a", set(), 10**6)
        self.assertEqual(counts["dev_subset"], counts["dev_pool"])
        self.assertEqual(counts["dev_subset_requested"], 10**6)
        roles = D.assign_roles(panel.keys, "a", set())
        self.assertTrue(np.all(roles[dev] == "dev"))
        counts, _, final = cohort(panel, "a", set(), 3, role="final")
        self.assertTrue(np.all(roles[final] == "final"))
        self.assertEqual(counts["final_scored"], int(final.sum()))
        self.assertGreater(counts["final_scored"], 0)


class LockTests(unittest.TestCase):
    def test_lock_refuses_incomplete_or_unlocked_config(self) -> None:
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = final_config(root / "hourly.csv", forced)
            config = root / "final.json"
            config.write_text(json.dumps({**cfg, "locked": False}))
            with self.assertRaises(L.LockError):
                L.write_lock(config)
            config.write_text(json.dumps({**cfg, "lambda_grid": ["TODO: fill"]}))
            with self.assertRaises(L.LockError):
                L.write_lock(config)
            config.write_text(json.dumps(cfg))
            with self.assertRaises(L.LockError):  # plan outside the repository: not committed
                L.write_lock(config, plan=str(forced))
            path = L.write_lock(config)
            self.assertEqual(path, root / "locks" / "final.lock.json")
            with self.assertRaises(L.LockError):  # never overwritten
                L.write_lock(config)

    def test_repository_final_template_is_not_lockable_yet(self) -> None:
        from tools import coldstart_lock as L

        cfg = json.loads((L.ROOT / "configs/coldstart/e2e-final-v1.json").read_text())
        self.assertIs(cfg["locked"], False)
        self.assertEqual(cfg["seeds"], [0, 1, 2, 3, 4])
        self.assertTrue(L.final_config_problems(cfg))


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class FinalRoleSmoke(unittest.TestCase):
    def test_guard_and_final_run(self) -> None:
        import pandas as pd

        from ev_coldstart import data as D
        from tools import coldstart_e2e
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=14)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            config = root / "final.json"
            config.write_text(json.dumps(final_config(csv, forced)))
            runs = root / "runs"
            argv = ["--config", str(config), "--out", str(runs), "--data-root", "/"]
            argv += ["--device", "cpu", "--role", "final"]

            self.assertEqual(coldstart_e2e.main(argv), 1)  # no lock
            self.assertFalse(runs.exists())
            L.write_lock(config)
            original = config.read_bytes()
            config.write_bytes(original + b" ")
            self.assertEqual(coldstart_e2e.main(argv), 1)  # config hash mismatch
            self.assertFalse(runs.exists())
            config.write_bytes(original)

            self.assertEqual(coldstart_e2e.main(argv), 0)
            run = next(runs.iterdir())
            self.assertTrue(run.name.startswith("final-"))
            manifest = json.loads((run / "manifest.json").read_text())
            self.assertEqual(manifest["role"], "final")
            self.assertEqual(manifest["lock"]["config_sha256"], L.sha256_bytes(original))
            table = pd.read_csv(run / "station_mae.csv")
            self.assertTrue({"M1", "M5", "M7", "M8", "M8prime", "M9", "M10"} <= set(table.method))
            panel = D.read_hourly_csv(csv, "urbanev")
            roles = dict(zip(panel.keys, D.assign_roles(panel.keys, "a", set())))
            self.assertEqual({roles[s] for s in table.station}, {"final"})
            records = manifest["datasets"]["urbanev"]["lambda"]
            self.assertEqual([r["lambda_star"] for r in records], [0.1, 1.0])
            for record in records:
                self.assertIn(record["m10_reference_row"], ["L2SP_0.01", "L2SP_1", "M8"])

            self.assertEqual(coldstart_e2e.main(argv), 1)  # the final run happens once
            self.assertEqual(len(list(runs.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
