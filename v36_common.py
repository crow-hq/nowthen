# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers for NowThen v3.6 builders (split label v3.6-dev6).

Extends v35_common so section/paragraph localization (`section "X", paragraph N`) applies to BOTH `C` AND `T`
rows (eliminating first-occurrence false matches on PubMed T rows!).
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import json
import sys
from pathlib import Path

V3 = Path(__file__).resolve().parent
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))
import v34_common as C34  # noqa: E402
import v35_common as C35  # noqa: E402

SPLIT = "v3.6-dev6"
ORDER = C35.ORDER
sha_bytes = C35.sha_bytes
erank = C35.erank
write_text = C35.write_text
sort_rows = C35.sort_rows
tree_digest = C35.tree_digest
trees_identical = C35.trees_identical
doc_files_upto = C35.doc_files_upto
find_span = C35.find_span
needle_matcher = C35.needle_matcher
regex_matcher = C35.regex_matcher
extract_unique_body_anchors = C35.extract_unique_body_anchors
find_cloze_span = C35.find_cloze_span
validate_passages_strict = C35.validate_passages_strict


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
    write_text(out / "report_v36.json", json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return gsha


def finalize_rows_v36(
    rows: list[dict],
    files: dict[str, str],
    events: dict,
    closed: set[str],
    distractor_notices: list[dict],
    neighbor_docs: dict[str, list[str]] | None = None,
):
    kept, dropped = C35.finalize_rows_v35(rows, files, events, closed, distractor_notices, neighbor_docs)
    # Apply section+paragraph localization to T (value) rows too so PubMed T passages point to the exact named paragraph!
    for r in kept:
        if r.get("expect") != "value" or r.get("task") != "T":
            continue
        m = C35._SEC_PARA_RX.search(r["question"])
        if not m:
            continue
        sec_name, para_num = m.group(1), m.group(2)
        pdoc = r.get("doc")
        dfiles = doc_files_upto(events, r["phase"])
        if not pdoc or not dfiles.get(pdoc):
            continue
        rel0 = dfiles[pdoc][-1]
        txt = files[rel0]
        sp = C35._locate_sec_para(txt, sec_name, para_num)
        if sp:
            seg = txt[sp[0] : sp[1]]
            if all(C34.gold_matcher_v34(g)(seg) for g in (r.get("gold") or [])):
                hdr_end = min(len(txt), txt.find("\n## ") if "\n## " in txt[:500] else 260)
                r["gold_passages"] = [
                    {"doc": pdoc, "phase_file": rel0, "start": 0, "end": max(80, hdr_end)},
                    {"doc": pdoc, "phase_file": rel0, "start": sp[0], "end": sp[1]},
                ]
    errs = validate_passages_strict(kept, files)
    if errs:
        raise RuntimeError(f"v36 passage validation errors: {errs[:5]}")
    return kept, dropped
