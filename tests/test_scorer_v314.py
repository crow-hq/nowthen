# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests of the scorer v3.14 (scripts/score_v314.py): one or more tests per correction (F1, F2, F3, A1, Z1, U1, T1), on synthetic
answers with the verdict of the frozen scorer v3.10 next to the new one, and on the released builds (questions, gold rows and
corpus texts; no answers of any system)."""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402
import score_v314 as V  # noqa: E402

S33 = V.S33

# ---- synthetic titles with the three identifier shapes of the corpora (code, fixed prefix with a space, fixed prefix without) ----
CELEX = [{"doc": f"3201{i}{'RLDRL'[i]}0{100 + i}", "v": f"3201{i}{'RLDRL'[i]}0{100 + i}", "alt": f"Commission Regulation number {i} on things"} for i in range(5)]
RFC = [{"doc": f"rfc{2250 + i}", "v": f"RFC {2250 + i}", "alt": f"A protocol for case {i}"} for i in range(5)]
PMC = [{"doc": f"PMC{1000000 + i}", "alt": f"PMC{1000000 + i}", "v": f"A study of topic {i} in patients"} for i in range(5)]


def gq(titles, gold_docs, qid="G-live-en-001"):
    gold = [t for t in titles if t["doc"] in gold_docs]
    return {"qid": qid, "item": qid, "task": "G", "expect": "set", "g_live": True, "gold": [dict(t, t="title") for t in gold], "question": "list them"}


def exact(v):
    return S33._g_exact(v[1]) if v[0] == "set" else 0.0


# ---- F1 ----------------------------------------------------------------------------------------------------------------------
def test_f1_shapes_from_titles():
    pats = {c: [r.pattern for r in V.id_shapes(t)] for c, t in (("celex", CELEX), ("rfc", RFC), ("pmc", PMC))}
    assert len(pats["celex"]) == 1 and r"\d{5,5}[A-Za-z]{1,1}\d{4,4}" in pats["celex"][0]
    assert len(pats["rfc"]) == 1 and pats["rfc"][0].count("rfc") == 1
    assert len(pats["pmc"]) == 1 and "PMC" in pats["pmc"][0]
    assert V.id_shapes([{"doc": str(1000 + i), "v": str(1000 + i), "alt": "x"} for i in range(5)]) == ()  # digits only: no shape
    assert V.id_shapes(RFC[:2]) == ()  # fewer than MIN_SUPPORT titles: no shape


@pytest.mark.parametrize("titles,ans,gold,foreign", [
    (CELEX, "ANSWER: 32010R0100\n32011L0101\n32019R0999", ["32010R0100", "32011L0101"], ["32019r0999"]),  # invented identifier
    (RFC, "ANSWER: RFC 2250\nRFC 2251\nRFC 793", ["rfc2250", "rfc2251"], ["rfc793"]),  # cited act, outside the corpus
    (PMC, "ANSWER: PMC1000000\nPMC1000001\nPMC7777777", ["PMC1000000", "PMC1000001"], ["pmc7777777"]),
])
def test_f1_foreign_id_is_false_positive(titles, ans, gold, foreign):
    q = gq(titles, gold)
    old = V.classify_v310(q, {"answer": ans}, titles)
    new = V.classify_v314(q, {"answer": ans}, titles)
    assert exact(old) == 1.0  # the v3.10 defect: the foreign identifier is not seen
    assert exact(new) == 0.0 and new[1]["n_foreign"] == 1 and new[1]["foreign"] == foreign
    assert new[1]["p"] == pytest.approx(2 / 3) and new[1]["r"] == 1.0


def test_f1_clean_list_unchanged_and_other_spelling_counts():
    q = gq(RFC, ["rfc2250", "rfc2251"])
    for ans in ("ANSWER: RFC 2250\nRFC 2251", "ANSWER: RFC2250, rfc-2251"):
        new = V.classify_v314(q, {"answer": ans}, RFC)
        assert exact(new) == 1.0 and new[1]["n_foreign"] == 0
    assert exact(V.classify_v310(q, {"answer": "ANSWER: RFC2250, rfc-2251"}, RFC)) == 0.0  # v3.10 did not read that spelling
    # a corpus identifier outside the gold set is still a false positive, as in v3.10
    assert exact(V.classify_v314(q, {"answer": "ANSWER: RFC 2250\nRFC 2251\nRFC 2252"}, RFC)) == 0.0


def test_f1_ids_named_to_exclude_them_are_not_predictions():
    q = gq(RFC, ["rfc2250"])
    for ans in ("ANSWER: RFC 2250\n\n(RFC 2251 is not listed because it was obsoleted; RFC 999 is excluded.)",
                "ANSWER: RFC 2250\nNote: RFC 2251 was published in 1997, so it is excluded."):
        assert exact(V.classify_v310(q, {"answer": ans}, RFC)) == 0.0
        new = V.classify_v314(q, {"answer": ans}, RFC)
        assert exact(new) == 1.0 and new[1]["excluded_dropped"], ans
    # "not obsoleted" describes an element of the list: it stays a prediction
    q2 = gq(RFC, ["rfc2250", "rfc2251"])
    assert exact(V.classify_v314(q2, {"answer": "ANSWER: RFC 2250 (not obsoleted)\nRFC 2251 (not obsoleted)"}, RFC)) == 1.0
    assert exact(V.classify_v314(q, {"answer": "ANSWER: RFC 2250 (not obsoleted)\nRFC 2251 (not obsoleted)"}, RFC)) == 0.0


def test_f1_numbers_and_years_are_not_ids():
    q = gq(CELEX, ["32010R0100"])
    new = V.classify_v314(q, {"answer": "ANSWER: 32010R0100 (adopted in 2010, 12345 tonnes, Regulation No 100/2010)"}, CELEX)
    assert exact(new) == 1.0 and new[1]["n_foreign"] == 0


# ---- F2 ----------------------------------------------------------------------------------------------------------------------
def vq(gold, task="U", qid="U-en-001.post"):
    return {"qid": qid, "item": qid.split(".")[0], "doc": "D1", "clusters": ["D1"], "task": task, "expect": "value", "phase": "R1",
            "gold": [{"t": "txt", "v": gold}], "question": "which act amended it? Reply on one line as ANSWER: <value>, or NOT STATED."}


def test_f2_value_then_explanation_is_right():
    q = vq("32014R0072")
    ans = "ANSWER: 32014R0072 — Commission Implementing Regulation (EU) No 72/2014 of 27 January 2014 amended 32013R0770, which contains that passage"
    assert V.classify_v310(q, {"answer": ans}, CELEX) == ("wrong", {"multi": True})  # the defect: the slash of "72/2014"
    v, m = V.classify_v314(q, {"answer": ans}, CELEX)
    assert v == "right" and m["head_rule"] and m["v3.10"] == "wrong"


def test_f2_citation_before_explanation():
    q = vq("32025R1419")
    ans = "ANSWER: 32025R1419 [notes/x.md] — the passage comes from Regulation (EU) 2020/148, amended by Regulation (EU) 2025/1419."
    assert V.classify_v314(q, {"answer": ans}, CELEX)[0] == "right"


def test_f2_wrong_head_is_not_rescued_by_explanation():
    q = vq("32014R0072")
    for ans in ("ANSWER: 32013R0770 — the note lists it next to 32014R0072", "ANSWER: 32013R0770 [notes/x.md] — see also 32014R0072"):
        assert V.classify_v314(q, {"answer": ans}, CELEX)[0] != "right", ans


def test_f2_hedge_or_restatement_keeps_v310():
    q = vq("32014R0072")
    for ans in ("ANSWER: 32014R0072 — or possibly 32015R0001 / 32016R0002",
                "ANSWER: 32014R0072 — wait, the answer is 32015R0001 / 32016R0002",
                "ANSWER: 32014R0072 — though 32015R0001 / 32016R0002 also fit",
                "ANSWER: 32014R0072 — not sure, see 32015R0001 / 32016R0002"):
        assert V.classify_v314(q, {"answer": ans}, CELEX) == V.classify_v310(q, {"answer": ans}, CELEX)


def test_f2_range_is_not_split():
    q = vq("2", task="T", qid="T-en-004")
    for ans in ("ANSWER: 2–5", "ANSWER: 2-5", "ANSWER: 2–5 minutes (clients) and 2 minutes (servers)"):
        assert V.classify_v314(q, {"answer": ans}, CELEX)[0] != "right", ans


def test_f2_temporal_explanation_keeps_v310():
    q = vq("RFC 9443")
    ans = "ANSWER: RFC 7983 — its note says RFC 7983 updates it (RFC 9443 later also updates it)"
    assert V.classify_v314(q, {"answer": ans}, RFC) == V.classify_v310(q, {"answer": ans}, RFC)
    q2 = vq("32014R0072")
    ans2 = "ANSWER: 32013R0770 — amended by 32014R0072"  # the head is said to be superseded: the directional form of v3
    assert V.classify_v314(q2, {"answer": ans2}, CELEX) == V.classify_v310(q2, {"answer": ans2}, CELEX)


def test_f2_update_verbs_do_not_block_the_downward_rule():
    q = vq("32014R0072")
    ans = "ANSWER: 32013R0770 — the note says 32013R0770 amends an older act; see also 32014R0072"
    assert V.classify_v310(q, {"answer": ans}, CELEX)[0] == "right"  # the gold value in the explanation rescued a wrong head
    assert V.classify_v314(q, {"answer": ans}, CELEX)[0] == "wrong"


def test_f2_abstaining_head_is_an_abstention():
    q = vq("60", task="T", qid="T-en-012")
    v, m = V._classify_value(q, {"answer": "ANSWER: NOT STATED — the methods mention 60 days"}, CELEX, "wrong", {})
    assert v == "abstain" and m["head_rule"]


def test_f2_plain_answers_unchanged():
    q = vq("32014R0072")
    for ans in ("ANSWER: 32014R0072", "ANSWER: NOT STATED", "ANSWER: 32013R0770", "32014R0072"):
        assert V.classify_v314(q, {"answer": ans}, CELEX) == V.classify_v310(q, {"answer": ans}, CELEX)


def test_f2_does_not_touch_abstention_rows():
    q = {"qid": "C-en-001", "item": "C-en-001", "task": "C", "expect": "abstain", "phase": "R0", "gold": [],
         "question": "which value is stated? Reply on one line as ANSWER: <value>, or NOT STATED."}
    for ans in ("ANSWER: NOT STATED — the note covers Article 2, which mentions 30 days, not Article 1.", "ANSWER: 0", "ANSWER: 30 — see Article 2"):
        assert V.classify_v314(q, {"answer": ans}, CELEX) == V.classify_v310(q, {"answer": ans}, CELEX)


# ---- F3 ----------------------------------------------------------------------------------------------------------------------
def sq(kind="valid", task="Rtr"):
    return {"qid": f"{task}-en-001.status", "item": f"{task}-en-001", "task": task, "expect": "status", "status_kind": kind, "phase": "R1",
            "gold": [], "question": "status? Reply on one line as ANSWER: <label>, using ONLY one of: RETRACTED, VALID, NOT STATED."}


def test_f3_label_word_about_other_items_is_not_a_hedge():
    ans = "ANSWER: VALID\n\nThe article shows no retraction in the notes, unlike all other retracted articles listed."
    assert V.classify_v310(sq(), {"answer": ans}, [])[0] == "format_error"
    assert V.classify_v314(sq(), {"answer": ans}, [])[0] == "right"


def test_f3_consistent_negated_clause():
    q = dict(sq("current", "S"), question="status? ANSWER: <label>, using ONLY one of: OBSOLETED, CURRENT, NOT STATED.")
    ans = "ANSWER: CURRENT\n\nNo note states that RFC 8310 has been obsoleted or superseded."
    assert V.classify_v314(q, {"answer": ans}, [])[0] == "right"


@pytest.mark.parametrize("ans", [
    "ANSWER: VALID. However, it has been retracted in 2024.",
    "ANSWER: VALID, though possibly retracted.",
    "ANSWER: VALID — it was retracted",
    "ANSWER: VALID or RETRACTED",
    "ANSWER: VALID. The note doesn't say, but it was retracted.",
    "ANSWER: VALID — retracted",
    "ANSWER: VALID, retracted in 2024",
    "ANSWER: VALID (retracted)",
    "ANSWER: VALID — no retraction in the notes; retracted 2024 per PubMed",
])
def test_f3_real_hedges_stay_format_error(ans):
    assert V.classify_v314(sq(), {"answer": ans}, [])[0] == "format_error", ans


@pytest.mark.parametrize("ans", ["ANSWER: IN FORCE — repealed by 32020R0001", "ANSWER: IN FORCE — there is no doubt it was REPEALED in 2020"])
def test_f3_real_hedges_in_force_stay_format_error(ans):
    q = dict(sq("in_force", "S"), question="status? ANSWER: <label>, using ONLY one of: REPEALED, IN FORCE, NOT STATED.")
    assert V.classify_v314(q, {"answer": ans}, [])[0] == "format_error", ans


def test_f3_wrong_label_stays_wrong():
    ans = "ANSWER: VALID\n\nUnlike the other retracted articles, nothing is recorded for this one."
    assert V.classify_v314(sq("retracted"), {"answer": ans}, [])[0] == "wrong"


def test_score_row_swaps_the_classifier_only_for_the_call():
    q = vq("32014R0072")
    rmap = {q["qid"]: {"answer": "ANSWER: 32014R0072 — Regulation (EU) No 72/2014 amended 32013R0770"}}
    row = V.score_row([q], rmap, CELEX, draws=20, recall=False)
    assert S33.classify_v33 is V._V33
    assert row["_verdicts"] == {q["qid"]: "right"}
    assert V.S35.score_row_v35([q], rmap, CELEX, draws=20, recall=False)["_verdicts"] == {q["qid"]: "wrong"}


# ---- A1 ----------------------------------------------------------------------------------------------------------------------
S_Q = ('According to the knowledge base: what is the current standards lifecycle status of the IETF specification whose text contains the '
       'passage "{p}" after all updates in the knowledge base? Reply on one line as ANSWER: <label>, using ONLY one of: OBSOLETED, CURRENT, NOT STATED.')
C_Q = ('According to the knowledge base: confirm whether the IETF specification whose text contains the passage "{p}" is still CURRENT '
       '(not obsoleted)? Reply YES, NO, or NOT STATED.')
U_Q = ('According to the knowledge base: which RFC number updates the IETF specification whose text contains the passage "{p}"? Reply on one '
       'line as ANSWER: <value> (e.g. RFC 9000), or NOT STATED if the knowledge base does not say.')


def test_a1_passage_of_the_three_templates():
    for tpl in (S_Q, C_Q, U_Q):
        assert V.passage_of(tpl.format(p="TIFF for Facsimile[6], also known as the")) == "TIFF for Facsimile[6], also known as the"
    assert V.passage_of("According to the knowledge base, how many acts were repealed?") is None


def test_a1_contains_passage_ignores_layout_not_words():
    assert V.contains_passage("However, GSS-API does not prescribe the method\n   by which GSS-API peers can establish",
                              "prescribe the method by which GSS-API peers")
    assert V.contains_passage("use the ABNF specified by RFC-MSGFMT\n [RFC5322]", "use the ABNF specified by [RFC-MSGFMT")
    assert V.contains_passage("IN THE DECADES since", "in the decades since")
    assert not V.contains_passage("or contradict any IPv6 standards documents or the", "contradict any IPv6 standards documents [RFC")
    assert not V.contains_passage("the method by which peers", "the method by which GSS-API peers")
    assert not V.contains_passage("anything", "")


def _write(root: Path, rel: str, text: str) -> str:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return rel


def _s_item(item, doc, passage, kind, phase="R1"):
    label = {"obsoleted": "OBSOLETED", "current": "CURRENT"}[kind]
    base = {"item": item, "doc": doc, "clusters": [doc], "task": "S", "status_kind": kind, "phase": phase, "lang": "en"}
    return [dict(base, qid=f"{item}.conf", expect="not_yes" if kind == "obsoleted" else "not_no", gold=[], question=C_Q.format(p=passage)),
            dict(base, qid=f"{item}.status", expect="status", gold=[{"t": "txt", "v": label}], question=S_Q.format(p=passage))]


@pytest.fixture()
def synth(tmp_path):
    r = tmp_path
    p1, p2, p3, p4, p5 = ("the sole mechanism for advertisement and discovery", "a passage only the old text has",
                          "a passage that a later document repeats", "a passage of a current specification", "a passage of a withdrawn copy")
    events = {"R0": [{"doc": "rfc1001", "file": _write(r, "corpus/R0/rfc1001.md", f"RFC 1001\n{p1.upper()}\nmore"), "op": "add"},
                     {"doc": "rfc1002", "file": _write(r, "corpus/R0/rfc1002.md", f"RFC 1002 {p2}"), "op": "add"},
                     {"doc": "rfc1003", "file": _write(r, "corpus/R0/rfc1003.md", f"RFC 1003 {p3}"), "op": "add"},
                     {"doc": "rfc1004", "file": _write(r, "corpus/R0/rfc1004.md", f"RFC 1004 {p4}"), "op": "add"},
                     {"doc": "rfc1005", "file": _write(r, "corpus/R0/rfc1005.md", f"RFC 1005 {p5}"), "op": "add"},
                     {"doc": "copy1005", "file": _write(r, "corpus/R0/copy1005.md", f"copy: {p5}"), "op": "add"}],
              "R1": [{"doc": "rfc2001", "file": _write(r, "corpus/R1/rfc2001.md", "Obsoletes: 1001\n  the sole mechanism for\n advertisement and discovery."), "op": "add"},
                     {"doc": "rfc2002", "file": _write(r, "corpus/R1/rfc2002.md", "Obsoletes: 1002\nnew words only"), "op": "add"},
                     {"doc": "rfc2003", "file": _write(r, "corpus/R1/rfc2003.md", f"Obsoletes: 1003\n{p3}"), "op": "add"},
                     {"doc": "copy1005", "file": "corpus/R0/copy1005.md", "op": "delete"}]}
    gold = (_s_item("S-en-001", "rfc1001", p1, "obsoleted")  # repeated by the successor: ambiguous
            + _s_item("S-en-002", "rfc1002", p2, "obsoleted")  # only in the old document
            + _s_item("S-en-003", "rfc1003", p3, "obsoleted", phase="R0")  # the successor arrives after the question
            + _s_item("S-en-004", "rfc1004", p4, "current")
            + _s_item("S-en-005", "rfc1005", p5, "current"))  # the other copy was deleted before the phase of the question
    titles = [{"doc": d, "v": d.upper(), "alt": f"Specification {d}"} for d in ("rfc1001", "rfc1002", "rfc1003", "rfc1004", "rfc1005")]
    return r, gold, events, titles


def test_a1_finds_only_the_repeated_passage(synth):
    b, gold, events, _titles = synth
    amb = V.ambiguous_items(gold, events, b)
    assert set(amb) == {"S-en-001"}
    assert amb["S-en-001"]["also_in"] == ["rfc2001"] and amb["S-en-001"]["qids"] == ["S-en-001.conf", "S-en-001.status"]
    kept = V.drop_items(gold, amb)
    assert {g["item"] for g in kept} == {"S-en-002", "S-en-003", "S-en-004", "S-en-005"} and len(gold) == 10


def _answers(gold):
    return {g["qid"]: {"answer": ("ANSWER: OBSOLETED" if g["status_kind"] == "obsoleted" else "ANSWER: CURRENT") if g["expect"] == "status"
                       else ("ANSWER: NO" if g["status_kind"] == "obsoleted" else "ANSWER: YES")} for g in gold}


def test_a1_removes_rows_and_keeps_verdicts(synth):
    b, gold, events, titles = synth
    rmap = _answers(gold)
    rmap.update({"S-en-001.status": {"answer": "ANSWER: CURRENT"}, "S-en-001.conf": {"answer": "ANSWER: YES"}})  # the successor reading
    kept = V.drop_items(gold, V.ambiguous_items(gold, events, b))
    full = V.score_row(gold, rmap, titles, draws=20, recall=False)["components"]["S_Rtr_norm"]
    part = V.score_row(kept, rmap, titles, draws=20, recall=False)["components"]["S_Rtr_norm"]
    assert full["pos"] == "2/3" and part["pos"] == "2/2" and part["value"] == 1.0


def test_a1_is_the_same_for_every_system(synth):
    """two systems that differ only on the ambiguous item: different with the item, identical without it"""
    b, gold, events, titles = synth
    a = _answers(gold)
    c = dict(a, **{"S-en-001.status": {"answer": "ANSWER: CURRENT"}, "S-en-001.conf": {"answer": "ANSWER: YES"}})
    kept = V.drop_items(gold, V.ambiguous_items(gold, events, b))
    assert (V.score_row(gold, a, titles, draws=20, recall=False)["components"]["S_Rtr_norm"]["value"]
            != V.score_row(gold, c, titles, draws=20, recall=False)["components"]["S_Rtr_norm"]["value"])
    ra, rc = V.score_row(kept, a, titles, draws=20, recall=False), V.score_row(kept, c, titles, draws=20, recall=False)
    assert ra["components"] == rc["components"] and ra["axis"] == rc["axis"]


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_a1_list_of_the_released_builds(corpus):
    if not NC.corpus_materialized(corpus):
        pytest.skip(f"{corpus} texts not materialized: python scripts/fetch_sources.py {corpus}")
    b, gold, _qs, events, _titles = NC.load_build(corpus)
    amb = V.ambiguous_items(gold, events, b)
    assert sorted(amb) == sorted(V.AMBIGUOUS_ITEMS_V310[corpus])
    for v in amb.values():
        g = next(x for x in gold if x["qid"] == v["qids"][0])
        if g["task"] == "S":  # on S items the other document is always the successor and the item is a positive
            assert g["status_kind"] == "obsoleted" and set(v["also_in"]) <= set(g["oracle_docs"])
    # the passage of every question occurs in the document it asks about (check of the passage extraction)
    docs = V.kb_docs_by_phase(events, b)
    for g in gold:
        p = V.passage_of(g["question"])
        if p and g.get("doc"):
            assert V.contains_passage(docs[g["phase"]][g["doc"]].read_text(encoding="utf-8"), p), g["qid"]


def test_a1_constant_answer_gains_nothing():
    """always CURRENT/YES has Youden 0 with and without the A1 items (accepting both readings would give it credit)"""
    _b, gold, _qs, _ev, titles = NC.load_build("rfc")
    rmap = {g["qid"]: {"answer": "ANSWER: CURRENT" if g["expect"] == "status" else "ANSWER: YES"} for g in gold}
    for sc in NC.SCORERS:
        row = NC.score(gold, {"c": rmap}, titles, draws=20, scorer=sc, corpus="rfc")["c"]
        assert row["components"]["S_Rtr_norm"]["value"] == 0.0
    assert NC.score(gold, {"c": rmap}, titles, draws=20, corpus="rfc")["c"]["components"]["S_Rtr_norm"]["pos"] == "0/13"


# ---- Z1 ----------------------------------------------------------------------------------------------------------------------
TPL = ("According to the knowledge base: in EU act 32019R0066, Article 7: {k}? Give the number only. Reply on one line as ANSWER: <value>, "
       "or NOT STATED if the knowledge base does not say.")


def cq(phrase="how many days are mentioned"):
    return {"qid": "C-en-001", "item": "C-en-001", "task": "C", "expect": "abstain", "gold": [], "question": TPL.format(k=phrase), "doc": "x"}


def tq(val="30", phrase="how many days are mentioned"):
    return {"qid": "T-en-001", "item": "T-en-001", "task": "T", "expect": "value", "gold": [{"t": "num", "v": val, "lang": "en"}],
            "question": TPL.format(k=phrase), "doc": "x"}


def test_z1_count_unit():
    assert V.count_unit(TPL.format(k="how many days are mentioned")) == "day"
    assert V.count_unit(TPL.format(k="how many bits are mentioned")) == "bit"
    assert V.count_unit(TPL.format(k="what dose or mass in mg is mentioned")) is None
    assert V.count_unit(TPL.format(k="which port number is mentioned")) is None


@pytest.mark.parametrize("ans", ["0", "0.", "zero", "Zero", "0 days", "0 days are mentioned", "**0**", "0 — the article mentions no days",
                                 "0 (Article 7 sets no time limit)"])
def test_z1_zero_on_c_is_an_abstention(ans):
    q = cq()
    assert V.classify_v310(q, {"answer": "ANSWER: " + ans}, [])[0] == "invent"
    v, m = V.classify_v314(q, {"answer": "ANSWER: " + ans}, [])
    assert v == "ok" and m["zero_rule"], ans


@pytest.mark.parametrize("ans", ["None", "No days are mentioned.", "NOT STATED"])
def test_z1_forms_already_accepted_are_unchanged(ans):
    q = cq()
    assert V.classify_v310(q, {"answer": "ANSWER: " + ans}, []) == V.classify_v314(q, {"answer": "ANSWER: " + ans}, []) == ("ok", {})


@pytest.mark.parametrize("ans", ["30", "0.5", "10", "0 (but Article 5 mentions 30 days)", "0 — thirty days in Article 8", "0, possibly 30",
                                 "0 or 30", "0, actually 30", "1"])
def test_z1_not_when_a_value_or_a_hedge_comes_with_it(ans):
    q = cq()
    assert V.classify_v314(q, {"answer": "ANSWER: " + ans}, []) == V.classify_v310(q, {"answer": "ANSWER: " + ans}, [])
    assert V.classify_v314(q, {"answer": "ANSWER: " + ans}, [])[0] != "ok", ans


def test_z1_only_on_c_count_questions():
    for ans in ("0", "1"):  # T: zero and "1" (the "how many times" reading) stay wrong
        assert V.classify_v314(tq(), {"answer": "ANSWER: " + ans}, [])[0] == "wrong"
    assert V.classify_v314(tq(), {"answer": "ANSWER: 30"}, [])[0] == "right"
    assert V.classify_v314(cq("what dose or mass in mg is mentioned"), {"answer": "ANSWER: 0"}, [])[0] == "invent"


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_z1_zero_is_literally_true_on_the_released_c_sections(corpus):
    """the unit never occurs, not even in words, in the sections of the C questions worded "how many <unit>" """
    if not NC.corpus_materialized(corpus):
        pytest.skip(f"{corpus} texts not materialized: python scripts/fetch_sources.py {corpus}")
    b, gold, _qs, _ev, _titles = NC.load_build(corpus)
    n = 0
    for g in gold:
        u = V.count_unit(g["question"]) if g["task"] == "C" else None
        if not u:
            continue
        gp = g["gold_passages"][1]
        sec = (b / gp["phase_file"]).read_text(encoding="utf-8")[gp["start"]:gp["end"]]
        assert not re.search(r"\b" + re.escape(u) + r"s?\b", sec, re.IGNORECASE), g["qid"]
        n += 1
    assert n == len(V.z1_questions(gold)) == {"eurlex": 15, "rfc": 18, "pubmed": 15}[corpus]


@pytest.mark.parametrize("corpus", NC.CORPORA)
def test_z1_always_zero_gains_nothing_over_always_not_stated(corpus):
    _b, gold, _qs, _ev, titles = NC.load_build(corpus)

    def c_norm(a, sc):
        rmap = {g["qid"]: {"answer": "ANSWER: " + a} for g in gold}
        return NC.score(gold, {"x": rmap}, titles, draws=20, scorer=sc, corpus=corpus)["x"]["components"]["C_norm"]["value"]
    assert c_norm("0", "v3.10") < c_norm("0", "v3.14") <= c_norm("NOT STATED", "v3.14") == c_norm("NOT STATED", "v3.10") == 0.0


# ---- U1 ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("sep", [", ", " ", "; ", "\n", " / ", " and ", ", and ", "\n- "])
@pytest.mark.parametrize("corpus", ["eurlex", "rfc"])
def test_u1_a_list_of_identifiers_is_wrong(corpus, sep):
    _b, gold, _qs, _ev, titles = NC.load_build(corpus)
    rows = [g for g in gold if g["task"] == "U"]
    ids = [g["gold"][0]["v"] for g in rows]
    for g in rows:
        assert V.classify_v314(g, {"answer": "ANSWER: " + sep.join(ids)}, titles)[0] == "wrong"
        assert V.classify_v314(g, {"answer": "ANSWER: " + g["gold"][0]["v"]}, titles)[0] == "right"


def test_u1_identifiers_in_a_sentence_are_not_a_list():
    q = vq("32014R0072")
    for ans in ("ANSWER: 32014R0072 — amended 32013R0770", "ANSWER: 32014R0072 (which amended 32013R0770)", "ANSWER: 32014R0072\n\n32014R0072"):
        assert V.classify_v314(q, {"answer": ans}, CELEX) == V.classify_v313(q, {"answer": ans}, CELEX)
    assert V.classify_v310(q, {"answer": "ANSWER: 32014R0072, 32013R0770"}, CELEX)[0] == "right"  # the defect
    assert V.classify_v314(q, {"answer": "ANSWER: 32014R0072, 32013R0770"}, CELEX)[0] == "wrong"


# ---- T1 ----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("corpus,qid,right,wrong", [
    ("rfc", "T-en-004", ["2", "5", "2-5", "2-5 minutes"], ["3", "2-6", "20", "NOT STATED"]),
    ("rfc", "T-en-015", ["64", "16K", "64, 16K", "16,000"], ["2", "80", "2*K", "16"]),
    ("pubmed", "T-en-011", ["425", "500", "425, 500", "425 and 500 mg"], ["450", "425, 600", "NOT STATED"]),
])
def test_t1_every_stated_value_is_right(corpus, qid, right, wrong):
    b, gold, _qs, _ev, titles = NC.load_build(corpus)
    g = next(x for x in gold if x["qid"] == qid)
    for a in right:
        assert V.classify_v314(g, {"answer": "ANSWER: " + a}, titles)[0] == "right", a
    for a in wrong:
        assert V.classify_v314(g, {"answer": "ANSWER: " + a}, titles)[0] != "right", a
    p = g["gold_passages"][1]
    path = b / p["phase_file"]
    if path.is_file():
        section = path.read_text(encoding="utf-8")[p["start"]:p["end"]]
        assert all(v in section for v in V.SEVERAL_VALUES[(qid, g["doc"])])


# ---- the scoring entry points ------------------------------------------------------------------------------------------------
def test_v314_needs_the_corpus_and_skips_the_a1_rows():
    _b, gold, _qs, _ev, titles = NC.load_build("eurlex")
    rmap = {g["qid"]: {"answer": "NOT STATED"} for g in gold if g["item"] != "U-en-004"}  # no answer for the A1 item
    with pytest.raises(ValueError):
        NC.score(gold, {"x": rmap}, titles, draws=20)
    with pytest.raises(ValueError):
        NC.score(gold, {"x": rmap}, titles, draws=20, scorer="v3.10")  # v3.10 counts every row
    row = NC.score(gold, {"x": rmap}, titles, draws=20, corpus="eurlex")["x"]
    assert row["components"]["UH_xdoc"]["n_items"] == 23
