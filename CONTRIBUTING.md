<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Contributing

Thank you for helping improve NowThen.

## Reporting a problem

Open an issue with the bug report template. For a problem in the data, give the corpus and the question
id (`qid`); for a problem in the scorer, give the answer that was scored and the verdict you expected.

## Sharing results

Open an issue with the "Results of a system" template and link your answer files. Evaluate on all three
corpora following [docs/evaluation.md](docs/evaluation.md), and report the reader model, the context budget,
the scores with their intervals and the cost in calls and tokens.

## Changing the code

The benchmark is frozen. These files must stay byte-identical; the tests check those listed in the freeze manifests:

- the Python modules at the repository root (the frozen scorer v3.10 and the builder);
- the corpus builds, manifests and request logs under `heldout-eurlex/`, `corpus3-ietf-rfc/`, `corpus4-pubmed/`;
- everything under `provenance/`.

A fix to any of them belongs in a new release with its own split and freeze, not in a patch. A scoring rule
that reads the form of an answer rather than its content, or a question with two defensible answers, is
corrected in `scripts/score_v314.py` (see [docs/scoring-corrections.md](docs/scoring-corrections.md)): the rule
must apply to every system, name no system or corpus, and come with tests. Changes to `scripts/`, `tests/`,
`docs/` and the README are welcome through pull requests:

```bash
pip install -e ".[dev]"
python scripts/fetch_sources.py rfc
pytest
```

## Licence

By contributing you agree that your contribution is licensed under the AGPL-3.0-or-later, like the rest of
the project (see [LICENSE](LICENSE) and [NOTICE](NOTICE)).
