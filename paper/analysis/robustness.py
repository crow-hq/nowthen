# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recompute the robustness checks of the NowThen paper (Sections 4.2, 4.5, 7.2 and 7.3) and print them as JSON.

No model is called. From the repository root, after python scripts/fetch_sources.py rfc:

    python paper/analysis/robustness.py > paper/analysis/robustness.json

Per corpus and scorer:
  u_list          a responder that lists every identifier read in R1 on U and answers NOT STATED elsewhere;
  change_blind    a reader that ignores every change of status: every document is live, whole buckets on G, T and C right;
  without_c_norm  mean of the components other than C_norm, for the reference baselines;
  status_only     S_Rtr_norm on the status question alone, for the reference baselines.
Per corpus: second_query, the questions (positive S/Rtr items and U) whose BM25 context holds the opening of the R1
document that states the change, with the query of the baseline and with a second query made of the identifier and title of
the first retrieved document plus fixed relation words.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402

LIVE = {"eurlex": "IN FORCE", "rfc": "CURRENT", "pubmed": "VALID"}
RELATION = {"eurlex": "repealed amended by", "rfc": "Obsoletes Updates", "pubmed": "Retracted Article"}
POSITIVE = ("repealed", "obsoleted", "retracted")
ARMS = ("closed", "bm25", "oracle")
DRAWS = 50  # only point estimates are used


def lifecycle(gold, answers, titles, scorer, corpus):
    rows = {q: {"qid": q, "answer": a} for q, a in answers.items()}
    return round(NC.score(gold, {"x": rows}, titles, draws=DRAWS, scorer=scorer, corpus=corpus)["x"]["axis"]["value"], 3)


def r1_identifiers(corpus, build, events):
    out = {}
    for e in events["R1"]:
        text = (build / e["file"]).read_text(encoding="utf-8")[:1500]
        found = re.findall(r"\b3\d{4}[A-Z]\d{4}\b", text) if corpus == "eurlex" else ["RFC " + re.sub(r"\D", "", e["doc"])]
        out.update(dict.fromkeys(found))
    return list(out)


def u_list(corpus, build, gold, events):
    ids = ", ".join(r1_identifiers(corpus, build, events))
    return {g["qid"]: "ANSWER: " + ids if g["task"] == "U" else "NOT STATED" for g in gold}


def change_blind(corpus, gold, by_doc):
    out = {}
    for g in gold:
        if g["qid"].endswith(".status"):
            a = "ANSWER: " + LIVE[corpus]
        elif g["qid"].endswith(".conf"):
            a = "YES"
        elif g["task"] == "G":
            a = "\n".join(by_doc[d]["v"] for d in g["clusters"])
        elif g["task"] == "T":
            a = "ANSWER: " + str(g["gold"][0]["v"])
        else:
            a = "NOT STATED"
        out[g["qid"]] = a
    return out


def second_query(corpus, build, gold, events, by_doc):
    mem = NC.Bm25Stream()
    texts = {}
    for phase in ("R0", "R1"):
        for e in events[phase]:
            texts[e["doc"]] = (build / e["file"]).read_text(encoding="utf-8")
            mem.put(e["doc"], texts[e["doc"]])
    n = first = second = 0
    for g in gold:
        if not (g["task"] == "U" or (g["qid"].endswith(".status") and g["status_kind"] in POSITIVE)):
            continue
        n += 1
        p = next(p for p in g["gold_passages"] if "/R1/" in p["phase_file"])
        opening = texts[p["doc"]][p["start"]:p["end"]].strip()[:120]
        context = mem.top(g["question"])
        first += opening in context
        top = re.search(r"^\[([^\]]+)\]$", context, re.M).group(1)
        top = top if top in by_doc else top.split("__")[-1]
        if top not in by_doc:
            continue
        name = top if corpus == "pubmed" else by_doc[top]["v"]
        query = " ".join(dict.fromkeys([name, by_doc[top]["alt"], top])) + " " + RELATION[corpus]
        second += opening in mem.top(query)
    return {"questions": n, "statement_retrieved": first, "statement_retrieved_second_query": second}


def main() -> None:
    out = {}
    for corpus in NC.CORPORA:
        build, gold, _qs, events, titles = NC.load_build(corpus)
        by_doc = {t["doc"]: t for t in titles}
        row = {"second_query": second_query(corpus, build, gold, events, by_doc)}
        for scorer in NC.SCORERS:
            r = {"change_blind": lifecycle(gold, change_blind(corpus, gold, by_doc), titles, scorer, corpus)}
            if corpus != "pubmed":
                r["u_list"] = lifecycle(gold, u_list(corpus, build, gold, events), titles, scorer, corpus)
            r["without_c_norm"], r["status_only"] = {}, {}
            for arm in ARMS:
                pred = NC.load_predictions(ROOT / "results/gpt-4.1-mini" / arm / f"{corpus}.jsonl")
                comps = NC.score(gold, {"x": pred}, titles, draws=DRAWS, scorer=scorer, corpus=corpus)["x"]["components"]
                vals = [comps[k]["value"] for k in ("UH_xdoc", "S_Rtr_norm", "G_live") if comps[k]["value"] is not None]
                r["without_c_norm"][arm] = round(sum(vals) / len(vals), 3)
                rate = {}
                for positive in (True, False):
                    items = [g for g in NC.scored_gold(gold, corpus, scorer)
                             if g["qid"].endswith(".status") and (g["status_kind"] in POSITIVE) == positive]
                    rate[positive] = sum(NC.classify(g, pred[g["qid"]], titles, scorer)[0] == "right" for g in items) / len(items)
                r["status_only"][arm] = round(rate[True] + rate[False] - 1, 3)
            row[scorer] = r
        out[corpus] = row
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
