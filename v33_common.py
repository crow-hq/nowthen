# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers of the NowThen v3.3 builders (split label v3.3-dev3): deterministic writer, gold passages for a chunked oracle,
item filters (no gold string in the question, no number glued to separators, no duplicated question text), constant responders.

Nothing here reads a network or a model; every gold value comes from the raw files through the builders."""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import collections
import hashlib
import json
import re
import sys
from pathlib import Path

V3 = Path(__file__).resolve().parent
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))
import score_brain3 as S3

SPLIT = "v3.3-dev3"
ORDER = {"R0": 0, "R1": 1, "R2": 2}
NUMBER_WORDS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|hundred|"
    r"due|tre|quattro|cinque|sei|sette|otto|nove|dieci|dodici|quindici|venti|trenta)\b", re.IGNORECASE)
HOWMANY = re.compile(r"\bhow\s+many\b|\bquant[ie]\b", re.IGNORECASE)


def sha_bytes(b) -> str:
    return hashlib.sha256(b.encode("utf-8") if isinstance(b, str) else b).hexdigest()


def erank(seed: str, key: str) -> str:
    return hashlib.sha256(f"{seed}|{key}".encode()).hexdigest()


# ---- writing ---------------------------------------------------------------------------------------------------------------------
def write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sort_rows(rows):
    return sorted(rows, key=lambda r: (r["task"], r["item"], ORDER[r["phase"]], r["qid"]))


def write_build(out: Path, files: dict[str, str], events: dict, rows: list[dict], titles: list, docs: list, report: dict):
    """Write one build deterministically (LF, sorted keys). `files` maps a path relative to `out` to its text."""
    rows = sort_rows(rows)
    for rel, txt in sorted(files.items()):
        write_text(out / rel, txt)
    gold = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    pub = "".join(json.dumps({"lang": r["lang"], "phase": r["phase"], "qid": r["qid"], "question": r["question"], "task": r["task"]},
                             ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    write_text(out / "gold.jsonl", gold)
    write_text(out / "questions.jsonl", pub)
    for name, obj in (("events.json", events), ("titles.json", titles), ("docs.json", docs)):
        write_text(out / name, json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    write_text(out / "deleted.json", "[]\n")
    gsha = sha_bytes(gold)
    write_text(out / "GOLD.sha256", f"{gsha}  gold.jsonl\n")
    report = dict(report, split=SPLIT, gold_sha256=gsha, questions_total=len(rows))
    write_text(out / "report_v33.json", json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return gsha


def tree_digest(root: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = sha_bytes(p.read_bytes())
    return out


def trees_identical(a: Path, b: Path) -> tuple[bool, list[str]]:
    da, db = tree_digest(a), tree_digest(b)
    diff = sorted(set(da) ^ set(db)) + sorted(k for k in da if k in db and da[k] != db[k])
    return (not diff), diff


# ---- phase state and passages ------------------------------------------------------------------------------------------------------
def doc_files_upto(events: dict, phase: str) -> dict[str, list[str]]:
    """doc -> files in order of arrival (oldest first) up to and including `phase`."""
    out: dict[str, list[str]] = collections.defaultdict(list)
    for ph in ("R0", "R1", "R2"):
        if ORDER[ph] > ORDER[phase]:
            break
        for ev in events.get(ph, []):
            if ev["op"] in ("add", "revise"):
                out[ev["doc"]].append(ev["file"])
    return out


def _blocks(text: str):
    """(start, end) of the lines, then of the blank-line paragraphs, of a text."""
    lines, pos = [], 0
    for ln in text.split("\n"):
        lines.append((pos, pos + len(ln)))
        pos += len(ln) + 1
    paras, st = [], None
    for s, e in lines:
        if text[s:e].strip():
            st = s if st is None else st
            last = e
        elif st is not None:
            paras.append((st, last))
            st = None
    if st is not None:
        paras.append((st, last))
    return lines, paras


def find_span(text: str, matcher, para: bool = False) -> tuple[int, int] | None:
    """smallest line, else paragraph, else window of 3 lines for which `matcher(block_text)` holds; with `para`, the paragraph
    (blank-line separated block) that holds the first matching line"""
    lines, paras = _blocks(text)
    if para:
        for s, e in lines:
            if e > s and matcher(text[s:e]):
                for ps, pe in paras:
                    if ps <= s and e <= pe:
                        return ps, pe
                return s, e
    for s, e in lines:
        if e > s and matcher(text[s:e]):
            return s, e
    for s, e in paras:
        if matcher(text[s:e]):
            return s, e
    for i in range(len(lines) - 2):
        s, e = lines[i][0], lines[i + 2][1]
        if matcher(text[s:e]):
            return s, e
    return None


def gold_matcher(g: dict):
    def m(block: str) -> bool:
        if S3.any_match([g], block, S3.answer_numbers(block)):
            return True
        cb = S3.canon_dates(block)
        return cb != block and bool(S3.any_match([g], cb, S3.answer_numbers(cb)))
    return m


def needle_matcher(needle: str):
    n = re.sub(r"\s+", " ", needle).strip().lower()

    def m(block: str) -> bool:
        return n in re.sub(r"\s+", " ", block).lower()
    return m


def regex_matcher(rx: str):
    pat = re.compile(rx, re.IGNORECASE)
    return lambda block: bool(pat.search(block))


def attach_passages(rows: list[dict], files: dict[str, str], events: dict) -> list[str]:
    """Add `gold_passages` ([{doc, phase_file, start, end}]) to every row; returns the qids that could not be located.
    Rows may carry `support` (list of {doc, needle, member}) naming the text that supports the gold (status, links, sets)."""
    by_item_status = {r["item"]: r.get("support") for r in rows if r.get("expect") == "status"}
    def text_of(rel):
        return files[rel]

    unlocated = []
    for r in rows:
        r["gold_passages_kind"] = "located"
        dfiles = doc_files_upto(events, r["phase"])
        newest_first = r["task"] in ("U", "V") and r["phase"] != "R0"

        def cand_docs(r=r, newest_first=newest_first):
            ds = list(r.get("oracle_docs") or []) + ([r["doc"]] if r.get("doc") else [])
            seen, res = set(), []
            for d in (reversed(ds) if newest_first else ds):
                if d not in seen:
                    seen.add(d)
                    res.append(d)
            return res

        def locate(matcher, docs, versions_back=False, para=False, dfiles=dfiles, newest_first=newest_first):
            for d in docs:
                fl = dfiles.get(d) or []
                for rel in (reversed(fl) if (newest_first or not versions_back) else fl):
                    sp = find_span(text_of(rel), matcher, para)
                    if sp:
                        return {"doc": d, "phase_file": rel, "start": sp[0], "end": sp[1]}
            return None

        exp = r.get("expect")
        if r.pop("negative_absence", False):
            r["gold_passages"] = []
            r["gold_passages_kind"] = "negative_absence"
            r.pop("support", None)
            continue
        if exp == "abstain":
            r["gold_passages"] = []
            r["gold_passages_kind"] = "abstain_empty"
            r.pop("support", None)
            continue
        if exp in ("not_yes", "not_no") and by_item_status.get(r["item"]) is not None:
            sup = by_item_status[r["item"]]
        else:
            sup = r.get("support")
        spans = []
        if sup:
            for s in sup:
                docs = [s["doc"]] if s.get("doc") else cand_docs()
                mt = regex_matcher(s["regex"]) if s.get("regex") else needle_matcher(s["needle"])
                sp = locate(mt, docs, versions_back=True, para=bool(s.get("para")))
                spans.append(sp)
        elif exp in ("value", "set", "title"):
            for g in r["gold"]:
                if g.get("t") == "title":
                    sp = None
                    for nm in (g["v"], g.get("alt")):
                        if nm:
                            sp = locate(needle_matcher(nm), [g["doc"]] + cand_docs(), versions_back=True)
                            if sp:
                                break
                else:
                    sp = locate(gold_matcher(g), cand_docs(), versions_back=True)
                spans.append(sp)
        else:
            spans = [None]
        if not spans or any(s is None for s in spans):
            unlocated.append(r["qid"])
        r["gold_passages"] = [s for s in spans if s]
        r.pop("support", None)
    return unlocated


# ---- item filters ------------------------------------------------------------------------------------------------------------------
def gold_in_question(q: dict, closed: set[str]) -> str | None:
    """the gold value found inside the question text (closed label vocabularies excepted), or None"""
    qt = q["question"]
    qn = " " + S3.norm(qt) + " "
    for g in q.get("gold") or []:
        if g.get("t") in ("title",):
            continue
        v = str(g["v"])
        if v.upper() in closed:
            continue
        if g["t"] == "num":
            if re.search(r"(?<![\d.,])" + re.escape(v) + r"(?![\d]|[.,]\d)", qt):
                return v
        else:
            nv = S3.norm(v)
            if len(nv) >= 3 and (" " + nv + " ") in qn:
                return v
    return None


def glued_number(q: dict, passage_texts: list[str]) -> bool:
    """a numeric gold that, in its passage, is part of a longer group of digits and separators (16 from 16,382; 1 from 1.5)"""
    for g in q.get("gold") or []:
        if g.get("t") != "num":
            continue
        v = re.escape(str(g["v"]))
        for t in passage_texts:
            if re.search(v, t) and not re.search(r"(?<![\d.,])" + v + r"(?![\d]|[.,]\d)", t):
                return True
    return False


def ambiguous_howmany(q: dict, passage_texts: list[str]) -> bool:
    if not any(g.get("t") == "num" for g in q.get("gold") or []):
        return False
    if not HOWMANY.search(q["question"]):
        return False
    return any(NUMBER_WORDS.search(t) for t in passage_texts)


def duplicate_questions(rows: list[dict]) -> list[tuple[str, str]]:
    seen: dict[tuple, str] = {}
    dup = []
    for r in rows:
        k = (r["phase"], r["lang"], r["question"])
        if k in seen:
            dup.append((seen[k], r["qid"]))
        else:
            seen[k] = r["qid"]
    return dup


# ---- constant responders -------------------------------------------------------------------------------------------------------------
def constant_table(gold: list[dict], titles) -> dict:
    """Best constant answer per task for the tasks scored by value or label: every distinct gold value, every status word, 'Final'.
    Returns {task: {"best": string, "share": x, "n": n}} where share is the fraction of rows of that task a constant string gets right."""
    import score_brain33 as S33
    out = {}
    tasks = sorted({q["task"] for q in gold})
    for t in tasks:
        qs = [q for q in gold if q["task"] == t]
        cands = {"NOT STATED"}
        for q in qs:
            for g in q.get("gold") or []:
                cands.add(str(g["v"]))
        if t in ("S", "Rtr", "U", "V", "H"):
            cands |= {"Final", "FINAL", "YES", "NO", "NOT STATED", "REPEALED", "IN FORCE", "OBSOLETED", "CURRENT", "RETRACTED", "VALID",
                      "SUPERSEDED", "ACTIVE", "Accepted", "Draft", "Rejected", "Withdrawn", "Superseded", "Active", "Deferred"}
        best = (None, -1.0, 0)
        for c in sorted(cands):
            ok = 0
            for q in qs:
                v, meta = S33.classify_v33(q, {"answer": f"ANSWER: {c}"}, titles)
                ok += v in ("right", "ok") or (v == "set" and bool(meta.get("exact")))
            share = ok / len(qs)
            if share > best[1]:
                best = (c, share, len(qs))
        out[t] = {"best": best[0], "share": round(best[1], 4), "n": best[2]}
    return out


# ---- finalize: passages, filters, drop closure -----------------------------------------------------------------------------------
def _span_texts(r, files):
    return [files[g["phase_file"]][g["start"]:g["end"]] for g in r.get("gold_passages", [])]


def finalize_rows(rows: list[dict], files: dict[str, str], events: dict, closed: set[str]):
    """attach gold passages, drop items that break a filter (and what depends on them); returns (rows, stats)."""
    unlocated = set(attach_passages(rows, files, events))
    reasons: dict[str, str] = {}
    for r in rows:
        why = None
        if r["qid"] in unlocated:
            why = "passage_not_located"
        elif r.get("expect") in ("value",) and gold_in_question(r, closed):
            why = "gold_in_question"
        elif any(g.get("t") == "txt" and S3.DATE_RE.search(str(g["v"])) and not re.fullmatch(r"\d{2}/\d{2}/\d{4}", str(g["v"]))
                 for g in (r.get("gold") or []) + (r.get("invented") or [])):
            why = "value_reads_as_a_date_to_the_scorer"  # e.g. a version 0.7.11 is read as 0/7/2011 by the frozen score_brain3
        elif glued_number(r, _span_texts(r, files)):
            why = "number_glued_to_separators"
        elif ambiguous_howmany(r, _span_texts(r, files)):
            why = "howmany_with_number_words"
        if why:
            reasons[r["qid"]] = why
    for a, b in duplicate_questions(rows):
        reasons.setdefault(b, "duplicate_question_in_phase")

    def key_of(r):
        m = re.match(r"^([UH])-(\w+)-(\d+)", r["item"])
        return f"UH-{m.group(2)}-{m.group(3)}" if m else r["item"]

    dropped_items = {key_of(r) for r in rows if r["qid"] in reasons}
    changed = True
    while changed:
        changed = False
        for r in rows:
            k = key_of(r)
            if k in dropped_items:
                continue
            parents = [r.get("from"), r.get("paired_with"), r.get("paired_item")]
            twins = [r.get("twin_of")]
            if any(p and (p in dropped_items or re.sub(r"~i$", "", p) in dropped_items) for p in parents + twins):
                dropped_items.add(k)
                changed = True
        for r in rows:  # a twin whose partner is dropped: the other direction (C <-> T, EN <-> IT G_live)
            for other in rows:
                if other.get("twin_of") == r["item"] and key_of(other) in dropped_items and key_of(r) not in dropped_items:
                    dropped_items.add(key_of(r))
                    changed = True
    kept = [r for r in rows if key_of(r) not in dropped_items]
    stats = collections.Counter()
    for r in rows:
        if key_of(r) in dropped_items:
            stats[reasons.get(r["qid"], "dependent_of_dropped_item")] += 1
    return kept, dict(sorted(stats.items()))
