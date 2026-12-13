# Defense slides (LaTeX Beamer source)

Build (XeLaTeX): `cd report/AIP491-G10-slides && latexmk -xelatex main.tex`

- `main.tex` assembles the cover, four speaker dividers, the four parts and the closing slide.
- `parts/part1-duc.tex` ... `parts/part4-quyen.tex`: one file per speaker, in speaking order. Speaker notes (Vietnamese) are in `\note{}` blocks.
- `Images/`, `Figures/`: PDF figures used by the slides.

The compiled deck is `reports/defense-v2/AIP491-G10-slides.pdf`; progress is tracked in `reports/defense-v2/AIP491-G10-slide-checklist.md`.
