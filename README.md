<h1 align="center">Adaptive Transfer Learning for Cold-Start<br>Electric Vehicle Charging Demand Forecasting</h1>

<p align="center">Day-ahead forecasting for a new charging station that has only a few days of history, using models trained on other stations.</p>

<p align="center">
  <a href="docs/data/COLDSTART_PIPELINE.md">Cold-start pipeline</a> ·
  <a href="https://github.com/HungLD9505/adaptive-retention-ev/releases">Run outputs</a> ·
  <a href="data/README.md">Data setup</a>
</p>

## Current study (cold-start rework, #139 / #141)

One pre-registered experiment answers three questions on UrbanEV (Shenzhen)
and CHARGED (five cities pooled, Shenzhen reported separately):

1. How much does transfer from source stations help a new station with
   k ∈ {1, 2, 4, 7, 14, 28, 56} days of history?
2. Does keeping the fine-tuned model close to the source model (L2-SP) help,
   compared with plain fine-tuning?
3. Which station characteristics predict how much a station gains from transfer?

Baselines are seasonal naive, a target-only model, the frozen source model and
Chronos-2 zero-shot. Final settings were locked before the Final runs; the
locked configurations are tagged `coldstart-final-urbanev-v*` and
`coldstart-final-charged-v1` (analysis plan: `docs/data/COLDSTART_ANALYSIS_PLAN.md`), and the Final
outputs are attached to the `runs-final-urbanev-v1` and `runs-final-charged-v1` releases.

The thesis (FPT capstone template) is in PR #143 under
`report/AIP491-G10-thesis-fpt/`.

The earlier retention/fusion study and its manuscripts were removed from this
branch on 2026-12-11. They remain in git history and under the tag
`archive/pre-cleanup-dev-20261211`.

## Earlier study: retention and fusion implementation

The sections below describe the earlier study's code, which is still in the
repository. Retention selection changes the training coefficient **λ**. Two-expert fusion
keeps the stable/fast coefficients fixed and changes their forecast weights
**w**. The paper reports both mechanisms and their matched controls separately.

![Implementation overview: inputs, model training, causal replay, saved artifacts and verification](docs/diagrams/system.svg)

[Data pipeline](docs/data/DATA_FLOW.md) ·
[Retention/controller contract](docs/data/CONTROLLER_CONTRACT.md) ·
[Causal replay](docs/data/PREQUENTIAL_RUNNER.md) ·
[Detailed diagrams](docs/diagrams/README.md)

## Reproduce

Use **Python 3.12** and a complete Git checkout with retained history and tags.
The offline checks use fixtures and require no raw-data download, GPU or
credentials.

```sh
python3.12 -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt -r requirements-model.txt
python -m tools.sources list
python -m tools.check_release
python -m unittest discover -s tests -v
python -m unittest discover -s experiments/fixed_adaptation -v
python -m unittest discover -s experiments/confidence_controller -v
python -m ruff check .
python -m ruff format --check .
git diff --check
```

Some provenance checks require a clean tracked checkout. Optional execution
conditions produce explicit skips. The [external-artifact checks](tests/artifact/README.md)
require original run files and are invoked separately. Passing fixtures verifies
software behavior; it does not reproduce training or establish forecasting
superiority.

For real data, use the [download and checksum guide](data/README.md) and
[identified shared snapshot](docs/data/DATA_DOWNLOADS.md). Keep datasets,
checkpoints, environments and large runs outside Git. Reproduce each study from
its own code, input, configuration and artifact identities; the original primary
execution is retained at `evidence/primary-final-20261027-v2`.

## Repository guide

| Path | Contents |
|---|---|
| `ev_inputs/` | Entity roles, features, scaling and 24→24 input windows |
| `ev_models/` | GRU, forecast/retention losses, training and checkpoints |
| `ev_control/` | Retention selection and expert-weighting rules |
| `ev_runner/` | Delayed-label replay, updates, saved state and resume |
| `ev_baselines/`, `ev_evaluation/` | Forecasting controls, metrics, paired comparisons and verification |
| `experiments/`, `tools/`, `configs/`, `notebooks/` | Study entry points, CLIs, execution locks and notebooks |
| `docs/`, `data/`, `tests/` | Contracts/evidence, source and distribution catalogues, regression/artifact checks |

[Documentation](docs/README.md) ·
[Experiment entry points](experiments/README.md) ·
[Contribution workflow](docs/WORKFLOW.md) ·
[Working rules](AGENTS.md)
