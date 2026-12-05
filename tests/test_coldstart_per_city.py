"""Per-city source models (#139 RQ1, #141): each target transfers only from its own city."""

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
    "batch_windows": 4,
    "initial_steps": 2,
    "daily_steps": 1,
    "chunk_size": 4,
}


def two_city_fixture(root: Path) -> list[Path]:
    """Two synthetic cities (SZH and AMS) with different levels, written as two hourly files."""
    first, second = root / "szh.csv", root / "ams.csv"
    write_fixture(first, stations=10, seed=0)
    write_fixture(second, stations=10, seed=1)
    second.write_text(second.read_text().replace(",SZH,", ",AMS,"))
    return [first, second]


class PretrainLengthTests(unittest.TestCase):
    @unittest.skipUnless(HAS_TORCH, "torch not installed")
    def test_steps_follow_epochs_and_pool_size(self) -> None:
        from ev_coldstart import replay as R

        # 23 stations x (2184 - 48 + 1) windows x 2 epochs / batch 2048 = 47.99 -> 48 steps
        self.assertEqual(R.pretrain_steps(23, 2184, 2.0, 2048), 48)
        self.assertEqual(R.pretrain_steps(671, 2184, 2.0, 2048), 1401)
        self.assertEqual(R.pretrain_steps(1, 10, 1.0, 2048), 1)  # at least one step

    @unittest.skipUnless(HAS_TORCH, "torch not installed")
    def test_city_scope_requires_epochs(self) -> None:
        from ev_coldstart import replay as R

        R.check_pretrain({"steps": 3, "batch": 8})
        R.check_pretrain({"source_scope": "city", "epochs": 2, "batch": 8})
        for bad in (
            {"source_scope": "city", "steps": 3, "batch": 8},
            {"steps": 3, "epochs": 2, "batch": 8},
            {"batch": 8},
            {"source_scope": "region", "epochs": 2, "batch": 8},
        ):
            with self.assertRaises(ValueError):
                R.check_pretrain(bad)


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class PerCitySourceTests(unittest.TestCase):
    def test_each_group_trains_only_on_its_own_stations(self) -> None:
        from ev_coldstart import replay as R

        rng = np.random.default_rng(0)
        series = rng.uniform(0, 2, size=(5, 24 * 6)).astype(np.float32)
        calendar = rng.integers(0, 2, size=(5, 24 * 6, 32)).astype(np.float32)
        groups = np.array(["B", "A", "B", "A", "B"])
        settings = R.TrainSettings(**TRAIN)
        pretrain = {"source_scope": "city", "epochs": 1.0, "batch": 8}
        stacked, names, log = R.pretrain_sources(
            series, calendar, groups, settings, pretrain, 0, "cpu"
        )
        self.assertEqual(names, ["A", "B"])
        self.assertEqual(log["A"]["stations"], 2)
        self.assertEqual(log["B"]["stations"], 3)
        for position, name in enumerate(names):
            rows = groups == name
            steps = R.pretrain_steps(int(rows.sum()), series.shape[1], 1.0, 8)
            self.assertEqual(log[name]["steps"], steps)
            alone, _ = R.pretrain_source(series[rows], calendar[rows], settings, steps, 8, 0, "cpu")
            for key, value in alone.items():
                np.testing.assert_array_equal(
                    stacked[key][position : position + 1].numpy(), value.numpy()
                )

    def test_target_station_uses_its_own_city_model(self) -> None:
        import torch

        from ev_coldstart import replay as R
        from ev_coldstart.model import init_params

        settings = R.TrainSettings(**TRAIN)
        first = init_params(1, 8, 8, torch.Generator().manual_seed(1), "cpu")
        second = init_params(1, 8, 8, torch.Generator().manual_seed(2), "cpu")
        stacked = {key: torch.cat([first[key], second[key]]) for key in first}
        rng = np.random.default_rng(1)
        k, eval_days = 2, 3
        series = rng.uniform(0, 2, size=(3, (k + eval_days) * 24)).astype(np.float32)
        calendar = rng.integers(0, 2, size=(3, (k + eval_days) * 24, 32)).astype(np.float32)
        scale = np.ones(3, dtype=np.float32)
        frozen = [R.Variant("M5", "source", trains=False)]
        mixed = R.replay_neural(
            frozen,
            series,
            calendar,
            scale,
            k,
            eval_days,
            stacked,
            settings,
            0,
            "cpu",
            source_index=np.array([1, 0, 1]),
        )["M5"]
        for model, rows in ((first, [1]), (second, [0, 2])):
            alone = R.replay_neural(
                frozen, series, calendar, scale, k, eval_days, model, settings, 0, "cpu"
            )["M5"]
            np.testing.assert_allclose(mixed[rows], alone[rows], rtol=1e-6)
        with self.assertRaisesRegex(ValueError, "need a source_index"):
            R.replay_neural(
                frozen, series, calendar, scale, k, eval_days, stacked, settings, 0, "cpu"
            )
        with self.assertRaisesRegex(ValueError, "no source model"):
            R.source_rows(np.array(["A", "C"]), ["A", "B"])

    def test_end_to_end_run_records_one_source_per_city(self) -> None:
        from tools import coldstart_e2e

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = two_city_fixture(root)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 4,
                "seeds": [0],
                "k_grid": [1, 2],
                "lambda_grid": [0.01, 1],
                "train": TRAIN,
                "lambda_search": {"mode": "bracket", "start": [-2, 1], "max_extra_decades": 1},
                "pretrain": {"source_scope": "city", "epochs": 0.01, "batch": 16},
                "datasets": {
                    "urbanev": {
                        "files": [str(f) for f in files],
                        "lambda_selection_exclude_cities": ["AMS"],
                    }
                },
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            argv = ["--config", str(config), "--out", str(root / "runs"), "--data-root", "/"]
            self.assertEqual(coldstart_e2e.main([*argv, "--device", "cpu", "--no-chronos"]), 0)
            run = next((root / "runs").iterdir())
            manifest = json.loads((run / "manifest.json").read_text())
            info = manifest["datasets"]["urbanev"]
            groups = info["pretrain_loss"]["0"]
            self.assertEqual(sorted(groups), ["AMS", "SZH"])
            sources = info["counts"]["roles"]
            for city, entry in groups.items():
                self.assertEqual(entry["stations"], sources[city]["source"])
            self.assertEqual(info["settings"]["pretrain"]["source_scope"], "city")

    def test_tuning_searches_pretrain_epochs_per_city(self) -> None:
        from tools import coldstart_select_settings as S
        from tools import coldstart_tune

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = two_city_fixture(root)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "dev_subset": 2,
                "tune": {"subset": 4, "k_list": [1, 2]},
                "search": {"pretrain.epochs": {"choices": [0.01, 0.02]}},
                "train": TRAIN,
                "pretrain": {"source_scope": "city", "batch": 16},
                "datasets": {"urbanev": {"files": [str(f) for f in files]}},
            }
            config = root / "cfg.json"
            config.write_text(json.dumps(cfg))
            argv = ["--config", str(config), "--out", str(root / "runs"), "--data-root", "/"]
            argv += ["--device", "cpu", "--dataset", "urbanev", "--row", "M7", "--trials", "3"]
            self.assertEqual(coldstart_tune.main(argv), 0)
            run = next((root / "runs").iterdir())
            manifest = json.loads((run / "manifest.json").read_text())
            entries = manifest["pretrain"]["entries"]
            self.assertTrue(entries)
            for entry in entries.values():
                self.assertEqual(sorted(entry["groups"]), ["AMS", "SZH"])
            self.assertIn("pretrain.epochs", manifest["best"]["params"])

            chosen = S.choose([S.candidate(run)], tolerance=0.0)
            self.assertNotIn("pretrain.epochs", chosen["train"])
            self.assertEqual(
                chosen["pretrain"]["epochs"], manifest["best"]["params"]["pretrain.epochs"]
            )


