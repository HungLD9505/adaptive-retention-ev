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

    def test_frozen_cohort_preserves_the_split_and_rejects_changed_inputs(self) -> None:
        from ev_coldstart import data as D
        from tools.coldstart_e2e import cohort, load_panel
        from tools.coldstart_freeze_cohort import build_cohort
        from tools.coldstart_inputs import read_cohort

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv = root / "hourly.csv"
            write_fixture(csv, stations=14)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            path = root / "cohort.json"
            cfg = {**final_config(csv, forced), "cohort_file": str(path)}
            path.write_text(json.dumps(build_cohort(cfg, root)))
            panel, hashes = load_panel("urbanev", [str(csv)], root)
            frozen = read_cohort(cfg, "urbanev", hashes)
            self.assertIsNotNone(frozen)
            for role in ("dev", "final"):
                counts, src, scored = cohort(panel, "a", set(), 99, role)
                frozen_counts, frozen_src, frozen_scored = cohort(
                    panel, "a", set(), 99, role, frozen
                )
                self.assertEqual(frozen_counts, counts)
                np.testing.assert_array_equal(frozen_src, src)
                np.testing.assert_array_equal(frozen_scored, scored)
            with self.assertRaisesRegex(ValueError, "different hourly inputs"):
                read_cohort(cfg, "urbanev", {str(csv): "wrong"})
            with self.assertRaisesRegex(ValueError, "does not match the hourly station IDs"):
                D.cohort_membership(panel, "a", set(), {})


class LockTests(unittest.TestCase):
    def test_lock_refuses_incomplete_or_unlocked_config(self) -> None:
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            csv = root / "hourly.csv"
            csv.touch()
            cfg = final_config(csv, forced)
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
            self.assertEqual(L.verify_lock(config)["input_sha256"][str(csv)], L.sha256_file(csv))
            csv.write_text("changed input")
            with self.assertRaisesRegex(L.LockError, "hourly inputs do not match"):
                L.verify_lock(config)
            with self.assertRaises(L.LockError):  # never overwritten
                L.write_lock(config)

    def test_repository_final_template_is_not_lockable_yet(self) -> None:
        from tools import coldstart_lock as L

        cfg = json.loads((L.ROOT / "configs/coldstart/e2e-final-v1.json").read_text())
        self.assertIs(cfg["locked"], False)
        self.assertEqual(cfg["seeds"], [0, 1, 2, 3, 4])
        self.assertTrue(L.final_config_problems(cfg))


def dev_manifest(path: Path, run_id: str, records: dict[str, list[tuple]]) -> Path:
    """A dev manifest with bracket records (seed, k, j_lo, j_hi, lambda_star) per dataset."""
    keys = ("seed", "k", "j_lo", "j_hi", "lambda_star")
    datasets = {d: {"lambda": [dict(zip(keys, r)) for r in rs]} for d, rs in records.items()}
    path.write_text(json.dumps({"run_id": run_id, "role": "dev", "datasets": datasets}))
    return path


