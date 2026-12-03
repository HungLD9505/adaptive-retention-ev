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
| `ev_coldstart/evaluate.py` | Scored cells, station MAE, one-SE rule, Hodges-Lehmann CI and Wilcoxon test | eq. (11), (14)-(18) |
| `tools/coldstart_e2e.py` | One run: cohort → pretrain → replay of every row per k → lambda* → M9 → `station_mae.csv` + manifest | §5 |
| `tools/coldstart_analyze.py` | Main table, declared contrasts with Holm, gates G1/G2, lambda curve, RQ3; combines several runs | §8, §9 |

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
