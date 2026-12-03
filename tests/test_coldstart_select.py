"""Backbone and settings selection from synthetic tune manifests (no torch needed)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

BASE_TRAIN = {"hidden": 64, "head": 64, "lr": 0.001, "batch_windows": 128}
M7_PARAMS = {"lr": 0.004, "hidden": 32}
M3_PARAMS = {"lr": 0.02, "daily_steps": 5}


def write_tune_run(root: Path, dataset: str, backbone: str, value: float, **changes) -> Path:
    row = changes.get("row", "M7")
    run_id = f"tune-{dataset}-{row}-{backbone}-x-s0"
    run = root / run_id
    run.mkdir()
    manifest = {
        "run_id": run_id,
        "cli": {"dataset": dataset, "row": row},
        "config": {
            "train": {**BASE_TRAIN, "backbone": backbone},
            "search": {"lr": {"log": [1e-4, 1e-2]}},
        },
        "config_sha256": "c" * 64,
        "budget": {"row": row, "trials": changes.get("trials", 3), "completed": 3},
        "best": {"value": value, "params": M3_PARAMS if row == "M3" else M7_PARAMS},
        "trials": [{"state": "COMPLETE"}, {"state": "COMPLETE"}, {"state": "FAIL"}],
        "tuning_salt": "s|tune-subset",
        "k_list": changes.get("k_list", [7, 28] if row == "M3" else [1, 7, 28]),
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
            for dataset in ("urbanev", "charged"):
                for backbone in ("dlinear", "lstm"):
                    write_tune_run(root, dataset, backbone, -0.05, row="M3")
            write_tune_run(root, "charged", "gru", -0.9, row="M3")  # not the chosen backbone
            out = root / "tuned.json"
            argv = ["--runs", str(root / "tune-*"), "--tag", "t", "--out", str(out)]
            self.assertEqual(S.main([*argv, "--tolerance", "0.01"]), 0)
            record = json.loads(out.read_text())
            urbanev = record["datasets"]["urbanev"]["source_rows"]
            charged = record["datasets"]["charged"]["source_rows"]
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
            # Unused M3 runs (urbanev dlinear, charged lstm and gru) are listed as ignored.
            self.assertEqual(len(record["ignored_runs"]), 3)
            self.assertEqual(S.main([*argv, "--tolerance", "0.01"]), 1)  # never overwritten

            out.unlink()
            self.assertEqual(S.main(argv), 0)  # tolerance 0: strictly the best objective
            charged_entry = json.loads(out.read_text())["datasets"]["charged"]
            self.assertEqual(charged_entry["source_rows"]["backbone"], "lstm")
            self.assertEqual(charged_entry["M3"]["run_id"], "tune-charged-M3-lstm-x-s0")

    def test_m3_settings_share_the_chosen_backbone(self) -> None:
        from tools import coldstart_select_settings as S

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runs = [
                write_tune_run(root, "urbanev", "gru", -0.20),
                write_tune_run(root, "urbanev", "lstm", -0.25),
                write_tune_run(root, "urbanev", "gru", -0.40, row="M3"),
                write_tune_run(root, "urbanev", "lstm", -0.05, row="M3"),
            ]
            entry = S.select(runs, "M7", 0.0)["datasets"]["urbanev"]
            # The backbone comes from M7 even though M3 tuned better on gru.
            self.assertEqual(entry["source_rows"]["backbone"], "lstm")
            m3 = entry["M3"]
            self.assertEqual(m3["backbone"], "lstm")
            self.assertEqual(m3["run_id"], "tune-urbanev-M3-lstm-x-s0")
            self.assertEqual(m3["objective"], -0.05)
            self.assertEqual(m3["train"], {**BASE_TRAIN, **M3_PARAMS, "backbone": "lstm"})
            self.assertEqual(len(m3["manifest_sha256"]), 64)
            self.assertEqual(entry["source_rows"]["train"]["lr"], 0.004)
            self.assertNotIn("daily_steps", entry["source_rows"]["train"])

    def test_refuses_without_comparable_m3_run(self) -> None:
        from tools import coldstart_select_settings as S

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m7 = write_tune_run(root, "urbanev", "lstm", -0.25)
            other = write_tune_run(root, "urbanev", "gru", -0.4, row="M3")
            with self.assertRaisesRegex(ValueError, "no M3 tune run for the chosen backbone"):
                S.select([m7, other], "M7", 0.0)
            with self.assertRaisesRegex(ValueError, "cannot be M3"):
                S.select([m7, other], "M3", 0.0)
            for name, changes in (("trials", {"trials": 5}), ("k_list", {"k_list": [1, 7, 28]})):
                with tempfile.TemporaryDirectory() as sub:
                    m3 = write_tune_run(Path(sub), "urbanev", "lstm", -0.1, row="M3", **changes)
                    with self.assertRaisesRegex(ValueError, name):
                        S.select([m7, m3], "M7", 0.0)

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
