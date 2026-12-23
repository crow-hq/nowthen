# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The shipped reference results are reproducible.

* re-scoring results/gpt-4.1-mini/*/*.jsonl with the frozen scorer v3.10 gives exactly results/gpt-4.1-mini/results.json,
  and with the scorer v3.14 exactly results/gpt-4.1-mini/results-v3.14.json;
* the baseline code in scripts/ rebuilds, for every question, the exact context the model was shown
  (same SHA-256 as recorded in the answer rows).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402

REF = ROOT / "results" / "gpt-4.1-mini"
ARMS = ("closed", "bm25", "oracle")


@pytest.fixture(scope="module")
def reference() -> dict:
    return json.loads((REF / "results.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_rescoring_reproduces_reported_results(corpus: str, reference: dict) -> None:
    b, gold, _qs, _ev, titles = NC.load_build(corpus)
    rows = {a: NC.load_predictions(REF / a / f"{corpus}.jsonl") for a in ARMS}
    scored = NC.score(gold, rows, titles, scorer="v3.10")
    diff = NC.paired_diff_ci(gold, rows["oracle"], rows["bm25"], titles, scorer="v3.10")
    yb = json.loads((b / "report_v37.json").read_text(encoding="utf-8"))["year_only_baseline"]
    ref = reference["corpora"][corpus]
    assert json.loads(json.dumps(scored)) == ref["scored"]
    assert json.loads(json.dumps(diff)) == ref["paired_oracle_minus_bm25"]
    assert NC.acceptance(corpus, gold, scored, diff, yb) == ref["criteria"]
    assert ref["criteria"]["all"]


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_rescoring_with_v314_reproduces_reported_results(corpus: str) -> None:
    ref = json.loads((REF / "results-v3.14.json").read_text(encoding="utf-8"))["corpora"][corpus]
    b, gold, _qs, _ev, titles = NC.load_build(corpus)
    rows = {a: NC.load_predictions(REF / a / f"{corpus}.jsonl") for a in ARMS}
    scored = NC.score(gold, rows, titles, scorer="v3.14", corpus=corpus)
    diff = NC.paired_diff_ci(gold, rows["oracle"], rows["bm25"], titles, scorer="v3.14", corpus=corpus)
    yb = json.loads((b / "report_v37.json").read_text(encoding="utf-8"))["year_only_baseline"]
    assert json.loads(json.dumps(scored)) == ref["scored"]
    assert json.loads(json.dumps(diff)) == ref["paired_oracle_minus_bm25"]
    assert NC.acceptance(corpus, NC.scored_gold(gold, corpus, "v3.14"), scored, diff, yb) == ref["criteria"]
    assert ref["excluded_items"] == list(NC.excluded_items(corpus, "v3.14"))


@pytest.mark.parametrize("arm", ARMS)
@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_baseline_contexts_reproduce_recorded_hashes(corpus: str, arm: str) -> None:
    if not NC.corpus_materialized(corpus):
        pytest.skip(f"{corpus} texts not materialized: python scripts/fetch_sources.py {corpus}")
    rows = NC.load_predictions(REF / arm / f"{corpus}.jsonl")
    n = 0
    for q, _g, ph, ctx, trunc in NC.baseline_contexts(corpus, arm):
        r = rows[q["qid"]]
        assert (r["phase"], r["context_sha256"]) == (ph, NC.sha(ctx)), q["qid"]
        assert not trunc
        n += 1
    assert n == len(rows)
