# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""NowThen v3.6 Brain-Category scorer (split label v3.6-prod-candidate).

Wraps `score_brain34` (which wraps `score_brain33` and frozen `score_brain3`, all read-only) and adds one
fairness fix discovered when auditing real CROW outputs on GitHub v3.5:
  - Citation stripping on value/abstain rows (`[folder/note.md]`, `[doc_id]`, etc.): `score_brain33` already
    stripped `[...]` citations on `.status` and `.conf`, but `score_brain3.classify` did not strip them on
    `U`/`H`/`T`/`C`/`A2`/`R`/`X`, so citing a note path containing digits (e.g. `[.../pep-690-lazy-imports.md]`)
    falsely failed exact value answers like `ANSWER: 3.12 [...]`. Stripping `[...]` citation brackets (outside
    set-valued questions where brackets are not titles) fixes this fairly for every citing memory system.
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import score_brain3 as S3  # noqa: E402
import score_brain33 as S33  # noqa: E402
import score_brain34 as S34  # noqa: E402

SPEC = "NowThen-v3.6-Brain"
BOOT_DRAWS = S34.BOOT_DRAWS
BOOT_SEED = S34.BOOT_SEED

# Strip trailing or inline markdown/note citations like `[folder/note.md]`, `[doc_id]`, `[1]` on value/abstain rows.
_CITE_BRACKET_RX = re.compile(r"\s*\[[^\]]{1,240}\]")


def strip_citations(text: str) -> str:
    """Remove `[...]` citation tags while preserving surrounding answer text."""
    return _CITE_BRACKET_RX.sub("", text).strip()


def _wrap_rec_v35(q: dict, rec: dict | None) -> dict | None:
    if rec is None:
        return None
    ans = rec.get("answer")
    if ans is None:
        return rec
    exp = q.get("expect")
    s = str(ans)
    # Strip `[...]` citation brackets on value/abstain/set rows (`.status`/`.conf` already handle CITE_RX in S33)
    if exp in ("value", "abstain", "title", "set"):
        s = strip_citations(s)
    # Apply v3.4 thousand-space normalization on numeric value rows
    if S34._needs_thousands_norm(q):
        s = S34.norm_thousands(s)
    if s == ans:
        return rec
    out = dict(rec)
    out["answer"] = s
    return out


def classify_v35(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """NowThen v3.6 per-row classifier (v3.4 + `[...]` citation stripping on value/abstain/set rows)."""
    wrec = _wrap_rec_v35(q, rec)
    return S33.classify_v33(q, wrec, titles)


def score_row_v35(gold: list[dict], rmap: dict[str, dict], titles, draws: int = BOOT_DRAWS, recall: bool = True) -> dict:
    gmap = {q["qid"]: q for q in gold}
    wrapped = {qid: _wrap_rec_v35(gmap[qid], rec) if qid in gmap else rec for qid, rec in rmap.items()}
    return S33.score_row_v33(gold, wrapped, titles, draws=draws, recall=recall)


def score_brain_v35(gold: list[dict], rows: dict[str, dict[str, dict]], titles, allow_missing=None, draws: int = BOOT_DRAWS) -> dict:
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
        row = score_row_v35(sub, rmap, titles, draws)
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
    res = score_brain_v35(gold, S3.load_rows(a.answers), titles, allow)
    s = json.dumps(res, indent=2, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
