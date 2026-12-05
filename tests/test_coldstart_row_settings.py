"""Per-row training settings: M3 tuned separately from the source rows (#139 rule 4, #141).

Synthetic data, CPU only, a few seconds. The regression fixture holds station MAE produced by the
pipeline before per-row settings existed (origin/feat/141-p1-data at 23c9700); old configs must
still reproduce it.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.test_coldstart_e2e import HAS_TORCH, write_fixture

FIXTURE = Path(__file__).parent / "fixtures" / "coldstart_tiny_station_mae.json"
TRAIN = {
    "hidden": 8,
    "head": 8,
    "lr": 0.01,
    "batch_windows": 8,
    "initial_steps": 2,
    "daily_steps": 1,
    "chunk_size": 4,
}


def tiny_config(root: Path) -> dict:
    """The tiny dev config of tests/test_coldstart_e2e.py (fixture data written under root)."""
    csv = root / "hourly.csv"
    write_fixture(csv, stations=12)
    forced = root / "forced.json"
    forced.write_text(json.dumps({"stations": []}))
    return {
        "salt": "test",
        "forced_source_file": str(forced),
        "dev_subset": 3,
        "seeds": [0],
        "k_grid": [1, 2, 7],
        "lambda_grid": [0.01, 1],
        "train": TRAIN,
        "pretrain": {"steps": 3, "batch": 16},
        "datasets": {"urbanev": {"files": [str(csv)]}},
    }


def run_tiny(root: Path, cfg: dict) -> Path:
    from tools import coldstart_e2e

    config = root / "cfg.json"
    config.write_text(json.dumps(cfg))
    out = root / "runs"
    argv = ["--config", str(config), "--out", str(out), "--data-root", "/", "--device", "cpu"]
    if coldstart_e2e.main(argv) != 0:
        raise AssertionError("coldstart_e2e failed")
    return next(out.iterdir())


def per_row_settings(path: Path, m3_train: dict) -> None:
    """A tuned-settings file in the per-row format written by coldstart_select_settings."""
    entry = {
        "source_rows": {"backbone": "gru", "train": {"backbone": "gru"}, "pretrain": {}},
        "M3": {
            "row": "M3",
            "run_id": "tune-urbanev-M3-gru-x",
            "objective": -0.1,
            "train": m3_train,
        },
    }
    path.write_text(json.dumps({"datasets": {"urbanev": entry}}))


class RowSettingsMergeTests(unittest.TestCase):
    def test_per_row_file_resolves_source_and_m3_settings(self) -> None:
        from tools.coldstart_e2e import own_row_settings
        from tools.coldstart_inputs import dataset_settings

        with tempfile.TemporaryDirectory() as tmp:
            tuned = Path(tmp) / "tuned.json"
            per_row_settings(tuned, {"lr": 0.02, "daily_steps": 3, "backbone": "gru"})
            cfg = {
                "train_from": str(tuned),
                "train": TRAIN,
                "pretrain": {"steps": 3, "batch": 16},
                "datasets": {"urbanev": {"files": [], "train": {"chunk_size": 2}}},
            }
            resolved = dataset_settings(cfg, "urbanev")
            self.assertEqual(resolved["train"]["daily_steps"], 1)
            self.assertEqual(resolved["train"]["chunk_size"], 2)
            m3 = resolved["row_train"]["M3"]
            self.assertEqual((m3["lr"], m3["daily_steps"], m3["chunk_size"]), (0.02, 3, 2))
            self.assertEqual(resolved["row_settings_from"]["M3"]["run_id"], "tune-urbanev-M3-gru-x")
            self.assertEqual(own_row_settings(resolved).daily_steps, 3)
            old = dataset_settings({**cfg, "train_from": None}, "urbanev")
            self.assertEqual(old["row_train"], {})
            self.assertIsNone(own_row_settings(old))
            with self.assertRaises(ValueError):  # only M3 has its own settings
                own_row_settings({"row_train": {"M7": TRAIN}})


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class RowSettingsSmoke(unittest.TestCase):
    def test_old_config_reproduces_station_mae(self) -> None:
        import numpy as np
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = run_tiny(root, tiny_config(root))
            manifest = json.loads((run / "manifest.json").read_text())
            self.assertEqual(manifest["datasets"]["urbanev"]["settings"]["m3_settings"], "train")
            got = pd.read_csv(run / "station_mae.csv")
        expected = pd.DataFrame(json.loads(FIXTURE.read_text())["rows"])
        keys = ["station", "seed", "k", "method"]
        merged = expected.merge(got, on=keys, how="outer", suffixes=("_before", "_now"))
        self.assertFalse(merged[["mae_before", "mae_now"]].isna().any().any(), "rows differ")
        np.testing.assert_allclose(merged["mae_now"], merged["mae_before"], rtol=1e-5)

    def test_m3_replayed_with_its_own_settings(self) -> None:
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = tiny_config(root)
            tuned = root / "tuned.json"
            # Different daily_steps and a smaller model: M3 must not reuse the source shapes.
            m3_train = {**TRAIN, "daily_steps": 3, "hidden": 4, "head": 4, "backbone": "gru"}
            per_row_settings(tuned, m3_train)
            run = run_tiny(root, {**cfg, "train_from": str(tuned)})
            manifest = json.loads((run / "manifest.json").read_text())
            table = pd.read_csv(run / "station_mae.csv")
        settings = manifest["datasets"]["urbanev"]["settings"]
        self.assertEqual(settings["m3_settings"], "row_train.M3")
        self.assertEqual(settings["train"]["daily_steps"], 1)
        self.assertEqual(settings["train"]["hidden"], 8)
        self.assertEqual(settings["row_train"]["M3"]["daily_steps"], 3)
        self.assertEqual(settings["row_train"]["M3"]["hidden"], 4)
        self.assertEqual(len(settings["train_from"]["sha256"]), 64)
        m3 = table[table.method == "M3"]
        self.assertEqual(sorted(m3.k.unique()), [2, 7])  # M3 is undefined at k=1
        self.assertEqual(len(m3), 2 * 3)  # every scored station, same cells as the other rows
        self.assertTrue(m3.mae.notna().all())
        self.assertTrue({"M5", "M7", "M8", "M9"} <= set(table.method))


class RowSettingsLockTests(unittest.TestCase):
    def test_lock_hashes_the_per_row_settings_file(self) -> None:
        from tests.test_coldstart_final import final_config
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            tuned = root / "tuned.json"
            per_row_settings(tuned, {**TRAIN, "daily_steps": 3})
            config = root / "final.json"
            csv = root / "x.csv"
            csv.touch()
            config.write_text(json.dumps({**final_config(csv, forced), "train_from": str(tuned)}))
            L.write_lock(config)
            lock = L.verify_lock(config)
            self.assertIn(str(tuned), lock["referenced_sha256"])
            per_row_settings(tuned, {**TRAIN, "daily_steps": 4})  # M3 settings edited after lock
            with self.assertRaises(L.LockError):
                L.verify_lock(config)


if __name__ == "__main__":
    unittest.main()
