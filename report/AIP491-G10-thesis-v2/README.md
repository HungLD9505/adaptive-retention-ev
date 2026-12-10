# AIP491-G10 thesis, version 2 (draft, 3 Dec 2026)

LaTeX source for the reworked thesis "Adaptive Transfer Learning for Cold-Start Electric Vehicle
Charging Demand Forecasting", written to the locked framework in issue #139 (data phase #141).
The old thesis in `../AIP491-G10-thesis/` is untouched; no result or number from it is reused.

Build from this directory with `latexmk -pdf main.tex` (pdfLaTeX and
BibTeX) or `tectonic main.tex` (XeTeX and BibTeX). Chapter 6, the discussion,
the conclusion and the abstract incorporate UrbanEV Final and CHARGED
development evidence. Appendix B indexes the run artifacts.

The UrbanEV Final source is the `final-all` analysis of the
[runs-final-urbanev-v1 release](https://github.com/HungLD9505/adaptive-retention-ev/releases/tag/runs-final-urbanev-v1).
The table fragments and PDF figures under `Results/` come from its generated
`tables/` and `figures/`. The main table retains only the applicable dataset
block. The separate CHARGED table uses the dev-v4 seed 0 and 1 readback
(`analysis-dev-charged-s01`), with the five-city group and SZH kept separate.

Placeholders are red `[TODO: ...]` boxes from the `\todo{}` macro in `main.tex`. Bibliography
entries not fully verified in `../research_notes/` carry a `% TODO verify` comment in
`references.bib`.

## Final text vs placeholder

| File | Status |
|---|---|
| `main.tex` | Final. Template preamble kept; adds `\todo`, source-tag macros (`\TagRef`, `\TagData`, `\TagConv`, `\TagOurs`), `\src`, `\Mp` (M8'). |
| `Preamble/titlepage.tex` | Copied unchanged (title kept). |
| `Preamble/abstract.tex` | Results and limitations for UrbanEV Final and CHARGED development. |
| `Preamble/acknowledgement.tex` | FPT template filler, not included (commented out in `main.tex`, as before). |
| `Chapters/ch01-introduction.tex` | Final text (problem, gap per #139 §2, RQs per §3, contribution per §10, scope). One TODO: update after reading STDeepSeek in full. |
| `Chapters/ch02-background.tex` | Final text. One TODO: re-check the Chronos-2 pretraining list. |
| `Chapters/ch03-data-protocol.tex` | Final text; cohort tables filled from dev manifests (UrbanEV dev-v3, CHARGED dev-v2; same salt, inputs and split code, recomputed on CPU at d8791c9). Open: P1 run ID, check against the final manifest. |
| `Chapters/ch04-methods.tex` | Final text with eqs. (2)–(13) of the framework; open items: target scale refit, holiday library version, backbone choice, M10 grid, Chronos-2 NaN handling, determinism and k=1 check, TPE budget. |
| `Chapters/ch05-setup-statistics.tex` | Final text with eqs. (14)–(23); open items: Holm family definition (M8 vs M10 membership), Spearman for rho_s, frozen config, sensitivity, compute table. |
| `Chapters/ch06-results.tex` | RQ1--RQ3 using generated UrbanEV Final tables and figures, with separate CHARGED development results. |
| `Chapters/ch07-discussion.tex` | Interpretation, methodological limits and the single missing UrbanEV Final combination. |
| `Chapters/ch08-conclusion.tex` | Findings, implications and future work. |
| `Chapters/appA-constants.tex` | Final: register of unreferenced numbers (#139 §7) and the map from the 23 framework equations to thesis equations with source tags. TPE budget, ranges and tie tolerance (0) filled; sensitivity and locked-config check are TODO. |
| `Chapters/appB-run-index.tex` | UrbanEV Final, development coefficient sources, CHARGED development readback, and v2 tuning run IDs. |
| `references.bib` | Old entries kept; 51 new entries appended, 42 of them marked `% TODO verify`. |

## Points that need a team decision (not silently changed)

- Holm family: the analysis code adjusts per (dataset, RQ) across k; the framework says "within each RQ".
- `rho_s`: the code uses Spearman; the framework writes "corr".
- Statistics: the dev symmetry check rejected symmetry in 91/124 contrasts, so the sign test (median, order-statistic CI) is primary; HL (exact C_alpha for n <= 50) and Wilcoxon are secondary.
- Whether the target scale `c_s` is refitted after T0 (open from #141).
- How M10's oracle grid is defined.

Before submission: replace every TODO from the final run manifests, verify every `% TODO verify`
bib entry against the publisher, and compile.
