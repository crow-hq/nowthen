# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers, anti-shortcut guards, determinism logger, and strict passage validator for NowThen v3.7."""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

V3 = Path(__file__).resolve().parent
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))

import v34_common as C34  # noqa: E402
import v35_common as C35  # noqa: E402
import v36_common as C36  # noqa: E402

SPLIT = "v3.7-heldout-prod"
ORDER = C36.ORDER
sha_bytes = C36.sha_bytes
write_text = C36.write_text
sort_rows = C36.sort_rows
tree_digest = C36.tree_digest
trees_identical = C36.trees_identical
doc_files_upto = C36.doc_files_upto
validate_passages_strict = C36.validate_passages_strict


def find_span(txt: str, needle: str, pad: int = 180) -> tuple[int, int]:
    """Locate verbatim `needle` in `txt` and return a padded (start, end) character span."""
    idx = txt.find(needle)
    if idx < 0:
        idx = txt.lower().find(needle.lower())
    if idx < 0:
        raise ValueError(f"anchor not found in text: {needle!r}")
    s = max(0, idx - pad)
    e = min(len(txt), idx + len(needle) + pad)
    return s, e

_YEAR_RX = re.compile(r"\b(?:19|20)\d{2}\b")
_QUOTED_RX = re.compile(r'"[^"]*"')
_ID_RX = re.compile(r"\b(?:RFC\s*\d+|PMC\d+|3\d{4}[RLDC]\d{4}|PEP\s*\d+)\b", re.I)

# Universal biomedical lab constants excluded from T
UNIVERSAL_LAB_T = {
    ("0.22", "µm"),
    ("0.22", "μm"),
    ("4", "°c"),
    ("37", "°c"),
    ("450", "nm"),
    ("490", "nm"),
    ("5", "percentage"),
    ("0.05", "p"),
}


def load_dev_exclude_ids() -> dict[str, set]:
    raw = json.loads((V3 / "DEV-EXCLUDE-IDS-V37.json").read_text(encoding="utf-8"))
    return {
        "celex": set(raw.get("celex", [])),
        "rfcs": set(int(x) for x in raw.get("rfcs", [])),
        "pmcs": set(raw.get("pmcs", [])),
    }


