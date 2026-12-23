# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recompute the numbers of the NowThen paper that are not printed verbatim in results/gpt-4.1-mini/results.json.

Run from the repository root (the RFC texts must have been fetched with scripts/fetch_sources.py rfc):

    python paper/analysis/paper_numbers.py > paper/analysis/paper_numbers.json

It reads only released files: the corpus builds, the reference answers, the frozen scorer v3.10 (the numbers of the
pre-registered results) and the corrected scorer v3.14 (the keys "v3.14", Section 4.5 and Table 6b of the paper).
"""
from __future__ import annotations

import collections
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402

POS_KINDS = ("repealed", "obsoleted", "retracted")
YEAR_RX = re.compile(r"\b(?:19|20)\d{2}\b")


def corpus_stats(c: str) -> dict:
    b, gold, qs, ev, titles = NC.load_build(c)
    o: dict = {}
    o["documents"] = {ph: len(ev[ph]) for ph in ev}
    o["date_range"] = {ph: [min(e["date"] for e in ev[ph]), max(e["date"] for e in ev[ph])] for ph in ev}
    o["questions"] = len(qs)
    o["questions_by_phase_task"] = dict(sorted(collections.Counter(f'{q["phase"]}:{q["task"]}' for q in qs).items()))
    sizes = {ph: [len((b / e["file"]).read_text(encoding="utf-8")) for e in ev[ph]] for ph in ev}
    o["characters"] = {ph: {"total": sum(s), "median": int(statistics.median(s)), "min": min(s), "max": max(s)} for ph, s in sizes.items()}
    anchors = sorted({m.group(1) for q in qs if q["task"] in ("S", "Rtr", "U") for m in [re.search(r'passage "([^"]+)"', q["question"])] if m})
    o["anchors"] = {"distinct": len(anchors), "words_min_max": [min(len(a.split()) for a in anchors), max(len(a.split()) for a in anchors)],
                    "chars_min_max": [min(map(len, anchors)), max(map(len, anchors))], "with_year": sum(1 for a in anchors if YEAR_RX.search(a))}
    o["S_questions_with_year"] = sum(1 for q in qs if q["task"] in ("S", "Rtr") and YEAR_RX.search(q["question"]))
    o["S_items_by_kind"] = dict(collections.Counter(g["status_kind"] for g in gold if g["task"] in ("S", "Rtr") and g["qid"].endswith(".status")))
    u_gold = [g["gold"][0]["v"] for g in gold if g["task"] == "U"]
    o["U_distinct_gold_ids"] = [len(set(u_gold)), len(u_gold)]
    g_sets = [tuple(sorted(x["v"] for x in g["gold"])) for g in gold if g["task"] == "G"]
    o["G_distinct_gold_sets"] = [len(set(g_sets)), len(g_sets)]
    o["G_live_per_question_min_max"] = [min(map(len, g_sets)), max(map(len, g_sets))]
    o["T_questions_per_document_top"] = collections.Counter(g["doc"] for g in gold if g["task"] == "T").most_common(3)
    cm = NC.S33.cluster_map(gold)
    o["clusters_all_items"] = len(set(cm.values()))
    o["largest_clusters_items"] = sorted(collections.Counter(cm.values()).values(), reverse=True)[:3]
    return o


def constant_responders(c: str, scorer: str = "v3.10") -> dict:
    _b, gold, _qs, _ev, titles = NC.load_build(c)
    consts = ["NOT STATED", "YES", "NO", "ANSWER: REPEALED", "ANSWER: IN FORCE", "ANSWER: OBSOLETED", "ANSWER: CURRENT",
              "ANSWER: RETRACTED", "ANSWER: VALID", "ANSWER: 1"]
    if scorer == "v3.14":
        consts.append("ANSWER: 0")  # Z1 accepts zero on some C questions
    systems = {k: {g["qid"]: {"qid": g["qid"], "answer": k} for g in gold} for k in consts}
    # template-level constants: one fixed answer per question template
    for name, st, cf, val in (("tmpl_change_NO", "chg", "NO", "NOT STATED"), ("tmpl_active_YES", "act", "YES", "NOT STATED"),
                              ("tmpl_change_NO_num", "chg", "NO", "ANSWER: 1")):
        lab = {"eurlex": ("REPEALED", "IN FORCE"), "rfc": ("OBSOLETED", "CURRENT"), "pubmed": ("RETRACTED", "VALID")}[c]
        rows = {}
        for g in gold:
            if g["qid"].endswith(".status"):
                a = "ANSWER: " + (lab[0] if st == "chg" else lab[1])
            elif g["qid"].endswith(".conf"):
                a = cf
            else:
                a = val
            rows[g["qid"]] = {"qid": g["qid"], "answer": a}
        systems[name] = rows
    sc = NC.score(gold, systems, titles, draws=200, scorer=scorer, corpus=c)
    return {k: {"lifecycle": round(v["axis"]["value"], 4), "S_Rtr_norm": v["components"]["S_Rtr_norm"]["value"],
                "C_norm": v["components"]["C_norm"]["value"]} for k, v in sc.items()}


def bm25_evidence(c: str) -> dict:
    """For positive S/Rtr items and U questions: was the start of the R1 document that states the change
    (its first gold passage) in the BM25 context, and was the item answered right?"""
    b, gold, _qs, _ev, titles = NC.load_build(c)
    ans = NC.load_predictions(ROOT / "results" / "gpt-4.1-mini" / "bm25" / f"{c}.jsonl")
    verdict = {g["qid"]: NC.S35.classify_v35(g, ans.get(g["qid"]), titles)[0] for g in gold}
    by_item = collections.defaultdict(list)
    for g in gold:
        by_item[g["item"]].append(g)
    st = collections.Counter()
    for _q, g, _ph, ctx, _tr in NC.baseline_contexts(c, "bm25"):
        is_s = g["task"] in ("S", "Rtr") and g["qid"].endswith(".status") and g.get("status_kind") in POS_KINDS
        is_u = g["task"] == "U"
        if not (is_s or is_u):
            continue
        k = "S_pos" if is_s else "U"
        labels = set(re.findall(r"^\[([^\]]+)\]$", ctx, flags=re.M))
        r1 = [p for p in g["gold_passages"] if p["phase_file"].startswith("corpus/R1/")][0]
        text = (b / r1["phase_file"]).read_text(encoding="utf-8")
        head = text[r1["start"]:r1["end"]].strip()[:120]
        has_head = head in ctx
        ok = all(verdict[x["qid"]] == "right" for x in by_item[g["item"]]) if is_s else verdict[g["qid"]] == "right"
        st[k + ":n"] += 1
        st[k + ":R0_doc_in_context"] += g["doc"] in labels
        st[k + ":any_R1_chunk_in_context"] += r1["doc"] in labels
        st[k + ":R1_change_statement_in_context"] += has_head
        st[k + ":right"] += ok
        st[k + ":right_with_statement"] += ok and has_head
    return dict(st)


def oracle_passage_cut(c: str) -> dict:
    """Gold passages longer than the 1,600 characters at which oracle_context cuts them, and the T questions whose
    gold number occurs only after the cut."""
    b, gold, _qs, _ev, _titles = NC.load_build(c)
    ans = NC.load_predictions(ROOT / "results" / "gpt-4.1-mini" / "oracle" / f"{c}.jsonl")
    long_passages, number_cut = [], []
    for g in gold:
        for p in g.get("gold_passages") or []:
            seg = (b / p["phase_file"]).read_text(encoding="utf-8")[int(p["start"]):int(p["end"])].strip()
            if len(seg) <= 1600:
                continue
            long_passages.append({"qid": g["qid"], "chars": len(seg)})
            if g["task"] == "T" and g.get("gold"):
                v = str(g["gold"][0]["v"])
                m = re.search(r"(?<![0-9])" + re.escape(v) + r"(?![0-9])", seg)
                if m is None or m.start() >= 1600:
                    number_cut.append({"qid": g["qid"], "gold": v, "first_at": m.start() if m else None,
                                       "oracle_answer": (ans.get(g["qid"]) or {}).get("answer")})
    return {"passages_over_1600": len(long_passages), "long_passages": long_passages, "T_gold_number_after_cut": number_cut}


def u_ids_cited_in_r0(c: str) -> dict:
    """U answers (identifiers of amending acts or updating RFCs) that are also cited in some R0 text."""
    b, gold, _qs, events, _titles = NC.load_build(c)
    r0 = {ev["doc"]: (b / ev["file"]).read_text(encoding="utf-8") for ev in events.get("R0", [])}
    hits = []
    for g in gold:
        if g["task"] != "U":
            continue
        for x in g.get("gold") or []:
            v = str(x.get("v", ""))
            num = re.sub(r"\D", "", v) if v.upper().startswith("RFC") else v
            rx = re.compile(r"RFC\s?" + num + r"(?![0-9])") if v.upper().startswith("RFC") else re.compile(re.escape(v))
            docs = [d for d, t in r0.items() if rx.search(t)]
            if docs:
                hits.append({"qid": g["qid"], "answer": v, "asked_doc": g["doc"], "cited_in": docs})
    return {"n": len(hits), "items": hits}


def v314_effects(c: str) -> dict:
    """What the corrected scorer v3.14 changes on this corpus: the A1 items (with a check that each anchor occurs character
    for character only in its own document, as the builder required), the reference answers on those items, and the verdicts
    that the other corrections change on the reference answers."""
    b, gold, _qs, events, titles = NC.load_build(c)
    amb = NC.V314.ambiguous_items(gold, events, b)
    texts = {ev["doc"]: (b / ev["file"]).read_text(encoding="utf-8") for ph in events.values() for ev in ph}
    items = {it: {"task": v["task"], "doc": v["doc"], "also_in": v["also_in"], "passage": v["passage"],
                  "verbatim_elsewhere": [d for d, t in texts.items() if d != v["doc"] and v["passage"] in t]} for it, v in sorted(amb.items())}
    out: dict = {"excluded_items": items, "excluded_rows": sum(1 for g in gold if g["item"] in amb), "reference_on_excluded": {},
                 "verdicts_changed_on_kept_rows": {}, "z1_questions": len(NC.V314.z1_questions(gold))}
    for arm in ("closed", "bm25", "oracle"):
        ans = NC.load_predictions(ROOT / "results" / "gpt-4.1-mini" / arm / f"{c}.jsonl")
        by_item = collections.defaultdict(list)
        for g in gold:
            if g["item"] in amb:
                by_item[g["item"]].append(g)
        right = sorted(it for it, rows in by_item.items() if all(NC.classify(g, ans.get(g["qid"]), titles, "v3.10")[0] == "right" for g in rows))
        status = collections.Counter(re.sub(r"^ANSWER:\s*", "", str((ans.get(g["qid"]) or {}).get("answer", "")).strip()).split("\n")[0].strip()
                                     for g in gold if g["item"] in amb and g["qid"].endswith(".status"))
        out["reference_on_excluded"][arm] = {"items_right_v3_10": right, "status_answers": dict(sorted(status.items()))}
        changed = []
        for g in gold:
            if g["item"] in amb:
                continue
            v10 = NC.classify(g, ans.get(g["qid"]), titles, "v3.10")[0]
            v13 = NC.classify(g, ans.get(g["qid"]), titles, "v3.14")[0]
            if v10 != v13:
                changed.append({"qid": g["qid"], "v3.10": v10, "v3.14": v13})
        out["verdicts_changed_on_kept_rows"][arm] = changed
    out["constant_responders"] = constant_responders(c, "v3.14")
    return out


def usage() -> dict:
    out = {}
    for arm in ("closed", "bm25", "oracle"):
        calls = pt = ct = 0
        for c in NC.CORPORA:
            for r in NC.read_jsonl(ROOT / "results" / "gpt-4.1-mini" / arm / f"{c}.jsonl"):
                calls += 1
                pt += r["prompt_tokens"]
                ct += r["completion_tokens"]
        out[arm] = {"calls": calls, "prompt_tokens": pt, "completion_tokens": ct, "prompt_tokens_per_call": round(pt / calls)}
    return out


def main() -> None:
    dev = json.loads((ROOT / "DEV-EXCLUDE-IDS-V310.json").read_text(encoding="utf-8"))
    res = {"dev_exclude_counts": {k: len(v) for k, v in dev.items()}, "usage": usage(), "corpora": {}}
    for c in NC.CORPORA:
        res["corpora"][c] = {"stats": corpus_stats(c), "constant_responders": constant_responders(c), "bm25_evidence": bm25_evidence(c),
                            "oracle_passage_cut": oracle_passage_cut(c), "u_ids_cited_in_r0": u_ids_cited_in_r0(c),
                            "v3.14": v314_effects(c)}
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
