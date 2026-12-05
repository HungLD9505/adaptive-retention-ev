# Issue #141: tuning and dev-v3 status (2026-12-04, 00:40 +07)

Phase handoff for the cold-start rework (#139 framework, #141 implementation, PR #142). This
note covers dev evidence only. Nothing here is a final result, and no final station has been
scored.

## Tuning (TPE, 15 trials per backbone and row, dev tuning stations)

The objective is the mean per-station log(MAE / MAE_M1) over k in {2, 7, 28}. Lower is better.

| Dataset | Row | GRU | LSTM | DLinear | Chosen |
|---|---|---|---|---|---|
| UrbanEV | M7 | -0.3854 | -0.3746 | **-0.3925** | DLinear (tolerance 0) |
| UrbanEV | M3 | – | – | -0.3045 | settings of M3 on DLinear |
| CHARGED | M7 | **-0.2714** | -0.2397 | -0.2485 | GRU |
| CHARGED | M3 | -0.0515 | – | – | settings of M3 on GRU |

- The settings are in `configs/coldstart/tuned-settings-v1.json` (commit 557e9e6). Run IDs and
  manifest hashes are recorded in that file.
- The CHARGED M3 GRU run used commit 23c9700 (notebook pinned at cc1b479, which cloned the branch head at the time). The later backbone fix only affects non-GRU M3.
- The tune runs are kept outside git in `TFL-EV-runs/tune_*`. They were assembled for
  selection in `TFL-EV-runs/select-v1`.

## dev-v3 UrbanEV: complete (seeds 0, 1, 2; all 285 dev stations)

- **Runs:**
  - `coldstart-20261203T141614Z-557e9e6-s0`
  - `coldstart-20261203T142013Z-557e9e6-s1`
  - `coldstart-20261203T141730Z-557e9e6-s2`
- **Hardware:** Colab T4 (fp16 autocast).
- **Combined analysis:** `TFL-EV-runs/analysis-dev-v3-urbanev`.

Geometric-mean relative MAE (vs M1, pooled over seeds):

| k | M2 | M3 | M5 | M7 | M8 | M9 | M11 |
|---|---|---|---|---|---|---|---|
| 1 | 1.133 | – | 0.780 | 0.731 | 0.774 | 0.768 | 0.651 |
| 7 | 1.152 | 0.759 | 0.764 | 0.709 | 0.749 | 0.746 | 0.637 |
| 28 | 1.152 | 0.737 | 0.755 | 0.703 | 0.739 | 0.740 | 0.633 |
| 56 | 1.152 | 0.741 | 0.756 | 0.705 | 0.741 | 0.741 | 0.634 |

Observations. These are dev-only and descriptive; nothing here is claimed for the final run.

- **M7 vs M3:** M7 (source-initialised, free fine-tuning) beats M3 (target-only) by 6.6–11.8% in
  median per-station effect. The sign test gives Holm p < 0.001 at every k ≥ 2.
- **M11 vs M7:** Chronos-2 zero-shot (M11) beats M7 by about 4.4–4.7% at every k.
- **M8 vs M7:** L2-SP at the one-SE λ* (M8) is 0.6–1.5% worse than M7. Small λ matches M7, and
  larger λ moves monotonically toward frozen (M5).
- **Gate 2 (high end):** at λ = 10^6, L2-SP and M5 agree to three decimals and per-station
  differences are below 0.01% for 90% of stations, but L2-SP is very slightly lower at most
  stations (e.g. seed 0, k = 56: 90 above, 188 below), so the sign-test CI excludes 0. With 285
  stations, "indistinguishable" by CI is very strict. This is recorded as a finding; the method
  is not changed.
- **Crossed brackets:** in 3 of 21 (seed, k) cases j_lo > j_hi; the code sorts the ends before
  building the grid. Documented in the thesis for team review.
- **Gate 1:** fails at k = 4 (M5 vs M7 not distinguishable).

## dev-v3 CHARGED: in progress

The CHARGED dev pool has about 420 stations. One k takes about 75 min on a T4 (bracketing about
25 λ values), so a full seed takes about 9 h.

| Seed | Where | State at 00:40 |
|---|---|---|
| 0 | Colab account 3 | Runtime killed at 22:53, likely by the GPU quota; results lost. Requeued on Kaggle notebook `notebook3b363d7c82` (`kaggle_e2e-dev-v3_charged_s0.ipynb`), queued for T4 x2 |
| 1 | Colab account 1 (authuser=0) | Running, at k = 2 of 7. Expected done about 07:30 if not cut |
| 2 | Kaggle notebook `kaggle-u12` v4 (`kaggle_e2e-dev-v3_charged_s2.ipynb`) | Queued for T4 x2 |

GPU quotas: Colab accounts 2 and 4 (authuser=1, 3) reported "cannot connect to GPU backend"
on 2026-12-03 evening. Kaggle had used 0.4 of 30 h this week.

### Update 02:20 +07

Both Kaggle jobs started at about 02:15. They are expected to finish at about 11:15; Kaggle runs
them server-side, so closing the laptop does not stop them.

- **Seed 0:** notebook `notebook3b363d7c82`.
- **Seed 2:** `kaggle-u12` v4.

The Kaggle jobs cloned the branch head `91900ed`, not `557e9e6`. `ev_coldstart/` is unchanged
between the two. `tools/coldstart_e2e.py` gained the optional `--k-list`, `--m9-from` and
`--chronos-cache` paths, which are not used by these full runs; the split equivalence test
covers them. Each run records its own commit. Report the mix when the runs are combined.

Seed 1 on Colab account 1 is still running: k = 2 at 02:10, about 3 h 40 min in.

### Update 02:45 +07

- Seed 1's Colab runtime (account 1) was disconnected at 02:34 during k = 4, after about 4 h. It
  was most likely the quota, and its results are lost. All four Colab accounts now report "cannot
  connect to GPU backend".
- Kaggle allows at most 2 batch GPU sessions at once; both are in use by seeds 0 and 2. A seed-1
  notebook is saved as a draft (`notebook16a6a4664b`, from `kaggle_e2e-dev-v3_charged_s1.ipynb`
  at 889e694). Submit it with Save Version as soon as a slot frees (about 11:15).
- Alternatively, run seed 1 as k-group jobs on Colab (`notebooks/coldstart_jobs/v3-kgroups/`,
  `*_s1_*`) once Colab quotas recover. Do not push changes under `ev_coldstart/` or `tools/`
  while a seed's k-group jobs are running, or `--m9-from` will refuse.

## Recovery if a CHARGED seed is lost

Use k-group jobs (commit 2962505, `--k-list` and `--m9-from`). Each job takes about 1 h, and the
equivalence with a full run is tested on CPU fixtures.

```sh
# notebooks already generated:
notebooks/coldstart_jobs/v3-kgroups/          # Colab, one per (seed, k group) + one M9 per seed
# regenerate (Kaggle variant):
python -m tools.make_job_notebooks --config configs/coldstart/e2e-dev-v3.json --datasets charged \
  --seeds <lost seeds> --k-groups 1,2 4 7 14 28 56 --platform kaggle --branch feat/141-p1-data \
  --out-dir notebooks/coldstart_jobs/v3-kgroups-kaggle
```

A seed's k-group runs and its M9 run must use the same code tree; `--m9-from` checks this. A
full-run seed (557e9e6) and k-group seeds can be combined in the analysis because each run is
self-contained per seed.

## After all six dev-v3 runs are in

1. `python -m tools.coldstart_analyze --run <6 runs> --out TFL-EV-runs/analysis-dev-v3`
2. Lock the final config:
   - `python -m tools.coldstart_lock propose-grid --config configs/coldstart/e2e-final-v1.json --manifests <6 manifests> --write`
   - `fill-lambda`
   - set `"locked": true`
   - commit
   - `lock`
   - commit the lock file
3. Generate the final notebooks:
   - `make_job_notebooks --role final --k-groups 1,2 4 7 14 28 56`
   - one platform per (dataset, seed, k group)
   - use `--chronos-cache`
4. Run final once (5 seeds). Then `coldstart_analyze`, `coldstart_thesis_tables` and
   `coldstart_figures`, and fill thesis v2.

The decision on 2026-12-03 was to keep the declared 5 final seeds and all dev and final stations.
More GPUs or k-group splitting are preferred over cutting the budget.

### Update 06:25 +07 (before the laptop is closed)

- Kaggle seeds 0 and 2 are running (about 4 h 05 min in), with an expected finish of about 11:15.
  Their outputs are `runs_charged_v3_s0.zip` in the Output tab of `notebook3b363d7c82` and
  `runs_charged_v3_s2.zip` in the Output tab of `kaggle-u12` v4. Download both and unzip them
  into `TFL-EV-runs/`.
- Seed 1 is not running. Colab reported "cannot connect to GPU" for all accounts up to 05:55.
- **Next steps on resume:**
  1. If a Kaggle slot is free, open the draft `notebook16a6a4664b` and use Save Version → Save &
     Run All (GPU T4 x2, seed 1).
  2. Otherwise, if Colab GPUs are back, run the `v3-kgroups/*_s1_*` notebooks (one per account),
     then `*_s1_m9`.
  3. When all six dev-v3 runs exist, follow "After all six dev-v3 runs are in" above.
- No Colab runtime holds unsaved work, so closing the laptop loses nothing.
