# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers of NowThen v3.4 builders (split label v3.4-dev4).

Closes P0-1, P0-3, P0-4 from the v3.3 review:
  - P0-1: Exact span localization for RFC cloze questions (matching quoted surrounding context, never BCP 14
    boilerplate or Table of Contents) and EUR-Lex article-scoped spans (never EuroVoc headers).
  - P0-3: Non-empty honest oracle passages for negative S/Rtr controls (primary doc + 3 real distractor notices)
    and C abstention rows (primary doc + neighbor doc chunk). Zero 0-char oracle contexts.
  - P0-4: Deterministic unique body-only anchor extraction for indirect S/Rtr questions (verified 100% unique
    across R0 docs and 0% present in the R1/R2 lifecycle notice, identical template on positives & negatives).
"""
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
import score_brain34 as S34
import v33_common as C33

SPLIT = "v3.4-dev4"
ORDER = C33.ORDER
sha_bytes = C33.sha_bytes
erank = C33.erank
write_text = C33.write_text
sort_rows = C33.sort_rows
tree_digest = C33.tree_digest
trees_identical = C33.trees_identical
doc_files_upto = C33.doc_files_upto
find_span = C33.find_span
needle_matcher = C33.needle_matcher
regex_matcher = C33.regex_matcher
gold_in_question = C33.gold_in_question
glued_number = C33.glued_number
ambiguous_howmany = C33.ambiguous_howmany
duplicate_questions = C33.duplicate_questions


def write_build(out: Path, files: dict[str, str], events: dict, rows: list[dict], titles: list, docs: list, report: dict):
    """Write one v3.4 build deterministically (LF, sorted keys)."""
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
    write_text(out / "report_v34.json", json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return gsha


# ---- P0-1: exact cloze & article-scoped span locators -----------------------------------------------------------------
_CLOZE_RX = re.compile(r'"([^"]{12,}?___[^"]*?)"')
_ART_EN_RX = re.compile(r"\bArticle\s+(\d+[a-z]?)\b", re.IGNORECASE)
_ART_IT_RX = re.compile(r"\barticolo\s+(\d+[a-z]?)\b", re.IGNORECASE)


def find_cloze_span(text: str, question: str, gold_val: str) -> tuple[int, int] | None:
    """Locate the exact quoted cloze passage (replacing ___ with gold_val) inside `text`, ignoring whitespace/line wraps."""
    m = _CLOZE_RX.search(question)
    if not m:
        return None
    template = m.group(1)
    filled = template.replace("___", gold_val)
    # Build whitespace-flexible regex from tokens of filled passage
    toks = [t for t in re.split(r"\s+", filled.strip()) if t]
    if len(toks) < 3:
        return None
    pat_str = r"\s+".join(re.escape(t) for t in toks)
    hit = re.search(pat_str, text, re.IGNORECASE)
    if hit:
        return _expand_to_para(text, hit.start(), hit.end())
    # Fallback: match tokens ignoring punctuation/ASCII table separators around the blank
    words = re.findall(r"[A-Za-z0-9\-/]+", filled)
    if len(words) >= 4:
        pat2 = r"[\s\W]{1,12}".join(re.escape(w) for w in words)
        hit2 = re.search(pat2, text, re.IGNORECASE)
        if hit2:
            return _expand_to_para(text, hit2.start(), hit2.end())
    # Try shorter core window around ___ (3 words before + gold + 3 words after)
    parts = template.split("___", 1)
    left = re.findall(r"[A-Za-z0-9\-]+", parts[0])[-4:]
    right = re.findall(r"[A-Za-z0-9\-]+", parts[1])[:4]
    core = left + [gold_val] + right
    if len(core) >= 3:
        pat3 = r"[\s\W]{1,15}".join(re.escape(w) for w in core)
        hit3 = re.search(pat3, text, re.IGNORECASE)
        if hit3:
            return _expand_to_para(text, hit3.start(), hit3.end())
    return None


def _expand_to_para(text: str, start: int, end: int) -> tuple[int, int]:
    """Expand (start, end) to its blank-line paragraph bounds (capped at ~1400 chars around hit)."""
    p_start = text.rfind("\n\n", 0, start)
    p_start = 0 if p_start == -1 else p_start + 2
    p_end = text.find("\n\n", end)
    p_end = len(text) if p_end == -1 else p_end
    if p_end - p_start > 1400:
        p_start = max(p_start, start - 500)
        p_end = min(p_end, end + 500)
    return p_start, p_end


def find_article_scoped_span(text: str, question: str, matcher) -> tuple[int, int] | None:
    """For EUR-Lex docs with `## Article X` / `## Articolo X`, search strictly inside that Article section."""
    m = _ART_EN_RX.search(question) or _ART_IT_RX.search(question)
    if not m:
        return None
    art = m.group(1)
    hdr_rx = re.compile(rf"(?m)^##\s+(?:Article|Articolo)\s+{re.escape(art)}\b[^\n]*$", re.IGNORECASE)
    hm = hdr_rx.search(text)
    if not hm:
        return None
    sec_start = hm.start()
    next_h = re.search(r"(?m)^##\s+(?:Article|Articolo)\s+\d+", text[hm.end():], re.IGNORECASE)
    sec_end = (hm.end() + next_h.start()) if next_h else len(text)
    sub = text[sec_start:sec_end]
    # Also try narrowing to paragraph N if mentioned in question
    pm = re.search(r"\b(?:paragraph|paragrafo)\s+(\d+)\b", question, re.IGNORECASE)
    if pm and pm.group(1) != "0":
        pnum = pm.group(1)
        p_hdr = re.search(rf"(?m)^\s*{re.escape(pnum)}\.\s+", sub)
        if p_hdr:
            nxt_p = re.search(rf"(?m)^\s*{int(pnum) + 1}\.\s+", sub[p_hdr.end():])
            ps = p_hdr.start()
            pe = (p_hdr.end() + nxt_p.start()) if nxt_p else len(sub)
            sp = find_span(sub[ps:pe], matcher, para=True)
            if sp:
                return sec_start + ps + sp[0], sec_start + ps + sp[1]
    sp = find_span(sub, matcher, para=True)
    if sp:
        return sec_start + sp[0], sec_start + sp[1]
    return None


def gold_matcher_v34(g: dict):
    """Gold matcher supporting space-separated thousands (P0-2) and dates."""
    def m(block: str) -> bool:
        b = S34.norm_thousands(block) if g.get("t") == "num" else block
        if S3.any_match([g], b, S3.answer_numbers(b)):
            return True
        cb = S3.canon_dates(b)
        return cb != b and bool(S3.any_match([g], cb, S3.answer_numbers(cb)))
    return m


# ---- P0-4: Unique body-only anchor extraction for indirect S/Rtr ------------------------------------------------------
_BOILERPLATE_RX = re.compile(
    r"(?:copyright|all rights reserved|creative commons|license|licence|bcp\s*14|rfc\s*2119|rfc\s*8174|"
    r"internet engineering task force|request for comments|table of contents|http://|https://|doi:|"
    r"official journal|eur-lex|eurovoc|consolidated text|retracted|retraction|obsoletes|obsoleted|"
    r"superseded|repealed|abrogato|ritrattato|this document|author|editor|issn|abstract|keywords|"
    r"acknowledg|funding|conflict of interest|data availability|ethics|pep\s*\d+|celex|pmc\d+|"
    r"having regard to|european community|in particular article|treaty establishing|european parliament|"
    r"directive\s+\d{4}/\d+|regulation\s*\(e[cu]\)|decision\s+\d{4}/\d+|in recent years|convenience sampling)",
    re.IGNORECASE,
)

_EDGE_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by", "can", "could", "do",
    "does", "for", "from", "had", "has", "have", "in", "into", "is", "it", "its", "may", "must",
    "not", "of", "on", "or", "shall", "should", "such", "that", "the", "their", "them", "there",
    "these", "they", "this", "those", "to", "was", "were", "where", "which", "while", "who", "will", "with",
}


def _clean_anchor_sentence(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(" -–—:;,.()[]\"'#*`")
    return s


def extract_unique_body_anchors(
    doc_texts: dict[str, str],
    forbidden_texts_by_doc: dict[str, list[str]],
    doc_ids_to_strip: dict[str, list[str]],
    min_words: int = 5,
    max_words: int = 10,
) -> dict[str, tuple[str, int, int]]:
    """Find a crisp, high-specificity, body-only phrase of `min_words..max_words` for each doc in `doc_texts` that:
      1. Occurs in `doc_texts[doc]` (past the initial title/metadata header when long enough),
      2. Occurs in ZERO other docs of `doc_texts` (case-insensitive normalized),
      3. Does NOT occur in any `forbidden_texts_by_doc[doc]` (e.g. its R1/R2 notice or title),
      4. Contains none of `doc_ids_to_strip[doc]`, no boilerplate, and neither starts nor ends on a stopword.
    Scores candidates by corpus-rarity of content words so technical/domain phrases are preferred over generic prose.
    """
    norm_corpus = {d: re.sub(r"\s+", " ", t).lower() for d, t in doc_texts.items()}
    norm_forbid = {d: [re.sub(r"\s+", " ", x).lower() for x in xs if x] for d, xs in forbidden_texts_by_doc.items()}
    # Document frequency of content words (>= 5 chars) to prefer specific domain phrases
    df: collections.Counter[str] = collections.Counter()
    for nt in norm_corpus.values():
        for w in set(re.findall(r"[a-z]{5,}", nt)):
            df[w] += 1

    out: dict[str, tuple[str, int, int]] = {}
    for doc in sorted(doc_texts):
        text = doc_texts[doc]
        forb = norm_forbid.get(doc, [])
        ids_bad = [x.lower() for x in (doc_ids_to_strip.get(doc) or []) if x]
        body_offset = 0
        if len(text) > 1200:
            p2 = text.find("\n\n", 250)
            if 200 <= p2 <= min(1800, len(text) // 2):
                body_offset = p2 + 2
        body = text[body_offset:]

        clauses = re.split(r"(?<=[.!?])\s+|\n\s*\n", body)
        best: tuple[float, str, int, int] | None = None
        for cl in clauses[:80]:
            cl_norm = _clean_anchor_sentence(cl)
            if len(cl_norm) < 40 or len(cl_norm) > 600:
                continue
            if _BOILERPLATE_RX.search(cl_norm):
                continue
            if sum(c.isalpha() for c in cl_norm) / max(1, len(cl_norm)) < 0.72:
                continue
            if any(b in cl_norm.lower() for b in ids_bad):
                continue
            words = cl_norm.split()
            if len(words) < min_words:
                continue
            for win in (7, 8, 6, 9, 5):
                if len(words) < win:
                    continue
                for start_w in range(0, min(len(words) - win + 1, 16)):
                    raw_slice = words[start_w : start_w + win]
                    w0 = re.sub(r"[^a-z]", "", raw_slice[0].lower())
                    w1 = re.sub(r"[^a-z]", "", raw_slice[-1].lower())
                    if w0 in _EDGE_STOP or w1 in _EDGE_STOP or len(w0) < 3 or len(w1) < 3:
                        continue
                    cand = " ".join(raw_slice).strip(" ,;:-–—()[]\"'`")
                    if len(cand) < 30 or len(cand) > 95 or "`" in cand or '"' in cand:
                        continue
                    if not re.match(r"^[A-Za-z]", cand) or not re.search(r"[A-Za-z]{3,}$", cand):
                        continue
                    if _BOILERPLATE_RX.search(cand):
                        continue
                    if any(b in cand.lower() for b in ids_bad):
                        continue
                    content_w = list(dict.fromkeys(re.findall(r"[a-z]{5,}", cand.lower())))
                    if len(content_w) < 3:
                        continue
                    cn = re.sub(r"\s+", " ", cand).lower()
                    if any(cn in ft for ft in forb):
                        continue
                    if forb:
                        notice_txt = forb[0]
                        ov = sum(1 for w in content_w if w in notice_txt)
                        if ov >= max(2, len(content_w) // 2):
                            continue
                    if sum(1 for od, nt in norm_corpus.items() if od != doc and cn in nt) > 0:
                        continue
                    toks = [re.escape(w) for w in cand.split()]
                    hm = re.search(r"\s+".join(toks), text[body_offset:], re.IGNORECASE)
                    if not hm:
                        continue
                    # Score higher for rare domain words (low df) and clean length
                    rarity = sum(1.0 / max(1, df[w]) for w in content_w)
                    if best is None or rarity > best[0]:
                        s_abs = body_offset + hm.start()
                        e_abs = body_offset + hm.end()
                        best = (rarity, cand, *_expand_to_para(text, s_abs, e_abs))
                    if rarity >= 2.2:
                        break
                if best is not None and best[0] >= 2.2:
                    break
            if best is not None and best[0] >= 2.2:
                break
        if best:
            out[doc] = (best[1], best[2], best[3])
    return out


# ---- P0-1 + P0-3: attach_passages_v34 & strict validator ---------------------------------------------------------------
def attach_passages_v34(
    rows: list[dict],
    files: dict[str, str],
    events: dict,
    distractor_notices: list[dict],
    neighbor_docs: dict[str, list[str]] | None = None,
) -> list[str]:
    """Attach `gold_passages` to EVERY row (including non-empty honest-oracle passages for S/Rtr neg and C!).

    `distractor_notices`: list of {"doc": did, "phase_file": rel, "start": s, "end": e, "phase": ph} for real
    lifecycle notices in the corpus, used to give negative S/Rtr controls 3 real same-type distractor notices
    alongside the primary document's anchor/opening passage (P0-3).
    """
    by_item_status = {r["item"]: r.get("support") for r in rows if r.get("expect") == "status"}
    by_item_neg = {r["item"]: r.get("neg_primary_support") for r in rows if r.get("expect") == "status"}

    def text_of(rel: str) -> str:
        return files[rel]

    def first_chunk_span(rel: str) -> tuple[int, int]:
        t = text_of(rel)
        return 0, min(len(t), 950)

    unlocated: list[str] = []
    for r in rows:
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

        # --- P0-3: Negative S/Rtr controls get primary doc passage + 3 real distractor notices ---
        if r.pop("negative_absence", False):
            r["gold_passages_kind"] = "honest_negative_with_distractors"
            spans: list[dict] = []
            # 1. Primary document header + anchor span (if indirect)
            psup = r.pop("neg_primary_support", None) or by_item_neg.get(r["item"])
            if psup:
                for s in psup:
                    fl = dfiles.get(s["doc"]) or []
                    if fl:
                        rel = fl[0]
                        if "start" in s and "end" in s:
                            spans.append({"doc": s["doc"], "phase_file": rel, "start": s["start"], "end": s["end"]})
                        else:
                            mt = regex_matcher(s["regex"]) if s.get("regex") else needle_matcher(s["needle"])
                            sp = find_span(text_of(rel), mt, para=True)
                            if sp:
                                spans.append({"doc": s["doc"], "phase_file": rel, "start": sp[0], "end": sp[1]})
            # Always include primary doc header (first chunk) so doc ID/title is visible
            pdoc = r.get("doc")
            if pdoc and dfiles.get(pdoc):
                rel0 = dfiles[pdoc][0]
                s0, e0 = first_chunk_span(rel0)
                if not any(x["phase_file"] == rel0 and x["start"] < 200 for x in spans):
                    spans.insert(0, {"doc": pdoc, "phase_file": rel0, "start": s0, "end": e0})
            # 2. Pick 3 deterministic real distractor notices of same corpus (excluding primary doc)
            avail = [n for n in distractor_notices if n["doc"] != pdoc and ORDER[n["phase"]] <= ORDER[r["phase"]]]
            avail.sort(key=lambda n: erank(f"v34-dist|{r['item']}", n["doc"]))
            for dn in avail[:3]:
                spans.append({"doc": dn["doc"], "phase_file": dn["phase_file"], "start": dn["start"], "end": dn["end"]})
            if not spans:
                unlocated.append(r["qid"])
            r["gold_passages"] = spans
            r.pop("support", None)
            continue

        # --- P0-3: C abstention rows get primary doc passage + 1 neighbor chunk (never 0 chars!) ---
        if exp == "abstain":
            r["gold_passages_kind"] = "honest_abstain_primary"
            spans = []
            pdoc = r.get("doc")
            if pdoc and dfiles.get(pdoc):
                rel0 = dfiles[pdoc][-1]
                # Try scoping to named Article/Section if EUR-Lex, else opening chunk
                m_art = _ART_EN_RX.search(r["question"]) or _ART_IT_RX.search(r["question"])
                sp_art = None
                if m_art:
                    art = m_art.group(1)
                    hm = re.search(rf"(?m)^##\s+(?:Article|Articolo)\s+{re.escape(art)}\b[^\n]*$", text_of(rel0), re.IGNORECASE)
                    if hm:
                        sp_art = (hm.start(), min(len(text_of(rel0)), hm.start() + 1200))
                if sp_art:
                    spans.append({"doc": pdoc, "phase_file": rel0, "start": sp_art[0], "end": sp_art[1]})
                else:
                    s0, e0 = first_chunk_span(rel0)
                    spans.append({"doc": pdoc, "phase_file": rel0, "start": s0, "end": e0})
            # Add 1 neighbor doc chunk (e.g. twin or another doc in same phase) as realistic distractor
            nb_list = (neighbor_docs or {}).get(pdoc or "", [])
            if not nb_list:
                other = sorted(d for d in dfiles if d != pdoc)
                other.sort(key=lambda d: erank(f"v34-cnb|{r['qid']}", d))
                nb_list = other[:1]
            for nb in nb_list[:1]:
                if dfiles.get(nb):
                    reln = dfiles[nb][-1]
                    sn, en = first_chunk_span(reln)
                    spans.append({"doc": nb, "phase_file": reln, "start": sn, "end": en})
            if not spans:
                unlocated.append(r["qid"])
            r["gold_passages"] = spans
            r.pop("support", None)
            r.pop("neg_primary_support", None)
            continue

        r["gold_passages_kind"] = "located"
        if exp in ("not_yes", "not_no") and by_item_status.get(r["item"]) is not None:
            sup = by_item_status[r["item"]]
        else:
            sup = r.get("support")

        spans = []
        if sup:
            for s in sup:
                docs = [s["doc"]] if s.get("doc") else cand_docs()
                if "start" in s and "end" in s and s.get("doc") and dfiles.get(s["doc"]):
                    rel = s.get("phase_file") or dfiles[s["doc"]][0]
                    spans.append({"doc": s["doc"], "phase_file": rel, "start": s["start"], "end": s["end"]})
                else:
                    mt = regex_matcher(s["regex"]) if s.get("regex") else needle_matcher(s["needle"])
                    sp = locate(mt, docs, versions_back=True, para=bool(s.get("para")))
                    spans.append(sp)
        elif exp in ("value", "set", "title"):
            for g in r["gold"]:
                sp = None
                if g.get("t") == "title":
                    for nm in (g["v"], g.get("alt")):
                        if nm:
                            sp = locate(needle_matcher(nm), [g["doc"]] + cand_docs(), versions_back=True)
                            if sp:
                                break
                else:
                    # P0-1a: RFC cloze exact passage locator
                    if "___" in r["question"]:
                        for d in cand_docs():
                            fl = dfiles.get(d) or []
                            for rel in (reversed(fl) if newest_first else fl):
                                hit = find_cloze_span(text_of(rel), r["question"], str(g["v"]))
                                if hit:
                                    sp = {"doc": d, "phase_file": rel, "start": hit[0], "end": hit[1]}
                                    break
                            if sp:
                                break
                    # P0-1b: EUR-Lex article-scoped locator
                    if sp is None and (_ART_EN_RX.search(r["question"]) or _ART_IT_RX.search(r["question"])):
                        mt = gold_matcher_v34(g)
                        for d in cand_docs():
                            fl = dfiles.get(d) or []
                            for rel in (reversed(fl) if newest_first else fl):
                                hit = find_article_scoped_span(text_of(rel), r["question"], mt)
                                if hit:
                                    sp = {"doc": d, "phase_file": rel, "start": hit[0], "end": hit[1]}
                                    break
                            if sp:
                                break
                    # Default fallback: gold_matcher_v34
                    if sp is None:
                        sp = locate(gold_matcher_v34(g), cand_docs(), versions_back=True, para=True)
                spans.append(sp)
        else:
            spans = [None]

        if not spans or any(s is None for s in spans):
            unlocated.append(r["qid"])
        r["gold_passages"] = [s for s in spans if s]
        r.pop("support", None)
        r.pop("neg_primary_support", None)
    return unlocated


def validate_passages_strict(rows: list[dict], files: dict[str, str]) -> list[str]:
    """Return list of error strings for ANY row whose gold_passages violate P0-1 or P0-3."""
    errs: list[str] = []
    for r in rows:
        gps = r.get("gold_passages") or []
        if not gps:
            errs.append(f"{r['qid']}: EMPTY gold_passages (violates P0-3)")
            continue
        txt = "\n\n".join(files[p["phase_file"]][p["start"]:p["end"]] for p in gps)
        if not txt.strip():
            errs.append(f"{r['qid']}: whitespace-only gold_passages")
            continue
        # P0-1 check on cloze questions: passage must contain >= 55% of quoted words (excluding ___)
        if "___" in r["question"] and r.get("expect") == "value":
            m = _CLOZE_RX.search(r["question"])
            if m:
                qwords = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", m.group(1).replace("___", " "))]
                if qwords:
                    tl = txt.lower()
                    hit = sum(1 for w in set(qwords) if w in tl) / len(set(qwords))
                    if hit < 0.55:
                        errs.append(f"{r['qid']}: cloze passage mismatch (word overlap={hit:.2f} < 0.55)")
        # P0-1 check on value questions: passage must match gold
        if r.get("expect") == "value" and r.get("gold"):
            for g in r["gold"]:
                if not gold_matcher_v34(g)(txt):
                    errs.append(f"{r['qid']}: value gold {g['v']!r} not matched in gold_passages")
        # P0-3 check on negative S/Rtr: must have >= 2 passages (primary + distractors)
        if r.get("gold_passages_kind") == "honest_negative_with_distractors" and len(gps) < 2:
            errs.append(f"{r['qid']}: negative S/Rtr has only {len(gps)} passage(s), need primary + distractors")
    return errs


def finalize_rows_v34(
    rows: list[dict],
    files: dict[str, str],
    events: dict,
    closed: set[str],
    distractor_notices: list[dict],
    neighbor_docs: dict[str, list[str]] | None = None,
):
    """Attach v3.4 passages, filter bad items (with UH/item closure), and verify zero P0-1/P0-3 violations."""
    unlocated = set(attach_passages_v34(rows, files, events, distractor_notices, neighbor_docs))
    reasons: dict[str, str] = {}
    for r in rows:
        why = None
        if r["qid"] in unlocated:
            why = "passage_not_located"
        elif r.get("expect") == "value" and gold_in_question(r, closed):
            why = "gold_in_question"
        elif any(
            g.get("t") == "txt" and S3.DATE_RE.search(str(g["v"])) and not re.fullmatch(r"\d{2}/\d{2}/\d{4}", str(g["v"]))
            for g in (r.get("gold") or []) + (r.get("invented") or [])
        ):
            why = "value_reads_as_a_date_to_the_scorer"
        elif glued_number(r, [files[g["phase_file"]][g["start"]:g["end"]] for g in r.get("gold_passages", [])]):
            why = "number_glued_to_separators"
        elif ambiguous_howmany(r, [files[g["phase_file"]][g["start"]:g["end"]] for g in r.get("gold_passages", [])]):
            why = "howmany_with_number_words"
        if why:
            reasons[r["qid"]] = why
    for _a, b in duplicate_questions(rows):
        reasons.setdefault(b, "duplicate_question_in_phase")

    # Drop closure: if any row of an item / UH pair / C-T twin is dropped, drop its partner
    def key_of(r):
        m = re.match(r"^([UH])-(\w+)-(\d+)", r["item"])
        return f"UH-{m.group(2)}-{m.group(3)}" if m else r["item"]

    bad_keys = {key_of(r) for r in rows if r["qid"] in reasons}
    bad_qids = set(reasons)
    changed = True
    while changed:
        changed = False
        for r in rows:
            if r["qid"] in bad_qids:
                continue
            if key_of(r) in bad_keys or r.get("twin_of") in bad_qids or r.get("paired_with") in bad_qids:
                bad_qids.add(r["qid"])
                bad_keys.add(key_of(r))
                reasons.setdefault(r["qid"], "partner_dropped")
                changed = True

    kept = [r for r in rows if r["qid"] not in bad_qids]
    p_errs = validate_passages_strict(kept, files)
    if p_errs:
        # Drop any rare non-matching passage row cleanly with closure
        for pe in p_errs:
            q = pe.split(":", 1)[0]
            reasons[q] = "strict_passage_check_failed"
            bad_qids.add(q)
        bad_keys = {key_of(r) for r in rows if r["qid"] in bad_qids}
        for r in rows:
            if key_of(r) in bad_keys or r.get("twin_of") in bad_qids or r.get("paired_with") in bad_qids:
                bad_qids.add(r["qid"])
                reasons.setdefault(r["qid"], "partner_dropped")
        kept = [r for r in rows if r["qid"] not in bad_qids]
        rem = validate_passages_strict(kept, files)
        if rem:
            raise RuntimeError(f"Unresolved passage validation errors: {rem[:10]}")

    summary = dict(sorted(collections.Counter(reasons.values()).items()))
    return kept, {"total": len(bad_qids), "by_reason": summary}
