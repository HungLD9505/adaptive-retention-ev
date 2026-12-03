# Master Research Flow: unified cold-start retention study

Working instructions: [WORKFLOW](WORKFLOW.md). Data acquisition: [data/README](../data/README.md). Tracking issue: #139.

This document replaces the earlier WHY → HOW → PROVE map. The earlier design followed [Report 1](../adaptive_retention_report_1.pdf), with a latent retention loss, a bootstrap switching controller and forecast fusion. Following `AGENTS.md`, this PR submits the method change separately for review. The team locked the change on 3 Dec 2026. The research gap, novelty and effectiveness still need experimental evidence; nothing here is a result.

```mermaid
flowchart TB
  subgraph DATA["1 · Data"]
    R["Raw archives: UrbanEV · CHARGED (never modified)"] --> A["Remove duplicate series; exclude stations with zero naive error"]
    A --> H["Hourly kWh + validity mask, no target imputation"]
    H --> S{"Split by hashed station ID, per city"}
  end
  S -->|"~60%"| SRC["Source stations"]
  S -->|"~20%"| DEV["Dev stations"]
  S -->|"~20%"| FIN["Final stations (none from the old Final)"]
  subgraph PRIOR["2 · Pretrained knowledge (data before T0 only)"]
    SRC --> PM["Pretrain small model (backbone chosen on dev)"]
    TS["Chronos-2, pinned checkpoint"]
  end
  subgraph TGT["3 · Target protocol, identical for dev and final"]
    K["k days of target history before T0: k = 1, 2, 4, 7, 14, 28, 56"] --> ARMS["12 method rows"]
    ARMS --> LOOP["Prequential replay: forecast, label, score, update"]
  end
  DEV --> K
  FIN --> K
  PM --> ARMS
  TS --> ARMS
  LOOP --> M[("One results table: station × day × k × row")]
  M --> E["Relative MAE vs lag-24 h naive; Wilcoxon / Hodges–Lehmann; Holm"]
  E --> Q["RQ1 · RQ2 · RQ3 contrasts"]
```

## Summary (one page)

- **Task.** Forecast the next day's 24 hourly kWh values for a charging station that has only $k$ days of its own data, with $k$ from 1 to 56.
- **Question.** Which pretrained knowledge should a new station use, and how far should fine-tuning move away from it?
  - **RQ1.** With $k$ days, which works best: seasonal naive, target-only, transfer from same-city stations, or zero-shot Chronos-2?
  - **RQ2.** How strongly should a transferred model stay near its source? Should that change as data accumulate (the "adaptive" part)?
  - **RQ3.** Does the same retention help when fine-tuning Chronos-2?
- **One experiment.**
  - 12 methods run on the same stations, the same days and the same metric.
  - Settings are chosen on dev stations. The final run happens once.
  - Each RQ is a comparison between rows of one results table.
- **Relation to the old work.** The idea and the data pipeline are kept. The controller, fusion and hand-set constants are removed. Added: naive baselines, Chronos-2, documented search procedures and standard statistics.
- **Why the design is credible.** It follows standard forecasting evaluation practice (Section 1c).
- **What is not claimed.** No new architecture. No result is known yet, and some answers may be negative.

Status: locked by the team on 3 Dec 2026. No code or data has changed yet. Docs PR: #140. This work does not build on the old Final, issue99 or issue119 results, and does not depend on #137.

---

## 1. Why the old experiments cannot be reused

Each point comes from the team's audit of the code, the runs and the processed data:

- **Three RQs, three cohorts.** RQ1 used a separate history study (issue99), RQ2 used the Final run, and fusion used a 46-station subset. The numbers are not on one scale, so the RQs cannot be compared with each other.
- **Adaptation too weak to measure retention.** Initial adaptation was 3 epochs on at most 27 examples with batch size 64, so about 3 Adam steps. After that it took one step per day on a single example. The λ variants barely differed. On the same four stations, Fixed and continuous λ reached 4.8031 and 4.8062 kWh, and 18 of 21 group intervals in the old RQ2 contained zero (#137). The design could not separate retention levels.
- **Strong baselines missing.** Seasonal naive was not in the thesis tables. In the team's re-analysis of the old Final run summaries, seasonal naive beat transfer on CHARGED AMS and SZH. Zero-shot foundation models were absent.
- **Constants without a documented source or selection rule.** Some were set by hand: controller block 14 d, MBB segment 3, levels Λ, δ and α, η = α = 0.1, latent scale s_k + ε with ε = 0.001, P95 scaling, learning rate 1e-3, batch 64, hidden size 64. Others were tuned on only four calibration stations without a documented search range or selection rule: λ* = 0.798445 from GP/EI, fusion w₀ = 0.430782, and the epoch count.
- **Scale-dominated metric.** MAE in kWh is dominated by large stations.
- **Data quality.** Counts below are from `data/processed/*integration-v1-20261020*`, whole period, valid hours only:

| Dataset / city | Stations | All-zero | Constant | Usable (non-constant, unique) |
|---|---:|---:|---:|---:|
| UrbanEV (Shenzhen) | 1682 | 50 | 0 | 1611 |
| CHARGED AMS | 2449 | 1061 | 3 | 1168 (plus 217 more duplicates removed) |
| CHARGED JHB | 47 | 12 | 3 | 32 |
| CHARGED LOA | 229 | 5 | 3 | 221 |
| CHARGED MEL | 63 | 1 | 2 | 60 |
| CHARGED SPO | 47 | 6 | 7 | 34 |
| CHARGED SZH | 1445 | 68 | 519 | 858 |

All CHARGED rows are marked valid. The publisher reports interpolating about 11.7% of values (10.70% + 0.99%; Guo et al. 2025), so CHARGED validity does not mean observed. These counts cover the whole period. The final exclusion rule in Section 4 uses the evaluation window, so the final counts will differ slightly.

---

## 1b. What is kept, removed, changed and added relative to the old implementation

**Kept**, after the P1 re-check:
- Raw archive catalog and verification (`tools/sources`).
- Hourly processing: UrbanEV 12/12 aggregation, validity masks, no zero-fill.
- Hashed station split code (`ev_inputs/splits.py`), with a new salt.
- Forecast-before-label replay engine (`ev_runner`).
- GRU model and training loop (`ev_models`).
- Naive baselines (`ev_baselines/naive.py`).
- Run records: config, input identity, code version, run ID.

**Removed**, because these parts have no source, no evidence of benefit, or both:
- The bootstrap switching controller (`ev_control/confidence.py`), with its block length, segment, levels Λ, δ and α.
- Forecast fusion (w₀, η).
- The latent retention penalty normalised by s_k + ε.
- The 15-policy bank in `ev_baselines/policies.py`, replaced by the 12 rows in Section 5.
- Fixed hyperparameters: 10 epochs, lr 1e-3, batch 64, hidden 64 × 2 layers, P95 scaling, sin/cos calendar, Softplus output, and adaptation of 3 epochs followed by one step per day.

**Changed**:
- Retention penalty: latent distance becomes L2-SP on parameters, Eq. (9).
- Scaling: P95 becomes Chronos mean-absolute scaling, Eq. (2).
- Calendar input: sin/cos becomes one-hot hour and weekday plus a holiday flag, Eq. (3).
- History budget: fixed 7/14/28 becomes the grid {1, 2, 4, 7, 14, 28, 56}.
- Metric: MAE in kWh becomes relative MAE against naive, with a geometric mean, Eqs. (20)–(21).
- Statistics: moving-block bootstrap becomes Wilcoxon with Hodges–Lehmann intervals and Holm adjustment, Eqs. (22)–(25).
- Cohort: a new split, a new final cohort that excludes old Final stations, and $T_0$ at the dataset midpoint.

**Added**:
- Rows M2 (weekly naive), M5 (frozen) and M10 (oracle) next to the transfer rows.
- Chronos-2 rows M11–M14 for zero-shot, free fine-tuning, L2-SP and LoRA.
- λ selection by bracketing, a log grid and the one-SE rule, Eqs. (14)–(16).
- The M9 data-adaptive λ schedule, Eq. (17).
- Retention distance $r$, Eq. (18).
- TPE search with an equal budget per row.
- Gates 1–2 and MDE reporting, Eq. (26).
- Batched multi-station training for compute.
- Holiday calendars.

---

## 1c. The evaluation design follows standard practice

| Practice | Used by | Here |
|---|---|---|
| All methods scored on the same test set | M4 competition (Makridakis et al., IJF 2020); GIFT-Eval (Aksu et al. 2024) | One experiment, same cells for every row |
| Errors expressed relative to a naive forecast, aggregated with a geometric mean | M4 (relative to Naive2); GIFT-Eval (relative to seasonal naive, geometric mean) | Eqs. (20)–(21). The denominator is out-of-sample naive MAE (Davydenko & Fildes 2013), because 1–56 days are too short for in-sample MASE |
| Strong simple baselines, no leakage, statistical testing | Hewamalage, Ackermann & Bergmeir, DMKD 2023 | Naive rows M1–M2, the $T_0$ boundary, Wilcoxon and Holm |
| Wilcoxon test across units | Demšar, JMLR 2006 | Eq. (24) |
| Tuning kept separate from the test data | Cawley & Talbot, JMLR 2010 | Dev for all choices, final run once |
| Pretraining data checked against the test data | Chronos-2 paper (2025) | No EV data found in the Chronos-2 or TTM pretraining lists |

Two differences from these benchmarks: the naive denominator is out-of-sample (explained above), and the contrasts are declared before the final run.

---

## 2. Research gap (checked against the literature on 2–3 Dec 2026)

**Established**
- In one study, transferring from residential to commercial EV stations beat training from scratch from roughly 24–60 h of target data onward. The same study compared discrete freezing strategies. Source: Banda et al., ICCS 2021, doi:10.1007/978-3-030-77977-1_20, read in full.
- Transfer helps data-poor stations: Narayana Gowda et al. (Energy Systems); Ali et al. 2024 (arXiv 2409.11862); Zafar et al. 2025 (Energy and AI 21:100545); MIK-TST 2025 (arXiv 2505.06657).
- STDeepSeek (IEEE TSG 2026, doi:10.1109/TSG.2026.3725028) reports few-shot and zero-shot forecasting motivated by data scarcity at newly built stations, on 124 Shenzhen stations. It uses a pretrained LLM, LoRA/OFT, and online updates with proximal regularisation. Read at abstract level.
- TimesFM has been fine-tuned for EV charging load: Bao et al., C-TEIT 2025, LNEE 1543, doi:10.1007/978-981-95-6762-1_31. The abstract shows no cold-start setting.
- Pruning before fine-tuning regularises time-series foundation models: Less Is More, NeurIPS 2025, arXiv 2505.23195.
- A preprint reports that zero-shot Chronos-2 beats trained deep models on UrbanEV at 3–12 h horizons: Yanes-Pulido & Rodrigues 2026, arXiv 2602.24238. Its baseline numbers differ from those in the UrbanEV paper, and the cause is unverified.

**Missing, to our knowledge**

The EV studies found either propose one model with one retention setting, or compare a few discrete freezing strategies (Banda 2021). For STDeepSeek, only the abstract was read, so it is unknown whether it varies its regularisation strength. No study found does all of the following in one station-level, day-ahead cold-start protocol with strong simple baselines (seasonal naive, zero-shot Chronos-2):
- measures how strongly fine-tuning should stay near pretrained parameters,
- measures how that depends on the days of target history,
- compares the kind of pretrained model: a small model from same-city stations or a time-series foundation model.

Two papers named in an earlier team review could not be found: a Time-MoE IEEE Access 2026 paper and a "newly commissioned EV chargers" Chronos-2 paper. This was a targeted search, not a systematic review.

---

## 3. Title and research questions

**Title (kept):** Adaptive Transfer Learning for Cold-Start Electric Vehicle Charging Demand Forecasting.

"Adaptive" means that the retention strength λ changes with the amount of target data accumulated (row M9).

**Proposed title if a change is allowed:** How Much Source Knowledge to Retain? Transfer Learning and Time-Series Foundation Models for Forecasting New EV Charging Stations.

**Central question:** a new station has only $k$ days of data. Which pretrained knowledge should it rely on, and how much should it learn from its own data on top of it?

- **RQ1.** With $k$ days of history, which approach forecasts the next 24 hours best: seasonal naive, target-only, transfer from same-city stations, or a zero-shot foundation model?
- **RQ2.** When the transferred model is fine-tuned, how strongly should it stay near the source parameters? Does the best strength change with $k$, and should it change as the station accumulates data?
- **RQ3.** For a foundation model, does fine-tuning with retention beat its zero-shot forecast, free fine-tuning and LoRA?

No row is required to win. The frozen and zero-shot rows are part of the comparison, so "do not adapt" is a valid answer.

---

## 4. Data and protocol

| Item | UrbanEV | CHARGED |
|---|---|---|
| Span | 2022-09-01 to 2023-02-28 | 2023-04-01 to 2023-09-30 |
| Cut date $T_0$ (dataset midpoint) | 2022-12-01 | 2023-07-01 |
| Evaluation after $T_0$ | 90 days | 92 days |

- **Split.** Stations are split by hashed ID with a new salt, within each city: about 60% source, 20% dev, 20% final. Stations from the old Final run go to source and never to final.
- **Time boundary.** Source pretraining uses only data before $T_0$. Target stations get $k \in \{1, 2, 4, 7, 14, 28, 56\}$ days just before $T_0$.
- **Exclusions.** No arbitrary thresholds. Exact duplicate series are removed, because they leak across splits. Stations whose lag-24 h naive MAE is zero on the evaluation window are excluded, because relative MAE is undefined there. Counts are reported.
- **Missing values.** Kept as missing with a mask. They are never zero-filled.
- **Datasets kept separate.** There is no transfer between UrbanEV and CHARGED. CHARGED-SZH is not treated as external data for UrbanEV.
- **Small cities.** JHB and SPO have about 6–7 final stations each. CHARGED is tested pooled across cities. Per-city results are descriptive only.
- **Prequential daily loop** (Dawid 1984; Gama et al. 2013). The forecast for day $d$ is issued at the end of day $d-1$. Then the labels arrive, the forecast is scored and the model is updated.
  - Small models update daily.
  - Chronos-2 fine-tuning rows M12–M14 share one update cadence, set in P2 from the cost benchmark: weekly if affordable, otherwise fine-tuned once at $T_0$.
  - The zero-shot row M11 always uses all labels available so far as context.

---

## 5. Methods: 12 rows of one experiment

| ID | Group | Row | RQ1 | RQ2 | RQ3 |
|---|---|---|:-:|:-:|:-:|
| M1 | Naive | Lag 24 h; also the metric denominator | ✓ | | |
| M2 | Naive | Lag 168 h, falling back to lag 24 h before day 7 | ✓ | | |
| M3 | Target-only | Same small model, random init; not applicable at $k=1$ | ✓ | | |
| M5 | Transfer | Frozen source model | ✓ | ✓ | |
| M7 | Transfer | Free fine-tuning, $\lambda=0$ | ✓ | ✓ | |
| M8 | Transfer | L2-SP with fixed $\lambda^*(k)$ | | ✓ | |
| M9 | Transfer | L2-SP with $\lambda$ scheduled by accumulated days (adaptive) | | ✓ | |
| M10 | Transfer | Oracle $\lambda$ on final (reference ceiling, declared) | | ✓ | |
| M11 | Chronos-2 | Zero-shot median | ✓ | | ✓ |
| M12 | Chronos-2 | Free full fine-tuning | | | ✓ |
| M13 | Chronos-2 | Full fine-tuning with L2-SP | | | ✓ |
| M14 | Chronos-2 | LoRA | | | ✓ |

**Comparability rules**
1. Within each $k$, every row is scored on the same (station, day, hour) cells.
2. At $T_0$, every row sees only the $k$ days of target history plus calendar inputs. After $T_0$, every row sees the same accumulated labels. Transfer rows also see source stations before $T_0$.
3. The metric is relative MAE against each station's own naive.
4. Every row gets the same tuning budget, on dev only.
5. Contrasts and tests are frozen before final, and final runs once.

---

<details>
<summary><b>6. Formulas (26 equations, with sources)</b></summary>

## 6. Formulas

Tags: **[Ref]** cited source · **[Data]** follows from the data or the task · **[Conv]** convention · **[Ours]** a declared design choice.

**Data**
- (1) Hourly aggregation (UrbanEV) [Data]:
$$y_{s,t}=\sum_{j=1}^{12}x_{s,t,j}\ \text{only if all 12 five-minute values are valid, otherwise missing;}\quad m_{s,t}=\mathbb 1[y_{s,t}\ \text{valid}]$$
- (2) Mean absolute scaling [Ref: Chronos, Ansari et al. 2024; zero fallback checked in source code]:
$$c_s=\frac1{|V_s|}\sum_{t\in V_s}|y_{s,t}|,\quad c_s\leftarrow1\ \text{if}\ c_s=0,\quad \tilde y=\frac{y}{c_s}$$

**Small model**
- (3) Inputs [Ref: Hong & Fan 2016 for the calendar; the 24 h window is Ours]:
$$\mathbf x_{s,d}=[\tilde y_{s,d-1,0:23};m_{s,d-1,0:23}],\qquad \mathbf z_d=[\mathrm{onehot}_{24}(h);\mathrm{onehot}_7(\mathrm{dow});\mathrm{hol}]$$
- (4) Backbone: GRU (Cho et al. 2014), LSTM (Hochreiter & Schmidhuber 1997) or DLinear (Zeng et al. 2023), chosen on dev. GRU and LSTM are comparable in the literature (Chung et al. 2014; Jozefowicz et al. 2015).
- (5) Multi-output head [Ref: Ben Taieb et al. 2012; the two-layer MLP and clipping at 0 are Ours]:
$$\hat{\tilde{\mathbf y}}=W_2\,\mathrm{ReLU}(W_1[\mathbf h_{24};\mathbf z_d]+\mathbf b_1)+\mathbf b_2\in\mathbb R^{24},\qquad \hat y=\max(0,c_s\hat{\tilde y})$$
- (6)–(7) Naive [Ref: Hyndman & Koehler 2006]:
$$\hat y^{M1}_{d,h}=y_{d-1,h},\qquad \hat y^{M2}_{d,h}=y_{d-7,h}\ \text{(lag 24 h before day 7)}$$

**Training**
- (8) Source pretraining: L1 loss with Adam (Kingma & Ba 2015). The best checkpoint on a temporal hold-out of the last pre-$T_0$ days is kept.
- (9) Fine-tuning with L2-SP [Ref: Li, Grandvalet & Davoine 2018]:
$$\mathcal L(\theta)=\frac1{|C_T|}\sum|\hat{\tilde y}(\theta)-\tilde y|+\lambda\lVert\theta-\theta_{\mathrm{src}}\rVert_2^2,\qquad \lambda=0\ \text{free},\quad \lambda\to\infty\ \text{frozen}$$
- (10) Number of target training pairs [Data; follows from the 24 h window and the 1 h stride, both Ours]:
$$P(k)=24(k-2)+1\ (k\ge2),\qquad P(1)=0$$

**Foundation model**
- (11) Zero-shot median forecast, because the median minimises expected absolute error:
$$\hat y=q_{0.5}(Y\mid k\ \text{days of context})$$
- (12) LoRA [Ref: Hu et al. 2022]:
$$W=W_0+BA,\quad r\ll d$$
- (13) M13 uses Eq. (9) with $\theta_{\mathrm{src}}$ set to the pretrained Chronos-2 weights.

**Choosing λ (dev only, per backbone and per $k$)**
- (14) Bracketing [Ref: Press et al. 2007, §10.1]:
$$j_{lo}=\max\{j:\mathrm{CI}_{95}(\Delta_{10^j,M7})\ni0\},\qquad j_{hi}=\min\{j:\mathrm{CI}_{95}(\Delta_{10^j,M5})\ni0\}$$
- (15) Log grid [Ref: Bergstra & Bengio 2012; 4 points per decade is a compute budget]:
$$\Lambda=\{10^{j_{lo}+i/4}\}$$
- (16) One-standard-error rule [Ref: Hastie, Tibshirani & Friedman 2009, §7.10]:
$$\lambda^*=\max\{\lambda:\bar E(\lambda)\le\bar E_{\min}+\mathrm{SE}\}$$
- (17) M9 schedule [Ours; motivation from Bishop 2006, ch. 3]:
$$\log\lambda(n)=\mathrm{interp}\big(\log n;\{\log k_i,\log\lambda^*(k_i)\}\big),\quad n=k+\tau$$
- (18) Retention distance, comparable across model sizes [Ours; cf. Nagarajan & Kolter 2019]:
$$r=\frac{\lVert\theta-\theta_{\mathrm{src}}\rVert}{\lVert\theta_{\mathrm{src}}\rVert}$$
- Other settings (learning rate, epochs, size, LoRA rank) use TPE (Bergstra et al. 2011) via Optuna (Akiba et al. 2019) with an equal budget per row. Chronos-2 ranges are centred on the AutoGluon defaults.

**Evaluation**
- (19) Station MAE in kWh over valid cells, averaged over seeds.
- (20) Relative MAE against a benchmark forecast [Ref: Davydenko & Fildes 2013; scaled-error idea from Hyndman & Koehler 2006]:
$$\mathrm{rel}_{m,s}=\frac{\mathrm{MAE}_{m,s}}{\mathrm{MAE}_{M1,s}}$$
- (21) Geometric-mean aggregation [Ref: Davydenko & Fildes 2013]:
$$\mathrm{Rel}_m=\exp\Big(\frac1S\sum_s\log\mathrm{rel}_{m,s}\Big)$$
- (22) Hodges–Lehmann effect [Ref: Hollander, Wolfe & Chicken, ch. 3]:
$$\ell_s=\log\frac{\mathrm{MAE}_{A,s}}{\mathrm{MAE}_{B,s}},\qquad \hat\Delta=\mathrm{median}\{(\ell_i+\ell_j)/2\}_{i\le j},\ \text{reported as } 100(e^{\hat\Delta}-1)\%$$
- (23) Distribution-free 95% CI from the Wilcoxon distribution:
$$\big[w_{(C_\alpha)},\,w_{(N+1-C_\alpha)}\big],\qquad N=\frac{S(S+1)}{2}$$
No resampling constant is needed.
- (24) Wilcoxon signed-rank test [Ref: Wilcoxon 1945; Demšar 2006].
- (25) Holm adjustment within each RQ, with $\alpha=0.05$ [Ref: Holm 1979; Conv: Fisher 1925].
- (26) Minimum detectable effect [Ref: Cohen 1988, power 0.80]:
$$\mathrm{MDE}=(z_{0.975}+z_{0.80})\,\frac{\sigma_\ell}{\sqrt S}$$

</details>

---

<details>
<summary><b>7. Register of numbers without a direct reference</b></summary>

## 7. Register of numbers without a direct reference

| Kind | Item | Reason or check |
|---|---|---|
| Data facts | 12, 24, 7, 168 | Units of time |
| Design choice [Ours] | 24 h input window, 1 h stride, two-layer MLP head, clip at 0, M2 fallback | One source model serves every $k \ge 2$; few target pairs; energy cannot be negative |
| Design choice, literature-anchored | $k$ grid {1, 2, 4, 7, 14, 28, 56} | Dense at the start and sparser later, following how Banda et al. 2021 sampled target data (12–120 h, then 1200 and 6961 h). Banda found transfer starts to win at 24–60 h, so the grid needs 1, 2 and 4 days. It covers the target histories used in the literature: 10/20 days (Narayana Gowda et al., known from a search snippet only, to verify), 2 weeks (Ali et al. 2024), and 7/14/28 days (Report 1). Points are log-spaced (Viering & Loog 2022) and whole weeks from 7 days. 56 is the largest value that fits before $T_0$. The k = 1 replay also shows how error evolves as days accumulate up to 91 under online updating. That is not the same as starting with that many days, which is what the separate k starts test |
| Design choice [Ours] | $T_0$ at the dataset midpoint | Equal halves for pretraining and evaluation |
| Design choice [Ours] | M9 interpolation, retention distance $r$ | Add no new constant |
| Compute budget | 5 seeds, 4 λ points per decade, TPE trial count, dev search subset, RQ3 subset | Declared, as the NeurIPS checklist asks. A sensitivity check on dev (for example 3 vs 5 seeds, 4 vs 8 points per decade) will be reported. If conclusions change, that is reported as a limitation |
| Convention | 95% level, 80% power | Fisher 1925; Cohen 1988 |
| Removed | Every old unsourced constant from Section 1 | — |

</details>

---

## 8. Declared contrasts, frozen before final

Each contrast is computed at every $k$.

- **RQ1:** M7 vs M3 · M7 vs M1 and M2 · M11 vs M1 · M7 vs M11 · M5 vs M7
- **RQ2:** M8 vs M7 · M8 vs M5 · M9 vs M8 · gap from M8 to M10 · $\lambda^*(k)$ and $r(k)$ curves
- **RQ3:** M13 vs M11 · M13 vs M12 · M13 vs M14 · $r$ of M12–M14

Gates check that the experiment can measure what it claims. They never require a method to win.
- **Gate 1:** M5 and M7 differ on dev, so fine-tuning moves the model.
- **Gate 2:** λ bracketing reaches both endpoints.

---

## 9. Outputs

1. Main table: Rel for all 12 rows × $k$ × dataset.
2. RQ1 figure: error-vs-$k$ curves.
3. RQ2 figures: error-vs-λ curves per $k$, the $\lambda^*(k)$ curve, and M9 vs M8 vs M10.
4. RQ3 table: M13 vs M11, M12 and M14, with $r$.
5. Contrast table: effect in %, 95% CI, Holm-adjusted p, MDE.
6. Cost table: runtime and memory per row.
7. Appendix: constants register, sensitivity checks, exclusion counts.

---

## 10. Contribution

1. One controlled protocol for new-station day-ahead forecasting from 1 to 56 days of history, with seasonal naive, target-only, transfer and zero-shot Chronos-2 on the same cells and metric.
2. A map of how strongly a transferred model should stay near its source as a function of target data, plus a test of the data-adaptive schedule (M9).
3. A test of whether retention makes foundation-model fine-tuning reliable with days of data, against zero-shot, free fine-tuning and LoRA.
4. A recommendation for each $k$ and compute budget.

The novelty is empirical. No new architecture is claimed. M9 is the only new procedure and is tested as a hypothesis. Both positive and negative outcomes answer open questions.

---

<details>
<summary><b>11. Compute plan</b></summary>

## 11. Compute plan (rough estimates, to be measured in P2)

Free GPUs are Kaggle (currently about 30 GPU-h per week for each team member's own account) and Colab. Planned work:

| Part | Estimate |
|---|---|
| Source pretraining | Hours |
| Dev search on a fixed random subset of about 100 dev stations | 10–20 GPU-h |
| Final RQ1 + RQ2, small models trained in batched parallel across stations | 10–20 GPU-h |
| Chronos-2 zero-shot | Hours |
| RQ3 reduced: about 100 final stations, $k \in \{2, 7, 28\}$, 3 seeds, fine-tuning at $T_0$ only | 10–20 GPU-h |

Total is about 40–70 GPU-h. The runs are split across team accounts, and each part is saved under its own run ID.

If the measured cost is too high, reduce in this order: seeds 5 → 3, then $k$ to {1, 2, 7, 28, 56}, then a final subset sized by MDE. Every reduction is declared. RQ3 runs last. If time runs out, the thesis stands on RQ1 and RQ2.

</details>

---

## 12. Phases and acceptance criteria

Each phase gets its own issue, a branch from `dev`, and a PR into `dev`.

- [ ] **P0 Framework.** Record this framework as a docs PR. It replaces `docs/MASTER_RESEARCH_FLOW.md`.
  - Acceptance: merged after peer review.
- [ ] **P1 Data.** Re-check the hourly pipeline, holiday calendars, duplicates and the exclusion rule. Make the new split and set $T_0$.
  - Acceptance: exclusion counts recorded, and every run records config, input identity, code version and run ID.
- [ ] **P2 Foundations.** Naive rows, Chronos-2 zero-shot, a cost benchmark on one station, batched training, backbone choice, TPE.
  - Acceptance: Gate 1 passes, and the cost estimate is re-measured.
- [ ] **P3–P5 Dev runs.** RQ1 curves, the λ procedure, M9, and the Chronos-2 rows.
  - Acceptance: Gate 2 passes, and config and analysis plan are frozen.
- [ ] **P6 Final.** One run.
  - Acceptance: every declared contrast is reported, including null results.
- [ ] **P7 Writing.** Thesis in the order gap → RQ → data → method → results, plus an 8-page paper.
  - Acceptance: every number traces to a run ID.

**Checks during P1–P2**
- Does Chronos-2 work with a 24-point context at $k=1$?
- Can L2-SP be added to the AutoGluon training loop?
- Are holiday calendars available for China and the six CHARGED cities?
- Does the Wilcoxon symmetry assumption hold on dev? If not, use a sign test.
- λ bracketing depends on how many dev stations are used. Report the dev MDE next to the brackets.
- Verify the 10/20-day target histories of Narayana Gowda et al. in the full text.
- Read the full texts of STDeepSeek and Bao et al. 2026 if library access becomes available.

---

<details>
<summary><b>References</b></summary>

## References

- Banda et al. 2021, ICCS, doi:10.1007/978-3-030-77977-1_20
- Narayana Gowda et al., Energy Systems, doi:10.1007/s12667-024-00682-8
- Ali et al. 2024, arXiv 2409.11862
- Zafar, Huang, Sun 2025, Energy and AI 21:100545
- MIK-TST, arXiv 2505.06657
- Gu et al. 2026 (STDeepSeek), IEEE TSG, doi:10.1109/TSG.2026.3725028
- Bao et al. 2026, LNEE 1543, doi:10.1007/978-981-95-6762-1_31
- Yanes-Pulido & Rodrigues 2026, arXiv 2602.24238
- Zhao et al. 2025 (Less Is More), NeurIPS, arXiv 2505.23195
- Ansari et al. 2024 (Chronos), arXiv 2403.07815
- Chronos-2, arXiv 2510.15821
- Li, Grandvalet, Davoine 2018 (L2-SP), ICML, arXiv 1802.01483
- Hu et al. 2022 (LoRA), arXiv 2106.09685
- Cho et al. 2014, arXiv 1406.1078
- Hochreiter & Schmidhuber 1997
- Zeng et al. 2023 (DLinear), arXiv 2205.13504
- Chung et al. 2014, arXiv 1412.3555
- Jozefowicz et al. 2015, ICML
- Ben Taieb et al. 2012, ESWA
- Hong & Fan 2016, IJF
- Kingma & Ba 2015, arXiv 1412.6980
- Bergstra et al. 2011 (TPE)
- Akiba et al. 2019 (Optuna), arXiv 1907.10902
- Bergstra & Bengio 2012, JMLR
- Press et al. 2007, Numerical Recipes §10.1
- Hastie, Tibshirani, Friedman 2009, §7.10
- Bishop 2006, ch. 3
- Nagarajan & Kolter 2019, arXiv 1901.01672
- Viering & Loog 2022, TPAMI
- Dawid 1984, JRSS A
- Gama et al. 2013, Machine Learning
- Hyndman & Koehler 2006, IJF
- Davydenko & Fildes 2013, IJF
- Hollander, Wolfe, Chicken, Nonparametric Statistical Methods
- Wilcoxon 1945
- Demšar 2006, JMLR
- Holm 1979
- Cohen 1988
- Fisher 1925
- Bouthillier et al. 2021, MLSys, arXiv 2103.03098
- Makridakis, Spiliotis, Assimakopoulos 2020, The M4 Competition, IJF 36(1)
- Aksu et al. 2024, GIFT-Eval, arXiv 2410.10393
- Hewamalage, Ackermann, Bergmeir 2023, DMKD 37:788–832, doi:10.1007/s10618-022-00894-5
- Cawley & Talbot 2010, JMLR 11:2079–2107
- UrbanEV: Li et al. 2025, Scientific Data, doi:10.1038/s41597-025-04874-4
- CHARGED: Guo et al. 2025, Scientific Data, doi:10.1038/s41597-025-05584-7

</details>
