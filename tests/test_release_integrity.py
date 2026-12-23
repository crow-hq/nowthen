# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integrity of the NowThen release.

* every frozen file listed in provenance/v3.10/FREEZE-*.sha256 is byte-identical to its frozen digest;
* the pre-registration digest matches the document;
* the corpus builds satisfy the construction invariants that make the Lifecycle score hard to game.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402

import build_v310_heldout as B310  # noqa: E402  (frozen)
import score_brain35 as S35  # noqa: E402  (frozen)
import v33_common as C33  # noqa: E402  (frozen)
import v37_common as C37  # noqa: E402  (frozen)

PROV = ROOT / "provenance" / "v3.10"
# Files that were frozen at the repository root and now live in the provenance archive.
RELOCATED = {
    "PREREG-V310-PRODUCTION.md": PROV / "PREREG-V310-PRODUCTION.md",
    "PREREG-V310-PRODUCTION.sha256": PROV / "PREREG-V310-PRODUCTION.sha256",
    "EMENDAMENTO-V310.md": PROV / "EMENDAMENTO-V310.md",
    "FREEZE-V310-CODE.sha256": PROV / "FREEZE-V310-CODE.sha256",
    "BUILD-DETERMINISM-V310-HELDOUT.log": PROV / "BUILD-DETERMINISM-V310-HELDOUT.log",
    "tests/test_v310_heldout_builds.py": PROV / "tests" / "test_v310_heldout_builds.py",
}
# The original model runner is not redistributed (machine-specific paths); scripts/run_baselines.py replaces it
# and tests/test_reference_results.py shows that it reproduces the original run exactly.
NOT_REDISTRIBUTED = {"validate_v310_production.py"}
RFC_TEXTS = "corpus3-ietf-rfc/v310_heldout/build/corpus/"


