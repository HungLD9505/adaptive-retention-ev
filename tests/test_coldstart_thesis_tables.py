"""Thesis table rendering from a synthetic analysis folder (no data, no training)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from tools import coldstart_analyze as A
from tools import coldstart_thesis_tables as T

RATIOS = {"M1": 1.0, "M2": 0.95, "M3": 0.9, "M5": 0.85, "M7": 0.8, "M8": 0.78, "M11": 0.88}


def synthetic_station(stations: int = 30) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    rows = []
    for s in range(stations):
        base = rng.uniform(1, 10)
        for method, ratio in RATIOS.items():
            noise = 1.0 if method == "M1" else float(np.exp(rng.normal(0, 0.05)))
            rows.append(
                {
                    "dataset": "urbanev",
                    "city": "SZH",
                    "station": f"u|{s}",
                    "k": 7,
                    "method": method,
                    "mae": base * ratio * noise,
                }
            )
    return pd.DataFrame(rows)


def write_run(root: Path) -> Path:
    run = root / "run"
    run.mkdir()
    manifest = {
        "run_id": "final_v1_seed0",
        "acceptance_scope": "test",
        "config": {"datasets": {"urbanev": {}}, "seeds": [0]},
        "datasets": {
            "urbanev": {
                "counts": {
                    "exclusions": {"SZH": {"no_valid": 2, "constant": 1, "kept": 40}},
                    "roles": {"SZH": {"source": 24, "dev": 8, "final": 8}},
                    "final_scored": 8,
                },
                "lambda": [],
            }
        },
        "runtime": {"device": "cpu"},
    }
    (run / "manifest.json").write_text(json.dumps(manifest))
    return run


class ThesisTablesTests(unittest.TestCase):
    def test_tables_and_macros(self) -> None:
        station = synthetic_station()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            analysis = root / "analysis"
            analysis.mkdir()
            main = A.main_table(station)
            con = A.contrasts(station)
            main.to_csv(analysis / "main_table.csv", index=False)
            con.to_csv(analysis / "contrasts.csv", index=False)
            A.gates(station, None, []).to_csv(analysis / "gates.csv", index=False)
            (analysis / "rq3.csv").write_text("")
            out = root / "tex"
            code = T.main(["--analysis", str(analysis), "--out", str(out)])
            code += T.main(
                ["--analysis", str(analysis), "--out", str(out), "--run", str(write_run(root))]
            )
            self.assertEqual(code, 0)
            names = {p.name for p in out.iterdir()}
            for name in ("main.tex", "rq1.tex", "rq2.tex", "gates.tex", "rq3.tex"):
                self.assertIn(name, names)
            self.assertIn("exclusions.tex", names)

            main_tex = (out / "main.tex").read_text()
            m7 = float(main[(main.method == "M7")].rel.iloc[0])
            self.assertIn(f" & M7 & -- & -- & -- & {m7:.3f} & -- & -- & -- \\\\\n", main_tex)
            self.assertTrue(main_tex.startswith("UrbanEV & M1 & -- & -- & -- & 1.000 &"))
            self.assertIn(r" & \Mp{} & -- &", main_tex)

            rq1 = (out / "rq1.tex").read_text()
            m7_m3 = con[con.contrast == "M7 vs M3"].iloc[0]
            effect, low, high = (
                T.num(m7_m3[c], 1) for c in ("effect_pct", "ci_low_pct", "ci_high_pct")
            )
            self.assertTrue(effect.startswith("$-$"))
            expected = f"M7 vs M3 & {effect} & [{low}, {high}] & $<$0.001"
            self.assertIn(expected, rq1)
            self.assertTrue(rq1.startswith("UrbanEV & 7 & M7 vs M3"))
            self.assertIn("M8 vs M7", (out / "rq2.tex").read_text())
            self.assertIn("(pass)", (out / "gates.tex").read_text())
            self.assertIn("fail", (out / "gates.tex").read_text())  # no bracket records

            macros = (out / "results-macros.tex").read_text()
            self.assertIn(f"\\newcommand{{\\RelUrbanEVMSevenKSeven}}{{{m7:.3f}}}", macros)
            self.assertIn(r"\newcommand{\RelUrbanEVMNineKSeven}{--}", macros)
            self.assertIn(r"\newcommand{\RunIDs}{\texttt{final\_v1\_seed0}}", macros)
            self.assertIn(r"\newcommand{\CountUrbanEVFinal}{8}", macros)
            roles = (out / "roles.tex").read_text()
            self.assertEqual(roles.strip(), r"UrbanEV & SZH & 24 & 8 & -- & 8 \\")

    def test_number_formats(self) -> None:
        self.assertEqual(T.pval(0.0004), "$<$0.001")
        self.assertEqual(T.pval(0.0031), "0.003")
        self.assertEqual(T.pval(float("nan")), "--")
        self.assertEqual(T.ci(-12.345, 3.21), "[$-$12.3, 3.2]")
        self.assertEqual(T.num(-0.04, 1), "$-$0.0")
        self.assertEqual(
            T.macro_name("rel", "CHARGED", "M8prime", "k7"), "RelCHARGEDMEightprimeKSeven"
        )


if __name__ == "__main__":
    unittest.main()