class ProposeGridTests(unittest.TestCase):
    def test_dev_scores_require_the_complete_method_matrix(self) -> None:
        import pandas as pd

        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "manifest.json"
            scores_path = root / "station_mae.csv"
            forced = root / "forced.json"
            forced.write_text('{"stations": []}')
            cohort = root / "cohort.json"
            inputs = {"hourly.csv": "input-hash"}
            station = "urbanev|SZH|dev-1"
            cohort.write_text(
                json.dumps(
                    {
                        "salt": "a",
                        "forced_source_sha256": L.sha256_file(forced),
                        "datasets": {
                            "urbanev": {"input_sha256": inputs, "stations": {station: "dev"}}
                        },
                    }
                )
            )
            cfg = {
                **final_config(root / "hourly.csv", forced),
                "cohort_file": str(cohort),
                "k_grid": [1, 2],
            }
            dev_config = {
                "datasets": {"urbanev": {}},
                "k_grid": [1, 2],
                "seeds": [1],
                "chronos": {"model": "test"},
                "lambda_search": {"mode": "bracket"},
            }
            record = {"k": 2, "seed": 1, "lambda_star": 0.1, "grid": [0.1], "probed_decades": [1]}
            manifest = {
                "config": dev_config,
                "cli_overrides": {"k_list": [2]},
                "partial_k": True,
                "datasets": {"urbanev": {"input_sha256": inputs, "lambda": [record]}},
            }
            methods = ["M1", "M2", "M3", "M5", "M7", "M8", "M11", "L2SP_0.1", "L2SP_10"]
            scores = pd.DataFrame(
                {
                    "dataset": "urbanev",
                    "station": station,
                    "seed": 1,
                    "k": 2,
                    "method": methods,
                    "mae": 1.0,
                }
            )

            def write_scores(rows: pd.DataFrame) -> None:
                rows.to_csv(scores_path, index=False)
                manifest["station_mae_sha256"] = L.sha256_file(scores_path)

            write_scores(scores)
            L.verify_dev_scores(cfg, manifest_path, manifest)
            for bad in (scores.iloc[:-1], scores.assign(seed=99), scores.assign(k=99)):
                write_scores(bad)
                with self.assertRaisesRegex(L.LockError, "missing or unexpected dev score groups"):
                    L.verify_dev_scores(cfg, manifest_path, manifest)
            write_scores(scores.assign(mae=-1))
            with self.assertRaisesRegex(L.LockError, "invalid or duplicate dev scores"):
                L.verify_dev_scores(cfg, manifest_path, manifest)

            manifest.update(
                cli_overrides={}, partial_k=False, m9_from={"run_ids": ["group-1", "group-2"]}
            )
            manifest["datasets"]["urbanev"]["lambda"] = []
            m9 = scores.head(2).assign(method="M9", k=[1, 2])
            write_scores(m9)
            L.verify_dev_scores(cfg, manifest_path, manifest)
            write_scores(m9.iloc[:1])
            with self.assertRaisesRegex(L.LockError, "missing or unexpected dev score groups"):
                L.verify_dev_scores(cfg, manifest_path, manifest)

    @unittest.skipUnless(HAS_TORCH, "torch not installed")
    def test_dev_lambda_requires_matched_sampler_and_complete_seed_coverage(self) -> None:
        from ev_coldstart.replay import WINDOW_SAMPLING
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            path = dev_manifest(
                Path(tmp) / "dev.json", "dev-u", {"urbanev": [(s, 2, -2, 1, 0.1) for s in range(3)]}
            )
            cfg = {"datasets": {"urbanev": {}}, "k_grid": [2]}
            with self.assertRaisesRegex(L.LockError, "expected a matched-window dev manifest"):
                L.verify_dev_sources(cfg, [path])
            m = json.loads(path.read_text())
            m.update(
                window_sampling=WINDOW_SAMPLING,
                config_sha256="config",
                code_version={"dirty": False},
            )
            m["datasets"]["urbanev"]["input_sha256"] = {"input.csv": "input-hash"}
            path.write_text(json.dumps(m))
            L.verify_dev_sources(cfg, [path])
            per_city = {**cfg, "pretrain": {"source_scope": "city"}}
            with self.assertRaisesRegex(L.LockError, "dev source scope"):
                L.verify_dev_sources(per_city, [path])
            m["datasets"]["urbanev"]["settings"] = {"pretrain": {"source_scope": "city"}}
            path.write_text(json.dumps(m))
            L.verify_dev_sources(per_city, [path])
            with self.assertRaisesRegex(L.LockError, "dev source scope"):
                L.verify_dev_sources(cfg, [path])
            del m["datasets"]["urbanev"]["settings"]
            m["datasets"]["urbanev"]["lambda"].pop()
            path.write_text(json.dumps(m))
            with self.assertRaisesRegex(L.LockError, "Missing dev"):
                L.verify_dev_sources(cfg, [path])

    def test_grid_spans_dev_brackets_and_covers_lambda_star(self) -> None:
        from tools import coldstart_e2e
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            urban = dev_manifest(
                root / "u.json",
                "dev-u",
                {"urbanev": [(0, 2, -2, 1, 0.1), (1, 2, -3, 0, 10**-0.5), (0, 7, 1, -1, 1.0)]},
            )
            charged = dev_manifest(root / "c.json", "dev-c", {"charged": [(0, 2, 2, 3, 10**5.25)]})
            proposal = L.propose_lambda_grid([urban, charged])
            # urbanev -3..1, charged 2..3, plus the decade of lambda* = 10^5.25 -> 5
            exponents = [-3, -2, -1, 0, 1, 2, 3, 5]
            self.assertEqual(proposal["lambda_grid"], [10.0**j for j in exponents])
            self.assertEqual(proposal["decades_by_dataset"]["urbanev"], {"j_min": -3, "j_max": 1})
            self.assertEqual(proposal["source_runs"], ["dev-u", "dev-c"])
            names = [coldstart_e2e.l2sp_name(lam) for lam in proposal["lambda_grid"]]
            self.assertEqual(len(set(names)), len(names))  # distinct M10 candidate rows

            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            config = root / "final.json"
            config.write_text(json.dumps({**final_config(root / "x.csv", forced), "locked": False}))
            from ev_coldstart.replay import WINDOW_SAMPLING

            complete = json.loads(urban.read_bytes())
            complete.update(
                window_sampling=WINDOW_SAMPLING,
                config_sha256="dev-config-hash",
                code_version={"dirty": False},
            )
            info = complete["datasets"]["urbanev"]
            info["input_sha256"] = {"hourly.csv": "input-hash"}
            info["lambda"].extend(
                {"seed": seed, "k": k, "j_lo": -1, "j_hi": 1, "lambda_star": 1.0}
                for seed, k in ((2, 2), (1, 7), (2, 7))
            )
            urban.write_text(json.dumps(complete))
            argv = ["propose-grid", "--config", str(config), "--manifests", str(urban)]
            self.assertEqual(L.main(argv), 0)
            self.assertEqual(json.loads(config.read_text())["lambda_grid"], [0.01, 1])  # no write
            self.assertEqual(L.main([*argv, "--write"]), 0)
            written = json.loads(config.read_text())
            self.assertEqual(written["lambda_grid"], [10.0**j for j in range(-3, 2)])
            self.assertIn("rule", written["lambda_grid_source"])
            self.assertFalse(
                [p for p in L.final_config_problems({**written, "locked": True}) if "lambda" in p]
            )
            config.write_text(json.dumps({**written, "locked": True}))
            self.assertEqual(L.main([*argv, "--write"]), 1)  # locked configs are not changed

    def test_refuses_runs_without_brackets_or_final_runs(self) -> None:
        from tools import coldstart_lock as L

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixed = root / "fixed.json"
            fixed.write_text(
                json.dumps(
                    {
                        "run_id": "r",
                        "datasets": {"urbanev": {"lambda": [{"k": 1, "lambda_star": 1}]}},
                    }
                )
            )
            with self.assertRaises(L.LockError):
                L.propose_lambda_grid([fixed])
            final = dev_manifest(root / "f.json", "final-x", {"urbanev": [(0, 1, 0, 1, 1.0)]})
            final.write_text(json.dumps({**json.loads(final.read_text()), "role": "final"}))
            with self.assertRaises(L.LockError):
                L.propose_lambda_grid([final])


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
