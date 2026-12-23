# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers for NowThen v3.5 builders (split label v3.5-dev5).

Extends v34_common with section/paragraph-scoped C (abstention) passage localization so PubMed C items
show the actual named section & paragraph (which genuinely omit the queried figure) instead of the Abstract.
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import json
import re
import sys
from pathlib import Path

V3 = Path(__file__).resolve().parent
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))
import v34_common as C34  # noqa: E402

SPLIT = "v3.5-dev5"
ORDER = C34.ORDER
sha_bytes = C34.sha_bytes
erank = C34.erank
write_text = C34.write_text
sort_rows = C34.sort_rows
tree_digest = C34.tree_digest
trees_identical = C34.trees_identical
doc_files_upto = C34.doc_files_upto
find_span = C34.find_span
needle_matcher = C34.needle_matcher
regex_matcher = C34.regex_matcher
extract_unique_body_anchors = C34.extract_unique_body_anchors
find_cloze_span = C34.find_cloze_span
validate_passages_strict = C34.validate_passages_strict

_SEC_PARA_RX = re.compile(r'section\s+"([^"]+)"\s*,\s*paragraph\s+(\d+)', re.IGNORECASE)


def write_build(out: Path, files: dict[str, str], events: dict, rows: list[dict], titles: list, docs: list, report: dict):
    rows = sort_rows(rows)
    for rel, txt in sorted(files.items()):
        write_text(out / rel, txt)
    gold = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    pub = "".join(
        json.dumps(
            {"lang": r["lang"], "phase": r["phase"], "qid": r["qid"], "question": r["question"], "task": r["task"]},
            ensure_ascii=False,
            sort_keys=True,
        )
        + "\n"
        for r in rows
    )
    write_text(out / "gold.jsonl", gold)
    write_text(out / "questions.jsonl", pub)
    for name, obj in (("events.json", events), ("titles.json", titles), ("docs.json", docs)):
        write_text(out / name, json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    write_text(out / "deleted.json", "[]\n")
    gsha = sha_bytes(gold)
    write_text(out / "GOLD.sha256", f"{gsha}  gold.jsonl\n")
    report = dict(report, split=SPLIT, gold_sha256=gsha, questions_total=len(rows))
    write_text(out / "report_v35.json", json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return gsha


def _locate_sec_para(text: str, sec_name: str, para_num: str) -> tuple[int, int] | None:
    hm = re.search(rf"(?m)^##\s+{re.escape(sec_name)}\s*$", text, re.IGNORECASE)
    if not hm:
        return None
    nxt = re.search(r"(?m)^##\s+", text[hm.end() :])
    sec_end = (hm.end() + nxt.start()) if nxt else len(text)
    sub = text[hm.start() : sec_end]
    pm = re.search(rf"(?m)^\[{re.escape(para_num)}\]\s+", sub)
    if pm:
        p_end = sub.find("\n\n", pm.end())
        p_end = len(sub) if p_end == -1 else p_end
        # Include section heading + target paragraph cleanly
        return hm.start() + pm.start(), min(hm.start() + p_end, hm.start() + pm.start() + 1200)
    return hm.start(), min(sec_end, hm.start() + 1200)


def finalize_rows_v35(
    rows: list[dict],
    files: dict[str, str],
    events: dict,
    closed: set[str],
    distractor_notices: list[dict],
    neighbor_docs: dict[str, list[str]] | None = None,
):
    kept, dropped = C34.finalize_rows_v34(rows, files, events, closed, distractor_notices, neighbor_docs)
    # Upgrade C abstention rows that name section + paragraph (PubMed) to point to the EXACT named paragraph + title header!
    for r in kept:
        if r.get("expect") != "abstain":
            continue
        m = _SEC_PARA_RX.search(r["question"])
        if not m:
            continue
        sec_name, para_num = m.group(1), m.group(2)
        pdoc = r.get("doc")
        dfiles = doc_files_upto(events, r["phase"])
        if not pdoc or not dfiles.get(pdoc):
            continue
        rel0 = dfiles[pdoc][-1]
        txt = files[rel0]
        sp = _locate_sec_para(txt, sec_name, para_num)
        if sp:
            # Keep title header (first 260 chars) + exact named paragraph + existing neighbor distractor(s)
            nb_gps = [g for g in r.get("gold_passages", []) if g["doc"] != pdoc]
            hdr_end = min(len(txt), txt.find("\n## ") if "\n## " in txt[:500] else 260)
            new_gps = [
                {"doc": pdoc, "phase_file": rel0, "start": 0, "end": max(80, hdr_end)},
                {"doc": pdoc, "phase_file": rel0, "start": sp[0], "end": sp[1]},
            ] + nb_gps[:1]
            r["gold_passages"] = new_gps
    errs = validate_passages_strict(kept, files)
    if errs:
        raise RuntimeError(f"v35 passage validation errors: {errs[:5]}")
    return kept, dropped
