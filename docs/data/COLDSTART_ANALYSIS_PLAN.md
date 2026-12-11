# Cold-start analysis plan (frozen before the final run)

Source: [#139](https://github.com/HungLD9505/adaptive-retention-ev/issues/139) §5, §6 eq. (14)-(23)
and §8. This file is the analysis plan whose SHA-256 is recorded in the final-run lock
(`configs/coldstart/locks/<config-stem>.lock.json`, written by `tools/coldstart_lock.py`).
Any edit after locking changes the hash, and `tools/coldstart_e2e.py --role final` then refuses
to run. The plan describes what `tools/coldstart_analyze.py` computes; the lock also records that
file's hash. It does not claim that any method wins: nulls and negative results are reported.

## Units and metric

- Unit of analysis: one final station within one dataset and one $k \in \{1,2,4,7,14,28,56\}$.
- Station MAE in kWh over the scored cells (label and lag-24 h value both valid), averaged over
  seeds before any comparison.
- Relative MAE against the station's own M1 (eq. 14); rows are summarised by the geometric mean
  of relative MAE (eq. 15) in the main table.
- Datasets (UrbanEV, CHARGED) are analysed separately. The CHARGED headline is pooled across
  AMS, JHB, LOA, MEL and SPO; per-city numbers are descriptive only.
- CHARGED SZH overlaps UrbanEV (accepted scope of 2026-10-17), so it is its own analysis unit
  `charged_szh`. It is run and scored like every other CHARGED station, with the CHARGED lambda*
  chosen without it (`lambda_selection_exclude_cities`). It has its own main-table block,
  contrasts and Holm families. It never enters the CHARGED headline, the cross-dataset RQ3 sign
  check or the RQ3 replication, and its gate G2 is not applicable.

## Declared contrasts (each at every k and for each dataset)

Effect: median of per-station $\ell_s=\log(\mathrm{MAE}_A/\mathrm{MAE}_B)$, reported as
$100(e^{\hat\Delta}-1)\%$ (negative means A is better), with the order-statistic 95% CI and the
sign-test p-value (primary; see the decision below). The Hodges-Lehmann estimate, its Wilcoxon
CI (eq. 16-17) and the Wilcoxon signed-rank p-value (eq. 18) are reported as secondary columns.
A contrast is reported only when at least 6 paired stations exist.

The CI limits are $w_{(C_\alpha)}$ and $w_{(N+1-C_\alpha)}$ of the sorted Walsh averages, with
$C_\alpha=T_{\mathrm{crit}}+1$. For $S\le 50$ the critical value comes from the exact null
distribution of $W^+$ (dynamic programming over ranks); above 50 from the normal approximation
with continuity correction. At $S=6$ the 95% CI is the full Walsh range. `contrasts.csv` records
`ci_method` and `c_alpha`.

**Primary test decision (settled on dev, 2026-12-03):** the Miao-Gel-Gastwirth check rejected symmetry of $\ell_s$ in 91 of 124 contrasts of the dev runs (analysis-e2e-dev-v2-stats-check), so, as this plan requires, the sign test replaces the Wilcoxon signed-rank test everywhere: contrasts (effect = median of $\ell_s$, order-statistic 95% CI, sign-test p with Holm), gate G1, gate G2 and the λ bracketing (`ev_coldstart.evaluate.PRIMARY_TEST`). Hodges-Lehmann and Wilcoxon are kept as secondary columns (`hl_*`, `wilcoxon_p`, `wilcoxon_p_holm`).

Assumption diagnostics reported next to every contrast:
the Miao-Gel-Gastwirth test of symmetry of $\ell_s$ (`symmetry_p`, `symmetry_rejected` at 0.05),
and the sign-test fallback: the sample median (`median_pct`), its order-statistic 95% CI
(`sign_ci_low_pct`, `sign_ci_high_pct`) and the sign-test p-value (`sign_p`; with Holm in `p_holm` since the sign test is primary). All CIs are written as two numeric columns.

| Family | Contrasts (A vs B) |
|---|---|
| RQ1 | M7 vs M3 · M7 vs M1 · M7 vs M2 · M11 vs M1 · M7 vs M11 · M5 vs M7 |
| RQ2 | M8 vs M7 · M8 vs M5 · M9 vs M8 · M8′ vs M8 · M8′ vs M7 |
| RQ2_oracle | M8 vs M10 (gap to the oracle reference; descriptive, its own family: M10 is chosen on the scored final stations, so it never changes the RQ2 Holm adjustment) |

M3 is undefined at $k=1$, so RQ1 contrasts involving M3 start at $k=2$.

## Multiple testing (eq. 19)

- Holm adjustment at $\alpha=0.05$ within each family, separately per dataset. A family is
  (dataset, RQ) and spans every declared contrast at every k in that family.
- RQ3: Holm across the four features within each (dataset, k, gain).

## Minimum detectable effect (eq. 20)

Reported next to every contrast: $\mathrm{MDE}=(z_{0.975}+z_{0.80})\,\sigma_\ell/\sqrt S$ in log
units, shown as $100(e^{\mathrm{MDE}}-1)\%$. A non-significant contrast whose MDE is larger than
a practically relevant effect is reported as inconclusive, not as "no effect".

## Rows that are references, not methods

- **M10** (oracle λ per k): for each (seed, k), the λ from the evaluated final grid
  (`lambda_grid` plus the dev-chosen λ*(k)) that minimises the mean per-station log relative MAE
  on final. It is a ceiling for RQ2 only. It is never used to choose any setting.
- **M8** and **M9** on final use λ*(k) chosen on dev (geometric median over dev seeds), frozen in
  the locked config. M8′ uses the other dataset's dev λ*(k), not re-tuned.

## Gates (never require a method to win)

- **Gate 1:** M5 and M7 differ (sign-test p < 0.05) on dev, so fine-tuning moves the model.
- **Gate 2:** λ bracketing on dev reaches both endpoints (free and frozen), checked with the
  retention distance $r$ (eq. 13). On final, the fixed grid's extremes are compared with M7 and M5
  as a descriptive check only.

Both gates are evaluated on dev before locking. A failed gate is reported; the final run is not
used to repair it.

## RQ3 (eq. 21-23)

- Gains $\ell^{TL}=\log(\mathrm{MAE}_{M7}/\mathrm{MAE}_{M3})$ and
  $\ell^{RT}=\log(\mathrm{MAE}_{M8}/\mathrm{MAE}_{M7})$.
- Features from the first $k$ days only: mean, CV, share of zero hours, correlation of the mean
  daily profile with the mean profile of its own city's source stations (one source model per
  city).
- Spearman ρ per feature (at least 10 stations), Holm across features; top vs bottom tertile
  compared with the Wilcoxon rank-sum (Mann-Whitney) test. Cross-dataset check: a feature
  Holm-significant on dev of dataset A replicates when its final Spearman on dataset B has the
  same sign (`coldstart_analyze --rq3-dev <dev rq3.csv>` on the final runs writes
  `rq3_replication.csv`); the same-sign column inside one analysis is descriptive only.

## Decisions that must be settled on dev before locking

- Wilcoxon symmetry check on dev (#139 §12). Settled: symmetry was rejected, so the sign test is
  primary (see the decision above); it is committed here and in the code before the lock.
- Training settings per dataset (backbone and TPE best parameters), from
  `configs/coldstart/tuned-settings-<tag>.json`.
- Dev λ*(k) per dataset and the final λ grid.
