"""Render coldstart_analyze outputs as LaTeX table bodies and macros for the thesis (#141).

Usage: python -m tools.coldstart_thesis_tables --analysis <analysis dir> --out <dir>
       [--run <run dir> ...]

Each table file holds only tabular rows (between \\midrule and \\bottomrule) so it can replace
the placeholder rows of the matching thesis table. Run directories, when given, supply the
merged manifest for cohort tables, run IDs and seeds. Missing values render as "--".
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd

from tools.coldstart_analyze import CONTRASTS, merged_manifest

MISSING = "--"
DATASETS = {"urbanev": "UrbanEV", "charged": "CHARGED", "charged_szh": "CHARGED SZH"}
# RQ3 compares the two datasets that answer the RQs; SZH is reported separately (scope 2026-10-17).
RQ3_DATASETS = ("urbanev", "charged")
K_COLUMNS = (1, 2, 4, 7, 14, 28, 56)
MAIN_ROWS = ("M1", "M2", "M3", "M5", "M7", "M8", "M8prime", "M9", "M10", "M11")
MACRO_ROWS = ("M2", "M3", "M5", "M7", "M8", "M8prime", "M9", "M10", "M11")
MACRO_K = 7
FEATURES = {"mean": r"$\mu$", "cv": "CV", "zero_share": "$z$", "profile_corr": r"$\rho$"}
GAINS = {"ell_TL": r"$\ell^{\mathrm{TL}}$", "ell_RT": r"$\ell^{\mathrm{RT}}$"}
EXCLUSIONS = ("no_valid", "constant", "duplicate", "no_eval_cells", "zero_naive_mae", "kept")
ROLES = ("source", "dev", "dev_subset", "final")
DIGITS = "Zero One Two Three Four Five Six Seven Eight Nine".split()


def is_missing(value: object) -> bool:
    return value is None or (isinstance(value, float) and not math.isfinite(value))


def num(value: object, digits: int) -> str:
    """Fixed decimals; a negative sign is typeset as a math minus."""
    if is_missing(value):
        return MISSING
    text = f"{float(value):.{digits}f}"
    return "$-$" + text[1:] if text.startswith("-") else text


def pval(value: object) -> str:
    if is_missing(value):
        return MISSING
    return "$<$0.001" if float(value) < 0.001 else f"{float(value):.3f}"


def ci(low: object, high: object) -> str:
    if is_missing(low) or is_missing(high):
        return MISSING
    return f"[{num(low, 1)}, {num(high, 1)}]"


def method_tex(method: str) -> str:
    return method.replace("M8prime", r"\Mp{}")


def row(cells: list[str]) -> str:
    return " & ".join(cells) + r" \\"


def read_csv(path: Path) -> pd.DataFrame:
    """Read an analysis CSV; a missing or empty file gives an empty frame."""
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def dataset_blocks(blocks: dict[str, list[str]]) -> str:
    """Join per-dataset row blocks with \\midrule, in thesis dataset order."""
    parts = ["\n".join(blocks[d]) for d in DATASETS if blocks.get(d)]
    return "\n\\midrule\n".join(parts) + "\n"


def rel_lookup(main: pd.DataFrame) -> dict[tuple[str, int, str], float]:
    if main.empty:
        return {}
    return {(r.dataset, int(r.k), r.method): float(r.rel) for r in main.itertuples()}


def main_rows(main: pd.DataFrame) -> str:
    """tab:r-main: geometric-mean relative MAE per dataset, row and k."""
    rel = rel_lookup(main)
    blocks = {}
    for dataset, label in DATASETS.items():
        lines = []
        for i, method in enumerate(MAIN_ROWS):
            cells = [num(rel.get((dataset, k, method)), 3) for k in K_COLUMNS]
            lines.append(row([label if i == 0 else "", method_tex(method), *cells]))
        blocks[dataset] = lines
    return dataset_blocks(blocks)


def contrast_rows(con: pd.DataFrame, families: tuple[str, ...]) -> str:
    """tab:r-rq1 / tab:r-rq2: one block per dataset, contrasts in declared order per k."""
    order = [(rq, f"{a} vs {b}") for rq in families for a, b in CONTRASTS[rq]]
    sub = con[con.rq.isin(families)] if not con.empty else con
    blocks = {}
    for dataset, label in DATASETS.items():
        data = sub[sub.dataset == dataset] if not sub.empty else sub
        lines = []
        for k in sorted(data.k.unique()) if not data.empty else []:
            if lines:
                lines.append(r"\addlinespace")
            first_k = True
            for rq, name in order:
                match = data[(data.k == k) & (data.rq == rq) & (data.contrast == name)]
                if match.empty:
                    continue
                r = match.iloc[0]
                oracle = rq == "RQ2_oracle"
                text = method_tex(name) + (" (oracle gap)" if oracle else "")
                lines.append(
                    row(
                        [
                            label if not lines else "",
                            str(int(k)) if first_k else "",
                            text,
                            num(r.effect_pct, 1),
                            ci(r.ci_low_pct, r.ci_high_pct),
                            pval(r.p),
                            MISSING if oracle else pval(r.p_holm),
                            num(r.mde_pct, 1),
                        ]
                    )
                )
                first_k = False
        blocks[dataset] = lines
    return dataset_blocks(blocks)


def gate_end(r: pd.Series, end: str) -> str:
    passed = r.get(f"G2_{end}_pass")
    if is_missing(passed):
        return MISSING
    text = "pass" if bool(passed) else "fail"
    low, high = r.get(f"G2_{end}_end_ci_low_pct"), r.get(f"G2_{end}_end_ci_high_pct")
    return text if is_missing(low) or is_missing(high) else f"{text} {ci(low, high)}"


def gate_rows(gate: pd.DataFrame, con: pd.DataFrame) -> str:
    """tab:r-gates: one row per dataset and k; dev MDE is that of the M5 vs M7 contrast."""
    blocks = {}
    for dataset, label in DATASETS.items():
        data = gate[gate.dataset == dataset] if not gate.empty else gate
        lines = []
        for r in data.sort_values("k").to_dict("records") if not data.empty else []:
            mde = None
            if not con.empty:
                hit = con[
                    (con.dataset == dataset) & (con.k == r["k"]) & (con.contrast == "M5 vs M7")
                ]
                mde = hit.iloc[0].mde_pct if not hit.empty else None
            g1 = pval(r.get("G1_m5_vs_m7_p"))
            if not is_missing(r.get("G1_pass")):
                g1 += " (pass)" if bool(r["G1_pass"]) else " (fail)"
            series = pd.Series(r)
            cells = [g1, gate_end(series, "low"), gate_end(series, "high"), num(mde, 1)]
            lines.append(row([label if not lines else "", str(int(r["k"])), *cells]))
        blocks[dataset] = lines
    return dataset_blocks(blocks)


def rq3_rows(table: pd.DataFrame) -> str:
    """tab:r-rq3: Spearman per dataset, Holm p (UrbanEV / CHARGED) and the same-sign flag."""
    if table.empty:
        return ""
    lines = []
    for gain, gain_tex in GAINS.items():
        for feature, feature_tex in FEATURES.items():
            for k in sorted(table.k.unique()):
                sel = table[(table.gain == gain) & (table.feature == feature) & (table.k == k)]
                by = {r.dataset: r for r in sel.itertuples()}
                rho = [num(getattr(by.get(d), "spearman", None), 2) for d in RQ3_DATASETS]
                holm = " / ".join(pval(getattr(by.get(d), "p_holm", None)) for d in RQ3_DATASETS)
                same = MISSING
                flags = sel.get("cross_dataset_same_sign")
                if flags is not None and flags.notna().any():
                    same = "yes" if bool(flags.dropna().iloc[0]) else "no"
                lines.append(row([gain_tex, feature_tex, str(int(k)), *rho, holm, same]))
    return "\n".join(lines) + "\n"


def replication_rows(table: pd.DataFrame) -> str:
    """No ch06 table yet: dev-significant features and their final sign on the other dataset."""
    lines = []
    for r in table.itertuples():
        cells = [
            DATASETS.get(r.dev_dataset, r.dev_dataset),
            GAINS.get(r.gain, r.gain),
            FEATURES.get(r.feature, r.feature),
            str(int(r.k)),
            num(r.dev_spearman, 2),
            DATASETS.get(r.final_dataset, r.final_dataset),
            num(r.final_spearman, 2),
            pval(r.final_p_holm),
            "yes" if bool(r.replicated) else "no",
        ]
        lines.append(row(cells))
    return "\n".join(lines) + "\n"


def count_rows(manifest: dict, kind: str, columns: tuple[str, ...]) -> str:
    """tab:d-exclusions (kind exclusions) or tab:d-roles (kind roles) per dataset and city."""
    lines = []
    for dataset, label in DATASETS.items():
        counts = manifest["datasets"].get(dataset, {}).get("counts", {})
        # The dev tuning subset is recorded per dataset, not per city, so it renders as missing.
        for city, values in sorted(counts.get(kind, {}).items()):
            lines.append(row([label, city, *(str(values.get(c, MISSING)) for c in columns)]))
    return "\n".join(lines) + "\n"


def macro_name(*parts: str) -> str:
    text = "".join(p[:1].upper() + p[1:] for p in parts)
    return "".join(DIGITS[int(c)] if c.isdigit() else c for c in text if c.isalnum())


def macros(main: pd.DataFrame, manifest: dict | None) -> str:
    lines = ["% Generated by tools/coldstart_thesis_tables.py; do not edit by hand."]

    def add(name: str, value: str) -> None:
        lines.append(f"\\newcommand{{\\{name}}}{{{value}}}")

    rel = rel_lookup(main)
    for dataset, label in DATASETS.items():
        for method in MACRO_ROWS:
            value = num(rel.get((dataset, MACRO_K, method)), 3)
            add(macro_name("rel", label, method, f"k{MACRO_K}"), value)
    if manifest:
        add("RunIDs", r"\texttt{" + manifest["run_id"].replace("_", r"\_") + "}")
        add("RunSeeds", ", ".join(str(s) for s in manifest["config"].get("seeds", [])))
        for dataset, label in DATASETS.items():
            counts = manifest["datasets"].get(dataset, {}).get("counts")
            if not counts:
                continue
            for role in ("source", "dev", "final"):
                total = sum(c.get(role, 0) for c in counts.get("roles", {}).values())
                add(macro_name("count", label, role), str(total))
            kept = sum(c.get("kept", 0) for c in counts.get("exclusions", {}).values())
            add(macro_name("count", label, "kept"), str(kept))
            scored = counts.get("final_scored", counts.get("dev_subset"))
            add(macro_name("count", label, "scored"), MISSING if scored is None else str(scored))
    return "\n".join(lines) + "\n"


def write_all(analysis: Path, out: Path, manifest: dict | None) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    main = read_csv(analysis / "main_table.csv")
    con = read_csv(analysis / "contrasts.csv")
    files = {
        "main.tex": main_rows(main),
        "rq1.tex": contrast_rows(con, ("RQ1",)),
        "rq2.tex": contrast_rows(con, ("RQ2", "RQ2_oracle")),
        "gates.tex": gate_rows(read_csv(analysis / "gates.csv"), con),
        "rq3.tex": rq3_rows(read_csv(analysis / "rq3.csv")),
        "results-macros.tex": macros(main, manifest),
    }
    replication = read_csv(analysis / "rq3_replication.csv")
    if not replication.empty:
        files["rq3-replication.tex"] = replication_rows(replication)
    if manifest:
        files["exclusions.tex"] = count_rows(manifest, "exclusions", EXCLUSIONS)
        files["roles.tex"] = count_rows(manifest, "roles", ROLES)
    written = []
    for name, text in files.items():
        (out / name).write_text(text)
        written.append(out / name)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", required=True, help="Folder written by coldstart_analyze")
    parser.add_argument("--out", required=True, help="Folder for the .tex files")
    parser.add_argument("--run", nargs="*", default=[], help="Run dirs with manifest.json")
    args = parser.parse_args(argv)
    manifest = merged_manifest([Path(r) for r in args.run]) if args.run else None
    for path in write_all(Path(args.analysis), Path(args.out), manifest):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