class LambdaSelectionTests(unittest.TestCase):
    @unittest.skipUnless(HAS_TORCH, "torch not installed")
    def test_excluded_city_does_not_choose_lambda(self) -> None:
        from tools import coldstart_e2e as C

        cities = np.array(["AMS", "SZH", "AMS", "SZH"])
        cfg = {"datasets": {"charged": {"lambda_selection_exclude_cities": ["SZH"]}}}
        selection = C.lambda_selection(cfg, "charged", cities)
        np.testing.assert_array_equal(selection, [True, False, True, False])
        self.assertIsNone(C.lambda_selection({"datasets": {"urbanev": {}}}, "urbanev", cities))
        with self.assertRaisesRegex(ValueError, "no stations left"):
            C.lambda_selection(cfg, "charged", np.array(["SZH"]))

        # AMS stations prefer lambda 1, SZH stations prefer lambda 0.01; M10 follows AMS only.
        m1 = np.ones(4)
        maes = {
            "M1": m1,
            "L2SP_0.01": np.array([0.9, 0.1, 0.9, 0.1]),
            "L2SP_1": np.array([0.5, 0.9, 0.5, 0.9]),
            "M8": np.array([0.95, 0.95, 0.95, 0.95]),
        }
        final = {"lambda_grid": [0.01, 1]}
        record = C.m10_reference(final, "charged", 0, 2, dict(maes), 1.0, selection)
        self.assertEqual(record["m10_reference_row"], "L2SP_1")
        record = C.m10_reference(final, "charged", 0, 2, dict(maes), 1.0)
        self.assertEqual(record["m10_reference_row"], "L2SP_0.01")


if __name__ == "__main__":
    unittest.main()
