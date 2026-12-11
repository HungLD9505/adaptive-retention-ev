"""Exact Wilcoxon C_alpha, sign test and symmetry diagnostic for the cold-start analysis (#139)."""

from __future__ import annotations

import unittest

import numpy as np

from ev_coldstart.evaluate import (
    hodges_lehmann,
    sign_test,
    signed_rank_null_cdf,
    symmetry_test,
    wilcoxon_c_alpha,
)

# Two-sided alpha = 0.05 critical values T_crit of the signed-rank statistic (standard tables,
# e.g. Hollander, Wolfe & Chicken 2014, Table A.4): reject when min(W+, W-) <= T_crit.
TABLE_T_CRIT = {6: 0, 7: 2, 8: 3, 9: 5, 10: 8, 12: 13, 15: 25, 20: 52, 25: 89, 30: 137, 50: 434}


def walsh_sorted(x: np.ndarray) -> np.ndarray:
    i, j = np.triu_indices(len(x))
    return np.sort((x[i] + x[j]) / 2)


class ExactWilcoxonTests(unittest.TestCase):
    def test_null_distribution_small_n(self) -> None:
        # n = 3: W+ takes 0,1,2,3,3,4,5,6 over the 8 sign patterns.
        np.testing.assert_allclose(signed_rank_null_cdf(3), np.cumsum([1, 1, 1, 2, 1, 1, 1]) / 8)

    def test_c_alpha_matches_tables(self) -> None:
        for n, t_crit in TABLE_T_CRIT.items():
            self.assertEqual(wilcoxon_c_alpha(n), (t_crit + 1, "exact"), n)
        self.assertEqual(wilcoxon_c_alpha(5), (0, "exact"))

    def test_normal_approximation_above_cutoff(self) -> None:
        c, method = wilcoxon_c_alpha(51)
        self.assertEqual(method, "normal_cc")
        exact = int(np.nonzero(signed_rank_null_cdf(51) <= 0.025)[0][-1]) + 1
        self.assertLessEqual(abs(c - exact), 1)

    def test_n6_ci_is_full_walsh_range(self) -> None:
        x = np.array([-0.3, -0.1, 0.05, 0.2, 0.4, 0.9])
        walsh = walsh_sorted(x)
        res = hodges_lehmann(x)
        self.assertEqual(res["c_alpha"], 1)
        self.assertAlmostEqual(res["ci_low_percent"], 100 * np.expm1(walsh[0]))
        self.assertAlmostEqual(res["ci_high_percent"], 100 * np.expm1(walsh[-1]))

    def test_n10_uses_ninth_walsh_average(self) -> None:
        x = np.linspace(-1, 1, 10)
        walsh = walsh_sorted(x)
        res = hodges_lehmann(x)
        self.assertAlmostEqual(np.log1p(res["ci_low_percent"] / 100), walsh[8])
        self.assertAlmostEqual(np.log1p(res["ci_high_percent"] / 100), walsh[55 - 9])

    def test_n5_has_no_finite_ci(self) -> None:
        res = hodges_lehmann(np.array([0.1, -0.2, 0.3, 0.05, -0.1]))
        # log ratio -inf / +inf maps to -100% / +inf%.
        self.assertEqual(res["ci_low_percent"], -100.0)
        self.assertTrue(np.isposinf(res["ci_high_percent"]))

    def test_coverage_on_symmetric_data(self) -> None:
        rng = np.random.default_rng(0)
        for n, sampler in ((12, rng.standard_t), (60, rng.standard_t)):
            hits = 0
            reps = 1500
            for _ in range(reps):
                x = 0.3 + 0.2 * sampler(5, size=n)
                res = hodges_lehmann(x)
                low = np.log1p(res["ci_low_percent"] / 100)
                high = np.log1p(res["ci_high_percent"] / 100)
                hits += low <= 0.3 <= high
            self.assertGreater(hits / reps, 0.93, n)
            self.assertLess(hits / reps, 0.98, n)


class SignAndSymmetryTests(unittest.TestCase):
    def test_sign_test_ci_and_p(self) -> None:
        x = np.arange(1, 11) / 10.0  # all positive
        res = sign_test(x)
        self.assertAlmostEqual(res["sign_p"], 2 / 2**10)
        # n = 10: d = 2 since P(B <= 1) = 11/1024 <= 0.025 < P(B <= 2).
        self.assertAlmostEqual(res["ci_low_percent"], 100 * np.expm1(0.2))
        self.assertAlmostEqual(res["ci_high_percent"], 100 * np.expm1(0.9))
        self.assertAlmostEqual(res["median_log"], 0.55)

    def test_sign_test_drops_zeros(self) -> None:
        res = sign_test(np.array([0.0, 0.0, 0.1, -0.1, 0.2, -0.2]))
        self.assertAlmostEqual(res["sign_p"], 1.0)

    def test_symmetry_size_and_power(self) -> None:
        rng = np.random.default_rng(3)
        reps = 600
        normal = np.mean([symmetry_test(rng.normal(size=80))["p"] < 0.05 for _ in range(reps)])
        skewed = np.mean([symmetry_test(rng.exponential(size=80))["p"] < 0.05 for _ in range(reps)])
        self.assertLess(normal, 0.09)
        self.assertGreater(skewed, 0.8)

    def test_symmetry_degenerate_input(self) -> None:
        self.assertTrue(np.isnan(symmetry_test(np.zeros(10))["p"]))


if __name__ == "__main__":
    unittest.main()


class Rq3ReplicationTests(unittest.TestCase):
    def test_dev_significant_feature_replicates_on_other_dataset(self) -> None:
        import pandas as pd

        from tools.coldstart_analyze import rq3_replication

        dev = pd.DataFrame(
            [
                {
                    "dataset": "urbanev",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "cv",
                    "spearman": 0.4,
                    "p_holm": 0.01,
                },
                {
                    "dataset": "urbanev",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "mean",
                    "spearman": 0.3,
                    "p_holm": 0.20,
                },
                {
                    "dataset": "charged",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "cv",
                    "spearman": -0.5,
                    "p_holm": 0.001,
                },
            ]
        )
        final = pd.DataFrame(
            [
                {
                    "dataset": "charged",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "cv",
                    "spearman": 0.2,
                    "p_holm": 0.3,
                },
                {
                    "dataset": "urbanev",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "cv",
                    "spearman": 0.1,
                    "p_holm": 0.5,
                },
                {
                    "dataset": "charged",
                    "k": 7,
                    "gain": "ell_TL",
                    "feature": "mean",
                    "spearman": 0.2,
                    "p_holm": 0.3,
                },
            ]
        )
        table = rq3_replication(final, dev)
        self.assertEqual(len(table), 2)  # mean is not dev-significant; same dataset never pairs
        by_dev = table.set_index("dev_dataset")
        self.assertTrue(bool(by_dev.loc["urbanev", "replicated"]))  # +0.4 dev, +0.2 final B
        self.assertFalse(bool(by_dev.loc["charged", "replicated"]))  # -0.5 dev, +0.1 final B
