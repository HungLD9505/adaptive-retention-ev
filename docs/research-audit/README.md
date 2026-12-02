# Independent research audit · decision record · 2 December 2026

**Decision requested of the team:** Keep RQ1 as the primary result, demote RQ2 to an exploratory policy comparison, and retain RQ3 as a revised, prespecified **test with a negative confirmation outcome**. All three address meaningful questions. Only RQ1 currently supplies a reasonably strong affirmative accuracy claim, on a bounded cohort. No verified arithmetic error or within-run future-label leak was found that overturns the reported primary tables. Physical real-time availability and unseen-population performance remain unknown.

**Read in order:** [Research map](#research-map) → [Claims and mathematics](methods.md) → [Experiment inventory](experiments.md) → [Reference audit](references.md) → [Remediation tracker](roadmap.md). The original team review and questions are preserved in issue #137.

### Evidence identity

- The local **17 November submission package** contains `AIP491-G10-Thesis.pdf`, **42 physical pages**, SHA-256 `fc7c39c73c0a211d2a94a8cb5bf19e2511408608755cbf88ddb8599fa3340876`, Overleaf ZIP `ee54a53820b442a4e70626ed458942b3548ef7fb0391e6967863141c4f4ebf67`. The published [thesis folder](https://github.com/HungLD9505/adaptive-retention-ev/tree/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/report/AIP491-G10-thesis) has a **46-page** PDF `08635b69dca7711a045eec302cb0cd57fc79a2eacdd7e30b0814b7ea56e6cb2e` and ZIP `c186a07f1f0e6caaf92bc17f8ff0e21fb5eec24fd3afe9462226ab5b9b66d285`. Their extracted abstracts differ. PRs #133–136 record publication and subsequent PDF refresh, including a PDF-only change. Do not identify the submitted bytes by the current PDF filename or infer which revision a reviewer downloaded. The 17 November folder is provenance evidence; an institutional upload receipt was unavailable. Use numbered sections/tables, with the PDF hash, before quoting pages. Defense copy `AIP491-G10-Defense.pdf`, 18 pages, SHA-256 `a075a8bc253be0a4d6ff437ebdcdbd8ecc9cec23fe9a4c208ef6e62413a3084b`.
- Sources for the audit: archived submission and editable package, both published PDFs, defense slides 1–18, [Report 1](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/adaptive_retention_report_1.pdf) §§5–8, [input contracts](https://github.com/HungLD9505/adaptive-retention-ev/tree/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/data), [dated integration evidence](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/dev-integration-final-20261102.md), issue #23, PR #72, issue #99, PRs #118/#120/#122/#124, issue #137 and the recorded defense discussion. The reviewer explicitly questioned the GRU choice, where transfer happens and the explanatory order. An oral answer attributed the ranking to the gates as a guess. The recording supports reporting a question or an answer, not a causal explanation. Hourly energy and its absolute error have units **kWh**. No transcript or participant-specific material is required to use this report.
- Historical execution code `61c32328d9829a69037dca629f727b4863015122`, [v2 Final lock](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/configs/issue23/final-execution-lock-20261027-v2.json), hash `9c65169cced1506a450fdd7b8a57a69d5a720cac7acaa0dcd1c8ccfd1723ce42`. The historical model, training, confidence and replay-engine source files match the inspected publication revision `9d0ed8f`. Later branch selection from a common forecast bank, continuous hypergradients and fusion have different implementations. The 46-ID protocol was locked at `6ef963d00415b79e4075975f3944e716b55005bb`. Current dev `ff7bf5b`; neither branch is a substitute for an executed-code fingerprint.
- Inspection included saved selection JSON, station/seed CSVs, group ledgers, run verification receipts and a historical boundary journal. Complete external raw archives, all provider checkpoints and real charger arrival logs were not reauthenticated. Some historical intermediate checkpoints were pruned. The [artifact inventory](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/external-artifact-test-inventory-20261102.json) and the individual handoffs specify which checks require external files. No new model output was generated.

## Research map

```mermaid
flowchart TD
  A[Released charging observations] --> B[Hourly kWh + validity + availability]
  B --> C[Within each dataset and city split IDs before selection]
  C --> D[Source IDs: historical examples and per-seed checkpoint]
  C --> E[Target ID: restricted prefix, scale and complete examples]
  D --> F[Full GRU initialization + target adaptation]
  E --> F
  E --> G[Random initialization + target adaptation]
  F --> H[Issue 24 hourly values from past 24h and next-day calendar]
  G --> H
  H --> I[Store prediction, wait for 24 valid actuals, score then learn]
  I --> J[RQ1: compare tuned training procedures]
  I --> K[RQ2: compare retention training trajectories]
  I --> L[RQ3: blend two stored forecasts]
```

```mermaid
flowchart LR
 C[Valid clocks, disjoint ID roles, same scored origins] --> A[Source vs random]
 C --> B[Fixed vs full fine-tuning]
 C --> F[Same two expert forecasts]
 A --> R1[Conditional evidence for transfer]
 B --> P[Value of imposing a penalty]
 P --> G[Question of when to change its strength]
 G --> R2[Historical policy comparison plus separate gate isolation]
 F --> S[Blend vs single]
 F --> W[Adaptive vs matched static]
 S --> R3[Conditional benefit from blending]
 W --> T[46-ID locked test of weight adaptation]
```

RQ3 uses the transferred initialization and draws motivation from different adaptation trajectories. Its validity is independent of a successful RQ2 switch. The experiments do not establish that RQ1 improvements require retention or that two experts must be combined.

| Stage | Input → output and reason | Evidence, limitation and decision |
|---|---|---|
| 1–4. Problem, operational definition, gap and hypotheses | An existing site with only 7/14/28 days made visible → next-day hourly kWh. Ask separately whether starting weights, subsequent training constraints and changing blend weights improve MAE. | Ch.1 and Report 1. Limited local histories are a credible use case. The outcomes concern simulated short history. Demand for a particular controller, deployment savings, user benefit and field novelty remain unmeasured. Essential question; optional mechanisms. |
| 5–6. Raw data → comparable entity-hours and roles | UrbanEV/SZH 1,682 station IDs, Sep 2022–Feb 2023; six standard CHARGED groups 4,280 site IDs total, Apr–Sep 2023. Use released volume, preserve zeros. UrbanEV needs 12 distinct valid five-minute values per hour; CHARGED uses a published harmonized hourly matrix. Salted entity key allocates roughly 60/20/20% Source/Development/Final before readiness. | Ch.3 Tables 3.1–3.2; [UrbanEV hourly audit](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/urbanev-hourly.md#L12), [CHARGED inventory](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/charged-inventory.md#L43). Missing history, unavailable labels, scale eligibility and study quota are different exclusions. Shenzhen appears in both datasets. Real station opening and physical alias identity are unverified. Essential. |
| 7–9. Eligible prefix → tensors → dated forecasts | Frozen per-ID valid prefix P95; zero P95 → scale 1, empty → undefined. History has energy/scale, mask, hour/day cyclics and weekend flag; future contains only five calendar fields. At local/nominal midnight issue 24 values. On complete earlier feedback score the stored forecast, update, decide if due, issue again. | [Scale](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/ev_inputs/scaling.py#L51), [features](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/ev_inputs/features.py#L61), [clock contract](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/data/SPLIT_SCALER_POLICY.md#L46), [replay](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/ev_runner/engine.py#L337). UrbanEV Dec 1 2022 and CHARGED Jul 1 2023 are protocol origins. At station 1001, 90 scheduled → 59 issued → 52 scored. Availability in a released series does not certify a smart-meter feed. Essential. |
| 10–13. Backbone, optimization and transfer | Four-target benchmark → choose practical GRU. Historical Source entities → one full predictor per namespace/seed → initialize and train full Target model. RQ1 compares to random target-only using separately calibrated budgets. | Ch.4, Ch.5 Tables 5.2–5.3, slides 9–11. Controls and estimates below. The evidence supports transfer more strongly than the architectural choice. Essential comparison; specific capacity is a design choice. |
| 14–17. Retention and policy | Same Target history through frozen Source encoder and trainable Target → standardized displacement → penalized optimizer step. Fixed λ or three trained branches; previous observed gains choose next block's branch. | Ch.4 Eqs. 4.1–4.3, Ch.5 §5.3, slides 10,12–14. Direct Fixed vs zero tests introducing the penalty; comparing selection rules asks a different question. Conditional usefulness; neither is a prerequisite for RQ1. |
| 18–20. Forecast fusion | Stable and Fast each produce a 24-vector. Static uses a calibrated blend; Adaptive uses the same pair and revises the blend after complete feedback. | Ch.4 §§4.5–4.6, Ch.5 §§5.4–5.5, slides 15–17. Same inputs enable a clean forecast-weight comparison. Stable/Fast differ in both λ and training memory. A single-versus-blend comparison cannot identify either difference. Optional extension. |
| 21–22. Inference and contribution | Paired forecasts → seed/ID/group aggregates and protocol-specific intervals → bounded claims. Document missing dates, practical effect sizes and dependence. | [Historical analysis](https://github.com/HungLD9505/adaptive-retention-ev/blob/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/report/full-results.csv), [fusion intervals](https://github.com/HungLD9505/adaptive-retention-ev/tree/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/issue117-evidence-20261113), [locked confirmation](https://github.com/HungLD9505/adaptive-retention-ev/tree/9d0ed8f6c4a799622434191bf1505dbf1ec5f97b/docs/reports/issue119-confirmation-20261113). Equal-group % gives each namespace the same weight, including singleton groups. No census, novel-city test or new-period validation. Essential. |
