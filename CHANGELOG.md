<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Changelog

## 1.1.0 (December 2026)

- `scripts/score_v314.py`: scorer v3.14, the frozen scorer v3.10 with seven corrections that apply to every system
  alike (`docs/scoring-corrections.md`). F1: in `G` lists, an identifier outside the corpus is a false positive,
  other spellings of corpus identifiers count, and identifiers named only to exclude them are ignored. F2: a value
  followed by an explanation is judged on the value. F3: a status label word used for other documents is not a
  hedge. A1: 12 items whose anchor also occurs, word for word, in a second document (11 on `rfc`, 1 on `eurlex`)
  are left out of the score. Z1: a plain zero on the `C` questions worded "how many <unit> are mentioned" is a
  correct abstention. U1: a list of identifiers on `U` is wrong. T1: three `T` questions accept each value their section states.
- `scripts/score.py` uses the scorer v3.14 by default; `--scorer v3.10` gives the frozen, pre-registered scorer.
  `nowthen_common.score` and `paired_diff_ci` take `scorer` and `corpus`.
- Reference results rescored with v3.14 in `results/gpt-4.1-mini/results-v3.14.json` and `REPORT-v3.14.md`;
  `results.json` and `REPORT.md` are unchanged. `scripts/run_baselines.py --report-only` writes both.
- Tests for every correction (`tests/test_scorer_v314.py`) and for the v3.14 reference results.
- Paper 1.1: shorter text; Section 4.5 on the corrections and Table 6b; the limits of the internal pre-registration; what
  the Lifecycle score does and does not measure; BM25 with a second query; the declaration of how the corrections were found.
- `paper/analysis/robustness.py`: recomputes the checks behind the last points.
- `corpus4-pubmed/ATTRIBUTION.md`: authors, DOI and licence of every PubMed Central text.
- The paper is licensed under CC BY 4.0.
- Example of a comparison between two memory systems, mem0 and CROW 2.x, with both scorers (paper, Section 7.5): answers in
  `results/memory-systems/`, script `paper/analysis/memory_systems.py`.
- Documentation: known limits of the scorer (`docs/scoring-corrections.md`) and of the freeze (`docs/reproducibility.md`).

## 1.0.0 (December 2026)

First version.

- Three corpora streamed in two lifecycle phases: `eurlex` (147 questions), `rfc` (182), `pubmed` (144).
- Frozen deterministic scorer with document-clustered bootstrap intervals.
- `scripts/fetch_sources.py`: rebuilds each corpus from the original public sources and verifies it byte for byte.
- `scripts/run_baselines.py` and `scripts/score.py`: reference baselines and scoring.
- Reference results with `gpt-4.1-mini` (closed book, streaming BM25, oracle).
- Pre-registration and freeze records in `provenance/v3.10/`.
- The paper, *NowThen: A Document-Lifecycle Benchmark for Memory Brains*, in `paper/`.