def _frozen(manifest: str) -> list[tuple[str, str]]:
    raw = (PROV / manifest).read_bytes()
    assert b"\r" not in raw, f"{manifest} must use LF line endings"
    return [tuple(line.split(None, 1)) for line in raw.decode("utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("manifest", ["FREEZE-V310-CODE.sha256", "FREEZE-V310-HELDOUT.sha256"])
def test_frozen_files_are_byte_identical(manifest: str) -> None:
    skipped_rfc = 0
    for digest, rel in _frozen(manifest):
        rel = rel.strip().lstrip("*")
        if rel in NOT_REDISTRIBUTED:
            continue
        path = RELOCATED.get(rel, ROOT / rel)
        if rel.startswith(RFC_TEXTS) and not path.exists():
            skipped_rfc += 1
            continue
        assert path.exists(), f"{manifest}: missing {rel}"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"{manifest}: {rel} differs from the frozen digest"
    if skipped_rfc and manifest.startswith("FREEZE-V310-HELDOUT"):
        assert skipped_rfc == 120, "the RFC texts are either all materialized or all absent"


def test_frozen_scorer_digests() -> None:
    assert hashlib.sha256((ROOT / "score_brain3.py").read_bytes()).hexdigest().startswith("46b2b1fe")
    assert hashlib.sha256((ROOT / "score_brain35.py").read_bytes()).hexdigest().startswith("bb11ad8b")


def test_preregistration_digest() -> None:
    recorded = (PROV / "PREREG-V310-PRODUCTION.sha256").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256((PROV / "PREREG-V310-PRODUCTION.md").read_bytes()).hexdigest() == recorded


def test_build_determinism_log() -> None:
    det = NC.read_jsonl(PROV / "BUILD-DETERMINISM-V310-HELDOUT.log")
    assert {r["corpus"] for r in det} == set(NC.CORPORA)
    assert all(r["identical"] and r["build1_tree_sha256"] == r["build2_tree_sha256"] for r in det)


SPECS = {
    "eurlex": {k: (ex, fam, forb) for k, ex, fam, forb in B310.EURLEX_QTY_SPECS},
    "rfc": {k: (ex, fam, forb) for k, ex, fam, forb in B310.RFC_QTY_SPECS},
    "pubmed": {k: (ex, fam, forb) for k, ex, fam, forb in B310.PUBMED_QTY_SPECS},
}


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_corpus_invariants(corpus: str) -> None:
    if not NC.corpus_materialized(corpus):
        pytest.skip(f"{corpus} texts not materialized: python scripts/fetch_sources.py {corpus}")
    b = NC.BUILDS[corpus]
    gold = NC.read_jsonl(b / "gold.jsonl")
    titles = json.loads((b / "titles.json").read_text(encoding="utf-8"))
    docs = json.loads((b / "docs.json").read_text(encoding="utf-8"))
    rep = json.loads((b / "report_v37.json").read_text(encoding="utf-8"))
    files = {p.relative_to(b).as_posix(): p.read_text(encoding="utf-8") for p in sorted((b / "corpus").rglob("*")) if p.is_file()}
    m = json.loads((b.parent / "manifest_v310_heldout.json").read_text(encoding="utf-8"))

    # 1. Disjoint from every development split, in R0 and in R1.
    excl = json.loads((ROOT / "DEV-EXCLUDE-IDS-V310.json").read_text(encoding="utf-8"))
    if corpus == "eurlex":
        ids = {d["celex"] for d in docs} | {x["rep_celex"] for x in m["repealed"]} | {x["amd_celex"] for x in m["amended"]}
        assert not ids & set(excl["celex"])
    elif corpus == "rfc":
        ids = ({int(d["rfc"]) for d in docs} | {int(x["obsoleted_by"]) for x in m["obsoleted"]}
               | {int(x["updated_by"]) for x in m["updated"]})
        assert not ids & {int(x) for x in excl["rfcs"]}
    else:
        ids = {d["pmcid"] for d in docs} | {x["notice_pmcid"] for x in m["retracted"]}
        assert not ids & set(excl["pmcs"])

    # 2. Answerable (T) and unanswerable (C) quantity questions are exactly balanced.
    n_t = sum(1 for g in gold if g["task"] == "T")
    n_c = sum(1 for g in gold if g["task"] == "C")
    assert n_t == n_c >= 15

    # 3. Every question has gold passages that match the text, and the oracle context is never truncated.
    assert all(g.get("gold_passages") for g in gold)
    assert not C37.validate_passages_strict(gold, files)
    for g in gold:
        assert sum(gp["end"] - gp["start"] + 24 for gp in g["gold_passages"]) <= 5600, g["qid"]

    # 4. T: the section heading is in the passage and the unit family occurs exactly once;
    #    C: the unit family never occurs in the target section.
    for g in gold:
        if g["task"] not in ("T", "C"):
            continue
        gp = g["gold_passages"][1]
        seg = files[gp["phase_file"]][gp["start"]:gp["end"]]
        ex_rx, fam_rx, forb_rx = SPECS[corpus][g["qty_kind"]]
        if g["task"] == "T":
            combined = "\n".join(files[p["phase_file"]][p["start"]:p["end"]] for p in g["gold_passages"])
            mm = re.search(r'section "([^"]+)"|"(Section [^"]+)"|(Article \d+[a-z]?):', g["question"])
            if mm:
                assert next(x for x in mm.groups() if x) in combined, g["qid"]
            assert len(ex_rx.findall(seg)) == 1 and len(fam_rx.findall(seg)) == 1, g["qid"]
        else:
            assert not forb_rx.search(seg), g["qid"]

    # 5. No publication year in status questions; the year alone does not predict the status.
    assert not C37.check_no_year_shortcut(gold)
    assert rep["year_only_baseline"]["best_acc"] <= 0.62

    # 6. A perfect (cited) responder scores 1.0 with no format errors; clusters are not degenerate.
    perfect = {}
    for g in gold:
        exp = g.get("expect")
        ans = {"abstain": "NOT STATED [x]", "not_yes": "NO [x]", "not_no": "YES [x]"}.get(exp)
        if ans is None:
            ans = "\n".join(f"{x['v']} [x]" for x in g["gold"]) if exp == "set" else f"ANSWER: {g['gold'][0]['v']} [x]"
        perfect[g["qid"]] = {"answer": ans}
    res = S35.score_brain_v35(gold, {"p": perfect}, titles, draws=25)["rows"]["p"]
    assert res["axis"]["value"] == 1.0 and res["format_error"]["total"] == 0
    for comp in ("S_Rtr_norm", "UH_xdoc", "C_norm"):
        if res["components"][comp]["n_items"]:
            assert res["components"][comp]["n_clusters"] >= 15
    assert res["components"]["G_live"]["n_clusters"] >= 8

    # 7. Constant responders cannot score above zero.
    if corpus in ("eurlex", "rfc"):
        assert C33.constant_table(gold, titles)["U"]["share"] <= 0.15
    ns = S35.score_brain_v35(gold, {"ns": {g["qid"]: {"answer": "NOT STATED"} for g in gold}}, titles, draws=25)["rows"]["ns"]
    assert ns["components"]["C_norm"]["value"] == 0.0 and ns["axis"]["value"] <= 0.0
    for const in ("REPEALED", "IN FORCE", "OBSOLETED", "CURRENT", "RETRACTED", "VALID", "NOT STATED", "YES", "NO"):
        rmap = {g["qid"]: {"answer": f"ANSWER: {const}"} for g in gold}
        assert S35.score_brain_v35(gold, {"c": rmap}, titles, draws=25)["rows"]["c"]["components"]["S_Rtr_norm"]["value"] <= 0.0
