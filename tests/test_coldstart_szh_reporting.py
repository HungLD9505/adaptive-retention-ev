"""CHARGED SZH is reported as its own analysis unit; RQ3 uses per-city source profiles (#141)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from tools import coldstart_analyze as A
from tools import coldstart_thesis_tables as T

CFG = {
    "datasets": {
        "urbanev": {},
        "charged": {"lambda_selection_exclude_cities": ["SZH"]},
    }
}
RATIOS = {"M1": 1.0, "M3": 0.9, "M5": 0.85, "M7": 0.8, "M8": 0.78}


def station_frame() -> pd.DataFrame:
    """UrbanEV (city SZH) and CHARGED AMS / SZH stations at k = 7."""
    rng = np.random.default_rng(2)
    rows = []
    for dataset, city in (("urbanev", "SZH"), ("charged", "AMS"), ("charged", "SZH")):
        for s in range(12):
            base = rng.uniform(1, 10)
            for method, ratio in RATIOS.items():
                noise = 1.0 if method == "M1" else float(np.exp(rng.normal(0, 0.05)))
                rows.append(
                    {
                        "dataset": dataset,
                        "city": city,
                        "station": f"{dataset}|{city}|{s}",
                        "k": 7,
                        "method": method,
                        "mae": base * ratio * noise,
                    }
                )
    return pd.DataFrame(rows)


class SeparateUnitTests(unittest.TestCase):
    def test_only_charged_szh_moves_to_its_own_unit(self) -> None:
        units = A.separate_units(CFG)
        self.assertEqual(units, {("charged", "SZH"): "charged_szh"})
        station = A.relabel_units(station_frame(), units)
        by_unit = station.groupby("dataset").station.nunique().to_dict()
        # UrbanEV's city is also SZH; only the CHARGED SZH stations move.
        self.assertEqual(by_unit, {"charged": 12, "charged_szh": 12, "urbanev": 12})
        self.assertFalse((station[station.dataset == "charged"].city == "SZH").any())
        features = pd.DataFrame(
            {"dataset": ["charged", "charged"], "station": ["charged|SZH|1", "charged|AMS|1"]}
        )
        self.assertEqual(list(A.relabel_units(features, units).dataset), ["charged_szh", "charged"])
        self.assertIs(A.relabel_units(station_frame(), {}).dataset.iloc[0], "urbanev")

    def test_szh_has_its_own_family_and_no_lambda_gate(self) -> None:
        station = A.relabel_units(station_frame(), A.separate_units(CFG))
        con = A.contrasts(station)
        self.assertEqual(set(con.dataset), {"urbanev", "charged", "charged_szh"})
        # Holm runs per (dataset, rq): adding SZH does not change the CHARGED adjustment.
        alone = A.contrasts(station[station.dataset != "charged_szh"])
        keys = ["dataset", "rq", "k", "contrast"]
        both = con.merge(alone, on=keys, suffixes=("", "_alone"))
        np.testing.assert_allclose(both.p_holm, both.p_holm_alone)
        brackets = [
            {"dataset": d, "k": 7, "low_reached": True, "high_reached": True}
            for d in ("urbanev", "charged")
        ]
        gate = A.gates(station, None, brackets, {"charged_szh"}).set_index("dataset")
        self.assertTrue(gate.loc["charged", "G2_low_pass"])
        self.assertIsNone(gate.loc["charged_szh", "G2_low_pass"])

    def test_rq3_cross_checks_use_the_two_datasets_only(self) -> None:
        rows = [
            {"dataset": d, "k": 7, "gain": "ell_RT", "feature": "cv", "spearman": rho, "p": 0.01}
            for d, rho in (("urbanev", 0.4), ("charged", 0.3), ("charged_szh", -0.5))
        ]
        dev = pd.DataFrame(rows).assign(p_holm=0.01)
        replication = A.rq3_replication(dev, dev)
        pairs = set(zip(replication.dev_dataset, replication.final_dataset))
        self.assertEqual(pairs, {("urbanev", "charged"), ("charged", "urbanev")})

        text = T.rq3_rows(dev.assign(cross_dataset_same_sign=True))
        self.assertIn(" & 7 & 0.40 & 0.30 & ", text)  # UrbanEV, CHARGED; no SZH column
        self.assertNotIn("$-$0.50", text)

    def test_thesis_main_table_has_a_separate_szh_block(self) -> None:
        station = A.relabel_units(station_frame(), A.separate_units(CFG))
        text = T.main_rows(A.main_table(station))
        blocks = text.split("\n\\midrule\n")
        self.assertEqual(len(blocks), 3)
        self.assertTrue(blocks[2].startswith("CHARGED SZH & M1"))


class PerCityProfileTests(unittest.TestCase):
    def test_profile_correlation_uses_the_own_city_source(self) -> None:
        start = datetime(2023, 4, 1)
        rng = np.random.default_rng(3)
        lines = ["city_id,entity_id,timestamp,energy_kwh,file_valid_mask"]
        peaks = {"AMS": 6, "LOA": 18}
        hours = np.arange(24)
        for city, peak in peaks.items():
            # A sharp morning (AMS) or evening (LOA) peak; the two profiles anti-correlate.
            profile = 1 + 5 * np.exp(-0.5 * ((hours - peak) / 2.0) ** 2)
            for s in range(20):
                level = rng.uniform(1, 5)
                for h in range(183 * 24):
                    ts = (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S")
                    value = level * profile[h % 24] + rng.normal(0, 0.05)
                    lines.append(f"{city},{s},{ts},{max(value, 0):.4f},1")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hourly.csv").write_text("\n".join(lines) + "\n")
            forced = root / "forced.json"
            forced.write_text(json.dumps({"stations": []}))
            cfg = {
                "salt": "test",
                "forced_source_file": str(forced),
                "k_grid": [7],
                "datasets": {"charged": {"files": [str(root / "hourly.csv")]}},
            }
            manifest = {"config": {**cfg, "pretrain": {"source_scope": "city"}}}
            per_city = A.station_features(manifest, Path("/"))
            pooled = A.station_features({"config": cfg}, Path("/"))
        own = per_city.groupby(per_city.station.str.split("|").str[1]).profile_corr.mean()
        mixed = pooled.groupby(pooled.station.str.split("|").str[1]).profile_corr.mean()
        self.assertGreater(own.min(), 0.8)
        self.assertLess(mixed.min(), own.min())


if __name__ == "__main__":
    unittest.main()
