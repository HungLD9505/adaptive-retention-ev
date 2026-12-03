"""Station MAE, relative MAE, geometric mean, lambda selection and paired tests (#139 eq. 9-20)."""

from __future__ import annotations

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
