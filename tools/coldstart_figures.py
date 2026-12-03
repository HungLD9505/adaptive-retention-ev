"""Figures for a cold-start analysis folder (#139 §9): RQ1, lambda curves and lambda*, contrasts, RQ3.

Usage: python -m tools.coldstart_figures --analysis <dir> --out <dir>
       [--runs <run dir> ...] [--data-root <repo with data/processed>] [--rq3-k 7 ...]

Reads main_table.csv, contrasts.csv and lambda_curve.csv written by tools.coldstart_analyze.
The lambda*(k) figure and the lambda* markers and retention distance r on the lambda curves come
from the lambda records in the run manifests (dev: per-seed bracketing; final: locked dev lambda*).
The RQ3 scatter needs station-level data: station_mae.csv from the runs (by default the run IDs in
report.md, found next to the analysis folder) and the processed data for k-prefix features.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

from tools import coldstart_analyze as A  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# Categorical slots in fixed order (validated colour-blind-safe on adjacent pairs); every series
# also carries its own marker, so identity never depends on colour alone.
PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
RQ1_METHODS = ["M1", "M2", "M3", "M5", "M7", "M8", "M9", "M11"]
REL_LABEL = "Relative MAE vs M1 (geometric mean, unitless)"
FEATURE_LABELS = {
    "mean": ("Mean load in first k days (kWh/h)", True),
    "cv": ("Coefficient of variation (unitless)", False),
    "zero_share": ("Share of zero hours (fraction)", False),
    "profile_corr": ("Daily-profile Spearman corr. with source (unitless)", False),
}
GAIN_LABELS = {
    "ell_TL": "M7 vs M3 MAE change (%); <0 = transfer helps",
    "ell_RT": "M8 vs M7 MAE change (%); <0 = retention helps",
}

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#e4e3df",
        "grid.linewidth": 0.6,
        "legend.frameon": False,
    }
)


def save(fig: plt.Figure, out: Path, name: str) -> list[Path]:
    paths = [out / f"{name}.{ext}" for ext in ("png", "pdf")]
    for path in paths:
        fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return paths


def rq1_curves(main: pd.DataFrame, out: Path) -> list[Path]:
    datasets = sorted(main.dataset.unique())
    fig, axes = plt.subplots(1, len(datasets), figsize=(5.5 * len(datasets), 4.2), squeeze=False)
    for ax, dataset in zip(axes[0], datasets):
        sub = main[main.dataset == dataset]
        for i, method in enumerate(RQ1_METHODS):
            line = sub[sub.method == method].sort_values("k")
            if line.empty:
                continue
            ax.plot(line.k, line.rel, color=PALETTE[i], marker=MARKERS[i], lw=2, ms=6, label=method)
        ax.axhline(1.0, color="#52514e", lw=1, ls="--")
        ax.set_xscale("log")
        ax.set_xticks(sorted(sub.k.unique()), [str(k) for k in sorted(sub.k.unique())])
        ax.minorticks_off()
        ax.set(
            title=f"RQ1: {dataset}", xlabel="Target history k (days, log scale)", ylabel=REL_LABEL
        )
    axes[0][-1].legend(loc="center left", bbox_to_anchor=(1.02, 0.5), title="Row")
    return save(fig, out, "rq1_rel_mae_vs_k")


def lambda_records(runs: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-seed lambda* records and the L2-SP retention distance r from the run manifests."""
    stars, retention = [], []
    for run in runs:
        manifest = json.loads((run / "manifest.json").read_text())
        role = manifest.get("role", "dev")
        for dataset, info in manifest["datasets"].items():
            for record in info["lambda"]:
                key = {"dataset": dataset, "seed": int(record["seed"]), "k": int(record["k"])}
                stars.append({**key, "lambda_star": float(record["lambda_star"]), "role": role})
                for name, r in record.get("retention_r", {}).items():
                    if name.startswith("L2SP_"):
                        retention.append({**key, "lam": float(name[5:]), "r": float(r)})
    stars_columns = ["dataset", "seed", "k", "lambda_star", "role"]
    return (
        pd.DataFrame(stars, columns=stars_columns),
        pd.DataFrame(retention, columns=["dataset", "seed", "k", "lam", "r"]),
    )


