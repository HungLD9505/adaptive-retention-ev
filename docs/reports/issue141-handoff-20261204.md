# Issue #141: handoff of the remaining cold-start work (2026-12-04, 08:50 +07)

This note hands the rest of the #139/#141 rework to the next owner. It lists what is finished and
pushed, what is running, and the exact remaining steps in order. Detailed dev-v3 evidence and
recovery commands are in `issue141-dev-v3-status-20261204.md`; this note does not repeat them.

Nothing below is a final result. All numbers so far are dev-only and descriptive.

## Where things are

| Item | Location | State |
|---|---|---|
| Pipeline code, configs, notebooks, tests | branch `feat/141-p1-data`, PR #142 → `dev` | Pushed; CI green on Ubuntu and Windows. Needs peer review (not the author) before merge |
| Thesis v2 LaTeX draft | branch `docs/141-thesis-v2`, folder `report/AIP491-G10-thesis-v2/` | Pushed; PR → `dev`. Final-dependent tables and text are red `\todo{}` boxes |
| Tuned settings | `configs/coldstart/tuned-settings-v1.json` (557e9e6) | Done |
| UrbanEV dev-v3 (seeds 0, 1, 2) | outside git, `TFL-EV-runs/coldstart-20261203T14*-557e9e6-s{0,1,2}` | Done; analysis in `TFL-EV-runs/analysis-dev-v3-urbanev` |
| CHARGED dev-v3 seed 0 | Kaggle notebook `notebook3b363d7c82` | Running since about 02:15; expected done about 11:15 |
| CHARGED dev-v3 seed 2 | Kaggle notebook `kaggle-u12` version 4 | Running since about 02:15; expected done about 11:15 |
| CHARGED dev-v3 seed 1 | Kaggle draft `notebook16a6a4664b` | Not started (Kaggle allows 2 GPU sessions at once; Colab GPU quotas were exhausted) |

