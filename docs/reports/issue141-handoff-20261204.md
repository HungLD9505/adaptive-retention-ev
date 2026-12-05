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
   then `fill-lambda`, set `"locked": true`, commit, run `lock --config configs/coldstart/e2e-final-v1.json --data-root <prepared-data-root>`, and commit the lock file. After
   this, do not change the method or the config; any change is a new config version reviewed
   separately (AGENTS.md).
5. **Generate the final notebooks:** `python -m tools.make_job_notebooks --config configs/coldstart/e2e-final-v1.json --datasets urbanev charged --seeds 0 1 2 3 4 --role final --k-groups 1,2 4 7 14 28 56 --platform <colab|kaggle> --seeds-per-job 1 --branch <branch> --out-dir <dir>`,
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

## Rules for the next owner (read before step 1)

### Matched-window follow-up

The submitted CHARGED implementation pretrains one model on pooled source stations. Record the
pool in the protocol and thesis when interpreting CHARGED. Keep the original author’s running
notebooks and all archived outputs intact. This follow-up gives each station a replay RNG stream
independent of variant batching. The original dev-v3 artifacts document the original sampler.
Reproduce dev with `coldstart_e2e --window-sampling station-seed-k-v1` before proposing a grid or
filling final λ values. For generated dev notebooks pass
`--extra-args "--window-sampling station-seed-k-v1"`. The Final template sets the sampler in the
configuration covered by the lock. Historical configs without a sampler reproduce the old replay.

These come from AGENTS.md and the #139 framework. Breaking one makes the final result invalid or
unreviewable.

**Branches and PRs**
1. Review PR #142 and PR #143 first, as the peer reviewer (you are not their author). Merge
   only with green CI and your approval. Never push to `main`; never force-push.
2. Do the lock and final work on a new branch from `dev` after #142 is merged (for example
   `feat/141-final-run`), with its own PR to `dev` linked to #141. Someone other than you
   approves that PR.
3. Repo text (docs, commits, PRs, issue comments) in English. No secrets or tokens in git.

**Data and runs**
4. No GPU training on laptops; use Kaggle or Colab. Never modify raw archives or the processed
   data release.
5. Run folders, zips and checkpoints stay outside git (`TFL-EV-runs/`). Share them as release
   assets, not commits. Never overwrite or delete a run folder, including failed ones.
6. Do not edit run outputs by hand (manifest, CSV, logs).

**Method (frozen)**
7. Do not change the task, cohorts, salt, seeds, k grid, rows M1–M11, tuned settings, λ search,
   statistics or analysis plan. If something looks wrong, open an issue and ask; do not fix it
   silently. A real change means a new config version and a separate reviewed PR.
8. Lock before final: `e2e-final-v1.json` must have `"locked": true`, be committed, and have its
   lock file committed in `configs/coldstart/locks/`. `coldstart_e2e --role final` refuses to
   run otherwise; never bypass that check. After locking, do not touch `ev_coldstart/`,
   `tools/`, the config or `docs/data/COLDSTART_ANALYSIS_PLAN.md` until all final jobs finish.
9. Final runs **once**: 5 seeds (0–4) × 2 datasets, all final stations. No reruns to get better
   numbers, no dropping seeds, stations or rows. If a job dies for infrastructure reasons
   (quota, disconnect), rerun only that job with the same locked config and record it in the
   thesis run index (appendix B).
10. Do not look at final-station results before the lock.

**Reporting**
11. Every number in the thesis comes from `coldstart_analyze` / `coldstart_thesis_tables` /
    `coldstart_figures` outputs of the final runs. No hand-typed or rounded-by-hand results;
    no numbers from the old thesis.
12. The sign test is the primary test (Holm per dataset and RQ); report negative and null results
    as they are (for example M8 not beating M7, Chronos-2 beating transfer rows, failed gates).
    Do not write that the gap, novelty or effectiveness is "proven".
13. Dev results are labelled dev and descriptive; only final results answer the RQs.

## Checks before moving to the next step

Run this on each run folder (dev or final) before using it:

```sh
python - <<'PY' TFL-EV-runs/<run_id>
import csv, json, sys, pathlib
run = pathlib.Path(sys.argv[1])
m = json.load(open(run / "manifest.json"))
rows = list(csv.DictReader(open(run / "station_mae.csv")))
ks = sorted({int(r["k"]) for r in rows}); methods = sorted({r["method"] for r in rows})
bad = [r for r in rows if r["mae"] in ("", "nan", "NaN")]
print(m["run_id"], m["role"], m["code_version"], "lock:", m["lock"])
print("stations:", len({r["station"] for r in rows}), "k:", ks, "NaN MAE:", len(bad))
print("rows:", [x for x in methods if not x.startswith("L2SP_")])
PY
```

| Check | Expected |
|---|---|
| `role` | `dev` for dev-v3, `final` for final runs |
| `lock` | `null` for dev; the committed lock for final |
| k | `[1, 2, 4, 7, 14, 28, 56]` |
| Rows | M1, M2, M3, M5, M7, M8, M9, M11 and the `L2SP_*` curve; M10 in final runs only; M3 starts at k = 2 |
| Stations | UrbanEV dev 285; CHARGED dev and all final counts must match the cohort tables in thesis ch03 and the manifest |
| NaN MAE | 0 |
| Seeds | dev-v3: 3 per dataset; final: 5 per dataset (0–4) |

## Definition of done for #141

- [ ] Six dev-v3 runs (2 datasets × 3 seeds) pass the checks; combined analysis saved.
- [ ] `e2e-final-v1.json` locked; lock file committed; PR reviewed.
- [ ] Ten final runs (2 datasets × 5 seeds) pass the checks; all run folders attached to a release.
- [ ] Final analysis, thesis tables and figures generated from those runs only.
- [ ] Thesis v2 has no `\todo{}` and no `% TODO verify`; compiles; matches the FPT template.
- [ ] Every thesis number traces to a generated table or figure; appendix B lists every run ID.
- [ ] New submission package and v2 defense slides and notes.
- [ ] #142, #143 and the final-run PR merged into `dev` with peer approval and green CI.
- [ ] Issue #141 closed only when every box above is ticked.