def geometric_median(stars: pd.DataFrame) -> pd.Series:
    """lambda*(k) per (dataset, k): geometric median over seeds (#139 eq. 11, as coldstart_lock)."""
    return stars.groupby(["dataset", "k"]).lambda_star.agg(
        lambda v: float(np.exp(np.median(np.log(v))))
    )


def lambda_star_plot(stars: pd.DataFrame, out: Path, name: str = "rq2_lambda_star") -> list[Path]:
    """lambda*(k) on log-log axes: per-seed points, geometric median and the M9 schedule line."""
    median = geometric_median(stars)
    datasets = sorted(stars.dataset.unique())
    fig, axes = plt.subplots(1, len(datasets), figsize=(5.5 * len(datasets), 4.2), squeeze=False)
    for ax, dataset in zip(axes[0], datasets):
        sub = stars[stars.dataset == dataset]
        locked = set(sub.role) == {"final"}
        seeds = sorted(sub.seed.unique())
        if not locked:
            for i, seed in enumerate(seeds):
                part = sub[sub.seed == seed].sort_values("k")
                # Small multiplicative offset so seeds with equal lambda* stay visible.
                shift = 1.06 ** (i - (len(seeds) - 1) / 2)
                ax.scatter(
                    part.k * shift,
                    part.lambda_star,
                    marker=MARKERS[i + 1],
                    s=30,
                    facecolor="white",
                    edgecolor=PALETTE[i + 1],
                    zorder=3,
                    label=f"seed {seed} (dev bracketing)",
                )
        med = median[dataset].sort_index()
        ks = np.geomspace(med.index.min(), med.index.max(), 200)
        schedule = np.exp(np.interp(np.log(ks), np.log(med.index), np.log(med.to_numpy())))
        ax.plot(ks, schedule, color="#52514e", lw=1.5, ls="--", label="M9 log-log schedule")
        ax.scatter(
            med.index,
            med.to_numpy(),
            marker=MARKERS[0],
            s=46,
            color=PALETTE[0],
            zorder=4,
            label="locked lambda* (M8)" if locked else "geometric median over seeds (M8, M9)",
        )
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks(list(med.index), [str(k) for k in med.index])
        ax.minorticks_off()
        role = "final, locked" if locked else f"dev, seeds {', '.join(map(str, seeds))}"
        ax.set(
            title=f"lambda*(k): {dataset} ({role})",
            xlabel="Target history k (days, log scale)",
            ylabel="L2-SP lambda* (log scale)",
        )
    axes[0][-1].legend(loc="center left", bbox_to_anchor=(1.02, 0.5))
    return save(fig, out, name)


def lambda_curves(
    main: pd.DataFrame,
    curve: pd.DataFrame,
    out: Path,
    stars: pd.DataFrame | None = None,
    retention: pd.DataFrame | None = None,
) -> list[Path]:
    """Relative MAE vs lambda per (dataset, k), with lambda* and retention r when records exist."""
    columns = {float(c): c for c in curve.columns if c not in ("dataset", "k")}
    lambdas = sorted(columns)
    datasets, ks = sorted(curve.dataset.unique()), sorted(curve.k.unique())
    fig, axes = plt.subplots(
        len(datasets), len(ks), figsize=(2.6 * len(ks), 2.6 * len(datasets)), squeeze=False
    )
    ref = main.set_index(["dataset", "k", "method"]).rel
    median = (
        geometric_median(stars) if stars is not None and not stars.empty else pd.Series(dtype=float)
    )
    r_mean = pd.Series(dtype=float)
    if retention is not None and not retention.empty:
        positive = retention[retention.r > 0]
        # Geometric mean over the seeds that probed this lambda (r spans several decades).
        r_mean = positive.groupby(["dataset", "k", "lam"]).r.agg(lambda v: np.exp(np.log(v).mean()))
    locked = stars is not None and set(stars.role) == {"final"}
    star_label = "locked lambda*" if locked else "lambda* (geometric median over seeds)"
    handles: dict[str, object] = {}
    for r, dataset in enumerate(datasets):
        for c, k in enumerate(ks):
            ax = axes[r][c]
            row = curve[(curve.dataset == dataset) & (curve.k == k)].iloc[0]
            values = pd.Series([row[columns[lam]] for lam in lambdas], index=lambdas).dropna()
            ax.plot(values.index, values, color=PALETTE[0], marker="o", lw=2, ms=4, label="L2-SP")
            for method, colour, style in (("M5", PALETTE[1], "--"), ("M7", PALETTE[2], ":")):
                if (dataset, k, method) in ref.index:
                    ax.axhline(
                        ref[(dataset, k, method)], color=colour, ls=style, lw=1.8, label=method
                    )
            if (dataset, k) in median.index:
                ax.axvline(median[(dataset, k)], color=PALETTE[3], lw=1.5, label=star_label)
            ax.set_xscale("log")
            ax.set_title(f"{dataset}, k={k} d")
            ax.set_xlabel("L2-SP lambda (log scale)" if r == len(datasets) - 1 else "")
            ax.set_ylabel("Relative MAE vs M1\n(geometric mean, unitless)" if c == 0 else "")
            for line in ax.get_lines():
                handles.setdefault(line.get_label(), line)
            if (dataset, k) in r_mean.index:
                dist = r_mean[(dataset, k)]
                twin = ax.twinx()
                twin.plot(dist.index, dist, color=PALETTE[4], marker="v", lw=1.2, ms=3, label="r")
                twin.set_yscale("log")
                twin.grid(False)
                twin.spines["right"].set_visible(True)
                twin.tick_params(axis="y", colors=PALETTE[4], labelsize=8)
                if c == len(ks) - 1:
                    twin.set_ylabel("Retention distance r (log scale)", color=PALETTE[4])
                handles.setdefault("retention distance r (right axis)", twin.get_lines()[0])
    fig.tight_layout()
    fig.legend(
        list(handles.values()),
        list(handles),
        loc="upper center",
        bbox_to_anchor=(0.5, 0.0),
        ncol=len(handles),
    )
    return save(fig, out, "rq2_rel_mae_vs_lambda")


def forest(contrasts: pd.DataFrame, out: Path) -> list[Path]:
    paths: list[Path] = []
    for rq, table in contrasts.groupby("rq"):
        names = list(dict.fromkeys(table.contrast))
        datasets = sorted(table.dataset.unique())
        rows = table[["contrast", "k"]].drop_duplicates().sort_values(["contrast", "k"])
        rows = rows.sort_values("contrast", key=lambda s: s.map(names.index), kind="stable")
        ypos = {(r.contrast, r.k): i for i, r in enumerate(rows.itertuples())}
        height = 1.0 + 0.22 * len(ypos)
        fig, axes = plt.subplots(
            1, len(datasets), figsize=(5.2 * len(datasets), height), sharey=True
        )
        for ax, dataset in zip(np.atleast_1d(axes), datasets):
            sub = table[table.dataset == dataset]
            for i, name in enumerate(names):
                part = sub[sub.contrast == name]
                y = [ypos[(name, k)] for k in part.k]
                err = [part.effect_pct - part.ci_low_pct, part.ci_high_pct - part.effect_pct]
                ax.errorbar(part.effect_pct, y, xerr=err, fmt="none", ecolor=PALETTE[i], lw=1.5)
                sig = part.p_holm < 0.05
                for mask, face in ((sig, PALETTE[i]), (~sig, "white")):
                    ax.scatter(
                        part.effect_pct[mask],
                        np.array(y)[mask.to_numpy()],
                        marker=MARKERS[i],
                        s=36,
                        color=face,
                        edgecolor=PALETTE[i],
                        zorder=3,
                    )
            ax.axvline(0, color="#52514e", lw=1)
            ax.set(
                title=f"{rq}: {dataset}", xlabel="Hodges-Lehmann MAE change of A vs B (%), 95% CI"
            )
            ax.grid(axis="y", visible=False)
        first = np.atleast_1d(axes)[0]
        first.set_yticks(list(ypos.values()), [f"{c}, k={k}" for c, k in ypos])
        first.set_ylabel("Contrast A vs B, target history k (days)")
        first.invert_yaxis()
        fig.text(
            0.01,
            -0.02,
            "Filled marker: Holm-adjusted p < 0.05; hollow: not significant. "
            "Negative = A has lower MAE.",
            fontsize=9,
        )
        paths += save(fig, out, f"contrasts_{rq.lower()}")
    return paths


def station_gains(runs: list[Path], data_root: Path) -> pd.DataFrame:
    """Per-station ell_TL / ell_RT joined with k-prefix features (same rules as coldstart_analyze)."""
    station = A.station_table(runs)
    features = A.station_features(A.merged_manifest(runs), data_root)
    wide = station.pivot_table(index=["dataset", "station", "k"], columns="method", values="mae")
    wide = wide.reset_index()
    wide["ell_TL"] = np.log(wide["M7"] / wide["M3"]) if "M3" in wide else np.nan
    wide["ell_RT"] = np.log(wide["M8"] / wide["M7"])
    return wide.merge(features, on=["dataset", "station", "k"])


def rq3_scatter(gains: pd.DataFrame, k: int, out: Path) -> list[Path]:
    paths: list[Path] = []
    for dataset, g in gains[gains.k == k].groupby("dataset"):
        fig, axes = plt.subplots(2, len(FEATURE_LABELS), figsize=(16, 7.5), squeeze=False)
        for r, gain in enumerate(GAIN_LABELS):
            for c, (feature, (label, logx)) in enumerate(FEATURE_LABELS.items()):
                ax = axes[r][c]
                sub = g[[feature, gain]].replace([np.inf, -np.inf], np.nan).dropna()
                if len(sub) < 3:
                    ax.set_title(f"{gain}: no data at k={k}")
                    ax.axis("off")
                    continue
                # rho uses every station (as in rq3.csv); the log axis only hides zero means.
                rho = stats.spearmanr(sub[feature], sub[gain])
                title = f"rho={rho.statistic:.2f}, p={rho.pvalue:.2g}, n={len(sub)}"
                if logx:
                    hidden = int((sub[feature] <= 0).sum())
                    sub = sub[sub[feature] > 0]
                    ax.set_xscale("log")
                    title += f" ({hidden} at 0 not drawn)" if hidden else ""
                ax.scatter(
                    sub[feature],
                    100 * np.expm1(sub[gain]),
                    s=14,
                    alpha=0.7,
                    color=PALETTE[0],
                    edgecolor="white",
                    linewidth=0.4,
                )
                ax.axhline(0, color="#52514e", lw=1)
                ax.set_title(title)
                ax.set_xlabel(label)
                ax.set_ylabel(GAIN_LABELS[gain] if c == 0 else "")
        fig.suptitle(f"RQ3: per-station gain vs feature, {dataset}, k={k} days (unadjusted p)")
        fig.tight_layout()
        paths += save(fig, out, f"rq3_{dataset}_k{k}")
    return paths


def runs_from_report(analysis: Path) -> list[Path]:
    first = (analysis / "report.md").read_text().splitlines()[0]
    ids = first.removeprefix("# Analysis of ").split(" + ")
    return [analysis.parent / run_id for run_id in ids]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", required=True, help="Folder written by coldstart_analyze")
    parser.add_argument("--out", required=True, help="Folder for PNG and PDF figures")
    parser.add_argument("--runs", nargs="+", help="Run folders (default: IDs in report.md)")
    parser.add_argument("--data-root", default=str(ROOT), help="Repo holding data/processed")
    parser.add_argument("--rq3-k", type=int, nargs="+", default=[7], help="k values for RQ3")
    args = parser.parse_args(argv)
    analysis, out = Path(args.analysis), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs = [Path(r) for r in args.runs] if args.runs else runs_from_report(analysis)
    stars, retention = lambda_records(runs)
    main_table = pd.read_csv(analysis / "main_table.csv")
    written = rq1_curves(main_table, out)
    curve = pd.read_csv(analysis / "lambda_curve.csv")
    written += lambda_curves(main_table, curve, out, stars, retention)
    if not stars.empty:
        written += lambda_star_plot(stars, out)
    written += forest(pd.read_csv(analysis / "contrasts.csv"), out)
    missing = [str(r) for r in runs if not (r / "station_mae.csv").exists()]
    if missing:
        parser.error(f"station_mae.csv not found in: {', '.join(missing)} (pass --runs)")
    gains = station_gains(runs, Path(args.data_root))
    for k in args.rq3_k:
        written += rq3_scatter(gains, k, out)
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