The run folders (`TFL-EV-runs/`) are not in git. The UrbanEV dev-v3 runs, the combined UrbanEV
analysis and all tune runs are attached to the prerelease
[`runs-dev-v3-20261204`](https://github.com/HungLD9505/adaptive-retention-ev/releases/tag/runs-dev-v3-20261204)
(`tfl-ev-runs-dev-v3-urbanev-20261204.zip`; unzip into `TFL-EV-runs/`). CHARGED dev-v3 zips are
added to the same release when the Kaggle jobs finish. They are needed for the combined dev-v3
analysis and the lock step.

## Remaining steps, in order

1. **Collect CHARGED seeds 0 and 2** (after about 11:15 on 2026-12-04). In each Kaggle notebook,
   open the Output tab and download `runs_charged_v3_s0.zip` / `runs_charged_v3_s2.zip`. Unzip
   into `TFL-EV-runs/`. Check that each run has a manifest and a metrics file for all seven k.
2. **Run CHARGED seed 1 on your own Kaggle account.** The original author can no longer run
   jobs. In Kaggle: New Notebook → File → Import Notebook → GitHub/URL →
   `https://github.com/HungLD9505/adaptive-retention-ev/blob/feat/141-p1-data/notebooks/coldstart_jobs/v3/kaggle_e2e-dev-v3_charged_s1.ipynb`.
   Settings: Accelerator GPU T4 x2, Internet on. Then Save Version → Save & Run All (Commit).
   It takes about 9 h; the output is `runs_charged_v3_s1.zip` in the Output tab. Alternative: the
   `notebooks/coldstart_jobs/v3-kgroups/*charged*_s1_*` notebooks in parallel on several Colab
   accounts (about 1 h each), then `*_s1_m9`. Do not push changes under `ev_coldstart/` or
   `tools/` while k-group jobs of one seed are running.
3. **Combined dev-v3 analysis** of all six runs:
   `python -m tools.coldstart_analyze --run <6 run dirs> --out TFL-EV-runs/analysis-dev-v3`.
   Note that the Kaggle runs record commit `91900ed` and UrbanEV runs `557e9e6`;
   `ev_coldstart/` is identical between them. Report the mix.
4. **Lock the final config** (`configs/coldstart/e2e-final-v1.json`):
   `python -m tools.coldstart_lock propose-grid --config configs/coldstart/e2e-final-v1.json --manifests <6 manifests> --write`,
   then `fill-lambda`, set `"locked": true`, commit, run `lock`, commit the lock file. After
   this, do not change the method or the config; any change is a new config version reviewed
   separately (AGENTS.md).
5. **Generate the final notebooks:** `python -m tools.make_job_notebooks --config configs/coldstart/e2e-final-v1.json --role final --k-groups 1,2 4 7 14 28 56 --platform <colab|kaggle> --branch <branch> --out-dir <dir>`,
   one job per (dataset, seed, k group). `--role final` adds the shared Chronos cache for M11
   automatically. Budget: 5 seeds × 2
   datasets, all stations (decision of 2026-12-03: do not cut seeds or stations; add GPUs or
   split jobs instead).
6. **Run final once.** Do not rerun or cherry-pick seeds. Keep every run folder outside git.
7. **Analyze and build thesis artefacts:** `tools.coldstart_analyze` (with `--rq3-dev` pointing
   at the dev-v3 analysis), `tools.coldstart_thesis_tables`, `tools.coldstart_figures`.
8. **Fill thesis v2:** replace the `\todo{}` boxes (mostly `ch06-results.tex`, `ch07`, `ch08`,
   abstract, appendix B run index) with the generated tables and honest wording, including
   negative findings (e.g. if L2-SP does not beat free fine-tuning). Compile with
   `latexmk -pdf main.tex`. It has not been compiled yet.
9. **Reviews and merge:** PR #142 and the thesis PR need approval from a peer who is not the
   author, with CI green. Do not push to `main`.

## Known findings to carry into the thesis (dev, descriptive)

- UrbanEV: M11 (Chronos-2 zero-shot) is the best row (relative MAE ≈ 0.63–0.65). M7 beats M3 by
  6.6–11.8% (sign test, Holm p < 0.001 at k ≥ 2). M8 (L2-SP at the one-SE λ*) is 0.6–1.5% worse
  than M7.
- Gate 2 (high end) fails at k ≥ 4 under the strict CI rule although per-station differences are
  below 0.01% for 90% of stations; Gate 1 fails at k = 4. Recorded as findings; method unchanged.
- Bracketing crossed (j_lo > j_hi) in 3 of 21 (seed, k) cases; the code sorts the ends.

## Constraints that still apply

- No GPU training on personal laptops; use Colab or Kaggle.
- Raw archives are never modified; runs, datasets and checkpoints stay outside git; no secrets in
  git.
- Repo text in English; PRs target `dev`; no autonomous merge; no force-push.

## Transfers the current owner must make first

- **Run folders.** `TFL-EV-runs/` exists only on the original author's laptop. Before step 3, send
  the next owner a zip of the three UrbanEV dev-v3 run folders
  (`coldstart-20261203T14*-557e9e6-s{0,1,2}`), `analysis-dev-v3-urbanev`, and the CHARGED dev-v3
  runs once collected. Share it through a private drive, not git.
- **Kaggle access.** Seeds 0 and 2 run in the original author's Kaggle account
  (`notebook3b363d7c82` and `kaggle-u12`). They finish server-side even if the author's laptop is
  off. The notebooks are shared with the next owner as collaborators so the next owner can
  download `runs_charged_v3_s0.zip` and `runs_charged_v3_s2.zip` from each Output tab. If a job
  fails or is cut, rerun that seed on your own account as in step 2 (use the `_s0` / `_s2`
  notebook files). The draft `notebook16a6a4664b` (seed 1) will not be submitted by the author.
- **Colab k-group notebooks** in `notebooks/coldstart_jobs/v3-kgroups/` clone the public branch
  and run from any Google account; data download instructions are in each notebook.

## Outside the repo pipeline (still needed to finish the thesis)

1. **Full read-through of thesis v2** after the final tables are in: check that every claim
   matches a generated table or figure, that dev numbers stay labelled dev, and that negative
   results are reported as such. Resolve every `\todo{}` and every `% TODO verify` in
   `references.bib`.
2. **Compile and format check** against the FPT capstone template (`latexmk -pdf main.tex`):
   title page, front matter order, page count, figure and table numbering, bibliography style.
3. **Final submission package**, in the same form as the earlier submission (Overleaf zip plus
   PDF), as a new dated folder; do not overwrite the earlier submission.
4. **Defense slides and Q&A notes.** The existing defense notes (`AIP491-G10-On-Bao-Ve.md`) are
   written for the old thesis (GRU, latent retention, 12 UrbanEV stations, 29.80–33.35%). None of
   those numbers apply to v2. Rewrite them from the v2 results: the three RQs, the M1–M11 rows,
   the sign-test protocol, the dev-to-final locking, and the honest findings (for example, if
   Chronos-2 zero-shot beats all transfer rows, say so and explain what that means for the gap).
5. **Team review.** Each member reads the final PDF and the slides before submission.
