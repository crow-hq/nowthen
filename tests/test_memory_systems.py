# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The results of the memory systems (Section 7.5 of the paper) follow from the released answers."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "paper" / "analysis"))
import memory_systems as MS  # noqa: E402

NC = MS.NC
REF = json.loads((ROOT / "paper" / "analysis" / "memory_systems.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("reader", MS.READERS)
@pytest.mark.parametrize("scorer", ["v3.10", "v3.11", "v3.14"])
def test_pooled_scores(scorer, reader):
    st = {s: {} for s in MS.SYSTEMS}
    clusters = set()
    for c in NC.CORPORA:
        _b, gold, _qs, _ev, titles = NC.load_build(c)
        gold = gold if scorer == "v3.11" else NC.scored_gold(gold, c, scorer)
        clusters |= {f"{c}:{x}" for x in MS.S33.cluster_map(gold).values()}
        for s in MS.SYSTEMS:
            rows = MS.answers(s, reader, c)
            assert {g["qid"] for g in gold} <= set(rows)
            for comp, cells in MS.cluster_stats(gold, rows, titles, scorer, c).items():
                st[s].setdefault(comp, {}).update(cells)
    for s in MS.SYSTEMS:
        ref = REF[scorer][reader]["pooled"]["systems"][s]
        assert round(MS.axis(st[s], sorted(clusters)), 3) == ref["lifecycle"]


@pytest.mark.parametrize("scorer,table", [("v3.10", 10), ("v3.14", 11)])
def test_paper_tables(scorer, table):
    text = (ROOT / "paper" / "nowthen-paper.md").read_text(encoding="utf-8")
    block = text.split(f"**Table {table}.**")[1].split("**Table")[0]
    rows = [[x.strip().strip("*") for x in line.strip("|\n ").split("|")] for line in block.splitlines() if line.startswith("|")][2:]
    names = {"bm25": "bm25", "mem0": "mem0", "CROW 2.x": "crow-2.x", "oracle": "oracle"}
    reader = None
    for row in rows:
        reader = {"GLM": MS.READERS[0], "DeepSeek": MS.READERS[1]}.get(row[-6] if len(row) == 6 else "", reader)
        name, values = names[row[-5]], [float(x) for x in row[-4:]]
        ref = REF[scorer][reader]
        assert values == [ref["corpora"][c]["systems"][name]["lifecycle"] for c in NC.CORPORA] + [ref["pooled"]["systems"][name]["lifecycle"]]
