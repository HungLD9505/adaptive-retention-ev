"""Station MAE, relative MAE, geometric mean, lambda selection and paired tests (#139 eq. 9-20)."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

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


EXACT_WILCOXON_MAX_N = 50
"""Largest n that uses the exact signed-rank null distribution; normal approximation above."""


@lru_cache(maxsize=None)
def signed_rank_null_cdf(n: int) -> np.ndarray:
    """Exact P(W+ <= t) for t = 0..n(n+1)/2 under H0 (no ties), by dynamic programming.

    Each rank r enters W+ with probability 1/2, so the distribution of W+ over ranks 1..n is
    the convolution of n two-point distributions (Hollander, Wolfe & Chicken 2014, §3.1).
    """
    total = n * (n + 1) // 2
    prob = np.zeros(total + 1)
    prob[0] = 1.0
    for rank in range(1, n + 1):
        shifted = np.zeros_like(prob)
        shifted[rank:] = prob[: total + 1 - rank]
        prob = 0.5 * (prob + shifted)
    return np.cumsum(prob)


def wilcoxon_c_alpha(n: int, alpha: float = 0.05) -> tuple[int, str]:
    """C_alpha of the HL confidence interval [w_(C), w_(N+1-C)] (#139 eq. 17) and its method.

    C_alpha = T_crit + 1, where T_crit is the largest t with P(W+ <= t) <= alpha / 2. For
    n <= EXACT_WILCOXON_MAX_N the exact null distribution is used; above that the normal
    approximation with continuity correction, T_crit = floor(N/2 - 1/2 - z sqrt(n(n+1)(2n+1)/24)).
    C_alpha = 0 means no finite two-sided interval exists at this alpha (n <= 5 at 0.05).
    """
    from scipy import stats

    if n < 1:
        raise ValueError("n must be positive")
    if n <= EXACT_WILCOXON_MAX_N:
        cdf = signed_rank_null_cdf(n)
        # Small tolerance so a tail probability equal to alpha / 2 counts as within the level.
        allowed = np.nonzero(cdf <= alpha / 2 * (1 + 1e-12))[0]
        return (int(allowed[-1]) + 1 if allowed.size else 0), "exact"
    total = n * (n + 1) / 2
    sd = np.sqrt(n * (n + 1) * (2 * n + 1) / 24)
    t_crit = int(np.floor(total / 2 - 0.5 - stats.norm.ppf(1 - alpha / 2) * sd))
    return max(t_crit + 1, 0), "normal_cc"


def hodges_lehmann(log_ratio: np.ndarray, alpha: float = 0.05) -> dict:
    """HL shift with the Wilcoxon-based distribution-free CI and the signed-rank test.

    The CI is [w_(C), w_(N+1-C)] over the sorted Walsh averages, with C_alpha from
    wilcoxon_c_alpha (exact for n <= 50). The exact level assumes a continuous, symmetric
    distribution without ties; see symmetry_test and sign_test for the diagnostics.
    """
    from scipy import stats

    x = np.asarray(log_ratio, dtype=float)
    i, j = np.triu_indices(len(x))
    walsh = np.sort((x[i] + x[j]) / 2)
    estimate = float(np.median(walsh))
    n = len(x)
    total = n * (n + 1) // 2
    c, method = wilcoxon_c_alpha(n, alpha)
    if c >= 1:
        low, high = float(walsh[c - 1]), float(walsh[total - c])
    else:
        low, high = -np.inf, np.inf
    p = float(stats.wilcoxon(x).pvalue) if np.any(x != 0) else 1.0
    low_pct, high_pct = 100 * (np.exp(low) - 1), 100 * (np.exp(high) - 1)
    return {
        "n": n,
        "hl_log": estimate,
        "hl_percent": 100 * (np.exp(estimate) - 1),
        "c_alpha": c,
        "ci_method": method,
        "ci_low_percent": low_pct,
        "ci_high_percent": high_pct,
        "ci_percent": (low_pct, high_pct),
        "wilcoxon_p": p,
    }


def sign_test(log_ratio: np.ndarray, alpha: float = 0.05) -> dict:
    """Sign test of median 0 and the distribution-free order-statistic CI for the median.

    Fallback when symmetry is doubtful (#139 §12): it needs no symmetry assumption. Zeros are
    dropped from the test (Conover 1999, §3.4). The CI is [x_(d), x_(n+1-d)], with d the largest
    integer such that P(B <= d - 1) <= alpha / 2 for B ~ Bin(n, 1/2); d = 0 means no finite CI.
    """
    from scipy import stats

    x = np.sort(np.asarray(log_ratio, dtype=float))
    n = len(x)
    nonzero = x[x != 0]
    p = (
        float(stats.binomtest(int((nonzero > 0).sum()), len(nonzero)).pvalue)
        if len(nonzero)
        else 1.0
    )
    cdf = stats.binom.cdf(np.arange(n + 1), n, 0.5)
    allowed = np.nonzero(cdf <= alpha / 2 * (1 + 1e-12))[0]
    d = int(allowed[-1]) + 1 if allowed.size else 0
    low, high = (float(x[d - 1]), float(x[n - d])) if d >= 1 else (-np.inf, np.inf)
    median = float(np.median(x))
    return {
        "n": n,
        "median_log": median,
        "median_percent": 100 * (np.exp(median) - 1),
        "sign_p": p,
        "ci_low_percent": 100 * (np.exp(low) - 1),
        "ci_high_percent": 100 * (np.exp(high) - 1),
    }


MGG_NULL_VARIANCE = np.pi / 2 - 1
"""Asymptotic variance of sqrt(n)(mean - median)/J under a symmetric (normal) parent."""


def symmetry_test(values: np.ndarray) -> dict:
    """Miao-Gel-Gastwirth test of symmetry about an unknown median.

    Miao, W., Gel, Y. R. and Gastwirth, J. L. (2006), "A new test of symmetry about an unknown
    median", in Random Walk, Sequential Analysis and Related Topics, World Scientific, 199-214.
    Statistic gamma = (mean - median) / J with J = sqrt(pi/2) / n * sum|x_i - median|;
    sqrt(n) gamma / sqrt(pi/2 - 1) is asymptotically N(0, 1) under symmetry (two-sided p).
    The null variance is derived for a normal parent, so the test is approximate for small n and
    heavy tails; it is a diagnostic for the signed-rank assumption, not a decisive test.
    """
    from scipy import stats

    x = np.asarray(values, dtype=float)
    n = len(x)
    median = float(np.median(x))
    spread = np.sqrt(np.pi / 2) * float(np.mean(np.abs(x - median)))
    if n < 3 or spread == 0:
        return {"n": n, "statistic": np.nan, "p": np.nan}
    statistic = np.sqrt(n) * (float(np.mean(x)) - median) / spread / np.sqrt(MGG_NULL_VARIANCE)
    return {"n": n, "statistic": float(statistic), "p": float(2 * stats.norm.sf(abs(statistic)))}


# Primary paired test. The dev symmetry check (Miao-Gel-Gastwirth) rejected symmetry of the
# per-station log ratios in 91 of 124 dev contrasts, so per #139 §12 and the analysis plan the
# sign test replaces the Wilcoxon signed-rank test; HL and Wilcoxon stay as secondary columns.
PRIMARY_TEST = "sign"


def primary_test(log_ratio: np.ndarray, alpha: float = 0.05) -> dict:
    """Effect (median, %), 95% CI (%) and p-value of the primary paired test."""
    res = sign_test(log_ratio, alpha)
    return {
        "test": PRIMARY_TEST,
        "effect_pct": res["median_percent"],
        "ci_low_pct": res["ci_low_percent"],
        "ci_high_pct": res["ci_high_percent"],
        "p": res["sign_p"],
    }


def indistinguishable(mae_a: np.ndarray, mae_b: np.ndarray, alpha: float = 0.05) -> bool:
    """True when the primary-test CI of per-station log(MAE_a / MAE_b) contains 0 (#139 eq. 9)."""
    res = primary_test(np.log(mae_a / mae_b), alpha)
    return bool(res["ci_low_pct"] <= 0 <= res["ci_high_pct"])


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
