# AIP491-G10 thesis, version 2 (draft, 3 Dec 2026)

LaTeX source for the reworked thesis "Adaptive Transfer Learning for Cold-Start Electric Vehicle
Charging Demand Forecasting", written to the locked framework in issue #139 (data phase #141).
The old thesis in `../AIP491-G10-thesis/` is untouched; no result or number from it is reused.

Build: `latexmk -pdf main.tex` (pdflatex + bibtex, IEEEtran style). Not compiled yet: there is no
LaTeX compiler on the machine where this draft was written, so structure was checked by script only
(inputs exist, environments and braces balanced, every `\ref`/`\eqref` has a label, every `\cite`
has a bib entry).

Placeholders are red `[TODO: ...]` boxes from the `\todo{}` macro in `main.tex`. Bibliography
entries not fully verified in `../research_notes/` carry a `% TODO verify` comment in
`references.bib`.

## Final text vs placeholder

| File | Status |
|---|---|
| `main.tex` | Final. Template preamble kept; adds `\todo`, source-tag macros (`\TagRef`, `\TagData`, `\TagConv`, `\TagOurs`), `\src`, `\Mp` (M8'). |
| `Preamble/titlepage.tex` | Copied unchanged (title kept). |
| `Preamble/abstract.tex` | New text; the results sentences are placeholders. |
| `Preamble/acknowledgement.tex` | FPT template filler, not included (commented out in `main.tex`, as before). |
| `Chapters/ch01-introduction.tex` | Final text (problem, gap per #139 §2, RQs per §3, contribution per §10, scope). One TODO: update after reading STDeepSeek in full. |
| `Chapters/ch02-background.tex` | Final text. One TODO: re-check the Chronos-2 pretraining list. |
| `Chapters/ch03-data-protocol.tex` | Final text; cohort tables filled from dev manifests (UrbanEV dev-v3, CHARGED dev-v2; same salt, inputs and split code, recomputed on CPU at d8791c9). Open: P1 run ID, check against the final manifest. |
| `Chapters/ch04-methods.tex` | Final text with eqs. (2)–(13) of the framework; open items: target scale refit, holiday library version, backbone choice, M10 grid, Chronos-2 NaN handling, determinism and k=1 check, TPE budget. |
| `Chapters/ch05-setup-statistics.tex` | Final text with eqs. (14)–(23); open items: Holm family definition (M8 vs M10 membership), Spearman for rho_s, frozen config, sensitivity, compute table. |
| `Chapters/ch06-results.tex` | Final tables and RQ text are TODOs. Section `sec:r-gates` holds dev (descriptive) UrbanEV gates, tuning runs, frozen settings, per-seed lambda*(k) and the dev lambda-curve figure (`Images/dev-v3-urbanev-lambda-curves.pdf`); CHARGED dev parts are TODO (dev-v3 CHARGED running). |
| `Chapters/ch07-discussion.tex` | Answers and prior-work comparison are placeholders; known limitations are final text (simulated cold start, CHARGED imputation, fp16/fp32 device mix, Chronos-2 context truncation, small cities, dev subset, statistical scope). |
| `Chapters/ch08-conclusion.tex` | Skeleton: summary paragraph and future work are text; findings, contribution and guidance are TODOs. |
| `Chapters/appA-constants.tex` | Final: register of unreferenced numbers (#139 §7) and the map from the 23 framework equations to thesis equations with source tags. TPE budget, ranges and tie tolerance (0) filled; sensitivity and locked-config check are TODO. |
| `Chapters/appB-run-index.tex` | Tuning and UrbanEV dev-v3 runs, dev-v2 runs used for CHARGED cohort counts and the symmetry check filled; CHARGED dev-v3, frozen config and final runs are TODO. |
| `references.bib` | Old entries kept; 51 new entries appended, 42 of them marked `% TODO verify`. |

## Points that need a team decision (not silently changed)

- Holm family: the analysis code adjusts per (dataset, RQ) across k; the framework says "within each RQ".
- `rho_s`: the code uses Spearman; the framework writes "corr".
- Statistics: the dev symmetry check rejected symmetry in 91/124 contrasts, so the sign test (median, order-statistic CI) is primary; HL (exact C_alpha for n <= 50) and Wilcoxon are secondary.
- Whether the target scale `c_s` is refitted after T0 (open from #141).
- How M10's oracle grid is defined.

Before submission: replace every TODO from the final run manifests, verify every `% TODO verify`
bib entry against the publisher, and compile.
