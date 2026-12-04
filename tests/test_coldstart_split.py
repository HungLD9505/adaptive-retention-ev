"""Split jobs: k-group runs plus an M9 run equal one full run (synthetic, CPU only)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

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


def dev_config(csv: Path, forced: Path) -> dict:
    return {
        "salt": "test",
        "forced_source_file": str(forced),
        "dev_subset": 3,
        "seeds": [0],
        "k_grid": [1, 2, 7],
        "lambda_search": {
            "mode": "bracket",
            "start": [-2, 0],
            "max_extra_decades": 1,
            "points_per_decade": 1,
        },
        "train": TRAIN,
        "pretrain": {"steps": 3, "batch": 16},
        "datasets": {"urbanev": {"files": [str(csv)]}},
    }


def sorted_rows(frame):
    keys = ["dataset", "station", "seed", "k", "method"]
    return frame.sort_values(keys).reset_index(drop=True)


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class SplitRunEquivalence(unittest.TestCase):
    def test_k_groups_plus_m9_equal_full_run(self) -> None:
        import pandas as pd

        from ev_coldstart.replay import WINDOW_SAMPLING
        from tools import coldstart_analyze, coldstart_e2e

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=12)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            config = root / "cfg.json"
            config.write_text(json.dumps(dev_config(csv, forced)))
            base = ["--config", str(config), "--data-root", "/", "--device", "cpu"]
            base += ["--window-sampling", WINDOW_SAMPLING]

            def run(out: str, *extra: str) -> Path:
                self.assertEqual(coldstart_e2e.main([*base, "--out", str(root / out), *extra]), 0)
                return max((root / out).iterdir(), key=lambda p: p.stat().st_mtime_ns)

            full = run("full")
            part_a = run("split", "--k-list", "2", "1")
            part_b = run("split", "--k-list", "7")
            manifest = json.loads((part_a / "manifest.json").read_text())
            self.assertTrue(manifest["partial_k"])
            self.assertEqual(manifest["cli_overrides"]["k_list"], [1, 2])
            self.assertTrue(part_a.name.endswith("-k1-2"))
            partial = pd.read_csv(part_a / "station_mae.csv")
            self.assertNotIn("M9", set(partial.method))
            self.assertEqual(set(partial.k), {1, 2})

            # Refusals: k missing, k twice, a non-partial source.
            m9 = ["--out", str(root / "m9"), "--m9-from"]
            self.assertEqual(coldstart_e2e.main([*base, *m9, str(part_a)]), 1)
            self.assertEqual(coldstart_e2e.main([*base, *m9, str(part_a), str(part_a)]), 1)
            self.assertEqual(coldstart_e2e.main([*base, *m9, str(full), str(part_b)]), 1)
            self.assertFalse((root / "m9").exists())

            m9_run = run("m9", "--m9-from", str(part_a), str(part_b))
            m9_manifest = json.loads((m9_run / "manifest.json").read_text())
            self.assertEqual(m9_manifest["window_sampling"], WINDOW_SAMPLING)
            self.assertEqual(m9_manifest["m9_from"]["run_ids"], [part_a.name, part_b.name])
            self.assertEqual(m9_manifest["datasets"]["urbanev"]["lambda"], [])
            self.assertEqual(set(pd.read_csv(m9_run / "station_mae.csv").method), {"M9"})

            combined = pd.concat(
                [pd.read_csv(r / "station_mae.csv") for r in (part_a, part_b, m9_run)]
            )
            expected = pd.read_csv(full / "station_mae.csv")
            pd.testing.assert_frame_equal(sorted_rows(combined), sorted_rows(expected))
            full_lambda = json.loads((full / "manifest.json").read_text())["datasets"]["urbanev"]
            split_lambda = [
                r
                for p in (part_a, part_b)
                for r in json.loads((p / "manifest.json").read_text())["datasets"]["urbanev"][
                    "lambda"
                ]
            ]
            self.assertEqual(split_lambda, full_lambda["lambda"])

            runs = [str(p) for p in (part_a, part_b, m9_run)]
            out = root / "combined"
            argv = ["--run", *runs, "--out", str(out), "--data-root", "/"]
            self.assertEqual(coldstart_analyze.main(argv), 0)
            self.assertEqual(coldstart_analyze.main(["--run", str(full), "--data-root", "/"]), 0)
            pd.testing.assert_frame_equal(
                pd.read_csv(out / "main_table.csv"),
                pd.read_csv(full / "analysis" / "main_table.csv"),
            )
            with self.assertRaises(ValueError):  # a full run and its k-group run overlap
                coldstart_analyze.station_table([full, part_b])


@unittest.skipUnless(HAS_TORCH, "torch not installed")
class FinalSplitEquivalence(unittest.TestCase):
    def test_final_k_groups_keep_m9_and_equal_full_run(self) -> None:
        import pandas as pd

        from tests.test_coldstart_final import final_config
        from tools import coldstart_analyze, coldstart_e2e
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=14)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            config = root / "final.json"
            config.write_text(json.dumps(final_config(csv, forced)))
            L.write_lock(config)
            base = ["--config", str(config), "--data-root", "/", "--device", "cpu"]
            base += ["--role", "final"]
            self.assertEqual(coldstart_e2e.main([*base, "--out", str(root / "full")]), 0)
            split = [*base, "--out", str(root / "split")]
            self.assertEqual(coldstart_e2e.main([*split, "--k-list", "7"]), 0)
            with self.assertRaisesRegex(ValueError, "Missing Final cells"):
                coldstart_analyze.merged_manifest(list((root / "split").iterdir()))
            self.assertEqual(coldstart_e2e.main([*split, "--k-list", "7"]), 1)  # repeat guard
            self.assertEqual(coldstart_e2e.main([*split, "--k-list", "2", "7"]), 1)
            self.assertEqual(coldstart_e2e.main([*split, "--k-list", "2"]), 0)
            self.assertEqual(coldstart_e2e.main(split), 1)  # every k already ran
            parts = list((root / "split").iterdir())
            coldstart_analyze.merged_manifest(parts)
            tables = [pd.read_csv(r / "station_mae.csv") for r in parts]
            expected = pd.read_csv(next((root / "full").iterdir()) / "station_mae.csv")
            self.assertIn("M9", set(expected.method))
            pd.testing.assert_frame_equal(sorted_rows(pd.concat(tables)), sorted_rows(expected))
            scores = parts[0] / "station_mae.csv"
            scores.write_bytes(scores.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "station scores do not match"):
                coldstart_analyze.merged_manifest(parts)


class FinalGuardPerK(unittest.TestCase):
    def test_partial_final_runs_claim_only_their_k(self) -> None:
        from tools import coldstart_lock as L

        cfg = {"datasets": {"charged": {}}, "seeds": [0], "k_grid": [1, 2, 7]}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            done = out / "final-x"
            done.mkdir()
            manifest = {"config_sha256": "h", "config": cfg, "cli_overrides": {"k_list": [2]}}
            (done / "manifest.json").write_text(json.dumps(manifest))
            L.refuse_repeat_final(out, "h", cfg, [1, 7])
            L.refuse_repeat_final(out, "other", cfg)
            L.refuse_repeat_final(out, "h", {**cfg, "seeds": [1]}, [2])
            for k_list in ([2], [1, 2], None):
                with self.assertRaises(L.LockError):
                    L.refuse_repeat_final(out, "h", cfg, k_list)


class SameCode(unittest.TestCase):
    def test_trees_not_commits_decide(self) -> None:
        from tools.coldstart_inputs import same_code

        trees = {"ev_coldstart": "a", "tools": "b"}
        run = {"commit": "c1", "dirty": False, "trees": trees}
        self.assertTrue(same_code(run, {**run, "commit": "c2"}))  # e.g. a docs-only commit
        self.assertFalse(same_code(run, {**run, "trees": {**trees, "tools": "x"}}))
        self.assertFalse(same_code(run, {**run, "dirty": True}))
        old = {"commit": "c1", "dirty": False}
        self.assertTrue(same_code(old, old))
        self.assertFalse(same_code(old, {**old, "commit": "c2"}))


class KGroupNotebooks(unittest.TestCase):
    def test_dev_k_groups_add_one_m9_notebook_per_seed(self) -> None:
        from tools import make_job_notebooks as M

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            argv = ["--config", "configs/coldstart/e2e-dev-v3.json", "--datasets", "charged"]
            argv += ["--seeds", "0", "1", "--k-groups", "1,2", "4", "7", "14", "28", "56"]
            argv += ["--extra-args", "--window-sampling station-seed-k-v1"]
            argv += ["--branch", "feat/x", "--out-dir", str(out)]
            self.assertEqual(M.main(argv), 0)
            names = {p.name for p in out.iterdir()}
            self.assertEqual(len(names), 2 * 7)
            stem = "colab_e2e-dev-v3_charged_s0"
            self.assertIn(f"{stem}_k1-2.ipynb", names)
            self.assertIn(f"{stem}_m9.ipynb", names)
            nb = json.loads((out / f"{stem}_k1-2.ipynb").read_text())
            code = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
            self.assertIn("--seeds 0 --datasets charged --k-list 1 2", code[4])
            self.assertIn("--window-sampling station-seed-k-v1 2>&1", code[4])
            nb = json.loads((out / f"{stem}_m9.ipynb").read_text())
            code = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
            self.assertIn("files.upload()", code[4])
            self.assertIn("git checkout -q {commit}", code[5])
            self.assertIn(
                "--m9-from {SOURCES[0]} --window-sampling station-seed-k-v1 2>&1", code[6]
            )
            self.assertNotIn("--seeds", code[6])

    def test_kaggle_and_final_k_groups(self) -> None:
        from tools import make_job_notebooks as M

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            argv = ["--config", "configs/coldstart/e2e-dev-v3.json", "--datasets", "charged"]
            argv += ["--seeds", "0", "1", "--k-groups", "1,2,4", "7,14", "28,56"]
            argv += ["--extra-args", "--window-sampling station-seed-k-v1"]
            argv += ["--platform", "kaggle", "--branch", "feat/x", "--out-dir", str(out)]
            self.assertEqual(M.main(argv), 0)
            nb = json.loads((out / "kaggle_e2e-dev-v3_charged_s0-1_m9.ipynb").read_text())
            command = "".join(nb["cells"][-1]["source"])
            self.assertIn("--m9-from $(cat /kaggle/working/partial/sources_$1.txt)", command)
            self.assertIn("--window-sampling station-seed-k-v1", command)
            self.assertIn("runs_charged_e2e-dev-v3_s01_m9.zip", command)
            self.assertEqual(len(list(out.iterdir())), 4)
        jobs = M.jobs_for("c.json", ["charged"], [0], "final", k_groups=[(1, 2), (7,)])
        self.assertEqual([j.name for j in jobs][-1], "colab_c_charged_s0_k7")
        self.assertFalse(any(j.m9 for j in jobs))  # final k-group runs keep M9
        with self.assertRaises(ValueError):
            M.parse_k_groups(["1,2", "2,7"], [1, 2, 7])


if __name__ == "__main__":
    unittest.main()
