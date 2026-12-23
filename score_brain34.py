# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""NowThen v3.4 Brain-Category scorer (split label v3.4-dev4).

Imports the frozen `score_brain3` (read-only) and `score_brain33` (read-only) and adds EMENDAMENTO-V34:
  - P0-2 wrapper: normalizes thousand-grouped digit runs separated by ASCII space, NBSP (U+00A0),
    thin space (U+2009), or narrow NBSP (U+202F) (e.g. "5 538 000" -> "5538000", "EUR 143 000" -> "EUR 143000")
    before delegating non-status/non-conf value/recall rows to `score_brain3.classify`, without modifying
    `score_brain3.py`. Does NOT collapse dates ("30 12 2025"), years + numbers ("2025 123"), or 2-digit groups ("12 34").
  - Inherits all v3.3 rules: citation-tolerant closed-label `.status`, symmetric `.conf`, explicit `format_error`,
    `ValueError` on missing gold rows, `UH_revised` kept outside Lifecycle axis, document-clustered bootstrap.
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import argparse
import collections
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import score_brain3 as S3
import score_brain32 as S32
import score_brain33 as S33

SPEC = "NowThen-v3.4-Brain"
BOOT_DRAWS = S33.BOOT_DRAWS
BOOT_SEED = S33.BOOT_SEED

# Match 1-3 leading digits followed by one or more space-like + exact 3-digit groups, not embedded in longer digit runs.
# Examples:
#   "5 538 000" -> "5538000"
#   "EUR 143 000" -> "EUR 143000"
#   "100\u2009000" -> "100000"
#   "30 12 2025" -> unchanged
#   "2025 123" -> unchanged (4 leading digits)
#   "12 34" -> unchanged
_THOUSANDS_SPACE_RX = re.compile(r"(?<!\d)(\d{1,3})((?:[ \u00a0\u2009\u202f]\d{3})+)(?!\d)")
_SPACE_SEP_RX = re.compile(r"[ \u00a0\u2009\u202f]+")


def norm_thousands(text: str) -> str:
    """Collapse ASCII/NBSP/thin-space thousand separators inside digit runs."""
    return _THOUSANDS_SPACE_RX.sub(lambda m: m.group(1) + _SPACE_SEP_RX.sub("", m.group(2)), text)


def _needs_thousands_norm(q: dict) -> bool:
    if q.get("expect") in ("status", "not_yes", "not_no", "conflict"):
        return False
    if any(g.get("t") == "num" for g in (q.get("gold") or [])):
        return True
    if any(g.get("t") == "num" for g in (q.get("invented") or [])):
        return True
    return False


def _wrap_rec(q: dict, rec: dict | None) -> dict | None:
    if rec is None or not _needs_thousands_norm(q):
        return rec
    ans = rec.get("answer")
    if ans is None:
        return rec
    normed = norm_thousands(str(ans))
    if normed == ans:
        return rec
    out = dict(rec)
    out["answer"] = normed
    return out


def classify_v34(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """NowThen v3.4 per-row classifier (v3.3 + P0-2 thousand-space normalization wrapper)."""
    wrec = _wrap_rec(q, rec)
    return S33.classify_v33(q, wrec, titles)


def score_row_v34(gold: list[dict], rmap: dict[str, dict], titles, draws: int = BOOT_DRAWS, recall: bool = True) -> dict:
    """Score one system on a gold list using v3.4 rules (same cluster bootstrap & structure as v3.3)."""
    gmap = {q["qid"]: q for q in gold}
    wrapped_rmap = {qid: _wrap_rec(gmap[qid], rec) if qid in gmap else rec for qid, rec in rmap.items()}
    out = S33.score_row_v33(gold, wrapped_rmap, titles, draws=draws, recall=recall)
    return out


def score_brain_v34(gold: list[dict], rows: dict[str, dict[str, dict]], titles, allow_missing=None, draws: int = BOOT_DRAWS) -> dict:
    """rows: system -> {qid: record}. Missing undeclared gold qids raise ValueError."""
    allow = set(allow_missing or [])
    out = {"spec": SPEC, "allow_missing": sorted(allow), "rows": {}}
    for rname, rmap in rows.items():
        missing = [q["qid"] for q in gold if q["qid"] not in rmap]
        undeclared = [x for x in missing if x not in allow]
        if undeclared:
            raise ValueError(
                f"system {rname!r}: no answer row for {len(undeclared)} gold qids: "
                f"{undeclared[:20]}{' ...' if len(undeclared) > 20 else ''}"
            )
        sub = [q for q in gold if q["qid"] not in allow]
        row = score_row_v34(sub, rmap, titles, draws)
        row["missing_declared"] = sorted(x for x in missing if x in allow)
        row.pop("_verdicts", None)
        out["rows"][rname] = row
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--allow-missing", help="file with one qid per line (a declared subset)")
    ap.add_argument("--out")
    a = ap.parse_args()
    with open(os.path.join(a.build, "gold.jsonl"), encoding="utf-8") as f:
        gold = [json.loads(x) for x in f if x.strip()]
    with open(os.path.join(a.build, "titles.json"), encoding="utf-8") as f:
        titles = json.load(f)
    allow = []
    if a.allow_missing:
        with open(a.allow_missing, encoding="utf-8") as f:
            allow = [x.strip() for x in f if x.strip()]
    res = score_brain_v34(gold, S3.load_rows(a.answers), titles, allow)
    s = json.dumps(res, indent=2, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
