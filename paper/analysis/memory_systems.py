# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recompute the results of the memory systems in the NowThen paper (Section 7.5) and print them as JSON.

No model is called: the script scores the released answers in results/memory-systems/<system>/<reader>/<corpus>.jsonl.
From the repository root:

    python paper/analysis/memory_systems.py > paper/analysis/memory_systems.json

Per scorer and reader:
  corpora  (v3.10 and v3.14) Lifecycle score of every system per corpus, and the paired differences between systems;
  pooled   the same with the items of the three corpora taken together, the comparison fixed before the runs, with a
           two-sided bootstrap p value, Holm-adjusted over the two readers.
"""
from __future__ import annotations

import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import nowthen_common as NC  # noqa: E402

ANSWERS = ROOT / "results" / "memory-systems"
SYSTEMS = ("closed", "bm25", "mem0", "crow-2.x", "oracle")
READERS = ("glm-5.3-flash", "deepseek-v4.1-flash")
PAIRS = (("crow-2.x", "mem0"), ("mem0", "bm25"), ("crow-2.x", "bm25"))
S33 = NC.S33


def answers(system, reader, corpus):
    return NC.load_predictions(ANSWERS / system / reader / f"{corpus}.jsonl")


def verdicts(gold, rows, titles, scorer):
    if scorer == "v3.11":  # v3.10 with F1 to F3, the scorer named in the plan of the second run
        return {g["qid"]: NC.V314.classify_v311(g, rows.get(g["qid"]), titles) for g in gold}
    return {g["qid"]: NC.classify(g, rows.get(g["qid"]), titles, scorer) for g in gold}


def cluster_stats(gold, rows, titles, scorer, corpus):
    """component -> cluster -> [right, items] (S_Rtr_norm: positives, then controls)."""
    cmap = S33.cluster_map(gold)
    verdict = verdicts(gold, rows, titles, scorer)
    right = {q: v[0] == "right" for q, v in verdict.items()}
    st = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0]))

    def add(comp, item, value, slot=0):
        cell = st[comp][f"{corpus}:{cmap[item]}"]
        cell[2 * slot] += value
        cell[2 * slot + 1] += 1

    status, tc = collections.defaultdict(list), {}
    for g in gold:
        q = g["qid"]
        if g["task"] in ("S", "Rtr"):
            status[g["item"]].append(g)
        elif g["task"] == "U":
            add("UH_xdoc", g["item"], float(right[q]))
        elif g["task"] == "G":
            add("G_live", g["item"], S33._g_exact(verdict[q][1]) if verdict[q][0] == "set" else 0.0)
        elif g["task"] in ("T", "C"):
            tc[q] = g
    cls = {q: "wrong" if v[0] == "format_error" else v[0] for q, v in verdict.items()}
    for _cl, q, s in S33.S3.units(list(tc.values()), cls, {q: v[1] for q, v in verdict.items()}, {})["C_norm"]:
        add("C_norm", tc[q]["item"], s)
    for item, qs in status.items():
        control = any(str(g.get("status_kind", "")).lower() in S33.NEG_KINDS for g in qs)
        add("S_Rtr_norm", item, float(all(right[g["qid"]] for g in qs)), 1 if control else 0)
    return st


def value(st, comp, sel):
    t = [0.0] * 4
    for cl in sel:
        cell = st[comp].get(cl)
        if cell:
            t = [a + b for a, b in zip(t, cell)]
    if comp == "S_Rtr_norm":
        return t[0] / t[1] + t[2] / t[3] - 1.0 if t[1] and t[3] else None
    return t[0] / t[1] if t[1] else None


def axis(st, sel):
    vs = [v for v in (value(st, c, sel) for c in NC.COMPONENTS) if v is not None]
    return sum(vs) / len(vs)


def interval(xs):
    xs = sorted(xs)
    return [round(xs[int(0.025 * len(xs))], 3), round(xs[int(0.975 * len(xs)) - 1], 3)]


def pooled(scorer, reader, builds):
    st = {}
    for s in SYSTEMS:
        st[s] = collections.defaultdict(dict)
        for c, (gold, titles) in builds.items():
            for comp, cells in cluster_stats(gold, answers(s, reader, c), titles, scorer, c).items():
                st[s][comp].update(cells)
    clusters = sorted({f"{c}:{x}" for c, (gold, _t) in builds.items() for x in S33.cluster_map(gold).values()})
    rg = random.Random(str(NC.S35.BOOT_SEED))
    draws = []
    for _ in range(NC.BOOT_DRAWS):
        sel = [clusters[rg.randrange(len(clusters))] for _k in clusters]
        draws.append({s: axis(st[s], sel) for s in SYSTEMS})
    out = {"clusters": len(clusters), "systems": {}, "differences": {}}
    for s in SYSTEMS:
        out["systems"][s] = {"lifecycle": round(axis(st[s], clusters), 3), "ci95": interval([d[s] for d in draws]),
                             **{k: round(value(st[s], k, clusters), 3) for k in NC.COMPONENTS}}
    for a, b in PAIRS:
        ds = [d[a] - d[b] for d in draws]
        p = min(1.0, 2 * min(sum(x <= 0 for x in ds) + 1, sum(x >= 0 for x in ds) + 1) / (len(ds) + 1))
        out["differences"][f"{a} - {b}"] = {"diff": round(axis(st[a], clusters) - axis(st[b], clusters), 3), "ci95": interval(ds), "p": p}
    return out


def main() -> None:
    raw = {}
    for c in NC.CORPORA:
        _b, gold, _qs, _ev, titles = NC.load_build(c)
        raw[c] = (gold, titles)
    res = {}
    for scorer in ("v3.10", "v3.11", "v3.14"):
        res[scorer] = {}
        builds = {c: (g if scorer == "v3.11" else NC.scored_gold(g, c, scorer), t) for c, (g, t) in raw.items()}
        for reader in READERS:
            corpora = {}
            for c, (gold, titles) in (raw.items() if scorer != "v3.11" else ()):
                rows = {s: answers(s, reader, c) for s in SYSTEMS}
                scored = NC.score(gold, rows, titles, scorer=scorer, corpus=c)
                corpora[c] = {
                    "systems": {s: {"lifecycle": round(r["axis"]["value"], 3), "ci95": [round(x, 3) for x in r["axis"]["ci95"]],
                                    "format_errors": r["format_error"]["total"],
                                    **{k: (None if v["value"] is None else round(v["value"], 3)) for k, v in r["components"].items()}}
                                for s, r in scored.items()},
                    "differences": {}}
                for a, b in PAIRS:
                    d = NC.paired_diff_ci(gold, rows[a], rows[b], titles, scorer=scorer, corpus=c)["axis"]
                    corpora[c]["differences"][f"{a} - {b}"] = {"diff": round(d["diff"], 3), "ci95": [round(x, 3) for x in d["ci95"]]}
            res[scorer][reader] = {"corpora": corpora, "pooled": pooled(scorer, reader, builds)}
        for pair in res[scorer][READERS[0]]["pooled"]["differences"]:  # Holm over the two readers
            cells = sorted((res[scorer][r]["pooled"]["differences"][pair] for r in READERS), key=lambda x: x["p"])
            cells[0]["p_holm"] = round(min(1.0, 2 * cells[0]["p"]), 4)
            cells[1]["p_holm"] = round(min(1.0, max(cells[0]["p_holm"], cells[1]["p"])), 4)
            for x in cells:
                x["p"] = round(x["p"], 4)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
