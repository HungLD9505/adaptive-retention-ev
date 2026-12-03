# Cold-start pipeline (`ev_coldstart`)

Implementation of the unified framework in
[#139](https://github.com/HungLD9505/adaptive-retention-ev/issues/139), tracked in
[#141](https://github.com/HungLD9505/adaptive-retention-ev/issues/141). One experiment: every
method row is scored on the same dev stations, days and hours.

## What each module does

| Module | Responsibility | #139 reference |
|---|---|---|
| `ev_coldstart/data.py` | Read processed hourly CSVs, exclusion rule, hashed split (old-Final stations forced to source), one-hot calendar with public holidays | §4, eq. (1), (3) |
| `ev_coldstart/model.py` | Station-batched GRU / LSTM / DLinear with a shared two-layer head, L2-SP penalty, retention distance | eq. (4), (5), (7), (13) |
| `ev_coldstart/replay.py` | Mean scaling, source pretraining, prequential replay for the neural rows, naive rows, Chronos-2 zero-shot | eq. (2), (6), (7), §4 |
| `ev_coldstart/evaluate.py` | Scored cells, station MAE, one-SE rule, sign test (primary), symmetry check, Hodges-Lehmann CI and Wilcoxon test (secondary) | eq. (11), (14)-(18) |
| `tools/coldstart_e2e.py` | One run: cohort → pretrain → replay of every row per k → lambda* → M9 → `station_mae.csv` + manifest | §5 |
| `tools/coldstart_analyze.py` | Main table, declared contrasts with Holm, gates G1/G2, lambda curve, RQ3; combines several runs | §8, §9 |
| `tools/coldstart_tune.py` | TPE tuning of one row's training settings on dev tuning stations | rule 4 |
| `tools/coldstart_select_settings.py` | Backbone per dataset from tune runs (row M7, tie rule dlinear < gru < lstm) plus M3's own settings on that backbone → `tuned-settings-<tag>.json` | eq. (4) |
| `tools/coldstart_inputs.py` | Per-dataset settings merge (`train_from`), dev lambda*(k) pooled over dev runs | eq. (11), M8′ |
| `tools/coldstart_lock.py` | Proposes the fixed final lambda grid and fills dev lambda* into the final config, writes the lock file; guard for `--role final` | rule 5, §8 |
| `tools/coldstart_chronos_cache.py` | Optional cache of M11 (Chronos-2) forecasts shared by jobs, keyed by an input hash | §4 |
| `tools/make_job_notebooks.py` | Generates Colab and Kaggle (T4 x2) job notebooks (one per dataset × seed group) | — |

## Running

```sh
python -m tools.coldstart_e2e --config configs/coldstart/e2e-dev-v2.json \
  --out <runs root> --data-root <repo with data/processed> --device cuda \
  --seeds 0 --datasets urbanev
python -m tools.coldstart_analyze --run <run dir> [<run dir> ...] --out <analysis dir>
```

`--seeds` and `--datasets` split the work across machines; they are recorded in the manifest
as `cli_overrides`. Each run writes a new directory `coldstart-<UTC>-<commit>-s<seeds>` and never
overwrites another. GPU notebooks for Colab and Kaggle are in `notebooks/coldstart_jobs/`.

M11 (Chronos-2) does not depend on the seed: `replay_chronos` uses the median of Chronos-2's
quantile head (`predict_quantiles`), a direct quantile forecast with no sampling. A run therefore
forecasts it once per (dataset, k), with its first seed, and only that seed has M11 rows (the
analysis averages seeds per station, so identical copies from other jobs do not change it).
`--chronos-cache <dir>` lets separate jobs share these forecasts: each (dataset, k) is stored as
`<dataset>_<key>.npy`, where the key is the SHA-256 of the scored stations' values (with dtype
and shape), t0, k, the number of eval days, the model name and the predict batch size. A job
reads an entry with a matching key instead of forecasting; the manifest records `chronos_cache`
and, per dataset and k, the key and whether the cache was `off`, `hit` or `stored`. GPU kernels
are not bit-reproducible across devices, so a cache hit may differ in the last float bits from
a fresh forecast on another GPU; within one shared cache every job uses the same numbers.

## Recorded per run

`manifest.json` holds the full config and its SHA-256, CLI overrides, code commit and dirty flag,
runtime (Python, torch, device, GPU name, seconds), SHA-256 of every input CSV, cohort counts per
city (exclusions per reason, roles, stations whose pre-T0 P95 is zero), lambda* per k and the
pretraining loss curve.

## Scope and limits

- Dev runs score a hashed dev subset only; final stations are never scored here.
- Training settings in `e2e-dev-v1/v2` are provisional until TPE tuning (P2).
- `e2e-dev-v2` enables fp16 autocast on CUDA; on Apple MPS the same config runs in fp32. The
  device is recorded per run and must be reported when runs are combined.
- Chronos-2 keeps at most its checkpoint context length (2048 in the library default), so the
  longest contexts are truncated from the left.
- Tuning (tools/coldstart_tune.py): TPE over lr, hidden and steps on a dev tuning subset disjoint from the evaluation subset. Pretraining uses the base train.lr so it can be cached per (hidden, head); the tuned lr applies to target adaptation.

## From tuning to the single final run

1. Tune each backbone for row M7 with the same `--trials` (`tools/coldstart_tune.py --backbone`),
   and row M3 with the same `--trials` on (at least) the backbone M7 will choose (#139 rule 4).
2. `python -m tools.coldstart_select_settings --runs '<root>/tune-*' --tag v1 [--tolerance x]`
   writes `configs/coldstart/tuned-settings-v1.json`. Per dataset, `source_rows` holds the M7
   choice used by every source-initialised row (backbone, best parameters, pretraining lr,
   objectives, margin to the runner-up, trial counts, run IDs and manifest hashes) and `M3` holds
   M3's own best parameters on the same backbone (its run ID, objective and manifest hash). It
   refuses when no comparable M3 run exists for the chosen backbone. `coldstart_e2e` then
   replays M3 alone with its settings (`row_train.M3` in the manifest); tuned-settings files
   without per-row entries keep every neural row on one shared setting, as before.
3. `configs/coldstart/e2e-dev-v3.json` reads it through `"train_from"` and **must not be run
   before that file exists** (the run stops with an error otherwise). It scores every kept dev
   station (`dev_subset` is capped at the dev pool; `dev_pool`, `dev_subset_requested` and
   `dev_subset` are recorded), brackets lambda from decades -4..3 and uses seeds 0-2. Its Colab
   notebooks are `notebooks/coldstart_jobs/v3/`, generated by `tools/make_job_notebooks.py`;
   they clone `feat/141-p1-data`, so regenerate them if the code moves to another branch.
4. Fill `configs/coldstart/e2e-final-v1.json` (template, `"locked": false`, seeds 0-4):
   `train_from`, `lambda_grid` (declared from the dev lambda curves) and
   `python -m tools.coldstart_lock fill-lambda --config ... --manifests <dev-v3 manifests>`.
   `python -m tools.coldstart_lock propose-grid --config ... --manifests <dev-v3 manifests>`
   prints the grid and its provenance; `--write` stores it as `lambda_grid` (plus
   `lambda_grid_source`) in the unlocked config. Rule: one point per integer decade, 10^j for every
   j from the smallest dev `j_lo` to the largest dev `j_hi` of each dataset (over all dev seeds
   and k; an overlapping bracket counts by its sorted ends), the union over datasets, plus the
   decade of every dev lambda* rounded half up. The grid is shared by both datasets because the
   config has one `lambda_grid`. On final it only defines the M10 oracle candidates (this grid
   plus M8 at the locked dev lambda*) and the final lambda curve; M8 and M9 never use it. It
   refuses manifests that are not dev runs or have no bracket records (`j_lo`, `j_hi`).
   Set `"locked": true`, commit, then `python -m tools.coldstart_lock lock --config ...` and commit
   `configs/coldstart/locks/<stem>.lock.json`.
5. `python -m tools.coldstart_e2e --config configs/coldstart/e2e-final-v1.json --role final ...`
   refuses unless the config bytes, the committed analysis plan
   ([COLDSTART_ANALYSIS_PLAN.md](COLDSTART_ANALYSIS_PLAN.md)), `tools/coldstart_analyze.py` and
   the referenced files match the lock. It scores all final stations and no dev station, uses the
   locked dev lambda*(k) for M8, M9 and M8′, adds M10 (per seed and k, the evaluated final
   lambda with the lowest mean log relative MAE: a reference ceiling, never used to choose), and
   names runs `final-...`. A (dataset, seed) that already has a final run under the same `--out`
   is refused; jobs split over machines should share one output root.
6. Final notebooks: `python -m tools.make_job_notebooks --config configs/coldstart/e2e-final-v1.json
   --role final --datasets urbanev charged --seeds 0 1 2 3 4 --branch <branch> --out-dir
   notebooks/coldstart_jobs/final` (Colab, one seed per job) and the same with `--platform kaggle`
   (T4 x2, two seeds per job in parallel, one per GPU). Final notebooks add `--role final` and
   `--chronos-cache`; Colab writes the run directory to `MyDrive/TFL-EV-runs/final-runs` so the
   repeat guard and the Chronos cache are shared by jobs of one Google account. Jobs on other
   accounts or on Kaggle are not visible to that guard: assign each (dataset, seed) to exactly one
   job, and `tools/coldstart_analyze.py` refuses duplicate (dataset, station, k, method, seed)
   rows when results are combined.
