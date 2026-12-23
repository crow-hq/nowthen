<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Reproducibility

Everything needed to check, rebuild and re-run the benchmark is in this repository, except the RFC texts
(re-downloaded on demand) and an API key for the model baselines.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"                             # Python 3.11+, no runtime dependencies
```

## 1. Verify the release

```bash
pytest
```

The test suite checks that

- every file frozen before and after the build (`provenance/v3.10/FREEZE-V310-CODE.sha256` and
  `FREEZE-V310-HELDOUT.sha256`, 362 files) is byte-identical to its recorded digest, and that the
  pre-registration matches its digest;
- every corpus satisfies the construction invariants listed in [construction.md](construction.md);
- re-scoring the reference answers in `results/gpt-4.1-mini/` gives exactly `results.json` with the frozen
  scorer v3.10 and `results-v3.14.json` with the corrected scorer v3.14;
- each correction of the scorer v3.14 behaves as described in [scoring-corrections.md](scoring-corrections.md);
- the baseline code rebuilds, for each of the 1,419 questions of the reference run, the exact context the
  model received.

Without the RFC texts the tests that need them are skipped. After step 2 all 122 tests run.

## 2. Rebuild the corpora from the original sources

```bash
python scripts/fetch_sources.py rfc             # needed once to evaluate on rfc
python scripts/fetch_sources.py eurlex pubmed   # optional
```

For each corpus the script downloads the source documents the builder needs from EUR-Lex, rfc-editor.org
or NCBI (72–120 files, about a minute each with a pause of 0.5 s between requests), checks each against
the SHA-256 recorded when the split was collected, runs the frozen builder into a temporary directory, and
compares every output file with the frozen digests. If a publisher has changed a source file since the
freeze, the script reports it, and the comparison of the rebuilt corpus shows whether it matters. For
`rfc` it then installs the document texts into `corpus3-ietf-rfc/v310_heldout/build/corpus/`.

When this release was prepared (December 2026), all three corpora rebuilt from the live sources with
identical digests.

## 3. Re-run the baselines

```bash
export OPENROUTER_API_KEY=...
python scripts/run_baselines.py --model openai/gpt-4.1-mini --out runs/gpt-4.1-mini
```

This makes 1,419 calls. Any OpenAI-compatible endpoint works
(`--base-url`, `--api-key-env`); `--arms` and `--corpora` restrict the run, and an interrupted run resumes
where it stopped. At `temperature = 0` providers are not fully deterministic, so a new run can differ from
the reference answers on a few questions; the contexts are deterministic and the tests check them.
`--report-only` rescores an existing run, with both scorers (`results.json` and `REPORT.md` with v3.10,
`results-v3.14.json` and `REPORT-v3.14.md` with v3.14):

```bash
python scripts/run_baselines.py --report-only --out results/gpt-4.1-mini
```

## What is in the repository

| Path | Content |
|---|---|
| `README.md`, `docs/` | Documentation; logo, banner and figures in `docs/assets/`. |
| `.github/` | Continuous integration (downloads the RFC corpus and runs the tests) and issue templates. |
| `CONTRIBUTING.md`, `CHANGELOG.md`, `CITATION.cff` | Contribution rules, release notes, citation metadata. |
| `heldout-eurlex/`, `corpus3-ietf-rfc/`, `corpus4-pubmed/` | The three corpora (see [data-format.md](data-format.md)). |
| `results/gpt-4.1-mini/` | Answers of the reference baselines; scores with the frozen scorer (`results.json`, `REPORT.md`) and with the scorer v3.14 (`results-v3.14.json`, `REPORT-v3.14.md`). |
| `results/memory-systems/` | Answers of mem0, CROW 2.x and the baselines with two other readers (paper, Section 7.5); `python paper/analysis/memory_systems.py` recomputes the scores. |
| `scripts/` | Tools: `fetch_sources.py`, `run_baselines.py`, `score.py`, their shared module `nowthen_common.py`, and `score_v314.py`, the scorer v3.14. |
| `tests/` | The test suite. |
| `provenance/v3.10/` | Verbatim records of the pre-registration and of the freeze. |
| `paper/` | The paper (Markdown source and PDF), the script that typesets it, the source of every number (`SOURCES.md`) and the script that recomputes the derived numbers. |
| `DEV-EXCLUDE-IDS-V310.json` | Identifiers of every document used during development. |
| root `*.py` | The frozen scorer and builder (below). |

### Frozen code

The Python modules at the repository root are kept as they were when the split was built, so that the recorded
digests still verify. Five helper modules are not listed in the freeze manifests, so no digest covers them:
`brain_common.py`, `score_brain.py`, `score_brain32.py`, `v35_common.py` and `v36_common.py`. The manifests are internal
records without a third-party timestamp. The modules therefore keep the internal version
labels of the development process in their names and docstrings.

| Module | Role |
|---|---|
| `score_brain35.py` | **Pre-registered scorer (v3.10).** Strips bracketed citations, then delegates. `scripts/score_v314.py` wraps it with the corrections of [scoring-corrections.md](scoring-corrections.md) without changing it. |
| `score_brain34.py` | Normalises thousands separators in numeric answers. |
| `score_brain33.py` | Status and confirmation parsing, the Lifecycle components, clusters and the bootstrap. |
| `score_brain3.py`, `score_brain32.py`, `score_brain.py`, `brain_common.py` | Answer matching for values, sets and abstentions. |
| `build_v310_heldout.py` | The builder: documents, questions, gold passages, checks. |
| `v33_common.py` … `v37_common.py` | Builder helpers: anchors, unit-family rules, passage validation, deterministic writing. |
| `corpus4-pubmed/pubmed_jats.py` | JATS parser and licence check for PubMed Central. |
| `heldout-eurlex/fetch_eurlex2.py` | HTTP and SPARQL helpers for the EUR-Lex Cellar. |
| `fetch_v310_heldout.py`, `fetch_v38_heldout.py` | The scripts that selected and downloaded the split. They read SPARQL results cached during development, which are not distributed, so they document the selection rather than re-run it; `scripts/fetch_sources.py` is the supported way to re-download the sources. |

### Provenance archive

[`provenance/v3.10/`](../provenance/v3.10/) holds, unchanged, the documents written while the release was
made: the pre-registration and its digest, the amendment that motivated this split, both freeze manifests,
the build determinism log, and the original test suite. They are in Italian and use the internal name of
the split. The freeze manifests also list `validate_v310_production.py`, the original baseline runner; it is
not redistributed because it depended on machine-specific paths and an unpublished helper module.
`scripts/run_baselines.py` replaces it, and `tests/test_reference_results.py` shows that it reproduces the
original run exactly.