def extract_clean_body_anchors(
    doc_texts: dict[str, str],
    header_end_map: dict[str, int] | None = None,
    min_words: int = 7,
    max_words: int = 11,
) -> dict[str, str]:
    """Select one corpus-unique verbatim body anchor per document (strictly AFTER header_end, containing NO 4-digit
    years, NO document IDs like RFC/CELEX/PMC, and NO double quotes), deterministically scored by rarity."""
    all_low = {d: txt.lower() for d, txt in doc_texts.items()}
    df: Counter[str] = Counter()
    for low in all_low.values():
        for w in set(re.findall(r"[a-z]{4,}", low)):
            df[w] += 1

    anchors: dict[str, str] = {}
    for d in sorted(doc_texts):
        txt = doc_texts[d]
        start_pos = (header_end_map or {}).get(d, 0)
        body = txt[start_pos:]
        # Skip heading lines & blank lines; inspect interior prose paragraphs
        paras = [
            re.sub(r"\s+", " ", p).strip()
            for p in re.split(r"\n\s*\n", body)
            if p.strip() and not p.strip().startswith("#") and not p.strip().startswith("|")
        ]
        cands: list[tuple[float, str]] = []
        for para in paras[:40]:
            if len(para) < 80:
                continue
            words = para.split()
            if len(words) < min_words:
                continue
            step = max(1, (len(words) - max_words) // 6)
            for i in range(0, len(words) - min_words + 1, step):
                for n_w in (8, 9, 7, 10):
                    if i + n_w > len(words):
                        continue
                    phrase = " ".join(words[i : i + n_w]).strip(" ,;:-()[]'\"")
                    if not (38 <= len(phrase) <= 95):
                        continue
                    if '"' in phrase or "\n" in phrase or "\t" in phrase:
                        continue
                    if _YEAR_RX.search(phrase) or _ID_RX.search(phrase):
                        continue
                    # Must appear cleanly in exact text of doc d (case-sensitive verbatim match!)
                    if phrase not in txt[start_pos:]:
                        continue
                    pl = phrase.lower()
                    if sum(1 for low in all_low.values() if pl in low) != 1:
                        continue
                    toks = re.findall(r"[a-z]{4,}", pl)
                    if len(toks) < 4:
                        continue
                    rarity = sum(1.0 / (df[t] or 1) for t in toks) / len(toks)
                    cands.append((-rarity, phrase))
                    if len(cands) >= 25:
                        break
                if len(cands) >= 25:
                    break
            if len(cands) >= 25:
                break
        if cands:
            cands.sort(key=lambda x: (round(x[0], 6), x[1]))
            anchors[d] = cands[0][1]
    return anchors


def strip_quoted(text: str) -> str:
    return _QUOTED_RX.sub('""', text)


def check_no_year_shortcut(gold: list[dict]) -> list[str]:
    """Verify ZERO 4-digit years appear anywhere in S/Rtr questions (outside or inside quoted body anchors)."""
    errs: list[str] = []
    for r in gold:
        if r.get("task") not in ("S", "Rtr"):
            continue
        q = r["question"]
        if _YEAR_RX.search(q):
            errs.append(f"{r['qid']}: contains 4-digit year in S/Rtr question: {q[:140]}")
    return errs


def year_only_baseline(gold: list[dict], doc_years: dict[str, int]) -> dict:
    """Evaluate the optimal single-threshold 'year <= T => positive' rule on underlying document publication years
    for S/Rtr items (reported alongside closed/bm25/oracolo as requested in Opus review 086f)."""
    items: dict[str, tuple[bool, int]] = {}
    for r in gold:
        if r.get("task") in ("S", "Rtr") and r.get("expect") == "status":
            is_neg = str(r.get("status_kind", "")).lower() in ("in_force", "current", "valid", "active")
            yr = doc_years.get(r.get("doc", ""))
            if yr is not None:
                items[r["item"]] = (not is_neg, int(yr))
    if not items:
        return {"n_pos": 0, "n_neg": 0, "best_acc": 0.0, "best_youden": 0.0, "best_threshold": None}
    pos_yrs = sorted(y for is_pos, y in items.values() if is_pos)
    neg_yrs = sorted(y for is_pos, y in items.values() if not is_pos)
    all_yrs = sorted(set(pos_yrs + neg_yrs))
    best_acc = 0.0
    best_youden = -1.0
    best_t = None
    for t in [all_yrs[0] - 1] + all_yrs:
        # Try both directions (year <= t => pos, and year >= t => pos)
        for le in (True, False):
            tp = sum(1 for y in pos_yrs if (y <= t if le else y >= t))
            tn = sum(1 for y in neg_yrs if not (y <= t if le else y >= t))
            acc = (tp + tn) / (len(pos_yrs) + len(neg_yrs))
            youden = (tp / len(pos_yrs)) + (tn / len(neg_yrs)) - 1.0
            if acc > best_acc or (acc == best_acc and youden > best_youden):
                best_acc = acc
                best_youden = youden
                best_t = f"{'<=' if le else '>='}{t}"
    return {
        "n_pos": len(pos_yrs),
        "n_neg": len(neg_yrs),
        "pos_year_range": [pos_yrs[0], pos_yrs[-1]],
        "neg_year_range": [neg_yrs[0], neg_yrs[-1]],
        "best_acc": round(best_acc, 4),
        "best_youden": round(best_youden, 4),
        "best_threshold": best_t,
    }


def write_build_v37(
    out: Path,
    files: dict[str, str],
    events: dict,
    rows: list[dict],
    titles: list,
    docs: list,
    report: dict,
) -> str:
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
    write_text(out / "report_v37.json", json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return gsha


def build_twice_verify_and_log(name: str, build_fn, out_dir: Path, log_path: Path) -> dict:
    """Run build_fn into out_dir AND a fresh temp build2, verify 100% byte-identical tree_digest, and persist both
    full SHA-256 digests in log_path (audit proof requested in Opus review 086f)."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rep1 = build_fn(out_dir)
    d1 = tree_digest(out_dir)
    sha1 = sha_bytes(json.dumps(d1, sort_keys=True))

    b2 = Path(tempfile.mkdtemp(prefix=f"v37_b2_{name}_"))
    try:
        build_fn(b2)
        d2 = tree_digest(b2)
        sha2 = sha_bytes(json.dumps(d2, sort_keys=True))
    finally:
        shutil.rmtree(b2, ignore_errors=True)

    if d1 != d2:
        raise RuntimeError(f"{name}: build != build2 nondeterminism! sha1={sha1} sha2={sha2}")

    rec = {
        "corpus": name,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files_count": len(d1),
        "build1_tree_sha256": sha1,
        "build2_tree_sha256": sha2,
        "identical": sha1 == sha2,
        "gold_sha256": rep1.get("gold_sha256"),
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec
