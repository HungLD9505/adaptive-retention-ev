"""Station MAE, relative MAE, geometric mean, lambda selection and paired tests (#139 eq. 9-20)."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np


def scoring_mask(values: np.ndarray, t0: int, eval_days: int) -> np.ndarray:
    """Cells scored for every row: label valid and lag-24 h value valid (so M1 is defined)."""
    actual = values[:, t0 : t0 + eval_days]
    previous = values[:, t0 - 1 : t0 - 1 + eval_days]
    return np.isfinite(actual) & np.isfinite(previous)


def station_mae(
    prediction: np.ndarray, values: np.ndarray, mask: np.ndarray, t0: int
) -> np.ndarray:
    actual = values[:, t0 : t0 + mask.shape[1]]
    if not np.isfinite(prediction[mask]).all():
        raise ValueError("non-finite forecast on a scored cell")
    error = np.where(mask, np.abs(np.nan_to_num(prediction) - np.nan_to_num(actual)), 0.0)
    return error.sum(axis=(1, 2)) / mask.sum(axis=(1, 2))


def geometric_mean_rel(rel: np.ndarray) -> float:
    return float(np.exp(np.mean(np.log(rel))))


def one_se_lambda(log_rel_by_lambda: dict[float, np.ndarray]) -> tuple[float, float]:
    """lambda* = largest lambda with mean log rel <= best + SE (Hastie et al. 2009, §7.10)."""
    lambdas = sorted(log_rel_by_lambda)
    means = {lam: float(np.mean(log_rel_by_lambda[lam])) for lam in lambdas}
    best = min(lambdas, key=lambda lam: means[lam])
    values = log_rel_by_lambda[best]
    if len(values) < 2:
        return best, best
    se = float(np.std(values, ddof=1) / np.sqrt(len(values)))
    chosen = max(lam for lam in lambdas if means[lam] <= means[best] + se)
    return chosen, best


def hodges_lehmann(log_ratio: np.ndarray, alpha: float = 0.05) -> dict:
    """HL shift with the Wilcoxon-based distribution-free CI and the signed-rank test."""
    from scipy import stats

    x = np.asarray(log_ratio, dtype=float)
    i, j = np.triu_indices(len(x))
    walsh = np.sort((x[i] + x[j]) / 2)
    estimate = float(np.median(walsh))
    n = len(x)
    total = n * (n + 1) // 2
    # Normal approximation to the Wilcoxon critical value (exact tables for small n are a P2 item).
    z = stats.norm.ppf(1 - alpha / 2)
    c = int(np.floor(total / 2 + 0.5 - z * np.sqrt(n * (n + 1) * (2 * n + 1) / 24))) + 1
    c = max(c, 1)
    low, high = walsh[c - 1], walsh[total - c]
    p = float(stats.wilcoxon(x).pvalue) if np.any(x != 0) else 1.0
    return {
        "n": n,
        "hl_log": estimate,
        "hl_percent": 100 * (np.exp(estimate) - 1),
        "ci_percent": (100 * (np.exp(low) - 1), 100 * (np.exp(high) - 1)),
        "wilcoxon_p": p,
    }


def indistinguishable(mae_a: np.ndarray, mae_b: np.ndarray, alpha: float = 0.05) -> bool:
    """True when the HL CI of per-station log(MAE_a / MAE_b) contains 0 (#139 eq. 9)."""
    low, high = hodges_lehmann(np.log(mae_a / mae_b), alpha)["ci_percent"]
    return bool(low <= 0 <= high)


def bracket_decades(
    probe: Callable[[list[int]], dict[int, np.ndarray]],
    free_mae: np.ndarray,
    frozen_mae: np.ndarray,
    start: tuple[int, int],
    max_extra_decades: int,
) -> dict:
    """Bracket lambda = 10^j between free (M7) and frozen (M5) fine-tuning (#139 eq. 9).

    j_lo = max{j : 10^j ~ M7}, j_hi = min{j : 10^j ~ M5} over the probed decades. probe(js)
    returns per-station MAE for each decade in js. The start range [a, b] is extended one decade
    at a time on each side whose endpoint is missing, at most max_extra_decades times. An endpoint
    still missing then falls back to the outermost probed decade and Gate 2 is marked failed.
    """
    low, high = start
    maes = dict(probe(list(range(low, high + 1))))

    def endpoints() -> tuple[int | None, int | None]:
        free = [j for j in maes if indistinguishable(maes[j], free_mae)]
        frozen = [j for j in maes if indistinguishable(maes[j], frozen_mae)]
        return (max(free) if free else None), (min(frozen) if frozen else None)

    j_lo, j_hi = endpoints()
    extra = 0
    while (j_lo is None or j_hi is None) and extra < max_extra_decades:
        extra += 1
        new = ([low - extra] if j_lo is None else []) + ([high + extra] if j_hi is None else [])
        maes.update(probe(new))
        j_lo, j_hi = endpoints()
    return {
        "j_lo": min(maes) if j_lo is None else j_lo,
        "j_hi": max(maes) if j_hi is None else j_hi,
        "low_reached": j_lo is not None,
        "high_reached": j_hi is not None,
        "gate2_pass": j_lo is not None and j_hi is not None,
        "probed_decades": sorted(maes),
    }


def log_grid(j_lo: float, j_hi: float, points_per_decade: int) -> list[float]:
    """Exponents of Lambda = {10^(j_lo + i / points_per_decade)} spanning both ends (#139 eq. 10).

    Endpoints are sorted, so an overlapping bracket (j_lo > j_hi) still yields a grid.
    """
    first, last = sorted((j_lo, j_hi))
    steps = int(round((last - first) * points_per_decade))
    return [round(first + i / points_per_decade, 9) for i in range(steps + 1)]


def oracle_choice(maes: dict[str, np.ndarray], m1: np.ndarray) -> tuple[str, dict[str, float]]:
    """M10 reference: the candidate row with the lowest mean per-station log(MAE / MAE_M1).

    Used only on final as a declared ceiling (#139 §5, M10); it never selects a setting.
    """
    scores = {name: float(np.mean(np.log(mae / m1))) for name, mae in maes.items()}
    return min(scores, key=lambda name: scores[name]), scores
