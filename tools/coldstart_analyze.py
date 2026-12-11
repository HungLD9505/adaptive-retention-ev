"""Analyse a cold-start run: main table, declared contrasts, gates and RQ3 (#139 §8-9).

Usage: python -m tools.coldstart_analyze --run <run dir> --data-root <repo with data/processed>

Reads station_mae.csv and manifest.json, writes CSV tables and report.md into <run>/analysis/.
RQ3 station features are recomputed from the same processed data, using only the k prefix days.
Cities listed in datasets.<d>.lambda_selection_exclude_cities (CHARGED SZH) are reported as their
own unit, e.g. "charged_szh": the "charged" rows then cover the other cities only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ev_coldstart import data as D
from ev_coldstart.evaluate import hodges_lehmann, primary_test, sign_test, symmetry_test
from tools.coldstart_inputs import read_cohort, sha256_file

ROOT = Path(__file__).resolve().parents[1]
CONTRASTS = {
    "RQ1": [("M7", "M3"), ("M7", "M1"), ("M7", "M2"), ("M11", "M1"), ("M7", "M11"), ("M5", "M7")],
    "RQ2": [
        ("M8", "M7"),
        ("M8", "M5"),
        ("M9", "M8"),
        ("M8prime", "M8"),
        ("M8prime", "M7"),
    ],
    # Gap to the oracle reference (M10 exists only in final runs). M10 is chosen on the scored
    # final stations, so this contrast is descriptive and kept out of the RQ2 Holm family.
    "RQ2_oracle": [("M8", "M10")],
}
FEATURES = ("mean", "cv", "zero_share", "profile_corr")
SYMMETRY_ALPHA = 0.05  # level of the per-contrast symmetry diagnostic (#139 §12)
# The two analysis units that answer the RQs; cities excluded from lambda* become extra units.
PRIMARY = ("urbanev", "charged")


def separate_units(cfg: dict) -> dict[tuple[str, str], str]:
    """(dataset, city) -> analysis unit for cities left out of lambda* (e.g. charged_szh).

    Such a city is reported on its own (scope of 2026-10-17 for CHARGED SZH): it gets its own
    tables, contrasts and Holm family, never enters the dataset headline, the cross-dataset
    RQ3 sign check or the RQ3 replication.
    """
    return {
        (dataset, city): f"{dataset}_{city.lower()}"
        for dataset, spec in cfg["datasets"].items()
        for city in spec.get("lambda_selection_exclude_cities", [])
    }


def relabel_units(frame: pd.DataFrame, units: dict[tuple[str, str], str]) -> pd.DataFrame:
    """Move rows of separately reported cities to their own analysis unit ("dataset")."""
    if not units or frame.empty:
        return frame
    city = frame["city"] if "city" in frame else frame["station"].str.split("|").str[1]
    keys = list(zip(frame["dataset"], city))
    frame = frame.copy()
    frame["dataset"] = [units.get(key, key[0]) for key in keys]
    return frame


def holm(pvalues: pd.Series) -> pd.Series:
    order = pvalues.sort_values().index
    m = len(order)
    adjusted, running = {}, 0.0
    for rank, idx in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[idx]))
        adjusted[idx] = running
    return pd.Series(adjusted).reindex(pvalues.index)


def station_table(runs: list[Path]) -> pd.DataFrame:
    frame = pd.concat([pd.read_csv(run / "station_mae.csv") for run in runs], ignore_index=True)
    duplicated = frame.duplicated(["dataset", "station", "k", "method", "seed"])
    if duplicated.any():
        raise ValueError("the same (dataset, station, k, method, seed) appears in two runs")
    return frame.groupby(["dataset", "city", "station", "k", "method"], as_index=False)[
        "mae"
    ].mean()


def main_table(station: pd.DataFrame) -> pd.DataFrame:
    base = station[station.method == "M1"][["dataset", "station", "k", "mae"]].rename(
        columns={"mae": "m1"}
    )
    merged = station.merge(base, on=["dataset", "station", "k"])
    merged["log_rel"] = np.log(merged.mae / merged.m1)
    table = merged.groupby(["dataset", "k", "method"]).log_rel.agg(["mean", "count"]).reset_index()
    table["rel"] = np.exp(table["mean"])
    return table.drop(columns="mean")


def paired(station: pd.DataFrame, dataset: str, k: int, a: str, b: str) -> np.ndarray:
    sub = station[(station.dataset == dataset) & (station.k == k)].pivot(
        index="station", columns="method", values="mae"
    )
    if a not in sub or b not in sub:
        return np.array([])
    both = sub[[a, b]].dropna()
    return np.log(both[a] / both[b]).to_numpy()


def contrasts(station: pd.DataFrame) -> pd.DataFrame:
    z = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)
    rows = []
    for dataset in sorted(station.dataset.unique()):
        for rq, pairs in CONTRASTS.items():
            for k in sorted(station.k.unique()):
                for a, b in pairs:
                    ell = paired(station, dataset, int(k), a, b)
                    if len(ell) < 6:
                        continue
                    res = hodges_lehmann(ell)
                    prim = primary_test(ell)
                    sign = sign_test(ell)
                    symmetry = symmetry_test(ell)
                    mde = z * np.std(ell, ddof=1) / np.sqrt(len(ell))
                    rows.append(
                        {
                            "dataset": dataset,
                            "rq": rq,
                            "k": int(k),
                            "contrast": f"{a} vs {b}",
                            "n": res["n"],
                            "test": prim["test"],
                            "effect_pct": prim["effect_pct"],
                            "ci_low_pct": prim["ci_low_pct"],
                            "ci_high_pct": prim["ci_high_pct"],
                            "p": prim["p"],
                            "hl_effect_pct": res["hl_percent"],
                            "hl_ci_low_pct": res["ci_low_percent"],
                            "hl_ci_high_pct": res["ci_high_percent"],
                            "ci_method": res["ci_method"],
                            "c_alpha": res["c_alpha"],
                            "wilcoxon_p": res["wilcoxon_p"],
                            "mde_pct": 100 * (np.exp(mde) - 1),
                            "symmetry_stat": symmetry["statistic"],
                            "symmetry_p": symmetry["p"],
                            "symmetry_rejected": bool(symmetry["p"] < SYMMETRY_ALPHA),
                            "median_pct": sign["median_percent"],
                            "sign_ci_low_pct": sign["ci_low_percent"],
                            "sign_ci_high_pct": sign["ci_high_percent"],
                            "sign_p": sign["sign_p"],
                        }
                    )
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    table["p_holm"] = np.nan
    table["wilcoxon_p_holm"] = np.nan
    for _, idx in table.groupby(["dataset", "rq"]).groups.items():
        table.loc[idx, "p_holm"] = holm(table.loc[idx, "p"])
        table.loc[idx, "wilcoxon_p_holm"] = holm(table.loc[idx, "wilcoxon_p"])
    return table


def symmetry_summary(con: pd.DataFrame) -> pd.DataFrame:
    """Count contrasts whose per-station log ratios reject symmetry, per (dataset, rq)."""
    if con.empty:
        return pd.DataFrame()
    summary = con.groupby(["dataset", "rq"]).agg(
        contrasts=("symmetry_rejected", "size"),
        symmetry_rejected=("symmetry_rejected", "sum"),
        sign_holm_sig=("p_holm", lambda p: int((p < 0.05).sum())),
        wilcoxon_holm_sig=("wilcoxon_p_holm", lambda p: int((p < 0.05).sum())),
    )
    return summary.reset_index()


def gates(
    station: pd.DataFrame,
    lambdas: list[float] | None,
    brackets: list[dict] | None = None,
    separate: set[str] | None = None,
) -> pd.DataFrame:
    """G1: M5 and M7 differ. G2 (fixed grid): smallest lambda ~ M7 and largest lambda ~ M5.

    With lambdas None (bracket search), G2 is read from the per-seed bracket records: it passes
    for (dataset, k) only if every seed reached both endpoints. Units in separate (cities left out
    of lambda*) never chose lambda*, so their G2 is not applicable.
    """
    rows = []
    for dataset in sorted(station.dataset.unique()):
        for k in sorted(station.k.unique()):
            names = [("M5", "M7")]
            if lambdas is not None:
                names += [(f"L2SP_{min(lambdas):g}", "M7"), (f"L2SP_{max(lambdas):g}", "M5")]
            pairs = [paired(station, dataset, int(k), *p) for p in names]
            if min(len(p) for p in pairs) < 6:
                continue
            g1 = primary_test(pairs[0])
            row = {
                "dataset": dataset,
                "k": int(k),
                "G1_m5_vs_m7_p": g1["p"],
                "G1_pass": g1["p"] < 0.05,
            }
            if lambdas is not None:
                low, high = primary_test(pairs[1]), primary_test(pairs[2])
                for name, res in (("low", low), ("high", high)):
                    row[f"G2_{name}_end_ci_low_pct"] = res["ci_low_pct"]
                    row[f"G2_{name}_end_ci_high_pct"] = res["ci_high_pct"]
                    row[f"G2_{name}_pass"] = res["ci_low_pct"] <= 0 <= res["ci_high_pct"]
            elif dataset in (separate or set()):
                row["G2_low_pass"] = row["G2_high_pass"] = None
            else:
                found = [
                    b for b in brackets or [] if b["dataset"] == dataset and int(b["k"]) == int(k)
                ]
                row["G2_low_pass"] = bool(found) and all(b["low_reached"] for b in found)
                row["G2_high_pass"] = bool(found) and all(b["high_reached"] for b in found)
            rows.append(row)
    return pd.DataFrame(rows)


def lambda_curve(table: pd.DataFrame) -> pd.DataFrame:
    grid = table[table.method.str.startswith("L2SP_")].copy()
    grid["lambda"] = grid.method.str.slice(5).astype(float)
    return grid.pivot_table(index=["dataset", "k"], columns="lambda", values="rel").reset_index()


def station_features(manifest: dict, data_root: Path) -> pd.DataFrame:
    """mu, CV, zero share and profile correlation with the source mean profile, from the k prefix.

    With per-city sources the profile is that of the station's own city's source stations.
    """
    cfg = manifest["config"]
    forced = set(json.loads((ROOT / cfg["forced_source_file"]).read_text())["stations"])
    rows = []
    for dataset, spec in cfg["datasets"].items():
        panel = D.concat_panels([D.read_hourly_csv(data_root / f, dataset) for f in spec["files"]])
        hashes = (
            {f: sha256_file(data_root / f) for f in spec["files"]} if cfg.get("cohort_file") else {}
        )
        reasons, roles = D.cohort_membership(
            panel, cfg["salt"], forced, read_cohort(cfg, dataset, hashes)
        )
        t0 = panel.t0_index
        per_city = cfg.get("pretrain", {}).get("source_scope", "dataset") == "city"
        groups = panel.cities if per_city else np.full(len(panel.keys), "*")
        is_source = (reasons == "") & (roles == "source")
        profiles = {}
        for group in set(groups.tolist()):
            source = panel.values[is_source & (groups == group), :t0]
            with np.errstate(all="ignore"):
                src_scaled = source / np.nanmean(np.abs(source), axis=(1, 2), keepdims=True)
                profiles[group] = np.nanmean(src_scaled, axis=(0, 1))
        for k in cfg["k_grid"]:
            prefix = panel.values[:, t0 - k : t0]
            with np.errstate(all="ignore"):
                mean = np.nanmean(prefix, axis=(1, 2))
                cv = np.nanstd(prefix, axis=(1, 2)) / mean
                zero = np.nanmean(np.where(np.isfinite(prefix), prefix == 0, np.nan), axis=(1, 2))
                profile = np.nanmean(prefix, axis=1)
            for i, key in enumerate(panel.keys):
                p, src_profile = profile[i], profiles[groups[i]]
                ok = np.isfinite(p) & np.isfinite(src_profile)
                corr = (
                    stats.spearmanr(p[ok], src_profile[ok]).statistic
                    if ok.sum() > 3 and np.nanstd(p) > 0
                    else np.nan
                )
                rows.append(
                    {
                        "dataset": dataset,
                        "station": key,
                        "k": k,
                        "mean": mean[i],
                        "cv": cv[i],
                        "zero_share": zero[i],
                        "profile_corr": corr,
                    }
                )
    return pd.DataFrame(rows)


def rq3(station: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    wide = station.pivot_table(
        index=["dataset", "station", "k"], columns="method", values="mae"
    ).reset_index()
    wide["ell_TL"] = np.log(wide["M7"] / wide["M3"]) if "M3" in wide else np.nan
    wide["ell_RT"] = np.log(wide["M8"] / wide["M7"])
    merged = wide.merge(features, on=["dataset", "station", "k"])
    rows = []
    for (dataset, k), g in merged.groupby(["dataset", "k"]):
        for gain in ("ell_TL", "ell_RT"):
            for feature in FEATURES:
                sub = g[[feature, gain]].replace([np.inf, -np.inf], np.nan).dropna()
                if len(sub) < 10:
                    continue
                rho = stats.spearmanr(sub[feature], sub[gain])
                tertile = pd.qcut(sub[feature].rank(method="first"), 3, labels=False)
                bottom, top = sub[tertile == 0][gain], sub[tertile == 2][gain]
                rank_sum = (
                    stats.mannwhitneyu(top, bottom).pvalue if len(top) and len(bottom) else np.nan
                )
                rows.append(
                    {
                        "dataset": dataset,
                        "k": int(k),
                        "gain": gain,
                        "feature": feature,
                        "n": len(sub),
                        "spearman": rho.statistic,
                        "p": rho.pvalue,
                        "top_tertile_median_gain_pct": 100 * (np.exp(top.median()) - 1),
                        "bottom_tertile_median_gain_pct": 100 * (np.exp(bottom.median()) - 1),
                        "tertile_rank_sum_p": rank_sum,
                    }
                )
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    table["p_holm"] = np.nan
    for _, idx in table.groupby(["dataset", "k", "gain"]).groups.items():
        table.loc[idx, "p_holm"] = holm(table.loc[idx, "p"])
    signs = table.pivot_table(index=["k", "gain", "feature"], columns="dataset", values="spearman")
    signs = signs[[d for d in PRIMARY if d in signs.columns]]
    if signs.shape[1] == 2:
        agree = (np.sign(signs.iloc[:, 0]) == np.sign(signs.iloc[:, 1])).rename(
            "cross_dataset_same_sign"
        )
        table = table.merge(agree.reset_index(), on=["k", "gain", "feature"], how="left")
    return table


def rq3_replication(final: pd.DataFrame, dev: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """Cross-dataset RQ3 check (#139 Section 9): a feature that is Holm-significant on dev of
    dataset A replicates when its final Spearman on the other dataset B has the same sign.

    dev and final are rq3 tables from separate analyses (dev runs, final runs)."""
    keys = ["k", "gain", "feature"]
    sig = dev[dev["p_holm"] < alpha][["dataset", *keys, "spearman"]]
    sig = sig.rename(columns={"dataset": "dev_dataset", "spearman": "dev_spearman"})
    other = final[["dataset", *keys, "spearman", "p_holm"]].rename(
        columns={"dataset": "final_dataset", "spearman": "final_spearman", "p_holm": "final_p_holm"}
    )
    pairs = sig.merge(other, on=keys)
    primary = pairs["dev_dataset"].isin(PRIMARY) & pairs["final_dataset"].isin(PRIMARY)
    pairs = pairs[primary & (pairs["dev_dataset"] != pairs["final_dataset"])].copy()
    pairs["replicated"] = np.sign(pairs["dev_spearman"]) == np.sign(pairs["final_spearman"])
    return pairs.reset_index(drop=True)


def md(table: pd.DataFrame, index: bool = False) -> str:
    """Plain fixed-width table in a code block (no tabulate dependency)."""
    if table.empty:
        return "(empty)"
    return "```\n" + table.to_string(index=index) + "\n```"


def report(
    out: Path,
    manifest: dict,
    main: pd.DataFrame,
    con: pd.DataFrame,
    gate: pd.DataFrame,
    curve: pd.DataFrame,
    rq3_table: pd.DataFrame,
) -> None:
    rel = main.pivot_table(index=["dataset", "k"], columns="method", values="rel").round(3)
    lines = [
        f"# Analysis of {manifest['run_id']}",
        "",
        f"Scope: {manifest['acceptance_scope']}",
        "",
        f"Devices per run: {json.dumps(manifest.get('devices', {}))}",
        "",
        "## Cohort counts",
        "```json",
        json.dumps({d: v["counts"] for d, v in manifest["datasets"].items()}, indent=1),
        "```",
        "## Main table: geometric-mean relative MAE vs M1 (lower is better, <1 beats naive)",
        md(rel, index=True),
        "",
        "## Lambda chosen per k (one-SE rule)",
        md(pd.DataFrame([r for d in manifest["datasets"].values() for r in d["lambda"]])),
        "",
        "## Error vs lambda (relative MAE)",
        md(curve.round(3)),
        "",
        "## Gates (never require a method to win)",
        md(gate),
        "",
        "## Declared contrasts (effect = median per-station % change of A vs B, sign test; "
        "negative = A better; HL and Wilcoxon in hl_* / wilcoxon_* columns)",
        "CI: exact Wilcoxon C_alpha for n <= 50, normal approximation with continuity correction"
        " above. symmetry_p: Miao-Gel-Gastwirth test of symmetry of the per-station log ratios;"
        " sign_p and sign_ci: sign test and order-statistic CI for the median (fallback, #139 §12).",
        "",
        md(con.round(4)),
        "",
        "## Symmetry diagnostic (rows rejecting symmetry at 0.05)",
        md(symmetry_summary(con)),
        "",
        "## RQ3 per-station analysis",
        md(rq3_table.round(4)),
    ]
    (out / "report.md").write_text("\n".join(lines))


def validate_final_scores(run: Path, manifest: dict, cells: set[tuple[str, int, int]]) -> None:
    """Check the declared method matrix and the locked cohort before averaging scores."""
    cfg = manifest["config"]
    frame = pd.read_csv(run / "station_mae.csv")
    if not np.isfinite(frame["mae"]).all() or (frame["mae"] < 0).any():
        raise ValueError(f"{run}: invalid station MAE")
    common = {"M1", "M2", "M5", "M7", "M8", "M8prime", "M9", "M10"}
    common.update(f"L2SP_{lam:g}" for lam in cfg["lambda_grid"])
    expected = set()
    for d, seed, k in cells:
        methods = set(common)
        if k >= 2:
            methods.add("M3")
        if cfg.get("chronos") and seed == cfg["seeds"][0]:
            methods.add("M11")
        expected.update((d, seed, k, method) for method in methods)
    groups = frame.groupby(["dataset", "seed", "k", "method"], sort=False, dropna=False)
    if set(groups.groups) != expected:
        raise ValueError(f"{run}: missing or unexpected Final methods")
    by_dataset = {}
    for dataset, info in manifest["datasets"].items():
        cohort = read_cohort(cfg, dataset, info["input_sha256"])
        by_dataset[dataset] = (
            {k for k, role in cohort.items() if role == "final"} if cohort else None
        )
    for (dataset, _, _, _), group in groups:
        keys = set(group["station"])
        count = manifest["datasets"][dataset]["counts"]["final_scored"]
        frozen = by_dataset[dataset]
        if len(group) != len(keys) or len(keys) != count or (frozen is not None and keys != frozen):
            raise ValueError(f"{run}: station scores do not cover the locked {dataset} cohort")


def validate_final_manifests(runs: list[Path], manifests: list[dict]) -> None:
    """Require a common lock and exactly one run for every declared dataset, seed and k."""
    first_lock = manifests[0].get("lock") or {}
    coverage = first_lock.get("coverage")
    if coverage is None:
        raise ValueError("Final manifests require a lock with declared coverage")
    identity = {key: value for key, value in first_lock.items() if key != "path"}
    expected = {
        (dataset, seed, k)
        for dataset in coverage["datasets"]
        for seed in coverage["seeds"]
        for k in coverage["k_grid"]
    }
    seen: set[tuple[str, int, int]] = set()
    for run, manifest in zip(runs, manifests):
        lock = {key: value for key, value in (manifest.get("lock") or {}).items() if key != "path"}
        if lock != identity or manifest["config_sha256"] != identity["config_sha256"]:
            raise ValueError(f"{run}: Final lock differs across runs")
        if manifest.get("station_mae_sha256") != sha256_file(run / "station_mae.csv"):
            raise ValueError(f"{run}: station scores do not match the manifest")
        cfg = manifest["config"]
        ks = manifest["cli_overrides"].get("k_list", cfg["k_grid"])
        cells = {(d, s, k) for d in cfg["datasets"] for s in cfg["seeds"] for k in ks}
        if not cells <= expected or seen & cells:
            raise ValueError(f"{run}: unexpected or overlapping Final coverage")
        validate_final_scores(run, manifest, cells)
        seen.update(cells)
    if seen != expected:
        raise ValueError(f"Missing Final cells: {sorted(expected - seen)}")


def merged_manifest(runs: list[Path]) -> dict:
    """Combine run manifests (one per dataset/seed job) into one view for the report."""
    manifests = [json.loads((run / "manifest.json").read_text()) for run in runs]
    roles = {m.get("role", "dev") for m in manifests}
    if len(roles) != 1:
        raise ValueError("Cannot combine dev and Final runs")
    if roles == {"final"}:
        validate_final_manifests(runs, manifests)
    config = dict(manifests[0]["config"])
    config["datasets"] = {}
    datasets: dict = {}
    for m in manifests:
        config["datasets"].update(m["config"]["datasets"])
        for name, info in m["datasets"].items():
            entry = datasets.setdefault(name, {"counts": info["counts"], "lambda": []})
            entry["lambda"] += info["lambda"]
    config["seeds"] = sorted({s for m in manifests for s in m["config"]["seeds"]})
    return {
        "run_id": " + ".join(m["run_id"] for m in manifests),
        "acceptance_scope": manifests[0]["acceptance_scope"],
        "config": config,
        "datasets": datasets,
        "devices": {
            m["run_id"]: m["runtime"].get("gpu") or m["runtime"]["device"] for m in manifests
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, nargs="+", help="One or more run directories")
    parser.add_argument("--out", help="Output folder (required with several runs)")
    parser.add_argument("--data-root", default=str(ROOT))
    parser.add_argument(
        "--rq3-dev",
        help="rq3.csv of the dev analysis; with final runs, writes rq3_replication.csv",
    )
    args = parser.parse_args(argv)
    runs = [Path(r) for r in args.run]
    if len(runs) > 1 and not args.out:
        parser.error("--out is required when combining runs")
    manifest = merged_manifest(runs)
    out = Path(args.out) if args.out else runs[0] / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    units = separate_units(manifest["config"])
    station = relabel_units(station_table(runs), units)
    main_t = main_table(station)
    con = contrasts(station)
    brackets = [r for d in manifest["datasets"].values() for r in d["lambda"]]
    cfg = manifest["config"]
    fixed_grid = None if cfg.get("lambda_search") else cfg["lambda_grid"]
    gate = gates(station, fixed_grid, brackets, set(units.values()))
    curve = lambda_curve(main_t)
    features = relabel_units(station_features(manifest, Path(args.data_root)), units)
    rq3_table = rq3(station, features)
    for name, table in {
        "main_table": main_t,
        "contrasts": con,
        "gates": gate,
        "lambda_curve": curve,
        "rq3": rq3_table,
    }.items():
        table.to_csv(out / f"{name}.csv", index=False)
    if args.rq3_dev:
        rq3_replication(rq3_table, pd.read_csv(args.rq3_dev)).to_csv(
            out / "rq3_replication.csv", index=False
        )
    report(out, manifest, main_t, con, gate, curve, rq3_table)
    print(
        main_t.pivot_table(index=["dataset", "k"], columns="method", values="rel")
        .round(3)
        .to_string()
    )
    print(f"analysis written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
