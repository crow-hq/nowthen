# NowThen paper

The paper (`nowthen-paper.md`, `nowthen-paper.pdf`) is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the scripts in this directory under AGPL-3.0-or-later.

Source and typeset version of the paper that presents NowThen (version 1.1), published on Zenodo:
[https://doi.org/10.5281/zenodo.25561847](https://doi.org/10.5281/zenodo.25561847).

| File | Content |
|---|---|
| `nowthen-paper.md` | The paper (Markdown source). |
| `nowthen-paper.pdf` | The typeset paper (A4). |
| `build_pdf.py` | Typesets the Markdown into the PDF. |
| `SOURCES.md` | For every number in the paper, the file it comes from. |
| `analysis/paper_numbers.py`, `analysis/paper_numbers.json` | Recomputes the numbers that are not printed in `results/gpt-4.1-mini/results.json` (corpus statistics, constant responders, the BM25 analysis of Table 9, token counts per arm, the effects of the corrected scorer of Section 4.5). |
| `analysis/memory_systems.py`, `analysis/memory_systems.json` | Recomputes the results of the memory systems (Section 7.5) from the answers in `results/memory-systems/`. No model is called. |
| `analysis/robustness.py`, `analysis/robustness.json` | Recomputes the robustness checks of Sections 4.2, 4.5, 7.2 and 7.3. No model is called. |

## Rebuild the PDF

```bash
python -m venv .paperenv && .paperenv\Scripts\activate      # Linux/macOS: source .paperenv/bin/activate
pip install reportlab pypdf
python paper/build_pdf.py                                   # writes paper/nowthen-paper.pdf
```

The script uses Times New Roman, DejaVu Serif (for the few characters Times lacks) and Consolas from
`C:/Windows/Fonts`. On other systems, put `times*.ttf`, `DejaVuSerif*.ttf` and `consola*.ttf` in a directory and set
`NOWTHEN_FONT_DIR` to it.

## Recompute the derived numbers

From the repository root, after `python scripts/fetch_sources.py rfc`:

```bash
python paper/analysis/paper_numbers.py > paper/analysis/paper_numbers.json
python paper/analysis/robustness.py > paper/analysis/robustness.json
```
