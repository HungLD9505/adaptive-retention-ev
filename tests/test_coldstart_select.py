"""Backbone and settings selection from synthetic tune manifests (no torch needed)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

BASE_TRAIN = {"hidden": 64, "head": 64, "lr": 0.001, "batch_windows": 128}


def write_tune_run(root: Path, dataset: str, backbone: str, value: float, **changes) -> Path:
    run_id = f"tune-{dataset}-{changes.get('row', 'M7')}-{backbone}-x-s0"
    run = root / run_id
    run.mkdir()
    manifest = {
        "run_id": run_id,
        "cli": {"dataset": dataset, "row": changes.get("row", "M7")},
        "config": {
            "train": {**BASE_TRAIN, "backbone": backbone},
            "search": {"lr": {"log": [1e-4, 1e-2]}},
        },
        "config_sha256": "c" * 64,
        "budget": {"row": "M7", "trials": changes.get("trials", 3), "completed": 3},
        "best": {"value": value, "params": {"lr": 0.004, "hidden": 32}},
        "trials": [{"state": "COMPLETE"}, {"state": "COMPLETE"}, {"state": "FAIL"}],
        "tuning_salt": "s|tune-subset",
        "k_list": [2, 7, 28],
        "tuning_stations": ["a", "b"],
    }
    (run / "manifest.json").write_text(json.dumps(manifest))
    return run


class SelectSettingsTests(unittest.TestCase):
    def test_best_backbone_tolerance_and_output(self) -> None:
        from tools import coldstart_select_settings as S

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_tune_run(root, "urbanev", "gru", -0.20)
            write_tune_run(root, "urbanev", "lstm", -0.25)
            write_tune_run(root, "urbanev", "dlinear", -0.10)
            write_tune_run(root, "charged", "gru", -0.300)
            write_tune_run(root, "charged", "lstm", -0.305)
            write_tune_run(root, "charged", "dlinear", -0.296)
            write_tune_run(root, "charged", "gru", -0.9, row="M3")  # other row: ignored
            out = root / "tuned.json"
            argv = ["--runs", str(root / "tune-*"), "--tag", "t", "--out", str(out)]
            self.assertEqual(S.main([*argv, "--tolerance", "0.01"]), 0)
            record = json.loads(out.read_text())
            urbanev, charged = record["datasets"]["urbanev"], record["datasets"]["charged"]
            self.assertEqual(urbanev["backbone"], "lstm")  # clear winner
            self.assertAlmostEqual(urbanev["margin_to_runner_up"], 0.05)
            self.assertEqual(urbanev["runner_up"]["backbone"], "gru")
            self.assertEqual(urbanev["train"]["lr"], 0.004)
            self.assertEqual(urbanev["train"]["head"], 64)
            self.assertEqual(urbanev["pretrain"], {"lr": 0.001})
            # All three within 0.01 of the best: the simplest (dlinear) wins by the rule.
            self.assertEqual(charged["backbone"], "dlinear")
            self.assertEqual(set(charged["tied_within_tolerance"]), {"gru", "lstm", "dlinear"})
            self.assertIn("dlinear < gru < lstm", record["rule"])
            self.assertEqual(charged["candidates"][0]["trials_completed"], 2)
            self.assertEqual(len(record["ignored_runs"]), 1)
            self.assertEqual(S.main([*argv, "--tolerance", "0.01"]), 1)  # never overwritten

            out.unlink()
            self.assertEqual(S.main(argv), 0)  # tolerance 0: strictly the best objective
            self.assertEqual(json.loads(out.read_text())["datasets"]["charged"]["backbone"], "lstm")

    def test_refuses_incomparable_or_duplicate_runs(self) -> None:
        from tools import coldstart_select_settings as S

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runs = [
                write_tune_run(root, "urbanev", "gru", -0.2),
                write_tune_run(root, "urbanev", "lstm", -0.3, trials=5),
            ]
            with self.assertRaises(ValueError):  # unequal trial budgets
                S.select(runs, "M7", 0.0)
            dup = root / "dup"
            dup.mkdir()
            dup.joinpath("manifest.json").write_bytes((runs[0] / "manifest.json").read_bytes())
            with self.assertRaises(ValueError):  # the same backbone twice
                S.select([runs[0], dup], "M7", 0.0)


if __name__ == "__main__":
    unittest.main()
