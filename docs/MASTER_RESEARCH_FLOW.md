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
    SRC --> PM["Pretrain small model per city (backbone chosen on dev)"]
    TS["Chronos-2, pinned checkpoint (zero-shot only)"]
  end
  subgraph TGT["3 · Target protocol, identical for dev and final"]
    K["k days of target history before T0: k = 1, 2, 4, 7, 14, 28, 56"] --> ARMS["10 method rows"]
    ARMS --> LOOP["Prequential replay: forecast, label, score, update"]
  end
  DEV --> K
  FIN --> K
  PM --> ARMS
  TS --> ARMS
  LOOP --> M[("One results table: station × day × k × row")]
  M --> E["Relative MAE vs lag-24 h naive; sign test + Holm (HL / Wilcoxon secondary)"]
  E --> Q["RQ1 · RQ2 · RQ3 contrasts and cross-dataset checks"]
```

## Summary (one page)

- **Task.** Forecast the next day's 24 hourly kWh values for a charging station that has only $k$ days of its own data, with $k$ from 1 to 56.
- **Question.** Should a new station transfer knowledge from other stations in its city, how strongly should it keep that knowledge, and for which stations does it pay off?
  - **RQ1.** With $k$ days, which approach forecasts best: seasonal naive, target-only, transfer from same-city stations, or zero-shot Chronos-2?
  - **RQ2.** How strongly should a transferred model stay near its source model (λ)? Should λ change as the station accumulates data? This is the "adaptive" part of the title.
  - **RQ3.** Which stations gain from transfer and retention and which lose? Can this be predicted from the first $k$ days?
- **One experiment.** Ten methods run on the same stations, the same days and the same metric. Settings are chosen on dev stations, and the final run happens once. Each RQ is a comparison between rows of one results table. Rules learned on one dataset are checked on the other without re-tuning.
- **Relation to the old work.** The idea and the data pipeline are kept. The controller, fusion and hand-set constants are removed. Added: naive baselines, zero-shot Chronos-2, documented search procedures, standard statistics, a per-station analysis and the cross-dataset check.
- **Why the design is credible.** It follows standard forecasting evaluation practice (Section 1c).
- **What is not claimed.** No new architecture. No result is known yet, and some answers may be negative. Conclusions are limited to hourly EV charging data.

Status: locked by the team on 3 Dec 2026. No code or data has changed yet. Docs PR: #140. This work does not build on the old Final, issue99 or issue119 results, and does not depend on #137.

---

## 1. Why the old experiments cannot be reused

- **Three RQs, three cohorts.** RQ1 used a separate history study (issue99), RQ2 used the Final run, and fusion used a 46-station subset. The numbers are not on one scale.
- **Adaptation too weak to measure retention.** Initial adaptation was 3 epochs on at most 27 examples with batch 64, which is about 3 Adam steps. After that it took one step per day on a single example. The λ variants barely differed: Fixed and continuous λ reached 4.8031 and 4.8062 kWh on the same four stations, and 18 of 21 group intervals in the old RQ2 contained zero (#137).
- **Strong baselines missing.** Seasonal naive was not in the thesis tables. In the team's re-analysis of the old Final run summaries, it beat transfer on CHARGED AMS and SZH.
- **Constants without a documented source or selection rule.**
  - Set by hand: controller block 14 d, MBB segment 3, levels Λ, δ, α, η = α = 0.1, latent scale s_k + ε with ε = 0.001, P95 scaling, lr 1e-3, batch 64, hidden 64.
  - Tuned on four calibration stations with no documented range or rule: λ* = 0.798445 (GP/EI), fusion w₀ = 0.430782, the epoch count.
- **Scale-dominated metric.** MAE in kWh is dominated by large stations.
- **Data quality.** Counts are from `data/processed/*integration-v1-20261020*`, whole period, valid hours only:

| Dataset / city | Stations | All-zero | Constant | Usable (non-constant, unique) |
|---|---:|---:|---:|---:|
| UrbanEV (Shenzhen) | 1682 | 50 | 0 | 1611 |
| CHARGED AMS | 2449 | 1061 | 3 | 1168 (217 more duplicates removed) |
| CHARGED JHB | 47 | 12 | 3 | 32 |
| CHARGED LOA | 229 | 5 | 3 | 221 |
| CHARGED MEL | 63 | 1 | 2 | 60 |
| CHARGED SPO | 47 | 6 | 7 | 34 |
| CHARGED SZH | 1445 | 68 | 519 | 858 |

All CHARGED rows are marked valid, but the publisher reports interpolating about 11.7% of values (Guo et al. 2025). Valid therefore does not mean observed. The final exclusion rule uses the evaluation window, so final counts will differ slightly.

---

## 1b. Kept, removed, changed, added

- **Kept**, after the P1 re-check:
  - raw archive catalog and verification,
  - hourly processing: UrbanEV 12/12 aggregation, masks, no zero-fill,
  - hashed station split code (new salt),
  - the forecast-before-label replay engine,
  - the GRU model and training loop,
  - naive baselines,
  - run records.
- **Removed:**
  - the bootstrap switching controller (`ev_control/confidence.py`),
  - forecast fusion,
  - the latent retention penalty normalised by s_k + ε,
  - the 15-policy bank,
  - all fixed hyperparameters listed in Section 1,
  - sin/cos calendar features and the Softplus output.
- **Changed:**
  - latent penalty → L2-SP (Eq. 7),
  - P95 → mean-absolute scaling (Eq. 2),
  - sin/cos → one-hot calendar plus a holiday flag (Eq. 3),
  - 7/14/28 → the grid {1, 2, 4, 7, 14, 28, 56},
  - MAE in kWh → relative MAE (Eqs. 14–15),
  - moving-block bootstrap → sign test with Holm as the primary test; Hodges–Lehmann and Wilcoxon as secondary columns (Eqs. 16–19),
  - a new split and a new final cohort.
- **Added:**
  - rows M2, M5, M8′, M10 and M11,
  - λ selection (Eqs. 9–11) and the M9 schedule (Eq. 12),
  - TPE search,
  - gates and MDE (Eq. 20),
  - RQ3 per-station analysis (Eqs. 21–23),
  - the cross-dataset check,
  - holiday calendars,
  - batched multi-station training.

---

## 1c. The evaluation design follows standard practice

| Practice | Used by | Here |
|---|---|---|
| All methods scored on the same test set | M4 competition (Makridakis et al., IJF 2020); GIFT-Eval (Aksu et al. 2024) | One experiment, same cells for every row |
| Errors relative to a naive forecast, aggregated with a geometric mean | M4 (relative to Naive2); GIFT-Eval (seasonal naive, geometric mean) | Eqs. (14)–(15). The denominator is out-of-sample naive MAE (Davydenko & Fildes 2013), because 1–56 days are too short for in-sample MASE |
| Strong simple baselines, no leakage, statistical testing | Hewamalage, Ackermann & Bergmeir, DMKD 2023 | Naive rows, the $T_0$ boundary, Wilcoxon and Holm |
| Wilcoxon test across units | Demšar, JMLR 2006 | Eq. (18) |
| Tuning kept separate from the test data | Cawley & Talbot, JMLR 2010 | Dev for every choice, final run once |
| Pretraining data checked against test data | Chronos-2 paper (2025) | No EV data in the Chronos-2 pretraining list |

There are two differences from those benchmarks. The naive denominator is out-of-sample, for the reason given in the table. The contrasts are declared before the final run.

---

## 2. Research gap (checked against the literature on 2–3 Dec 2026)

**Established**
- In one study, transfer from residential to commercial EV stations beat training from scratch from roughly 24–60 h of target data onward. The same study compared discrete freezing strategies (Banda et al., ICCS 2021, read in full).
- Transfer helps data-poor stations (Narayana Gowda et al.; Ali et al. 2024; Zafar et al. 2025; MIK-TST 2025).
- STDeepSeek (IEEE TSG 2026) proposes a pretrained-LLM model with LoRA/OFT and proximally regularised online updates. It targets data scarcity at newly built stations, using 124 Shenzhen stations. Only the abstract was read.
- TimesFM has been fine-tuned for EV charging load (Bao et al. 2026, abstract only, no cold-start setting).
- A preprint reports that zero-shot Chronos-2 beats trained deep models on UrbanEV at 3–12 h horizons (Yanes-Pulido & Rodrigues 2026). Its baseline numbers differ from the UrbanEV paper.
- Transfer can hurt when source and target differ, which is called negative transfer (Rosenstein et al. 2005; Wang et al., CVPR 2019).

**Missing, to our knowledge**

The EV studies found either propose one model with one retention setting or compare a few freezing strategies. They report averages over a few target stations. None of them, in one station-level, day-ahead protocol with seasonal naive and zero-shot Chronos-2 as baselines, does any of the following:
1. compare transfer against those baselines as target history grows from days to weeks,
2. map how strongly fine-tuning should stay near the source as a function of target history,
3. analyse which stations gain or lose from transfer, and whether that can be predicted at deployment.

The two papers named in an earlier team review could not be found. This was a targeted search, not a systematic review.

---

## 3. Title and research questions

**Title (kept):** Adaptive Transfer Learning for Cold-Start Electric Vehicle Charging Demand Forecasting. "Adaptive" means that λ changes with the amount of target data accumulated (row M9).

**Proposed title if a change is allowed:** How Much Source Knowledge to Retain? Transfer Learning for Forecasting New EV Charging Stations.

| RQ | Question | Rows used |
|---|---|---|
| RQ1 | With $k$ days, which approach forecasts the next 24 h best? | M1, M2, M3, M5, M7, M11 |
| RQ2 | How strongly should transfer stay near the source, and should λ change as data accumulate? Does λ*(k) learned on one dataset work on the other? | M5, M7, M8, M8′, M9, M10 |
| RQ3 | Which stations gain or lose from transfer and retention, and is it predictable from the first $k$ days? | M3, M7, M8 per station |

The three questions run in order: should we transfer (RQ1), then how much to keep (RQ2), then for which stations (RQ3). No row is required to win. "Do not transfer" and "do not adapt" are valid answers.

---

## 4. Data and protocol

| Item | UrbanEV | CHARGED |
|---|---|---|
| Span | 2022-09-01 to 2023-02-28 | 2023-04-01 to 2023-09-30 |
| Cut date $T_0$ (dataset midpoint) | 2022-12-01 | 2023-07-01 |
| Evaluation after $T_0$ | 90 days | 92 days |

- **Split.** Hashed station ID with a new salt, within each city: about 60% source, 20% dev, 20% final. Stations from the old Final run go to source, never to final.
- **Same-city source.** Each target station transfers from a model pretrained only on source stations of its own city. UrbanEV has one city, so it has one source model. CHARGED has one source model per city. Pretraining length is set in epochs over that city's source windows, and the number of epochs is tuned on dev.
- **Time boundary.** Source pretraining uses only data before $T_0$. Target stations get $k \in \{1,2,4,7,14,28,56\}$ days just before $T_0$.
- **Exclusions.** Exact duplicate series are removed because they leak across splits. Stations whose lag-24 h naive MAE is zero on the evaluation window are removed because relative MAE is undefined there. Counts are reported.
- **Missing values.** Kept as missing with a mask, never zero-filled.
- **Datasets kept separate.** Models never transfer between UrbanEV and CHARGED. Only learned rules are carried across, in the M8′ and RQ3 cross-checks. CHARGED-SZH is not treated as external data for UrbanEV.
- **CHARGED reporting scope.** The CHARGED headline contrasts, gates and λ* selection (and the Final M10 choice) pool the stations of AMS, JHB, LOA, MEL and SPO, each transferred from its own city's source model. CHARGED SZH overlaps UrbanEV, so it is excluded from the λ* and M10 choice. It is still run and scored, and it is analysed as its own unit (`charged_szh`) with its own Holm family and no λ gate. Per-city results inside the headline are descriptive only: the [frozen cohort](../configs/coldstart/cohort-v1.json) has 2 Final stations in JHB and 5 in SPO.
- **Prequential daily loop** (Dawid 1984; Gama et al. 2013). The forecast for day $d$ is issued at the end of day $d-1$. Then the labels arrive, the forecast is scored and the model is updated. Small models update daily. Zero-shot Chronos-2 uses all labels available so far as context.

---

## 5. Methods: 10 rows of one experiment

| ID | Row | RQ |
|---|---|---|
| M1 | Seasonal naive, lag 24 h (also the metric denominator) | 1 |
| M2 | Seasonal naive, lag 168 h (lag 24 h before day 7) | 1 |
| M3 | Target-only small model, random init (not applicable at $k=1$) | 1, 3 |
| M5 | Transfer, frozen source model | 1, 2 |
| M7 | Transfer, free fine-tuning ($\lambda=0$) | 1, 2, 3 |
| M8 | Transfer, L2-SP with $\lambda^*(k)$ chosen on the same dataset's dev | 2, 3 |
| M8′ | Transfer, L2-SP with $\lambda^*(k)$ taken from the other dataset, not re-tuned | 2 |
| M9 | Transfer, L2-SP with λ scheduled by accumulated days (adaptive) | 2 |
| M10 | Oracle λ per $k$ on final (declared reference ceiling, not a method) | 2 |
| M11 | Chronos-2 zero-shot median | 1 |

**Comparability rules**
1. Within each $k$, every row is scored on the same (station, day, hour) cells.
2. At $T_0$, every row sees only the $k$ days of target history plus calendar inputs. After $T_0$, every row sees the same accumulated labels. Transfer rows also see source stations before $T_0$.
3. The metric is relative MAE against each station's own naive.
4. Every row gets the same tuning budget, on dev only.
5. Contrasts and tests are frozen before final, and final runs once.

---

<details>
<summary><b>6. Formulas (23 equations, with sources)</b></summary>

Tags: **[Ref]** cited source · **[Data]** follows from the data or task · **[Conv]** convention · **[Ours]** declared design choice.

**Data and model**
- (1) Hourly aggregation (UrbanEV) [Data]:
$$y_{s,t}=\sum_{j=1}^{12}x_{s,t,j}\ \text{only if all 12 values are valid, otherwise missing;}\quad m_{s,t}=\mathbb 1[y_{s,t}\text{ valid}]$$
- (2) Mean absolute scaling [Ref: Chronos, Ansari et al. 2024; zero fallback checked in source code]:
$$c_s=\frac1{|V_s|}\sum_{t\in V_s}|y_{s,t}|,\quad c_s\leftarrow1\text{ if }c_s=0,\quad \tilde y=\frac{y}{c_s}$$
- (3) Inputs [Ref: Hong & Fan 2016 for the calendar; Ours: 24 h window]:
$$\mathbf x_{s,d}=[\tilde y_{s,d-1,0:23};m_{s,d-1,0:23}],\quad \mathbf z_d=[\mathrm{onehot}_{24}(h);\mathrm{onehot}_7(\mathrm{dow});\mathrm{hol}]$$
- (4) Backbone: GRU (Cho et al. 2014), LSTM (Hochreiter & Schmidhuber 1997) or DLinear (Zeng et al. 2023), chosen on dev. GRU and LSTM are comparable in the literature (Chung et al. 2014; Jozefowicz et al. 2015).
- (5) Multi-output head [Ref: Ben Taieb et al. 2012; Ours: two-layer MLP, clip at 0]:
$$\hat{\tilde{\mathbf y}}=W_2\mathrm{ReLU}(W_1[\mathbf h_{24};\mathbf z_d]+\mathbf b_1)+\mathbf b_2\in\mathbb R^{24},\quad \hat y=\max(0,c_s\hat{\tilde y})$$
- (6) Naive [Ref: Hyndman & Koehler 2006]:
$$\hat y^{M1}_{d,h}=y_{d-1,h},\qquad \hat y^{M2}_{d,h}=y_{d-7,h}\ \text{(lag 24 h before day 7)}$$
- Zero-shot M11: the median of the Chronos-2 forecast distribution, because the median minimises expected absolute error.

**Training**
- (7) Fine-tuning with L2-SP [Ref: Li, Grandvalet & Davoine 2018]. Source pretraining uses the same L1 term without the penalty, with Adam (Kingma & Ba 2015):
$$\mathcal L(\theta)=\frac1{|C_T|}\sum|\hat{\tilde y}(\theta)-\tilde y|+\lambda\lVert\theta-\theta_{\mathrm{src}}\rVert_2^2,\qquad \lambda=0\text{ free},\ \lambda\to\infty\text{ frozen}$$
- (8) Gradient. $|x|$ has no derivative at 0, so a subgradient is used there. PyTorch takes 0. With continuous predictions an exact tie is practically never hit, and everywhere else the L1 gradient is ±1. The L2-SP term is differentiable everywhere:
$$\frac{\partial\mathcal L}{\partial\theta}=\frac1{|C_T|}\sum\operatorname{sign}(\hat{\tilde y}-\tilde y)\frac{\partial\hat{\tilde y}}{\partial\theta}+2\lambda(\theta-\theta_{\mathrm{src}})$$
- Number of target training pairs [Data; follows from the 24 h window and 1 h stride, both Ours]: $P(k)=24(k-2)+1$ for $k\ge2$, and $P(1)=0$.

**Choosing λ (dev only, per backbone and per $k$)**
- (9) Bracketing [Ref: Press et al. 2007, §10.1]:
$$j_{lo}=\max\{j:\mathrm{CI}_{95}(\Delta_{10^j,M7})\ni0\},\quad j_{hi}=\min\{j:\mathrm{CI}_{95}(\Delta_{10^j,M5})\ni0\}$$
- (10) Log grid [Ref: Bergstra & Bengio 2012; 4 points per decade is a compute budget]: $\Lambda=\{10^{j_{lo}+i/4}\}$
- (11) One-standard-error rule [Ref: Hastie, Tibshirani & Friedman 2009, §7.10]:
$$\lambda^*=\max\{\lambda\in\Lambda:\bar E(\lambda)\le\bar E_{\min}+\mathrm{SE}\}$$
- (12) M9 schedule [Ours; motivation from Bishop 2006, ch. 3: a prior's influence shrinks as data grow]:
$$\log\lambda(n)=\mathrm{interp}\big(\log n;\{\log k_i,\log\lambda^*(k_i)\}\big),\quad n=k+\tau,\quad \lambda(n)=\lambda^*(56)\text{ for }n>56$$
- (13) Retention distance, used to check that the λ grid spans frozen to free [Ours; cf. Nagarajan & Kolter 2019]:
$$r=\frac{\lVert\theta-\theta_{\mathrm{src}}\rVert}{\lVert\theta_{\mathrm{src}}\rVert}$$
- Other settings (learning rate, epochs, size) use TPE (Bergstra et al. 2011) via Optuna (Akiba et al. 2019), with an equal budget per row.

**Evaluation and tests**
- Station MAE in kWh is computed over valid evaluation cells and averaged over seeds.
- (14) Relative MAE [Ref: Davydenko & Fildes 2013; scaled-error idea from Hyndman & Koehler 2006]:
$$\mathrm{rel}_{m,s}=\frac{\mathrm{MAE}_{m,s}}{\mathrm{MAE}_{M1,s}}$$
- (15) Geometric-mean aggregation [Ref: Davydenko & Fildes 2013]:
$$\mathrm{Rel}_m=\exp\Big(\frac1S\sum_s\log\mathrm{rel}_{m,s}\Big)$$
- (16) Hodges–Lehmann effect [Ref: Hollander, Wolfe & Chicken, ch. 3]:
$$\ell_s=\log\frac{\mathrm{MAE}_{A,s}}{\mathrm{MAE}_{B,s}},\quad \hat\Delta=\mathrm{median}\{(\ell_i+\ell_j)/2\}_{i\le j},\ \text{reported as }100(e^{\hat\Delta}-1)\%$$
- (17) Distribution-free 95% CI for the Hodges–Lehmann effect from the Wilcoxon distribution (secondary). No resampling constant is needed:
$$[w_{(C_\alpha)},\,w_{(N+1-C_\alpha)}],\quad N=S(S+1)/2$$
- (18) Primary test: the paired sign test on $\ell_s$, with the sample median and its order-statistic 95% CI as the effect [Ref: Hollander, Wolfe & Chicken, ch. 3]. The Wilcoxon signed-rank test [Ref: Wilcoxon 1945; Demšar 2006] is a secondary column. Settled on dev (2026-12-03): the Miao–Gel–Gastwirth check rejected symmetry of $\ell_s$ in 91 of 124 dev contrasts, so the sign test is primary for contrasts, gates and λ bracketing (see `docs/data/COLDSTART_ANALYSIS_PLAN.md`).
- (19) Holm adjustment within each (dataset or analysis unit, RQ), $\alpha=0.05$ [Ref: Holm 1979; Conv: Fisher 1925].
- (20) Minimum detectable effect [Ref: Cohen 1988, power 0.80]:
$$\mathrm{MDE}=(z_{0.975}+z_{0.80})\,\sigma_\ell/\sqrt S$$

**RQ3: per-station analysis**
- (21) Per-station gains ($\ell<0$ means a gain):
$$\ell^{\mathrm{TL}}_s=\log\frac{\mathrm{MAE}_{M7,s}}{\mathrm{MAE}_{M3,s}},\qquad \ell^{\mathrm{RT}}_s=\log\frac{\mathrm{MAE}_{M8,s}}{\mathrm{MAE}_{M7,s}}$$
- (22) Station features, computed only from the first $k$ days so they are usable at deployment [Ours]. Here $\bar{\mathbf p}$ is the mean 24-hour daily profile, and $\bar{\mathbf p}_{\mathrm{src}}$ is that of the station's own-city source. The RQ3 cross-dataset check compares UrbanEV with the CHARGED headline; CHARGED SZH is not part of it:
$$\mu_s=\overline{y_s},\quad \mathrm{CV}_s=\sigma_s/\mu_s,\quad z_s=\text{share of zero hours},\quad \rho_s=\mathrm{corr}(\bar{\mathbf p}_s,\bar{\mathbf p}_{\mathrm{src}})$$
- (23) Association and groups [Ref: Spearman rank correlation; Holm 1979; Wilcoxon 1945]. Use Spearman $\rho(\text{feature},\ell_s)$ with Holm across features, then compare gains across tertile groups with the Wilcoxon rank-sum (Mann–Whitney) test. A feature that is significant on one dataset's dev must show the same sign on the other dataset's final.

</details>

---

<details>
<summary><b>7. Register of numbers without a direct reference</b></summary>

| Kind | Item | Reason or check |
|---|---|---|
| Data facts | 12, 24, 7, 168 | Units of time |
| Design choice [Ours] | 24 h input window, 1 h stride, two-layer MLP head, clip at 0, M2 fallback | One source model serves every $k\ge2$; few target pairs; energy cannot be negative |
| Design choice, literature-anchored | $k$ grid {1, 2, 4, 7, 14, 28, 56} | Dense at the start and sparser later, the way Banda et al. 2021 sampled target data (12–120 h, then 1200 and 6961 h). Banda saw transfer win from 24–60 h, so 1, 2 and 4 days are needed. Covers 10/20 days (Narayana Gowda et al., from a snippet only, to verify), 2 weeks (Ali et al. 2024) and 7/14/28 (Report 1). Log-spaced (Viering & Loog 2022), whole weeks from 7 days. 56 is the largest value that fits before $T_0$. The k = 1 replay also shows error as days accumulate under online updating, which differs from starting with that many days |
| Design choice [Ours] | $T_0$ at the dataset midpoint | Equal halves for pretraining and evaluation |
| Design choice [Ours] | M9 interpolation, retention distance $r$, RQ3 features | No new constants. Features use only pre-$T_0$ data |
| Compute budget | 5 seeds, 4 λ points per decade, TPE trial count, dev search subset | Declared, as the NeurIPS checklist asks. A sensitivity check on dev (for example 3 vs 5 seeds, 4 vs 8 points per decade) will be reported. Any change in conclusions is reported as a limitation |
| Convention | 95% level, 80% power | Fisher 1925; Cohen 1988 |
| Removed | Every old unsourced constant from Section 1 | — |

</details>

---

## 8. Declared contrasts, frozen before final

Each contrast is computed at every $k$ and for each dataset.

- **RQ1:** M7 vs M3 · M7 vs M1 and M2 · M11 vs M1 · M7 vs M11 · M5 vs M7
- **RQ2:** M8 vs M7 · M8 vs M5 · M9 vs M8 · gap from M8 to M10 · M8′ vs M8 and M8′ vs M7 (cross-dataset) · $\lambda^*(k)$ curve
- **RQ3:** Spearman of each feature against $\ell^{\mathrm{TL}}$ and $\ell^{\mathrm{RT}}$ · tertile-group comparisons · cross-dataset sign check

Gates check that the experiment can measure what it claims. They never require a method to win.
- **Gate 1:** M5 and M7 differ on dev, so fine-tuning moves the model.
- **Gate 2:** λ bracketing (Eq. 9) reaches both endpoints on dev. A decade $10^j$ reaches an endpoint when the 95% CI of the primary paired test (sign test, Eq. 18) on per-station $\log(\mathrm{MAE}_{10^j}/\mathrm{MAE}_{\mathrm{ref}})$ contains 0, with ref = M7 for the low (free) endpoint and ref = M5 for the high (frozen) endpoint. A missing endpoint extends the start range one decade at a time, up to the configured number of extensions. An endpoint still missing then falls back to the outermost probed decade, and the run records Gate 2 as failed. The retention distance $r$ is reported as a separate diagnostic and does not decide Gate 2.
  - Failed endpoint (lead decision, 2026-12-10): a Gate 2 failure does not block acceptance of a dev run that passes its run checks, nor the lock. The Final λ grid uses the recorded $j_{lo}$ and $j_{hi}$, fallbacks included (`lambda_grid_source` in the locked config, built by `tools/coldstart_lock.py`). The failure stays visible as a finding in the dev and Final reports.

---

## 9. Outputs

1. Main table: Rel for all 10 rows × $k$ × dataset.
2. RQ1 figure: error-vs-$k$ curves.
3. RQ2 figures: error-vs-λ curves per $k$, the $\lambda^*(k)$ curve, M9 vs M8 vs M10, and the M8′ cross-dataset result.
4. RQ3 figure and table: gain by station feature, plus the "which stations should transfer" rule and its cross-dataset check.
5. Contrast table: effect in %, 95% CI, Holm-adjusted p, MDE.
6. Appendix: constants register, sensitivity checks, exclusion counts, compute cost.

---

## 10. Contribution

1. One controlled protocol for new-station day-ahead forecasting from 1 to 56 days of history, with seasonal naive, target-only, transfer and zero-shot Chronos-2 on the same cells and metric. It shows from how many days transfer starts or stops paying off.
2. A map of how strongly a transferred model should stay near its source as a function of target data, plus a test of the data-adaptive λ schedule (M9).
3. An analysis of which stations gain or lose from transfer, with a rule that can be computed from the first days at a new station.
4. A cross-dataset check of these rules (UrbanEV ↔ CHARGED without re-tuning), so the conclusions are not tied to one dataset.

The contribution is empirical, and no new architecture is claimed. M9 is the only new procedure, and it is tested as a hypothesis. Positive and negative outcomes both answer open questions. Conclusions are limited to hourly EV charging data.

**Future work, outside the thesis scope:** retention-regularised fine-tuning of time-series foundation models such as Chronos-2.

---

<details>
<summary><b>11. Compute plan (rough estimates, to be measured in P2)</b></summary>

GPU time comes from Kaggle (about 30 GPU-h per week for each team member's own account) and Colab.

| Part | Estimate |
|---|---|
| Source pretraining | Hours |
| Dev search on a fixed random subset of about 100 dev stations | 10–20 GPU-h |
| Final runs, small models trained in batched parallel across stations | 10–20 GPU-h |
| Chronos-2 zero-shot (inference only) | Hours |
| RQ3 analysis | Minutes, no training |

Total is about 30–50 GPU-h. Each part is saved under its own run ID.

Start Final only after every dev row is accepted and λ is locked. The pushed lock commit is then tagged; in practice one tag per dataset (`coldstart-final-urbanev-v2` exists, `coldstart-final-charged-v1` is planned), and tags are never moved. Final jobs start after the `Final ready` post with the tag hash and notebook folder. The lead override of 2026-12-08 in [#148](https://github.com/HungLD9505/adaptive-retention-ev/issues/148) allows this before the lock PR merges. Each Final job includes M9 from the locked $\lambda^*(k)$; there is no separate Final M9 job (`--m9-from` is for dev runs only). Score UrbanEV and CHARGED with seeds 0–4, the full $k$ grid $\{1,2,4,7,14,28,56\}$ and every station in the frozen Final cohort, including CHARGED-SZH for separate reporting. Follow the job board in [#148](https://github.com/HungLD9505/adaptive-retention-ev/issues/148) for execution and acceptance.

If an infrastructure failure interrupts a job, retry only its affected board rows under the same Final lock and pinned code after recording the reason and failed run ID. Preserve the failed attempt and record both attempts in the run index.

</details>

---

## 12. Phases and acceptance criteria

Each phase gets its own issue, a branch from `dev`, and a PR into `dev`.

- [ ] **P0 Framework.** Record this framework as a docs PR that replaces `docs/MASTER_RESEARCH_FLOW.md` (#140).
  - Acceptance: merged after peer review.
- [ ] **P1 Data.** Re-check the hourly pipeline, holiday calendars, duplicates and the exclusion rule; make the new split; set $T_0$.
  - Acceptance: exclusion counts recorded, and runs record config, input identity, code version and run ID.
- [ ] **P2 Foundations.** Naive rows, Chronos-2 zero-shot, a cost benchmark, batched training, backbone choice, TPE.
  - Acceptance: Gate 1 passes and the cost estimate is re-measured.
- [ ] **P3–P5 Dev runs.** RQ1 curves, the λ procedure, M9, M8′, and RQ3 features.
  - Acceptance: every dev run passes its run checks, the Gate 2 outcome (passed, or failed with fallback endpoints) is recorded per dataset, seed and $k$ as defined in Section 8, and config and analysis plan are frozen.
- [ ] **P6 Final.** Execute the locked Final design in Section 11.
  - Acceptance: every declared Final job passes the run checks, the analysis uses those accepted outputs, and every declared contrast is reported, including nulls.
- [ ] **P7 Writing.** Thesis in the order gap, RQ, data, method, results, plus an 8-page paper.
  - Acceptance: every number traces to a run ID.

**Checks during P1–P2**
- Does Chronos-2 work with a 24-point context at $k=1$?
- Are holiday calendars available for China and the six CHARGED cities?
- [x] Wilcoxon symmetry on dev: settled 2026-12-03. Symmetry was rejected, so the sign test is primary (Eq. 18).
- λ bracketing depends on the dev size; report the dev MDE next to the brackets.
- Verify the 10/20-day target histories of Narayana Gowda et al. in the full text.
- Read STDeepSeek and Bao et al. 2026 in full if library access appears.
- Re-check "seasonal naive beat transfer on AMS and SZH" with the new runs.

---

<details>
<summary><b>References</b></summary>

- Banda et al. 2021, ICCS, doi:10.1007/978-3-030-77977-1_20
- Narayana Gowda et al., Energy Systems, doi:10.1007/s12667-024-00682-8
- Ali et al. 2024, arXiv 2409.11862
- Zafar, Huang, Sun 2025, Energy and AI 21:100545
- MIK-TST, arXiv 2505.06657
- Gu et al. 2026 (STDeepSeek), IEEE TSG, doi:10.1109/TSG.2026.3725028
- Bao et al. 2026, LNEE 1543, doi:10.1007/978-981-95-6762-1_31
- Yanes-Pulido & Rodrigues 2026, arXiv 2602.24238
- Rosenstein, Marx, Kaelbling, Dietterich 2005, To transfer or not to transfer, NIPS Workshop on Inductive Transfer
- Wang, Dai, Póczos, Carbonell 2019, Characterizing and avoiding negative transfer, CVPR, arXiv 1811.09751
- Ansari et al. 2024 (Chronos), arXiv 2403.07815
- Chronos-2, arXiv 2510.15821
- Li, Grandvalet, Davoine 2018 (L2-SP), ICML, arXiv 1802.01483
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
