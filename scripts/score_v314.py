# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""NowThen scorer v3.14: the pre-registered scorer v3.10 (score_brain35.py, frozen and unchanged) with seven corrections.

Every correction applies to every system in the same way: no rule names a system or a corpus, and each one reads only the
answer, the question, the gold rows, titles.json and the corpus texts. docs/scoring-corrections.md explains each one with
examples; tests/test_scorer_v314.py has a test for each rule, with the v3.10 verdict next to the new one.

Verdict corrections (v3.11):
  F1  G lists. An identifier with the shape of the corpus identifiers that is not a corpus document (invented, or an act
      cited inside a document) is a false positive. An identifier written in another spelling ("RFC2259" for "RFC 2259")
      counts as that document. Identifiers named in a clause that excludes them ("RFC 9499 is not listed because ...") are
      not predictions.
  F2  Value answers. "ANSWER: <value> — <explanation>" is judged on the value at its head when the explanation neither
      restates nor hedges the answer. Before, a slash or an "or" in the explanation ("Regulation (EU) No 72/2014") made a
      right answer "multi". The rule works both ways: a wrong head stays wrong when the explanation names the gold value.
  F3  Status answers. A lower-case label word used attributively for other documents ("unlike all other retracted
      articles") is not a hedge.
Dataset correction (v3.12):
  A1  An item whose question identifies its document by a quoted passage that also occurs, word for word, in another
      document of the knowledge base at the phase of the question has two defensible answers. The whole item (all its
      rows) is left out of the score.
Verdict correction (v3.13):
  Z1  On C questions worded "how many <unit> are mentioned", an answer that says zero ("0", "0 days") is a correct
      abstention, like "None", which v3.10 already accepted.
Verdict corrections (v3.14):
  U1  A U answer names one document. An answer that lists several identifiers is wrong, also when one of them is right.
  T1  Three T sections state more than one value of the unit. Every value stated there is right, alone or with the others.
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import collections
import functools
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import score_brain35 as S35  # noqa: E402  (frozen scorer v3.10)

S33, S3 = S35.S33, S35.S3

SPEC = "NowThen-v3.14"
VERSION = "v3.14"
PHASES = ("R0", "R1")
_V33 = S33.classify_v33  # the v3.10 classifier, taken at import: score_row swaps S33.classify_v33 for the length of a call


def classify_v310(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """The verdict of the frozen scorer v3.10 (score_brain35.classify_v35), independent of the swap done by score_row."""
    return _V33(q, S35._wrap_rec_v35(q, rec), titles)


# ---- F1: corpus identifiers and foreign identifiers in G lists ---------------------------------------------------------------
_RUN_RX = re.compile(r"[A-Za-z]+|\d+")
_IDLIKE_RX = re.compile(r"^[A-Za-z0-9]+(?:[ \-][A-Za-z0-9]+)?$")
MIN_SUPPORT = 3  # a shape counts when at least this many corpus titles use it
MIN_DIGITS = 3  # and when it has at least this many digits (not "a1", "v2")


def canon_id(s: str) -> str:
    """Comparison key of an identifier: lower case, letters and digits only ("RFC 2259" and "rfc2259" give "rfc2259")."""
    return re.sub(r"[^0-9a-z]", "", str(s).casefold())


def _id_forms(ti: dict):
    for k in ("doc", "v", "alt"):
        s = str(ti.get(k) or "").strip()
        if s and len(s) <= 24 and _IDLIKE_RX.match(s) and any(ch.isdigit() for ch in s) and any(ch.isalpha() for ch in s):
            yield s


def _key_of_titles(titles) -> tuple:
    return tuple(sorted((str(t.get("doc")), str(t.get("v")), str(t.get("alt"))) for t in titles))


@functools.lru_cache(maxsize=32)
def _shapes_cached(key: tuple):
    groups = collections.defaultdict(list)
    for doc, v, alt in key:
        seen = set()
        for s in _id_forms({"doc": doc, "v": v, "alt": alt}):
            runs = _RUN_RX.findall(s)
            sig = tuple("D" if r.isdigit() else "L" for r in runs)
            if (sig, canon_id(s)) in seen:
                continue
            seen.add((sig, canon_id(s)))
            seps = [bool(re.search(re.escape(runs[i]) + r"[ \-]" + re.escape(runs[i + 1]), s)) for i in range(len(runs) - 1)]
            groups[sig].append((runs, seps, doc))
    out = []
    for sig, lst in groups.items():
        if len({d for _r, _s, d in lst}) < MIN_SUPPORT or "L" not in sig or "D" not in sig:
            continue
        literal_any = False
        parts = []
        for i, kind in enumerate(sig):
            vals = [r[i] for r, _s, _d in lst]
            if kind == "L":
                lows = {x.casefold() for x in vals}
                if len(lows) == 1:
                    parts.append(("L", re.escape(vals[0]), True))
                    literal_any = True
                else:
                    lo, hi = min(map(len, vals)), max(map(len, vals))
                    parts.append(("L", f"[A-Za-z]{{{lo},{hi}}}", False))
            else:
                lo, hi = min(map(len, vals)), max(map(len, vals))
                parts.append(("D", (lo, hi), False))
        if sum(p[1][1] for p in parts if p[0] == "D") < MIN_DIGITS:
            continue
        rx = ""
        for i, (kind, pat, lit) in enumerate(parts):
            if kind == "D":
                lo, hi = pat
                rx += rf"\d{{1,{hi + 1}}}" if literal_any else rf"\d{{{lo},{hi}}}"
            else:
                rx += pat
            if i < len(parts) - 1:
                sep_seen = any(s[i] for _r, s, _d in lst)
                boundary = (kind == "L") != (parts[i + 1][0] == "L")
                if sep_seen or (boundary and (lit or parts[i + 1][2])):
                    rx += r"[ \-]?"
        out.append(re.compile(r"(?<![A-Za-z0-9])" + rx + r"(?![A-Za-z0-9])", re.IGNORECASE))
    return tuple(out)


def id_shapes(titles) -> tuple:
    """Regular expressions for the identifier shapes of the corpus, derived from titles.json."""
    return _shapes_cached(_key_of_titles(titles))


@functools.lru_cache(maxsize=32)
def _canon_map_cached(key: tuple) -> dict:
    out = {}
    for doc, v, alt in key:
        for s in _id_forms({"doc": doc, "v": v, "alt": alt}):
            out.setdefault(canon_id(s), doc)
    return out


def titles_and_ids(ans: str, titles):
    """Return (corpus documents named, keys of foreign identifiers). Titles are matched first, as titles_in of v3
    does (same order, same text removed); then identifiers with a corpus shape are read in the text that remains."""
    t = " " + S3.norm(ans) + " "
    pred = set()
    for ti in sorted(titles, key=lambda x: -len(S3.norm(x["alt"]))):
        for nm in (ti["v"], ti["alt"]):
            n = S3.norm(nm)
            if n and (" " + n + " ") in t:
                pred.add(ti["doc"])
                t = t.replace(" " + n + " ", " ")
                break
    cmap = _canon_map_cached(_key_of_titles(titles))
    foreign = set()
    for rx in id_shapes(titles):
        for m in rx.finditer(t):
            k = canon_id(m.group(0))
            if k in cmap:
                pred.add(cmap[k])
            else:
                foreign.add(k)
    return pred, foreign


EXCL_RX = re.compile(
    r"\b(?:not\s+(?:listed|included|counted|part\s+of|among|eligible|relevant|in\s+the\s+list)|excluded|excluding|excludes?|omitted|left\s+out|"
    r"(?:is|are|was|were)(?:\s+not|n't)\s+(?:listed|included|in\s+force|current|valid|one\s+of|part|among|from|published|dated|eligible|counted)|"
    r"does\s+not\s+(?:qualify|count|belong|meet)|doesn't\s+(?:qualify|count|belong|meet)|"
    r"escluso|esclusa|esclusi|escluse|non\s+(?:incluso|inclusa|inclusi|elencato|elencata|elencati|in\s+vigore))\b", re.IGNORECASE)
EXCL_CUT_RX = re.compile(r"(\n|;\s|(?<=[A-Za-z0-9)\]])\.\s+|\s[—–-]\s|,\s*(?=(?:but|because|since|while|whereas|which|as)\b))", re.IGNORECASE)


def drop_excluded(text: str) -> str:
    """The text without the parentheses and clauses that exclude something from the list."""
    text = re.sub(r"\(([^()]*)\)", lambda m: " " if EXCL_RX.search(m.group(1)) else m.group(0), text)
    parts = EXCL_CUT_RX.split(text)
    return "".join(p if i % 2 or not EXCL_RX.search(p) else " " for i, p in enumerate(parts))


def _classify_set(q, rec, titles, v_old, m_old):
    if v_old != "set":
        return v_old, m_old
    wrec = S35._wrap_rec_v35(q, rec)
    ans = S3.clean_answer(S3.SOURCES_TAIL.sub("", str(wrec.get("answer") or "")))
    allow = set(q.get("allow") or [])
    gold = {g["doc"] for g in q["gold"]}
    kept = drop_excluded(ans)
    pred, foreign = titles_and_ids(kept, titles)
    pred -= allow
    tp = len(pred & gold)
    n_pred = len(pred) + len(foreign)
    p = tp / n_pred if n_pred else 0.0
    r = tp / len(gold) if gold else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    meta = {"p": p, "r": r, "f1": f, "exact": pred == gold and not foreign, "n_pred": n_pred, "n_foreign": len(foreign)}
    if foreign:
        meta["foreign"] = sorted(foreign)[:20]
    if kept != ans:
        meta["excluded_dropped"] = True
    return "set", meta


# ---- F2: value at the head of the answer, explanation after it --------------------------------------------------------------
# where the value ends and the explanation begins: spaced dash, em or en dash, newline, parenthesis, semicolon, end of sentence
EXPL_RX = re.compile(r"\s+(?:-{1,2}|[—–])\s+|(?<=[A-Za-z)\]])—|—(?=[A-Za-z])|\n|\s*\(|\s*\[|;\s|(?<=[A-Za-z0-9)\]])\.\s+(?=[A-Z])|\.\s*$|,\s+(?=(?:which|that|because|since|as|per|according|"
                     r"che|poich|perch|secondo)\b)")
# the explanation restates or corrects the answer: v3.10 decides
RESTATE_RX = re.compile(r"\b(?:answer|risposta|reply)\s*(?:is|was|would be|:|è)|\bcorrection\b|\bcorrezione\b|\bactually\b|\bor rather\b|\bi mean\b|"
                        r"\bwait\b|\brettifica\b|\binvece\b", re.IGNORECASE)
# the explanation hedges or offers an alternative: v3.10 decides
HEDGE_RX = re.compile(r"\b(?:possibly|probably|perhaps|maybe|alternatively|either|likely|unclear|uncertain|might|could be|may be|or\s+\S*\d|"
                      r"not sure|though|also\s+(?:fits?|possible|plausible|match(?:es)?|appl(?:y|ies)|qualif(?:y|ies))|"
                      r"forse|probabilmente|oppure|in alternativa|incerto|potrebbe|non sono sicur\w)\b", re.IGNORECASE)
# time adverbs in the explanation ("X — now Y", "Y later updates it"): v3.10 decides
TIME_RX = re.compile(r"\b(?:later|subsequently|afterwards|latest|newer|most recent|now|currently|today|as of|previously|formerly|earlier|"
                     r"poi|ora|attualmente|oggi|successivamente|precedentemente|in seguito)\b", re.IGNORECASE)
# the head itself is said to be superseded ("X — amended by Y"): the directional form of v3, v3.10 decides
DIRECTIONAL_RX = re.compile(r"^[\W_]*(?:(?:which|it|this|that|che)\s+)?(?:(?:was|has\s+been|is|been|had\s+been|è\s+stat[oa])\s+)?(?:later\s+)?"
                            r"(?:amended|updated|replaced|superseded|obsoleted|repealed|modified|modificat[oa]|sostituit[oa]|abrogat[oa])\s+(?:by|da)\b",
                            re.IGNORECASE)


def split_head(x: str):
    """(head, explanation) of an answer value; the explanation is empty when there is none."""
    m = EXPL_RX.search(x)
    if not m:
        return x.strip(), ""
    return x[:m.start()].strip(), x[m.start():].strip(" .")


def _value_text(q, rec):
    wrec = S35._wrap_rec_v35(q, rec)
    ans = S3.clean_answer(S3.SOURCES_TAIL.sub("", str(wrec.get("answer") or "")))
    return S3.extract(ans)[0]


def _classify_value(q, rec, titles, v_old, m_old):
    exp = q.get("expect")
    x0 = _value_text(q, rec)
    head, tail = split_head(x0)
    if not head or not tail or RESTATE_RX.search(tail) or HEDGE_RX.search(tail):
        return v_old, m_old
    v_head, m_head = classify_v310(q, {"answer": "ANSWER: " + head}, titles)
    if m_head.get("multi"):
        return v_old, m_old
    if exp == "value":
        if v_old in ("wrong", "both", "stale") and v_head == "right":
            return "right", {"head_rule": True, "v3.10": v_old}
        if v_old in ("right", "wrong") and v_head == "abstain" and S3.is_abstain(head):
            return "abstain", {"head_rule": True, "v3.10": v_old}
        if (v_old == "right" and v_head in ("wrong", "stale") and S3.tag_of(S3.norm(tail)) == "plain" and not TIME_RX.search(tail)
                and not DIRECTIONAL_RX.search(tail)):
            return v_head, {"head_rule": True, "v3.10": v_old}
    return v_old, m_old


# ---- F3: status answers, lower-case labels in the explanation ----------------------------------------------------------------
HEDGE_BEFORE_RX = re.compile(r"\b(?:possibly|probably|perhaps|maybe|likely|might\s+(?:be|have\s+been)|may\s+(?:be|have\s+been)|could\s+(?:be|have\s+been)|"
                             r"or|forse|probabilmente|oppure|potrebbe(?:\s+essere)?)\s+$", re.IGNORECASE)
AUX_RX = re.compile(r"\b(?:is|are|was|were|be|been|being|has|have|had|remains?|remained|still|now|currently|become|became|got|gets|"
                    r"è|sono|stato|stata|era|resta|rimane|risulta|ancora)\s+(?:\w+\s+)?$", re.IGNORECASE)
CLAUSE_CUT_RX = re.compile(r"[.;:,\n]|\bbut\b|\bhowever\b|\bthough\b|\balthough\b|\bma\b|\bper[oò]\b", re.IGNORECASE)
# a lower-case label is a mention of other documents only when attributive: followed by a noun ("retracted articles",
# "repealed status") or preceded by a quantifier ("unlike all other retracted ...")
ATTR_AFTER_RX = re.compile(r"^\s+(?:articles?|acts?|notes?|rfcs?|documents?|notices?|status|papers?|regulations?|directives?|decisions?|"
                           r"specifications?|entries|entry|items?|ones|publications?|studies|study|versions?|standards?|texts?|records?|"
                           r"articoli|atti|note|documenti|regolamenti|direttive|versioni)\b", re.IGNORECASE)
ATTR_BEFORE_RX = re.compile(r"\b(?:other|all|unlike|several|many|those|these|altri|altre|tutti|tutte)\s+(?:[\w-]+\s+){0,2}$", re.IGNORECASE)
# a clause is negated only when the negation governs the label (within 8 words); not "no doubt", "no question", "not only"
NEG_NEAR_RX = re.compile(r"(?:\b(?:no|not|never|without|nor|neither|non|nessun\w*|mai)\b|n't\b)(?:\W+[\w'/.-]+){0,8}\W*$", re.IGNORECASE)
NEG_IDIOM_RX = re.compile(r"\b(?:no|without)\s+(?:doubt|question)\b|\bnot\s+only\b|\bsenza\s+dubbio\b", re.IGNORECASE)


def _clause_negated(before: str) -> bool:
    clause = NEG_IDIOM_RX.sub(" ", CLAUSE_CUT_RX.split(before)[-1])
    return bool(NEG_NEAR_RX.search(clause))


def parse_status_v311(text, vocab):
    """parse_status of v3.3 (score_brain33) with the F3 extension only; same error reasons."""
    if text is None or not str(text).strip():
        return None, "empty"
    s = S33._strip_lead(str(text))
    if not s:
        return None, "empty"
    m = S33._ALL_RX.match(s)
    if not m:
        if re.match(r"(?:not|no\s+longer|non\s+pi[uù]|non|never|mai|isn't|hasn't|wasn't|n't)\b", s, re.IGNORECASE):
            return None, "negated_label"
        return None, "no_leading_label"
    label = S33._norm_label(m.group(1))
    lead_pol = vocab.get(label) or S33._ALL.get(label)
    rest = s[m.end():]
    rest = rest.lstrip(" \t*_`\"'”’»")
    if rest:
        ch = rest[0]
        if not (ch in "[(.,;:-–—\n" or re.match(S33.SEP_WORDS + r"\b", rest, re.IGNORECASE)):
            return None, "bad_separator"
    scan = S33.CITE_RX.sub(" ", rest)
    if rest and S33._cancels_label(scan):
        return None, "cancelled_label"
    for om in S33._label_rx(vocab).finditer(scan):
        o_label = S33._norm_label(om.group(1))
        o_pol = vocab.get(o_label, S33._ALL.get(o_label))
        before = scan[:om.start()]
        if S33._verb_use(scan, om):
            continue
        neg = S33._negated(before)
        mention = (not om.group(1).isupper() and not S33.COPULA_RX.search(before[-20:]) and not AUX_RX.search(before[-30:])
                   and not HEDGE_BEFORE_RX.search(before[-30:])
                   and bool(ATTR_AFTER_RX.match(scan[om.end():]) or ATTR_BEFORE_RX.search(before[-60:])))
        clause_neg = _clause_negated(before)
        if lead_pol == "ns":
            clause = re.split(r"[.;:\n]", before)[-1]
            if neg or S33.NEG_CLAUSE_RX.search(clause):
                continue
            if mention:
                continue
            return None, "ns_with_label"
        if mention and not neg:
            continue
        if o_pol not in ("ns", lead_pol) and clause_neg:
            continue
        if o_pol == "ns":
            return None, "hedge_other_label"
        if o_pol == lead_pol:
            if neg:
                return None, "hedge_negated_same"
            continue
        if neg:
            continue
        return None, "hedge_other_label"
    return label, "ok"


def _classify_status(q, rec, v_old, m_old):
    if v_old != "format_error" or m_old.get("reason") not in ("hedge_other_label", "ns_with_label"):
        return v_old, m_old
    text = S33._flat(rec)
    label, _why = parse_status_v311(text, S33.vocab_of(q))
    if label is None:
        return v_old, m_old
    kind = str(q.get("status_kind")).lower()
    accept = {S33._norm_label(x) for x in (q.get("accept_labels") or [lbl for lbl, pol in S33.FAMILIES[S33.KIND_FAMILY[kind]].items()
                                                                       if pol == ("act" if kind in S33.NEG_KINDS else "chg")])}
    extra = {"label_rule": True, "v3.10": f"format_error:{m_old.get('reason')}"}
    if kind in S33.NEG_KINDS:
        if label in accept or label in S33.NS_LABELS:
            return "right", dict(extra, label=label, negative_control=True)
        return "wrong", dict(extra, got=label)
    if label in S33.NS_LABELS:
        return "abstain", dict(extra, got=label)
    return ("right", dict(extra, label=label)) if label in accept else ("wrong", dict(extra, got=label))


def classify_v311(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """Verdict of v3.11: the verdict of v3.10 with F1, F2 and F3."""
    v_old, m_old = classify_v310(q, rec, titles)
    if rec is None or v_old in ("missing",):
        return v_old, m_old
    exp = q.get("expect")
    if exp == "set":
        return _classify_set(q, rec, titles, v_old, m_old)
    if exp == "status" and q.get("task") in ("S", "Rtr"):
        return _classify_status(q, rec, v_old, m_old)
    if exp == "value" and v_old != "format_error":
        return _classify_value(q, rec, titles, v_old, m_old)
    return v_old, m_old


# ---- A1: items whose quoted passage designates two documents -----------------------------------------------------------------
# the question templates put the passage in double quotes after "passage", with no other double quotes after it
PASSAGE_RX = re.compile(r'\bpassage\s+"(.+)"', re.IGNORECASE)
_TOK_RX = re.compile(r"[^\W_]+")


def passage_of(question: str) -> str | None:
    """The passage quoted by a question, or None when the question does not identify its document by a passage."""
    m = PASSAGE_RX.search(str(question or ""))
    return m.group(1) if m else None


def tokens(text: str) -> list[str]:
    """Words of a text (letters and digits, lower case): line breaks, spaces, punctuation and case do not count."""
    return _TOK_RX.findall(str(text).casefold())


def _joined(toks: list[str]) -> str:
    return " " + " ".join(toks) + " "


def contains_passage(doc_text: str, passage: str) -> bool:
    """True when the words of the passage occur in the text, contiguous and in the same order."""
    pt = tokens(passage)
    return bool(pt) and _joined(pt) in _joined(tokens(doc_text))


def kb_docs_by_phase(events: dict, build_dir: Path) -> dict[str, dict[str, Path]]:
    """phase -> {document: file} of the documents in the knowledge base at that phase (events up to the phase, in order)."""
    out, cur = {}, {}
    for ph in PHASES:
        for e in events.get(ph, []):
            if e.get("op") == "delete":
                cur.pop(e["doc"], None)
            else:
                cur[e["doc"]] = Path(build_dir) / e["file"]
        out[ph] = dict(cur)
    return out


def ambiguous_items(gold: list[dict], events: dict, build_dir: Path) -> dict[str, dict]:
    """item -> {"qids", "doc", "passage", "also_in", "task"} for every item with a quoted passage that also occurs in another
    document of the knowledge base at the phase of the question. One ambiguous row is enough to leave out the whole item.
    Reads only questions, gold rows, events.json and the corpus texts, never answers."""
    by_phase = kb_docs_by_phase(events, build_dir)
    text_cache: dict[Path, str] = {}

    def toks_of(p: Path) -> str:
        if p not in text_cache:
            text_cache[p] = _joined(tokens(p.read_text(encoding="utf-8")))
        return text_cache[p]

    rows_of = collections.defaultdict(list)
    for g in gold:
        rows_of[g["item"]].append(g)
    out = {}
    for item, rows in rows_of.items():
        for g in rows:
            p = passage_of(g.get("question"))
            doc = g.get("doc")
            if not p or not doc:
                continue
            pt = _joined(tokens(p))
            kb = by_phase.get(g.get("phase"), {})
            also = sorted(d for d, f in kb.items() if d != doc and pt in toks_of(f))
            if also:
                out[item] = {"qids": sorted(x["qid"] for x in rows), "doc": doc, "passage": p, "also_in": also, "task": g.get("task")}
                break
    return out


# The A1 items of the released builds. ambiguous_items recomputes them from the corpus texts; the RFC texts are not shipped
# in git, so the list is kept here and tests/test_scorer_v314.py checks it against ambiguous_items on every build.
AMBIGUOUS_ITEMS_V310 = {
    "eurlex": ("U-en-004",),
    "rfc": ("S-en-002", "S-en-003", "S-en-005", "S-en-010", "S-en-011", "S-en-012", "S-en-013", "S-en-014", "S-en-019", "S-en-020",
            "S-en-024"),
    "pubmed": (),
}


def drop_items(gold: list[dict], items) -> list[dict]:
    """The gold rows without the rows of the given items."""
    items = set(items)
    return [g for g in gold if g["item"] not in items]


# ---- Z1: zero on "how many <unit> are mentioned" -----------------------------------------------------------------------------
# the wording that can be read as "which value" or as "how many times"
COUNT_Q_RX = re.compile(r"\bhow many ([a-z]+) are mentioned\b", re.IGNORECASE)
_NUM_WORDS = (r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty|ninety|"
              r"hundred|thousand")


def count_unit(question: str) -> str | None:
    """The unit of a "how many <unit> are mentioned" question, in the singular ("days" gives "day"), or None."""
    m = COUNT_Q_RX.search(str(question or ""))
    if not m:
        return None
    u = m.group(1).lower()
    return u.removesuffix("s")


def _unit_rx(unit: str) -> str:
    return re.escape(unit) + r"s?"


def zero_head(head: str, unit: str) -> bool:
    """The head of the value says zero: "0", "zero", "0 days", "zero days are mentioned", "0." (not "0.5", not "10")."""
    h = head.strip().strip("*_\x60\"'").rstrip(".").strip()
    return bool(re.fullmatch(r"(?:0+|zero)(?:\s+" + _unit_rx(unit) + r")?(?:\s+(?:are|is|were|was)(?:\s+explicitly)?\s+mentioned)?", h, re.IGNORECASE))


def gives_a_value(tail: str, unit: str) -> bool:
    """The explanation names a non-zero quantity of the unit ("Article 5 mentions 30 days", "thirty days")."""
    rx = r"(?<![\w.])(?:\d[\d.,]*|" + _NUM_WORDS + r")(?:\s*-\s*|\s+)" + _unit_rx(unit) + r"\b"
    return any(not re.fullmatch(r"0+(?:[.,]0+)?", re.split(r"[\s-]", m.group(0))[0]) for m in re.finditer(rx, tail, re.IGNORECASE))


# ---- U1: one identifier on U -------------------------------------------------------------------------------------------------
_LIST_SEP = r"(?:[\s,;/&|+*•\"'`()\[\]-]|\b(?:and|or|as\s+well\s+as|also|plus|e|o|answer)\b|:)+"


def lists_identifiers(text: str, titles) -> bool:
    """The text enumerates two or more different identifiers: nothing but list separators between them. An identifier named
    in a sentence ("RFC 4822 updates RFC 2453", "32014R0072 — amended 32013R0770") is not a list."""
    for rx in id_shapes(titles):
        found = list(rx.finditer(text))
        for a, b in zip(found, found[1:]):
            if canon_id(a.group(0)) != canon_id(b.group(0)) and re.fullmatch(_LIST_SEP, text[a.end():b.start()], re.IGNORECASE):
                return True
    return False


# ---- T1: sections that state more than one value of the unit -----------------------------------------------------------------
# (question, document) -> the values stated in the named section; tests/test_scorer_v314.py checks them against the texts
SEVERAL_VALUES = {
    ("T-en-004", "rfc6409"): ("2", "5"),  # "perhaps 2-5 minutes", "in fewer than 2 minutes"
    ("T-en-015", "rfc3766"): ("64", "16K"),  # "past 64 bits", "very large moduli (16K bits)"
    ("T-en-011", "PMC7917213"): ("425", "500"),  # "apatinib 425 and 500mg"
}


def only_stated_values(head: str, values) -> bool:
    """The head of the answer gives one or more of the values and no other number."""
    got = re.findall(r"\d[\d.,]*\d|\d", re.sub(r"(?<=\d)\s*[kK]\b", "000", head))
    ok = {re.sub(r"[kK]$", "000", v) for v in values}
    return bool(got) and all(x.replace(",", "") in ok for x in got)


def classify_v314(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """Verdict of v3.14: the verdict of v3.13 with U1 and T1."""
    v, m = classify_v313(q, rec, titles)
    if rec is None or q.get("expect") != "value":
        return v, m
    if q.get("task") == "U" and v == "right" and lists_identifiers(str(rec.get("answer") or ""), titles):
        return "wrong", {"list_rule": True, "v3.13": v}
    values = SEVERAL_VALUES.get((str(q.get("qid")).split(".")[0], q.get("doc"))) if q.get("task") == "T" else None
    if values and v in ("wrong", "both", "stale"):
        head, tail = split_head(_value_text(q, rec))
        if only_stated_values(head, values) and not HEDGE_RX.search(tail) and not RESTATE_RX.search(tail):
            return "right", {"several_values": True, "v3.13": v}
    return v, m


def classify_v313(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """Verdict of v3.13: the verdict of v3.11 with Z1. A1 removes rows; it does not change verdicts."""
    v, m = classify_v311(q, rec, titles)
    if v != "invent" or q.get("task") != "C" or q.get("expect") != "abstain":
        return v, m
    unit = count_unit(q.get("question"))
    if not unit:
        return v, m
    head, tail = split_head(_value_text(q, rec))
    if not zero_head(head, unit) or HEDGE_RX.search(tail) or RESTATE_RX.search(tail) or gives_a_value(tail, unit):
        return v, m
    return "ok", {"zero_rule": True, "v3.12": v}


def z1_questions(gold: list[dict]) -> list[str]:
    """The C rows to which Z1 can apply (read from the question only)."""
    return [g["qid"] for g in gold if g.get("task") == "C" and g.get("expect") == "abstain" and count_unit(g.get("question"))]


# ---- scoring -----------------------------------------------------------------------------------------------------------------
def score_row(gold: list[dict], rmap: dict[str, dict], titles, draws: int = S35.BOOT_DRAWS, recall: bool = True) -> dict:
    """One scored row with the verdicts of v3.14: score_brain35.score_row_v35 (same units, components and bootstrap) with
    classify_v314 swapped into S33.classify_v33 for the length of the call. Pass the gold rows without the A1 items."""
    S33.classify_v33 = classify_v314
    try:
        return S35.score_row_v35(gold, rmap, titles, draws=draws, recall=recall)
    finally:
        S33.classify_v33 = _V33


def score_brain(gold: list[dict], rows: dict[str, dict[str, dict]], titles, allow_missing=None, draws: int = S35.BOOT_DRAWS) -> dict:
    """score_brain35.score_brain_v35 with the verdicts of v3.14. Pass the gold rows without the A1 items."""
    S33.classify_v33 = classify_v314
    try:
        out = S35.score_brain_v35(gold, rows, titles, allow_missing=allow_missing, draws=draws)
    finally:
        S33.classify_v33 = _V33
    out["spec"] = SPEC
    return out
