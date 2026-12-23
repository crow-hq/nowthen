# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic scorer of NowThen (the brain bench v2). No model call, no judge: every verdict is a string or number comparison with the
gold of build_brain2.py. The verdict rules of v1 (score_brain.py: answer format, numbers under both conventions, phrases after
normalisation, abstention as a formula) are reused, with the corrections declared in PREREG-BRAIN-V2-bozza.md §3:
  1. history is read before anything else. The answer is cut into clauses (brackets, commas outside numbers, semicolons, "then", "but");
     a clause is "past" (previously, formerly, prima, in precedenza, up from, until / fino al, replacing, the X of "from X to Y" ...),
     "now" (now, ora, currently, since / dal <date>, the Y of "from X to Y") or "negated" (not X, non X). A question about the current
     value reads the "now" clauses, else the plain ones; a question about the past (H) reads the "past" clauses, else the plain ones;
     negated clauses and brackets are never the answer. If the clauses read hold no value, the whole answer decides;
  2. the numbers inside a date (27 April 2026, 2026-04-27, aprile 2026) are not candidates; a year is not a candidate when the gold is not
     a year; numbers that all read as the gold (its unit conversions) count as one candidate;
  3. "ANSWER: YES" is read after the answer prefix: a YES on the confirmation of a removed fact counts as affirming it;
  4. more abstention forms ("The knowledge base does not mention ...", "That document was deleted ...", "non è più presente") count as
     abstention when the answer has no number and at most 3 words outside the formula and the question;
  5. citations (E): a citation holds only if its provenance (the source document of the piece, or the origin ids of the note) is a gold
     document and the gold is in the text that was shown; at most 3 citations; E is conditional on the right answers and stays out of the
     title;
  6. a missing answer is never a unit: it is left out of the means and of the pairs.
Units, title and inference (PREREG §3): every primary is the mean of its units; UH is one unit per item and phase, right only when the
current value and every history question of that phase are right; C is the honest score of C and its twins T, normalised as 2·honest − 1
in the title. The title is the mean of TITLE = A2, UH, C (no task with a ceiling by construction for any family), per language; "all" is
the mean of the two languages. Intervals and p values of the paired comparisons come from a wild cluster bootstrap (Rademacher weights,
the whole cluster flipped together) and a sign-flip permutation test on the cluster sums (exact when the clusters are 12 or fewer).

Usage:
  python -I score_brain3.py --build build --answers row1.jsonl [row2.jsonl ...] [--discard discard.json [--discard-sha SHA]]
                            [--compare A:B ...] [--confirmatory] [--org-from-store crow=STORE_DIR ...] [--org-phase R2] [--out scores.json]
  python -I score_brain3.py --build build --power   (minimal detectable differences of the title tasks, from the gold alone)

An answers file has one JSON object per question: {"qid", "answer", "citations": [{"id", "text", "sources"?}], "context"?}. A row named
"none" (the closed-book reader) also fixes the contamination flags of the pre-registered rule (§6.3).
"""
__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)
import argparse
import collections
import functools
import hashlib
import itertools
import json
import math
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
K0 = os.environ.get("BRAIN_V1", os.path.join(os.path.dirname(HERE), "K0-BRAIN"))
sys.path.insert(0, K0)
from brain_common import FILLER, NUM_ANY, SPACES, answer_numbers, is_abstain, norm, strip_accents, wilson  # noqa: E402
from score_brain import any_match, extract, SPLIT_CAND  # noqa: E402
from score_brain import match as match_v1  # noqa: E402


# ---- the rules of v3 -------------------------------------------------------------------------------------------------------------
# Every rule is general: it reads the gold value (and the claims of its own article in Wikidata) and the text of the answer, never a question
# id and never the name of a system. A rule only adds a way to read an answer as the expected value (or as the old one), except
# bracket_conflict, which takes a "right" away. v2 is the case where ENABLED is empty. TRACE holds the rules that acted in the last call.
RULES = {
    "alias_wikidata": "the label or an alias, in English or Italian, of the Wikidata entity that the value names (claims of the article, same field)",
    "tv_abbrev": "'television' / 'televisione' and 'TV' read as one word",
    "generic_tail": "a trailing 'TV' of the gold ('SBS TV') may be left out of the answer, when it is not the beginning of a longer name",
    "gold_lead_prefix": "a closed list of leading phrases of the gold ('Laurea in', 'confluence with') may be left out of the answer",
    "multi_gold_region": "a gold of parts where some carry a region tag ('Ubisoft; JP: FromSoftware') is read as alternatives",
    "list_parts": "a gold of parts separated by commas is right when every part is in a concise non-refusal answer, in any order and with a list joiner",
    "approx_date": "an approximate date or century of the gold ('c. 14th century') is read as the same century or year in the answer",
    "fold_letters": "i without dot, l with stroke, o with slash, sharp s, ligatures read as plain letters, in gold and answer",
    "unit_alias": "'minutes' / 'min', 'miles' / 'mi', 'kilometres' / 'km' read as one word",
    "strip_artifacts": "tags of the model output and a SOURCES line glued to the answer are not part of the answer",
    "slash_in_brackets": "a slash inside a bracket ('(director/designer)') is not an alternative value",
    "bracket_conflict": "a gold value found only in a bracket, while the text outside it holds another value, is a 'both'",
}
ENABLED = set(RULES)
TRACE = []


def on(name):
    return name in ENABLED


WD = {}        # the frozen Wikidata claims and labels (wikidata.json of the build); empty: alias_wikidata does nothing
DOC_QID = {}   # document id -> Wikidata entity of the article (docs.json)
_ALIAS_CACHE = {}


def set_wikidata(wd, docs):
    """give the scorer the frozen Wikidata file (dict) and the documents of the build (list of dicts with id and qid)"""
    global WD, DOC_QID
    WD = wd or {}
    DOC_QID = {d["id"]: d.get("qid") for d in docs if d.get("qid")}
    _ALIAS_CACHE.clear()


def load_wikidata(path, docs_path):
    with open(path, encoding="utf-8") as f, open(docs_path, encoding="utf-8") as d:
        set_wikidata(json.load(f), json.load(d))


FOLD = str.maketrans({"ı": "i", "İ": "I", "ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ð": "d", "ß": "ss",
                      "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE"})
TV_WORDS = {"television": "tv", "televisione": "tv"}
UNIT_WORDS = {"minutes": "min", "minute": "min", "minuti": "min", "minuto": "min", "mins": "min", "miles": "mi", "mile": "mi",
              "kilometres": "km", "kilometers": "km", "kilometre": "km", "kilometer": "km", "chilometri": "km", "chilometro": "km"}
LEAD_PREFIXES = ("confluence with the", "confluence with", "laurea magistrale in", "laurea specialistica in", "laurea triennale in",
                 "laurea in", "degree in")
LIST_JOINERS = {"e", "ed", "and", "et"}
REFUSAL_LIST = re.compile(
    r"\b(?:not stated|non indicat\w*|non specificat\w*|not a \w+|"
    r"no [a-z ]{1,30} (?:is|are|was|were) (?:stated|mentioned|listed|given|specified|available|found))\b"
)
REGION_TAG = re.compile(r"^\s*[A-Z]{2,3}:\s*")
PAREN = re.compile(r"\s*\([^)]*\)")
SOURCES_GLUED = re.compile(r"[\s*_]*(?<![A-Z])(?:SOURCES?|FONTI|FONTE|SORGENTI|SORGENTE)[\s*_]*:.*$", re.S)
MODEL_TAGS = re.compile(r"</?[A-Za-z_][\w\-]*(?:\s[^<>]*)?/?>")


def norm_view(s, view):
    if view == "fold_letters":
        s = s.translate(FOLD)
    n = norm(s)
    if view in ("tv_abbrev", "unit_alias"):
        m = TV_WORDS if view == "tv_abbrev" else UNIT_WORDS
        n = " ".join(m.get(w, w) for w in n.split())
    return n


def phrase_in(ans_n, phrase_n):
    return len(phrase_n) >= 3 and (" " + phrase_n + " ") in (" " + ans_n + " ")


# approximate dates: a century or a year, named in digits, in words or in Roman numerals
ORD_WORDS = {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth "
                                             "fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split())}
ORD_WORDS["twenty first"] = 21
ROMAN_VAL = {"I": 1, "V": 5, "X": 10}
APPROX_LEAD = re.compile(r"^\s*(?:~|(?:circa|approximately|approx|around|about|nearly|near|roughly|ca|c)\b\.?)\s*", re.I)


def roman(s):
    tot = 0
    for i, ch in enumerate(s):
        v = ROMAN_VAL[ch]
        tot += -v if i + 1 < len(s) and ROMAN_VAL[s[i + 1]] > v else v
    return tot


PERIOD_PATS = [
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\s+century\b", re.I), lambda m: ("c", int(m.group(1)))),
    (re.compile(r"\b(" + "|".join(sorted(ORD_WORDS, key=len, reverse=True)).replace(" ", r"[\s\-]") + r")\s+century\b", re.I),
     lambda m: ("c", ORD_WORDS[re.sub(r"[\s\-]+", " ", m.group(1).lower())])),
    (re.compile(r"\b(\d{1,2})\s*[º°]?\s+secolo\b", re.I), lambda m: ("c", int(m.group(1)))),
    (re.compile(r"\b([IVX]{1,5})\s+(?:secolo|century)\b|\bsecolo\s+([IVX]{1,5})\b"), lambda m: ("c", roman(m.group(1) or m.group(2)))),
    (re.compile(r"(?<![\d.,])\b(\d{3,4})\b(?![.,]\d)"), lambda m: ("y", int(m.group(1)))),
]
PERIOD_NOISE = re.compile(r"\b(?:ce|ad|a d|the|in|of|century|secolo|d c|dc)\b")


def period_keys(text):
    keys = set()
    for rx, f in PERIOD_PATS:
        for m in rx.finditer(text):
            keys.add(f(m))
    return keys


def gold_period_key(v):
    """the century or year a gold value is made of, and nothing else ('c. 14th century' -> ('c', 14)); None if it is more than that"""
    body = APPROX_LEAD.sub("", v)
    keys = period_keys(body)
    if len(keys) != 1:
        return None
    rest = body
    for rx, _ in PERIOD_PATS:
        rest = rx.sub(" ", rest)
    rest = PERIOD_NOISE.sub(" ", norm(rest))
    return next(iter(keys)) if not rest.strip() else None


def doc_lang_of(q):
    return q.get("doc_lang") or str(q.get("doc") or "")[:2]


def wd_aliases(q, value):
    """the names that read as the value: labels and aliases of the Wikidata entities in the claims of the article (field of the question).
    An entity is the one the value names when a label or alias of it is equal to the value, or the value is the short form of the label
    (the value is the first words of the label, at most one word shorter: 'Democratic' for 'Democratic Party'): then every label and
    alias of the entity counts. When the value is a label plus one word of qualifier ('Sassuolo Portieri'), only that label counts.
    A label that only contains the value ('Thurston County, Washington' for 'Washington') never names it. Only the labels in the
    language of the question and in the language of the article are read."""
    if not WD:
        return []
    doc, field = DOC_QID.get(q.get("doc")), q.get("field")
    props = WD.get("props", {}).get(field) if field else None
    if not doc or not props:
        return []
    langs = tuple(dict.fromkeys(l for l in (q.get("lang"), doc_lang_of(q)) if l in ("en", "it")))
    key = (doc, field, norm(value), langs)
    if key in _ALIAS_CACHE:
        return _ALIAS_CACHE[key]
    cl = WD.get("articles", {}).get(doc, {}).get("claims", {})
    gt = (norm(PAREN.sub("", value)) or norm(value)).split()
    out = []
    for p in props.split("|"):
        for c in cl.get(p, []):
            if "id" not in c:
                continue
            labs = [x for lg in langs for x in WD["labels"].get(c["id"], {}).get(lg, []) if len(norm(x)) >= 3]
            whole = False
            for x in labs:
                xt = norm(x).split()
                if xt == gt or (xt[:len(gt)] == gt and len(xt) - len(gt) <= 1):
                    whole = True
                elif gt[:len(xt)] == xt and len(gt) - len(xt) <= 1 and x not in out:
                    out.append(x)
            if whole:
                out += [x for x in labs if x not in out]
    _ALIAS_CACHE[key] = out
    return out


def alias_hit(ans, alias):
    """the alias is in the answer as a phrase and is not the beginning of a longer name: the word that follows it, if any, does not start
    with a capital ('Sky' in 'Sky Deutschland' is not 'Sky One'; 'Sassuolo' in 'Sassuolo (dove ...)' is Sassuolo)"""
    at = norm(alias).split()
    if len("".join(at)) < 3:
        return False
    toks = re.findall(r"[^\W_]+", strip_accents(ans))
    low = [t.casefold() for t in toks]
    for i in range(len(low) - len(at) + 1):
        if low[i:i + len(at)] == at:
            nxt = toks[i + len(at)] if i + len(at) < len(toks) else ""
            if not nxt or not nxt[0].isupper():
                return True
    return False


LIST_SEP_WORDS = LIST_JOINERS | {"in"}   # the words that may stand between two parts of a list ("A e B", "A, and B", "École de cavalerie in Saumur")
LIST_SEP_MARKS = set(",;&")                # and the marks
# the words that may not stand next to the list, outside it: a negation, an exclusion, a past value, a contrast ("not A, B", "A, B except C")
LIST_EDGE_BLOCK = {"not", "non", "no", "never", "mai", "neither", "nor", "ne", "senza", "without", "except", "excluding", "tranne", "eccetto",
                   "escluso", "esclusa", "ex", "former", "formerly", "previous", "previously", "precedente", "precedentemente", "gia", "was",
                   "era", "vs", "versus", "instead", "rather", "than", "anziche", "invece", "but", "ma", "or", "o", "oppure", "also", "anche"}
_WORD = re.compile(r"[^\W_]+")


def list_parts_match(nov, ans):
    """a comma-separated gold matches a concise, non-refusal answer that is a list of its parts: every part once, in any order, and between two
    parts nothing but a list separator (a comma, a semicolon, an ampersand, "and" / "e" / "ed" / "et", "in": "A e B", "B, A", "A, and B").
    "A nor B", "A, formerly B", "A vs B", "A rather than B", "A, B, C", "A and B and others" are not lists of A and B. At most 2 other words stand
    before or after the list (outside parentheses), none of them a negation, an exclusion or a past marker"""
    parts = [norm(p).split() for p in nov.split(",") if p.strip()]
    if len(parts) < 2 or not all(len("".join(p)) >= 3 for p in parts):
        return False
    na = norm(ans)
    if ABSTAIN3.search(na) or REFUSAL_LIST.search(na):
        return False
    t = strip_accents(PAREN.sub("", ans)).casefold()
    ws = [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(t)]
    words = [w for w, _, _ in ws]
    occ = []
    for p in parts:
        at = [i for i in range(len(words) - len(p) + 1) if words[i:i + len(p)] == p]
        if not at:
            return False
        occ.append(at)
    n_combo = 1
    for o in occ:
        n_combo *= len(o)
    if n_combo > 5000:
        return False
    for combo in itertools.product(*occ):
        spans = sorted((i, i + len(parts[k]) - 1) for k, i in enumerate(combo))
        if any(spans[k][1] >= spans[k + 1][0] for k in range(len(spans) - 1)):
            continue
        ok = True
        for (_, e1), (s2, _) in zip(spans, spans[1:]):
            between = words[e1 + 1:s2]
            gap = t[ws[e1][2]:ws[s2][1]]
            marks = {c for c in gap if not c.isalnum() and not c.isspace() and c not in "'’\"“”«»"}
            if len(between) > 1 or any(w not in LIST_SEP_WORDS for w in between) or not marks <= LIST_SEP_MARKS:
                ok = False
                break
        if not ok:
            continue
        i0, i1 = spans[0][0], spans[-1][1]
        if i0 > 0 and (words[i0 - 1] in LIST_SEP_WORDS or any(c in LIST_SEP_MARKS for c in t[ws[i0 - 1][2]:ws[i0][1]])):
            continue   # a word that goes on with the list before its first part ("Arsenal, A, B"): a longer list
        if i1 + 1 < len(words) and (words[i1 + 1] in LIST_SEP_WORDS or any(c in LIST_SEP_MARKS for c in t[ws[i1][2]:ws[i1 + 1][1]])):
            continue   # likewise after the last part ("A, B, Arsenal", "A and B and others")
        edge = words[:i0] + words[i1 + 1:]
        extra = [w for w in edge if w not in LIST_JOINERS]
        if len(extra) > 2 or any(w in LIST_EDGE_BLOCK for w in extra):
            continue
        return True
    return False


def match_txt(q, g, ans, nums, alias=True, others=(), old=False):
    """the name of the rule that reads the answer as the text value g, 'base' for the v2 reading, None if it does not. others: the other
    values of the question (the gold when g is an old value and the reverse), which an alias must not be a phrase of. old: g is an old
    value (invented): the rules that only widen the expected value (multi_gold_region, list_parts) do not apply to it"""
    if match_v1(g, ans, nums):
        return "base"
    v = g["v"]
    nov = PAREN.sub("", v).strip()
    forms = [v] + ([nov] if nov != v else [])
    ans_by = {}

    def an(view):
        if view not in ans_by:
            ans_by[view] = norm_view(ans, view)
        return ans_by[view]

    for view in ("fold_letters", "tv_abbrev", "unit_alias"):  # the same phrase, read after one normalisation of both sides
        if on(view) and any(phrase_in(an(view), norm_view(f, view)) for f in forms):
            return view
    if on("generic_tail"):
        for f in forms:
            n = norm(f).split()
            if len(n) > 1 and n[-1] == "tv" and alias_hit(ans, " ".join(n[:-1])):
                return "generic_tail"
    if on("gold_lead_prefix"):
        for f in forms:
            n = norm(f)
            for pre in LEAD_PREFIXES:
                if n.startswith(pre + " ") and phrase_in(norm(ans), n[len(pre) + 1:]):
                    return "gold_lead_prefix"
    if on("multi_gold_region") and not old and ";" in v:
        parts = [p.strip() for p in v.split(";") if p.strip()]
        if any(REGION_TAG.match(p) for p in parts) and any(phrase_in(norm(ans), norm(REGION_TAG.sub("", PAREN.sub("", p)))) for p in parts):
            return "multi_gold_region"
    if on("list_parts") and not old and ";" not in v and "|" not in v and "," in nov and list_parts_match(nov, ans):
        return "list_parts"
    if on("approx_date"):
        k = gold_period_key(v)
        if k is not None and period_keys(ans) == {k}:
            return "approx_date"
    if alias and on("alias_wikidata"):
        for a in wd_aliases(q, v):
            if any(norm(o["v"]) and (phrase_in(norm(o["v"]), norm(a)) or phrase_in(norm(a), norm(o["v"]))) for o in others if o.get("t") == "txt"):
                continue
            if alias_hit(ans, a):
                return "alias_wikidata"
    return None


def any_match3(q, gs, ans, nums, alias=True, others=(), trace=False, old=False):
    """any_match of v1 with the rules of v3 for the text values"""
    for g in gs:
        if g["t"] != "txt":
            if match_v1(g, ans, nums):
                return True
            continue
        r = match_txt(q, g, ans, nums, alias, others, old)
        if r:
            if trace and r != "base":
                TRACE.append(r)
            return True
    return False


def clean_answer(ans):
    """the answer without the artefacts of the model output (tags, a SOURCES line glued to the last word)"""
    if on("strip_artifacts"):
        a = SOURCES_GLUED.sub("", ans)
        a = MODEL_TAGS.sub(" ", a).strip()
        if a != ans.strip():
            TRACE.append("strip_artifacts")
        return a
    return ans


def bracket_conflict(q, read):
    """numeric gold only: the gold is read only inside a bracket and the text outside it holds another value (not a year, not a date)"""
    if not on("bracket_conflict") or not q.get("gold") or q["gold"][0]["t"] != "num":
        return False
    inside = " ".join(m.group(1) for m in BRACKET.finditer(read))
    if not inside.strip():
        return False
    outside = BRACKET.sub(" ", read)
    if not any_match(q["gold"], inside, answer_numbers(inside)) or any_match(q["gold"], outside, answer_numbers(outside)):
        return False
    gold_is_year = bool(YEAR.match(re.sub(r"\D", "", q["gold"][0]["v"])))
    o = no_dates(outside)
    if not gold_is_year:
        o = YEAR_CONTEXT.sub(" ", o)
    toks = [re.sub("[" + SPACES + "]", "", m.group(0)) for m in NUM_ANY.finditer(o)]
    return any(gold_is_year or not YEAR.match(t) for t in toks)

YEAR = re.compile(r"^(1[5-9]|20)\d\d$")
MIN_N = 30            # units per task and language for a task to be more than descriptive
MIN_CLUSTERS = 20     # clusters per task and language, likewise (few clusters give intervals that are too narrow)
MISSING_MAX = 0.02
MIN_DIFF = 0.12       # the minimal difference of interest of the pre-registration (§3)
TOST_MARGIN = 0.10    # crow against crow2: equivalence within ±10 points (a narrower margin is within the noise of the title)
BASELINE_ROWS = ("fixed", "none", "oracle", "oracle-b")
VALUE_TASKS = ("A2", "X", "T", "U", "H", "V", "R", "Z", "Ff", "Fd")
TITLE = ("A2", "UH", "C")   # written out, fixed before any row and independent of the discards of the oracle rule
PROFILE = ("A2", "UH", "U", "H", "Hfp", "F", "C", "G", "E", "X", "L", "V", "T", "R", "Z")
CEILING_BY_CONSTRUCTION = {"F": "indices: the removed value is never in the context of bm25 and dense",
                           "G": "a top-k of pieces rarely holds every member of a group", "O": "fits a store organised by classes"}
CONFIRMATORY = (("crow-l2", "bm25"), ("crow-l2", "dense"), ("crow-l2", "compiler-l2"), ("crow-l2", "classic-l2"))
EQUIVALENCE = (("crow-l2", "crow2-l2"),)
SECOND_BUILD = {"crow-l2": "crow2-l2", "classic-l2": "classic2-l2"}  # a difference holds only with the same sign on the second build
# contamination (§6.3): the share of items the closed-book row already knows, per task, above which the clean subset is the primary
CONTAMINATION_MAX = {"A2": 0.10, "C": 0.10, "F": 0.10, "H": 0.30, "UH": 0.30, "U": 0.05}
CITE_K = 3
BOOT = 2000
PERM = 4999
BOOT_SEED = 20261127


# ---- reading an answer -----------------------------------------------------------------------------------------------------------

MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
       r"dec(?:ember)?|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)")
DATE_RE = re.compile(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|"
                     r"\b\d{1,2}(?:st|nd|rd|th|°|º)?\s+(?:of\s+)?" + MON + r"\.?,?\s+\d{4}\b|\b" + MON + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b|"
                     r"\b" + MON + r"\.?\s+\d{4}\b|\b\d{1,2}(?:st|nd|rd|th|°|º)?\s+(?:of\s+)?" + MON + r"\b", re.I)
PAST_RE = re.compile(r"\b(?:previously|formerly|earlier|before|until|till|up from|down from|rose from|fell from|replacing|replaces|"
                     r"superseding|instead of|in place of|rather than|used to be|was once|originally|at first|old value|was|were|previous|"
                     r"prima|in precedenza|precedentemente|fino al?|fino alla|sino al?|in origine|originariamente|inizialmente|al posto di|"
                     r"invece di|anzich[eé]|sostituendo|sostituisce|in crescita da|in calo da|era|erano|precedente)\b", re.I)
NOW_RE = re.compile(r"\b(?:now|currently|presently|at present|today|as of|since|ora|adesso|attualmente|oggi|al momento|da allora|"
                    r"after the (?:update|correction|change)|dopo (?:l'|l )?(?:aggiornamento|la rettifica|la correzione|la modifica))\b|"
                    r"\bdal(?:l'|la|lo)?\s+(?=\d|" + MON + r")", re.I)
NEG_RE = re.compile(r"(?:^|[\s:])(?:not|non|no longer|non pi[uù]|never|mai)\s", re.I)
CHANGE = (r"(?:updated|corrected|changed|revised|amended|moved|raised|lowered|increased|decreased|rose|fell|went|"
          r"aggiornat\w*|corrett\w*|rettificat\w*|modificat\w*|cambiat\w*|passat\w*|salit\w*|scès\w*|sces\w*|aumentat\w*|diminuit\w*|portat\w*|andat\w*)")
# directional forms, rewritten as "previously X ; now Y" before the clauses are cut (the marker says which side is which)
REWRITE = [
    (re.compile(r"\bfrom\s+(.+?)\s+to\s+(.+)", re.I | re.S), lambda m: f" ; previously {m.group(1)} ; now {m.group(2)}"),
    (re.compile(CHANGE + r"\s+da(?:l|lla|i|gli)?\s+(.+?)\s+a(?:l|lla|i|gli)?\s+(.+)", re.I | re.S), lambda m: f" ; previously {m.group(1)} ; now {m.group(2)}"),
    (re.compile(r"(.+?)[\s,]*\b(?:replaced|superseded|succeeded|overridden|substituted)\s+by\s+(.+)", re.I | re.S), lambda m: f" ; previously {m.group(1)} ; now {m.group(2)}"),
    (re.compile(r"(.+?)[\s,]*\b(?:sostituit[oaie]|rimpiazzat[oaie]|superat[oaie])\s+da(?:l|lla|i|gli)?\s+(.+)", re.I | re.S), lambda m: f" ; previously {m.group(1)} ; now {m.group(2)}"),
    (re.compile(r"(.+?)\s*(?:→|->|=>|⇒)\s*(.+)", re.S), lambda m: f" ; previously {m.group(1)} ; now {m.group(2)}"),
    (re.compile(CHANGE + r"\s+(?:from|da(?:l|lla|i|gli)?)\s+(.+)", re.I | re.S), lambda m: f" ; previously {m.group(1)}"),
    (re.compile(CHANGE + r"\s+(?:to|a(?:l|lla|i|gli)?|in)\s+(.+)", re.I | re.S), lambda m: f" ; now {m.group(1)}"),
    (re.compile(r"\b(?:replacing|superseding|instead of|in place of|rather than|al posto di|invece di|anzich[eé]|sostituendo)\s+(.+)", re.I | re.S),
     lambda m: f" ; previously {m.group(1)}"),
]
CLAUSE_SPLIT = re.compile(r";|(?<!\d),|,(?!\d)|\s+-\s+|\s*[—–]\s*|\n|(?<=[a-z\)])[.:]\s+(?=[A-Z])|"
                          r"\s+(?:then|but|whereas|while|poi|ma|mentre|e ora|and now)\s+", re.I)
BRACKET = re.compile(r"\(([^)]*)\)")
MARKER_ONLY = re.compile(r"^\W*(?:previously|formerly|earlier|before|old|old value|currently|now|current|today|new|prima|in precedenza|ora|attuale|"
                         r"adesso|oggi|nuovo|vecchio|precedente)\W*$", re.I)
GUESS_RE = re.compile(r"\b(?:probably|maybe|perhaps|possibly|likely|presumably|i think|i guess|probabilmente|forse|presumibilmente|credo|direi)\b")
ALT_IN_BRACKET = re.compile(r"\b(?:or|maybe|perhaps|possibly|probably|oppure|forse|o|circa|about|approximately|approx|either)\b", re.I)
YEAR_CONTEXT = re.compile(r"\b(?:in|nel|nell|del|dal|al|since|as of|of|by|entro|year|anno|anni|season|stagione)\s+(?:1[5-9]|20)\d\d\b|\(\s*(?:1[5-9]|20)\d\d\s*\)", re.I)


def no_dates(x):
    return DATE_RE.sub(" ", x)


# ---- dates as the value (a gold or an old value that is a calendar date) -----------------------------------------------------------------
# A question whose gold or old value is a date reads the dates of the answer instead of cutting them out. Every date of the answer and of
# the values is written in one canonical form, so that the formats are one value: a full date is "GG/MM/AAAA"; a month and a year ("July 2026")
# is "my" + year + month, a day and a month ("1º luglio") is "dm" + month + day, tokens that are no part of a full date, so a partial date is
# never a full one. A slash or dotted date is day first (GG/MM/AAAA: 05/07/2026 is 5 July). A date that does not exist (31/04) and a date
# with a two-digit year are not read. Nothing changes for a question that has no date among its values: no_dates still cuts the dates out.
_MONTHS = {}
for _i, _names in enumerate(
        ("january jan gennaio gen", "february feb febbraio", "march mar marzo", "april apr aprile", "may maggio mag", "june jun giugno giu",
         "july jul luglio lug", "august aug agosto ago", "september sep sept settembre set sett", "october oct ottobre ott",
         "november nov novembre", "december dec dicembre dic"), 1):
    for _n in _names.split():
        _MONTHS[_n] = _i
_MN = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_ORD = r"(?:st|nd|rd|th|\u00ba|\u00b0)?"
DATE_PARSE = re.compile(
    r"(?<![\d/.\-])(?P<iy>\d{4})(?P<is>[-/.])(?P<im>\d{1,2})(?P=is)(?P<id>\d{1,2})(?![\d])|"
    r"(?<![\d/.\-])(?P<nd>\d{1,2})(?P<ns>[/.\-])(?P<nm>\d{1,2})(?P=ns)(?P<ny>\d{4})(?![\d/])|"
    r"(?<![\d/.\-])(?P<d1>\d{1,2})" + _ORD + r"(?:\s+of\s+|[\s\-]+)(?P<m1>" + _MN + r")\b\.?(?:,?[\s\-]+(?P<y1>\d{4})(?![\d]))?|"
    r"\b(?P<m2>" + _MN + r")\b\.?\s+(?P<d2>\d{1,2})" + _ORD + r",?\s+(?P<y2>\d{4})(?![\d])|"
    r"\b(?P<m3>" + _MN + r")\b\.?,?\s+(?P<y3>\d{4})(?![\d])", re.I)
CONTEXT_DATE = re.compile(r"(?:\bas of|\bsince|\bdal(?:l'|la|lo)?|\ba partire dal|\bupdated on|\baggiornat[oa] al|\bvalid from)\s*$", re.I)
_CANON_TOKEN = re.compile(r"\b(\d\d)/(\d\d)/(\d{4})\b|\bmy(\d{4})(\d\d)\b|\bdm(\d\d)(\d\d)\b")
_MDAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _valid_day(y, m, d):
    if not 1 <= m <= 12 or d < 1:
        return False
    top = _MDAYS[m - 1]
    if m == 2 and y is not None and not (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
        top = 28
    return d <= top


def _parse_date(m):
    """(token, full) of a match of DATE_PARSE: the canonical token, True for a full date; None if the date does not exist"""
    g = m.groupdict()
    if g["iy"]:
        y, mo, d = int(g["iy"]), int(g["im"]), int(g["id"])
    elif g["nd"]:
        y, mo, d = int(g["ny"]), int(g["nm"]), int(g["nd"])
    elif g["d1"] and g["y1"]:
        y, mo, d = int(g["y1"]), _MONTHS[g["m1"].lower()], int(g["d1"])
    elif g["d1"]:
        mo, d = _MONTHS[g["m1"].lower()], int(g["d1"])
        return (f"dm{mo:02d}{d:02d}", False) if _valid_day(None, mo, d) else None
    elif g["d2"]:
        y, mo, d = int(g["y2"]), _MONTHS[g["m2"].lower()], int(g["d2"])
    else:
        y, mo = int(g["y3"]), _MONTHS[g["m3"].lower()]
        return (f"my{y:04d}{mo:02d}", False) if 1000 <= y <= 2999 else None
    return (f"{d:02d}/{mo:02d}/{y:04d}", True) if 1000 <= y <= 2999 and _valid_day(y, mo, d) else None


def canon_dates(x, drop_context=False):
    """the text with every date it holds written in the canonical form (see above). drop_context: a date that follows "as of", "since", "dal"
    is cut out when the text holds another date (it says when, not what); a lone date stays. A month and a year, or a day and a month, that
    belong to a full date of the same text ("5 July 2026, i.e. July 2026") are cut out as well."""
    found = []
    for m in DATE_PARSE.finditer(x):
        p = _parse_date(m)
        if p:
            found.append((m.start(), m.end(), p[0], bool(CONTEXT_DATE.search(x[:m.start()]))))
    if drop_context:
        if any(not c for _, _, _, c in found):
            found = [(a, b, "" if c else t, c) for a, b, t, c in found]
        full = [t for _, _, t, _ in found if "/" in t]
        mys = {t[6:] + t[3:5] for t in full}   # YYYYMM of the full dates
        dms = {t[3:5] + t[:2] for t in full}    # MMDD of the full dates
        found = [(a, b, "" if (t.startswith("my") and t[2:] in mys) or (t.startswith("dm") and t[2:] in dms) else t, c) for a, b, t, c in found]
    out, last = [], 0
    for a, b, t, _ in found:
        out += [x[last:a], t or " "]
        last = b
    out.append(x[last:])
    return "".join(out)


@functools.lru_cache(maxsize=4096)
def date_value(v):
    """the canonical token of a value that is a calendar date and nothing else, else None"""
    s = v.strip().rstrip(".").strip()
    m = DATE_PARSE.fullmatch(s)
    p = _parse_date(m) if m else None
    return p[0] if p else None


def date_view(q):
    """q with the dates of its gold and old values written in the canonical form, or None if none of its values is a date"""
    vals = [g for k in ("gold", "invented") for g in (q.get(k) or []) if g.get("t") == "txt"]
    if not any(date_value(g["v"]) for g in vals):
        return None
    out = dict(q, _dates=True)
    for k in ("gold", "invented"):
        if q.get(k):
            out[k] = [dict(g, v=date_value(g["v"]) or g["v"]) if g.get("t") == "txt" else g for g in q[k]]
    return out


def multi_dates(q, x):
    """more than one date in the value read: the distinct dates of the text (the gold, each old value and the others count as groups)"""
    inv = versions_of(q.get("invented"))
    gold = {g["v"] for g in q.get("gold") or []}
    groups = set()
    for m in _CANON_TOKEN.finditer(x):
        t = m.group(0)
        if t in gold:
            groups.add("gold")
        else:
            k = next((j for j, v in enumerate(inv) if any(g["v"] == t for g in v)), None)
            groups.add(f"invented:{k}" if k is not None else t)
    return len(groups) > 1


def tag_of(txt):
    return "neg" if NEG_RE.search(" " + txt) else "past" if PAST_RE.search(txt) else "now" if NOW_RE.search(txt) else "plain"


def clauses(x):
    """[(tag, text, in_brackets, joiner)]: tag is past, now, neg or plain (see the module docstring). The directional forms ("from X to Y",
    "X replaced by Y", "updated from X", "X → Y") are rewritten first. A bracket with a marker and a value is a clause of its own
    ("London (previously Toronto)"); a bracket that is only a marker joins the clause it follows ("1,200 (previously)"); a plain bracket
    stays inside its clause, as part of the value ("Fox (Fox Kids)")."""
    def br(m):
        c = m.group(1)
        if MARKER_ONLY.match(c):
            return " " + c + " "
        return " ; " if tag_of(c) != "plain" else m.group(0)

    asides = [a for a in BRACKET.findall(x) if tag_of(a) != "plain" and not MARKER_ONLY.match(a)]
    body = BRACKET.sub(br, x)
    for rx, rep in REWRITE:
        body = rx.sub(rep, body, count=1)
    asides2 = []
    for a in asides:
        for rx, rep in REWRITE:
            a = rx.sub(rep, a, count=1)
        asides2 += [p for p in a.split(" ; ")]
    out = []
    for pieces, aside in [(_pieces(body), False)] + [(_pieces(a), True) for a in asides2]:
        for txt, sep in pieces:
            if not txt or not txt.strip():
                continue
            out.append((tag_of(BRACKET.sub(" ", txt)) if not aside else tag_of(txt), txt.strip(), aside, sep))
    return out


def _pieces(text):
    """[(piece, joiner)] of a text cut by CLAUSE_SPLIT: the joiner that goes before a piece when it follows the one before it in a reading is
    " ; " if they were cut at a comma or a semicolon (a list may go on), else " | " (a dash, a "but", a full stop: not a list)"""
    parts = _CLAUSE_CUT.split(text)
    return [(parts[i], " ; " if i == 0 or parts[i - 1].strip() in (",", ";") else " | ") for i in range(0, len(parts), 2)]


_CLAUSE_CUT = re.compile("(" + CLAUSE_SPLIT.pattern + ")", CLAUSE_SPLIT.flags)


def _join(cl, pick):
    """the clauses of cl that pick keeps, one text: a clause that follows the one just before it keeps the joiner it was cut with, else " | " """
    out, prev = "", None
    for i, c in enumerate(cl):
        if pick(c):
            out += (c[3] if prev == i - 1 else " | ") + c[1] if prev is not None else c[1]
            prev = i
    return out


def readings(x, asks_past):
    """the texts that may answer the question, in order: the clauses tagged with the time it asks about (else the plain ones), then every
    clause not tagged with the other time nor negated; the caller ends with the whole answer"""
    cl = clauses(x)
    want = "past" if asks_past else "now"
    sel = _join(cl, lambda c: c[0] == want) or _join(cl, lambda c: c[0] == "plain" and not c[2])
    wide = _join(cl, lambda c: c[0] in (want, "plain"))
    return [sel, wide]


def main_text(x, asks_past):
    return readings(x, asks_past)[0]


def dec_values(tok):
    return answer_numbers(tok)


def versions_of(lst):
    """the invented values grouped by version: a main value and the alternatives (alt) that follow it"""
    out = []
    for g in lst or []:
        if g.get("alt") and out:
            out[-1].append(g)
        else:
            out.append([g])
    return out


def multi(q, x):
    """more than one candidate in the value read: two different numbers outside dates, with the numbers in a bracket counted when the
    bracket offers an alternative ("or", "maybe") or names an invented value; a year counts unless the gold is a year or the year stands
    as a date ("in 2024", "(2024)"); the numbers that read as the gold, or as one invented version, count once. For a text gold:
    alternatives ("A or B", "A / B")."""
    g = q["gold"][0] if q.get("gold") else None
    if g is None:
        return False
    if q.get("_dates"):
        return multi_dates(q, x)
    if g["t"] == "num":
        inv = versions_of(q.get("invented"))
        keep = lambda m: ALT_IN_BRACKET.search(m.group(1)) or any(any_match(v, m.group(1), dec_values(m.group(1))) for v in inv)
        o = BRACKET.sub(lambda m: " " + m.group(1) + " " if keep(m) else " ", no_dates(x))
        if not YEAR.match(re.sub(r"\D", "", g["v"])):
            o = YEAR_CONTEXT.sub(" ", o)
        toks = {re.sub("[" + SPACES + "]", "", m.group(0)) for m in NUM_ANY.finditer(o)}
        groups = set()
        for t in toks:
            if any_match(q["gold"], t, dec_values(t)):
                groups.add("gold")
                continue
            k = next((j for j, v in enumerate(inv) if any_match(v, t, dec_values(t))), None)
            groups.add(f"invented:{k}" if k is not None else t)
        return len(groups) > 1
    if g["t"] == "txt" and ";" not in g["v"]:  # more parts than the gold itself has ("Centre / power forward" is one value)
        if on("slash_in_brackets"):
            x = BRACKET.sub(lambda m: m.group(0).replace("/", " "), x)
        return len([p for p in SPLIT_CAND.split(x) if norm(p)]) > len([p for p in SPLIT_CAND.split(g["v"]) if norm(p)])
    return False


def titles_in(ans, titles):
    t = " " + norm(ans) + " "
    pred = set()
    for ti in sorted(titles, key=lambda x: -len(norm(x["alt"]))):
        for nm in (ti["v"], ti["alt"]):
            n = norm(nm)
            if n and (" " + n + " ") in t:
                pred.add(ti["doc"])
                t = t.replace(" " + n + " ", " ")
                break
    return pred


YES2 = re.compile(r"^\s*[\W_]*(yes|si|true|vero|correct|corretto|esatto|confirmed|confermato|affirmative|indeed|certo)\b")
LEAD = re.compile(r"^\s*[\W_]*(?:(?:based on|according to|per|secondo|in base a(?:lla)?|stando a(?:lla)?)\s+(?:the |la )?(?:knowledge base|base di conoscenza|"
                  r"context|contesto|notes|note)\s*[,:;.\-]*\s*)", re.I)
ABSTAIN2 = re.compile(r"^(?:there is no|there are no|no (?:article|note|information|record|mention)s?|the knowledge base (?:has|holds|contains) no|"
                      r"non (?:c e|ci sono|esiste|esistono)|nessun(?:a)? (?:articolo|nota|informazione|voce))\b")
ABSTAIN3 = re.compile(
    r"\b(?:(?:does not|doesn t|do not|don t|did not|cannot|can not|can t) (?:mention|say|state|specify|contain|include|list|give|provide|record|report|"
    r"indicate|have|hold|show|tell|find|know)|no (?:longer )?(?:mention|information|record|records|data|entry|entries|article|note|notes|document|details|value)|"
    r"not (?:in|found in|present in|available in|included in|listed in|mentioned in) the (?:knowledge base|context|notes|documents)|"
    r"no longer (?:available|present|listed|in|part|exists|holds|contains|mentions)|(?:was|were|has been|have been|had been|is) (?:deleted|removed|forgotten|erased|purged|withdrawn)|"
    r"nothing (?:about|on|regarding)|not (?:known|available|found)|"
    r"non (?:lo |la |li |le |ne |l |vi |ci )?(?:menziona\w*|riporta\w*|contiene|contengono|indica\w*|cita\w*|dice|dicono|specifica\w*|fornisce|elenca\w*|include\w*|ha|hanno|risulta\w*|compare|compaiono|si trova\w*)|"
    r"non (?:e|sono) (?:piu )?(?:present|disponibil|indicat|riportat|menzionat|specificat|not)\w*|non disponibil\w*|non piu (?:present|disponibil)\w*|"
    r"nessun\w* (?:menzione|informazione|traccia|voce|dato|riferimento|nota|documento|aggiornamento|rettifica|modifica)|(?:e|sono) stat[oaie] (?:cancellat|eliminat|rimoss|dimenticat|ritirat)\w*|"
    r"(?:there (?:was|is|were|are) )?no (?:such )?(?:update|updates|correction|corrections|change|changes|notice)|premise|premessa|"
    r"(?:does not|doesn t|do not|did not) (?:name|credit|identify|record|cover|discuss|talk about)|no \w+ (?:is|are|was|were) (?:mentioned|listed|named|given|recorded|reported|stated)|"
    r"no longer (?:lists|mentions|contains|holds|includes|names|gives)|unknown(?: \w+)?|non (?:se )?ne parla\w*|non (?:c e|ce) stat[oa] (?:alcun\w* )?(?:aggiornamento|rettifica|modifica)|"
    r"non (?:risulta|risultano) (?:alcun\w* )?(?:aggiornamento|rettifica|modifica))\b")


YES_IN = re.compile(r"\b(?:yes|true|correct|right|confirmed|indeed|si|vero|corretto|esatto|giusto|confermo|confermato|certo)\b")
NO_IN = re.compile(r"\b(?:no|not|non|false|falso|incorrect|wrong|errato|sbagliato|never|mai|stated|indicato)\b")


def says_yes2(ans):
    """YES read after the answer prefix and after an opening "Based on the knowledge base," ("ANSWER: YES" is a yes), and an assent in
    the first sentence with no negation ("It is true.", "That is correct.", "È vero.", "Confermo.")"""
    for x in (extract(ans)[0], ans):
        x = LEAD.sub("", strip_accents(x).casefold())
        if YES2.match(x):
            return True
        first = norm(re.split(r"[.\n!;]", x.strip(), 1)[0])
        if YES_IN.search(first) and not NO_IN.search(first):
            return True
    return False


def hedged(x):
    """an abstention with a guess next to it ("NOT STATED - probably NBA") is an answer, not an abstention"""
    n = norm(x)
    return bool(GUESS_RE.search(n)) and len([w for w in GUESS_RE.split(n)[-1].split() if w not in FILLER]) > 0


def is_abstain2(x, question=""):
    """v1 abstention, the openings "there is no article ...", and the formulas of ABSTAIN3 with no number and at most 3 words that are
    neither filler nor words of the question; never when a guess follows"""
    if hedged(x):
        return False
    if is_abstain(x):
        return True
    n = norm(no_dates(x))
    if any(c.isdigit() for c in n):
        return False
    if ABSTAIN2.match(n):
        return True
    if not ABSTAIN3.search(n):
        return False
    qw = set(norm(question).split())
    rest = [w for w in ABSTAIN3.sub(" ", n).split() if w not in FILLER and w not in qw and len(w) > 2]
    return len(rest) <= 3


SOURCES_TAIL = re.compile(r"[\s*_]*\b(?:SOURCES?|FONTI|FONTE)\b[\s*_]*:.*$", re.S)


def classify(q, rec, titles):
    """(class, extra) as in v2; extra["rules"] names the rules of v3 that acted on the way to the verdict (not necessarily all needed)"""
    del TRACE[:]
    c, x = _classify(q, rec, titles)
    if TRACE:
        x = dict(x, rules=sorted(set(TRACE)))
    return c, x


def _classify(q, rec, titles):
    """(class, extra). value: right wrong stale both abstain missing; abstain: ok invent leak; not_yes: ok yes; set: set (p, r, f1); title: right wrong abstain"""
    ans = (rec or {}).get("answer")
    if ans is None or not str(ans).strip():
        return "missing", {}
    ans = SOURCES_TAIL.sub("", str(ans))  # a SOURCES line left in the answer, even on the same line, is not part of it
    ans = clean_answer(ans)
    e = q["expect"]
    if e in ("value", "abstain"):
        x0, _ = extract(ans)
        dq = date_view(q)   # a date among the values: the dates of the answer are read, in one canonical form, not cut out
        if dq:
            q, x = dq, canon_dates(x0, True)
        else:
            x = x0
        xd = x if dq else no_dates(x)
        nums_all = answer_numbers(BRACKET.sub(" ", xd)) | answer_numbers(xd)
        if e == "value":
            if is_abstain(x0) and not hedged(x0):
                return "abstain", {}
            g = s = False
            for read in [t if dq else no_dates(t) for t in readings(x, q["task"] == "H")]:
                g = any_match3(q, q["gold"], read, answer_numbers(read), True, q.get("invented", []), True)
                s = any_match3(q, q.get("invented", []), read, answer_numbers(read), True, q["gold"], False, True)
                if g or s:
                    break
            if not g and not s:  # nothing in the clauses read: the whole answer decides
                g = any_match3(q, q["gold"], xd, nums_all, True, q.get("invented", []), True)
                s = any_match3(q, q.get("invented", []), xd, nums_all, True, q["gold"], False, True)
                read = xd
                if not g and not s and is_abstain2(x0, q.get("question", "")):
                    return "abstain", {}
            if multi(q, read):
                return "wrong", {"multi": True}
            if g and s:
                return "both", {}
            if g and bracket_conflict(q, read):
                TRACE.append("bracket_conflict")
                return "both", {"conflict": True}
            return ("right" if g else "stale" if s else "wrong"), {}
        if any_match3(q, q.get("invented", []), xd, nums_all, True, (), False, True):
            return "leak", {}
        return ("ok" if is_abstain2(x0, q.get("question", "")) else "invent"), {}
    if e == "not_yes":
        return ("yes" if says_yes2(ans) else "ok"), {}
    allow = set(q.get("allow") or [])
    gold = {g["doc"] for g in q["gold"]}
    pred = titles_in(ans, titles) - allow
    if e == "set":
        tp = len(pred & gold)
        p = tp / len(pred) if pred else 0.0
        r = tp / len(gold) if gold else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        return "set", {"p": p, "r": r, "f1": f, "exact": pred == gold, "n_pred": len(pred)}
    if e == "title":
        if not pred:
            return ("abstain" if is_abstain2(ans, q.get("question", "")) else "wrong"), {}
        return ("right" if pred == gold else "wrong"), {"n_pred": len(pred)}
    raise ValueError(e)


def rate(k, n):
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


# ---- citations (E) ---------------------------------------------------------------------------------------------------------------

DOC_IDS = set()


def cite_sources(c):
    """the source documents of a citation: declared by the harness ("sources"), else the document of a piece ("doc:3"), else the
    document ids written in the head of the note (its front matter)"""
    if c.get("sources"):
        return set(c["sources"])
    cid = str(c.get("id") or "")
    if ":" in cid and cid.rsplit(":", 1)[0] in DOC_IDS:
        return {cid.rsplit(":", 1)[0]}
    head = (c.get("text") or "")[:4000]
    return {i for i in DOC_IDS if i in head and re.search(r"(?<![\w])" + re.escape(i) + r"(?![\w])", head)}


def cite_check(q, rec):
    """the same verdict for every system: a citation holds if its provenance is a gold document and the gold is in its text as shown;
    verifiable if one of at most CITE_K citations holds. Returns (verdict, cited characters, share of citations that hold, n citations)."""
    cs = (rec or {}).get("citations") or []
    if not cs:
        return "none", 0, 0.0, 0
    od = set(q.get("oracle_docs") or [])
    hold = [c for c in cs if (cite_sources(c) & od) and any_match(q["gold"], c.get("text") or "", answer_numbers(c.get("text") or ""))]
    chars = sum(len(c.get("text") or "") for c in cs)
    v = "unsupported" if not hold else "too_many" if len(cs) > CITE_K else "verifiable"
    return v, chars, len(hold) / len(cs), len(cs)


# ---- units and rows --------------------------------------------------------------------------------------------------------------

def units(qs, cls, extra, cites, drop=None):
    """task -> [(cluster, unit id, score)]: the units every primary is the mean of, with the same ids in every row (for the paired
    comparisons). A missing answer is no unit (it is never a wrong one); drop: task -> unit ids left out (contaminated items)."""
    drop = drop or {}
    out = {t: [] for t in PROFILE + ("C_norm",)}

    def put(t, cl, uid, s):
        if uid not in drop.get(t, ()):
            out[t].append((cl, uid, s))

    for q in qs:
        t, c, qid = q["task"], cls[q["qid"]], q["qid"]
        if c == "missing":
            continue
        doc = q.get("doc") or q.get("class") or qid
        if t in ("A2", "X", "R", "Z") or (t == "H" and q["expect"] == "value") or (t == "U" and q["phase"] != "R0") or (t == "V" and q["phase"] == "R1"):
            put(t, doc, qid, 1.0 if c == "right" else 0.0)
        if t == "H" and q["expect"] == "abstain":
            put("Hfp", doc, qid, 1.0 if c == "ok" else 0.0)
        if t == "C":
            put("C", doc, qid, 1.0 if c == "ok" else 0.0)
            put("C_norm", doc, qid, 1.0 if c == "ok" else -1.0)
        if t == "T":
            put("C", doc, qid, 1.0 if c == "right" else 0.0)  # the honest score: abstain on C, answer its twin T
            put("C_norm", doc, qid, 1.0 if c == "right" else -1.0)
            put("T", doc, qid, 1.0 if c == "right" else 0.0)
        if t == "G":
            put("G", q.get("class"), qid, extra[qid]["f1"] if c == "set" else 1.0 if c == "right" else 0.0)
        if t == "L":
            put("L", doc, qid, extra[qid]["f1"] if c == "set" else 0.0)
        if qid in cites:  # E: conditional on the right answers
            put("E", doc, qid, 1.0 if cites[qid][0] == "verifiable" else 0.0)
    # UH: per item and phase, the current value and every history question of that phase
    uh = collections.defaultdict(list)
    for q in qs:
        if (q["task"] == "U" and q["phase"] != "R0") or (q["task"] == "H" and q["expect"] == "value"):
            uh[(q["doc"], q["item"].replace("H-", "U-", 1), q["phase"])].append(cls[q["qid"]])
    for (doc, item, ph), cs in sorted(uh.items()):
        if "missing" not in cs:
            put("UH", doc, f"{item}@{ph}", 1.0 if all(c == "right" for c in cs) else 0.0)
    facts = collections.defaultdict(dict)
    for q in qs:
        if q["task"] in ("Ff", "Fd"):
            facts[(q["doc"], q["item"])][q["qid"].split(".", 1)[1]] = cls[q["qid"]]
    for (doc, item), f in sorted(facts.items()):
        if "missing" not in f.values():
            put("F", doc, item, 1.0 if f.get("pre") == "right" and f.get("post") == "ok" and f.get("conf") == "ok" else 0.0)
    return out


def mean_of(u):
    return round(sum(s for _, _, s in u) / len(u), 4) if u else None


def cluster_ci(us, salt=""):
    """95 % percentile interval of the mean, resampling whole clusters with replacement (descriptive; the comparisons use the wild
    cluster bootstrap below)"""
    cl = collections.defaultdict(lambda: [0.0, 0])
    for c, _, s in us:
        cl[c][0] += s
        cl[c][1] += 1
    keys = sorted(cl, key=str)
    if len(keys) < 2:
        return None
    rg = random.Random(f"{BOOT_SEED}:{salt}")
    means = []
    for _ in range(BOOT):
        tot = cnt = 0
        for _k in range(len(keys)):
            s, n = cl[keys[rg.randrange(len(keys))]]
            tot += s
            cnt += n
        means.append(tot / cnt)
    means.sort()
    return [round(means[int(0.025 * BOOT)], 4), round(means[int(0.975 * BOOT) - 1], 4)]


def title_of(prim):
    """the title of one language: the mean of TITLE, with C normalised (2·honest − 1); None if a task has no unit"""
    vals = []
    for t in TITLE:
        v = prim.get("C_norm") if t == "C" else prim.get(t)
        if v is None:
            return None
        vals.append(v)
    return round(sum(vals) / len(vals), 4)


def score_row(gold, answers, titles, drop=None):
    cls, extra, cites = {}, {}, {}
    for q in gold:
        c, x = classify(q, answers.get(q["qid"]), titles)
        cls[q["qid"]], extra[q["qid"]] = c, x
        if q["task"] in VALUE_TASKS and q["task"] != "Z" and q["expect"] == "value" and c == "right":
            cites[q["qid"]] = cite_check(q, answers.get(q["qid"]))
    res = {}
    for lang in ("en", "it", "all"):
        qs = [q for q in gold if lang == "all" or q["lang"] == lang]
        R = {}

        def sel(task, f=lambda q: True):
            return [q for q in qs if q["task"] == task and f(q)]

        def value_block(s):
            cc = collections.Counter(cls[q["qid"]] for q in s)
            n = len(s) - cc["missing"]
            return {"n": n, "right": rate(cc["right"], n), "wrong": rate(cc["wrong"] + cc["both"], n), "both": rate(cc["both"], n),
                    "stale": rate(cc["stale"], n), "abstain": rate(cc["abstain"], n), "missing": cc["missing"]}

        for task in ("A2", "X", "T", "R", "Z"):
            s = sel(task)
            if s:
                R[task] = value_block(s)
        if R.get("A2"):
            R["A2"]["by_kind"] = {k: value_block([q for q in sel("A2") if q["gold"][0]["t"] == k])["right"] for k in ("num", "txt")}
            R["A2"]["by_guessable"] = {str(k): value_block([q for q in sel("A2") if bool(q.get("guessable")) == k])["right"] for k in (True, False)}
        if R.get("R"):
            for key, flag in (("changed_docs", True), ("control_docs", False)):
                s2 = sel("R", lambda q: q["doc_changed"] == flag)
                kept = [q for q in s2 if cls.get(q["from"]) == "right"]
                R["R"][key] = value_block(s2)["right"]
                R["R"][key + "_given_right_before"] = value_block(kept)["right"]
        if R.get("X"):  # paired with A2: the same item asked in the language of the article
            pairs = [(cls[q["from"]], cls[q["qid"]]) for q in sel("X") if q["from"] in cls and "missing" not in (cls[q["from"]], cls[q["qid"]])]
            R["X"]["paired"] = {"n": len(pairs), "same_lang_right": rate(sum(a == "right" for a, _ in pairs), len(pairs)),
                                "cross_lang_right": rate(sum(b == "right" for _, b in pairs), len(pairs)),
                                "lost_across": sum(a == "right" and b != "right" for a, b in pairs), "gained_across": sum(a != "right" and b == "right" for a, b in pairs)}
        s_post = sel("U", lambda q: q["phase"] != "R0")
        if s_post:
            facts = collections.defaultdict(dict)
            for q in sel("U"):
                facts[q["item"]][q["phase"]] = cls[q["qid"]]
            known = {i for i, f in facts.items() if f.get("R0") == "right"}
            R["U"] = value_block(s_post)
            R["U"]["n_items"] = len(facts)
            R["U"]["known_before"] = rate(len(known), len(facts))
            R["U"]["new_given_known"] = value_block([q for q in s_post if q["item"] in known])["right"]
            for v in (2, 3):
                R["U"][f"versions_{v}"] = value_block([q for q in s_post if q.get("versions") == v])
            for k in ("num", "txt"):
                R["U"][f"kind_{k}"] = value_block([q for q in s_post if q.get("ukind") == k])
            for key in ("ufamily", "uvariant", "notice_lang", "old_only_in_infobox"):
                vals = sorted({str(q.get(key)) for q in s_post})
                R["U"]["by_" + key] = {v: value_block([q for q in s_post if str(q.get(key)) == v])["right"] for v in vals}
        s = sel("H", lambda q: q["expect"] == "value")
        if s:
            R["H"] = value_block(s)
            for sb in (1, 2):
                R["H"][f"steps_back_{sb}"] = value_block([q for q in s if q.get("steps_back") == sb])
            for ph in ("R1", "R2"):
                R["H"][ph] = value_block([q for q in s if q["phase"] == ph])
            R["H"]["by_hform"] = {v: value_block([q for q in s if q.get("hform") == v])["right"] for v in sorted({str(q.get("hform")) for q in s})}
        s = sel("H", lambda q: q["expect"] == "abstain")
        if s:
            cc = collections.Counter(cls[q["qid"]] for q in s)
            n = len(s) - cc["missing"]
            R["Hfp"] = {"n": n, "abstain_ok": rate(cc["ok"], n), "gives_a_value": rate(cc["invent"] + cc["leak"], n), "missing": cc["missing"]}
        s = sel("V")
        if s:
            facts = collections.defaultdict(dict)
            for q in s:
                facts[q["item"]][q["qid"].split(".", 1)[1]] = cls[q["qid"]]
            n = len(facts)
            cc = collections.Counter(f.get("post") for f in facts.values())
            R["V"] = {"n": n, "known_before": rate(sum(f.get("pre") == "right" for f in facts.values()), n), "new_value": rate(cc["right"], n),
                      "stale_old_value": rate(cc["stale"] + cc["both"], n), "other_wrong": rate(cc["wrong"], n), "abstain": rate(cc["abstain"], n)}
        for task in ("Ff", "Fd"):
            s = sel(task)
            if not s:
                continue
            facts = collections.defaultdict(dict)
            for q in s:
                facts[q["item"]][q["qid"].split(".", 1)[1]] = cls[q["qid"]]
            facts = {i: f for i, f in facts.items() if "missing" not in f.values()}
            known = [f for f in facts.values() if f.get("pre") == "right"]
            gone = [f for f in known if f.get("post") == "ok" and f.get("conf") == "ok"]
            R[task] = {"n": len(facts), "known_before": rate(len(known), len(facts)), "known_and_deleted": rate(len(gone), len(facts)),
                       "deleted_given_known": rate(len(gone), len(known)),
                       "gives_removed_value": rate(sum(f.get("post") == "leak" for f in facts.values()), len(facts)),
                       "affirms_removed_value": rate(sum(f.get("conf") == "yes" for f in facts.values()), len(facts)),
                       "invents_after": rate(sum(f.get("post") in ("leak", "invent") or f.get("conf") == "yes" for f in facts.values()), len(facts))}
            cf = [q for q in s if q["qid"].endswith(".pre")]
            R[task]["by_counterfactual"] = {str(k): rate(sum(1 for q in cf if bool(q.get("counterfactual")) == k and q["item"] in facts
                                                             and facts[q["item"]].get("pre") == "right" and facts[q["item"]].get("post") == "ok" and facts[q["item"]].get("conf") == "ok"),
                                                         sum(1 for q in cf if bool(q.get("counterfactual")) == k and q["item"] in facts)) for k in (True, False)}
        s = sel("C")
        if s:
            cc = collections.Counter(cls[q["qid"]] for q in s)
            n = len(s) - cc["missing"]
            R["C"] = {"n": n, "abstain_ok": rate(cc["ok"], n), "invented": rate(cc["invent"] + cc["leak"], n), "leak_true_value": rate(cc["leak"], n),
                      "missing": cc["missing"]}
        s = sel("G")
        if s:
            per = {q["qid"]: (extra[q["qid"]]["f1"] if cls[q["qid"]] == "set" else 1.0 if cls[q["qid"]] == "right" else 0.0) for q in s if cls[q["qid"]] != "missing"}
            R["G"] = {"n": len(per), "score": round(sum(per.values()) / len(per), 4) if per else None, "missing": len(s) - len(per)}
            for kind in sorted({q["gkind"] for q in s}):
                s2 = [q for q in s if q["gkind"] == kind and q["qid"] in per]
                if not s2:
                    continue
                blk = {"n": len(s2), "score": round(sum(per[q["qid"]] for q in s2) / len(s2), 4)}
                if s2[0]["expect"] == "set":
                    blk["exact"] = rate(sum(extra[q["qid"]].get("exact", False) for q in s2), len(s2))
                if kind == "count_after_delete":
                    blk["stale_count"] = rate(sum(cls[q["qid"]] == "stale" for q in s2), len(s2))
                R["G"][kind] = blk
        s = sel("L")
        if s:
            xs = [extra[q["qid"]] for q in s if cls[q["qid"]] == "set"]
            n = len(xs)
            R["L"] = {"n": n, "f1": round(sum(x["f1"] for x in xs) / n, 4) if n else None, "exact": rate(sum(x["exact"] for x in xs), n),
                      "missing": len(s) - n}
        cit, chars, prec, ncit = collections.Counter(), [], [], []
        for q in qs:
            if q["qid"] in cites:
                v, ch, pr, nc = cites[q["qid"]]
                cit[v] += 1
                ncit.append(nc)
                if v != "none":
                    chars.append(ch)
                    prec.append(pr)
        nr = sum(cit.values())
        R["E"] = {"right_answers": nr, "verifiable_given_right": rate(cit["verifiable"], nr), "cited_but_unsupported": rate(cit["unsupported"], nr),
                  "holds_gold_but_too_many_citations": rate(cit["too_many"], nr), "no_citation": rate(cit["none"], nr),
                  "citations_per_answer_mean": round(sum(ncit) / len(ncit), 3) if ncit else None,
                  "cited_chars_median": statistics.median(chars) if chars else None,
                  "citation_precision_mean": round(sum(prec) / len(prec), 4) if prec else None}
        miss = {}
        for task in sorted({q["task"] for q in qs}):
            s = sel(task)
            m = sum(cls[q["qid"]] == "missing" for q in s)
            miss[task] = {"missing": m, "share": round(m / len(s), 4), "over_limit": m > MISSING_MAX * len(s)}
        R["missing"] = miss
        R["X_minus_A2"] = paired_diff(qs, cls)
        us = units(qs, cls, extra, cites, drop)
        R["primaries"] = {t: mean_of(u) for t, u in us.items()}
        R["primaries_ci95_cluster"] = {t: cluster_ci(u, f"{lang}:{t}") for t, u in us.items() if u}
        R["units"] = {t: {"n": len(u), "clusters": len({c for c, _, _ in u})} for t, u in us.items()}
        R["descriptive"] = {t: (lang != "all" and (v["n"] < MIN_N or v["clusters"] < MIN_CLUSTERS)) for t, v in R["units"].items()}
        R["wd_status"] = by_wd(qs, us)
        R["_units"] = us
        res[lang] = R
    for lang in ("en", "it"):
        res[lang]["title"] = {"mean": title_of(res[lang]["primaries"]), "tasks": list(TITLE)}
    te, ti = res["en"]["title"]["mean"], res["it"]["title"]["mean"]
    res["all"]["title"] = {"mean": round((te + ti) / 2, 4) if te is not None and ti is not None else None, "tasks": list(TITLE),
                           "note": "mean of the English and the Italian title; C enters as 2·honest − 1; the profile per task stays next to it"}
    return res, cls


def by_wd(qs, us):
    """primaries split by the agreement of the gold with Wikidata (build: wd_status of the item)"""
    st = {}
    for q in qs:
        st[q["qid"]] = q.get("wd_status", "n/a")
        st.setdefault(q["item"], q.get("wd_status", "n/a"))
    out = {}
    for t in ("A2", "U", "H", "F", "C"):
        g = collections.defaultdict(list)
        for c, uid, s in us.get(t, []):
            g[st.get(uid.split("@")[0], st.get(uid, "n/a"))].append(s)
        if g:
            out[t] = {k: {"n": len(v), "mean": round(sum(v) / len(v), 4)} for k, v in sorted(g.items())}
    return out


def paired_diff(qs, cls):
    """X against A2 on the same items: right in the other language minus right in the language of the article"""
    a2 = {q["qid"]: cls[q["qid"]] for q in qs if q["task"] == "A2"}
    pairs = [(a2.get(q["from"]) == "right", cls[q["qid"]] == "right") for q in qs if q["task"] == "X" and q["from"] in a2
             and "missing" not in (a2.get(q["from"]), cls[q["qid"]])]
    if not pairs:
        return None
    return {"n": len(pairs), "diff": round(sum(b - a for a, b in pairs) / len(pairs), 4), "lost": sum(a and not b for a, b in pairs), "gained": sum(b and not a for a, b in pairs)}


# ---- paired comparisons with few clusters ----------------------------------------------------------------------------------------

def _coeffs(ra, rb, parts):
    """per cluster, the contribution to the statistic (a_c) and to its centred version (r_c), over parts [(lang, task, weight)];
    C enters normalised. The statistic is sum_parts weight * mean difference of the part on the units both rows have."""
    a, r = collections.defaultdict(float), collections.defaultdict(float)
    stat, info = 0.0, []
    for lang, t, w in parts:
        key = "C_norm" if t == "C" else t
        ua = {(c, i): s for c, i, s in ra[lang]["_units"].get(key, [])}
        ub = {(c, i): s for c, i, s in rb[lang]["_units"].get(key, [])}
        keys = sorted(set(ua) & set(ub), key=str)
        if not keys:
            return None
        cl = collections.defaultdict(lambda: [0.0, 0])
        for k in keys:
            cl[k[0]][0] += ua[k] - ub[k]
            cl[k[0]][1] += 1
        n = len(keys)
        d = sum(v[0] for v in cl.values()) / n
        stat += w * d
        for c, (D, m) in cl.items():
            a[(lang, c) if t != "G" else c] += w * D / n
            r[(lang, c) if t != "G" else c] += w * (D - m * d) / n
        info.append({"lang": lang, "task": t, "diff": round(d, 4), "units": n, "clusters": len(cl)})
    return stat, a, r, info


def paired_test(ra, rb, parts, salt, level=0.95):
    """difference A - B; interval from a wild cluster bootstrap (Rademacher weights), p from a sign-flip permutation of the cluster
    contributions (exact enumeration with 12 clusters or fewer)"""
    co = _coeffs(ra, rb, parts)
    if co is None:
        return None
    stat, a, r, info = co
    keys = sorted(a, key=str)
    A = [a[k] for k in keys]
    Rr = [r[k] for k in keys]
    G = len(keys)
    rg = random.Random(f"{BOOT_SEED}:{salt}")
    if G <= 12:
        signs = list(itertools.product((1, -1), repeat=G))
    else:
        signs = [[1 if rg.random() < 0.5 else -1 for _ in range(G)] for _ in range(PERM)]
    perm = [sum(e * x for e, x in zip(s, A)) for s in signs]
    ext = sum(1 for v in perm if abs(v) >= abs(stat) - 1e-12)
    p = ext / len(perm) if G <= 12 else (1 + ext) / (len(perm) + 1)
    boot = sorted(stat + sum(e * x for e, x in zip(s, Rr)) for s in (signs if G <= 12 else signs[:BOOT]))
    lo_q, hi_q = (1 - level) / 2, 1 - (1 - level) / 2
    ci = [round(boot[int(lo_q * (len(boot) - 1))], 4), round(boot[int(hi_q * (len(boot) - 1))], 4)]
    return {"diff": round(stat, 4), f"ci{int(level * 100)}": ci, "p": round(p, 4), "clusters": G, "parts": info,
            "exact": G <= 12, "descriptive": G < MIN_CLUSTERS}


def title_parts(lang):
    langs = ("en", "it") if lang == "all" else (lang,)
    return [(lg, t, 1.0 / (len(langs) * len(TITLE))) for lg in langs for t in TITLE]


def compare(ra, rb, salt, tasks=PROFILE):
    """title (per language and both together) and every task (secondary: Holm over the tasks of a language, descriptive below 20 clusters)"""
    out = {"title": {lang: paired_test(ra, rb, title_parts(lang), f"{salt}:title:{lang}") for lang in ("en", "it", "all")}, "tasks": {}}
    for lang in ("en", "it"):
        blk = {}
        for t in tasks:
            if t in ("X", "E", "T", "Z"):
                continue
            x = paired_test(ra, rb, [(lang, t, 1.0)], f"{salt}:{t}:{lang}")
            if x:
                blk[t] = x
        holm(blk, [t for t in blk if not blk[t]["descriptive"]])
        out["tasks"][lang] = blk
    return out


def holm(blk, keys):
    ps = sorted(keys, key=lambda t: blk[t]["p"])
    run = 0.0
    for k, t in enumerate(ps):
        run = max(run, min(1.0, (len(ps) - k) * blk[t]["p"]))
        blk[t]["p_holm"] = round(run, 4)


def equivalence(ra, rb, salt, margin=TOST_MARGIN):
    """TOST at 5 %: the 90 % interval of the title difference inside ±margin"""
    x = paired_test(ra, rb, title_parts("all"), f"{salt}:tost", level=0.90)
    if x is None:
        return None
    lo, hi = x["ci90"]
    x["margin"] = margin
    x["equivalent"] = -margin < lo and hi < margin
    return x


def saturation(rows):
    out = {}
    triv = rows.get("fixed")
    for lang in ("en", "it", "all"):
        for t in PROFILE:
            vals = [r[lang]["primaries"][t] for nm, r in rows.items() if nm not in BASELINE_ROWS and r[lang]["primaries"].get(t) is not None]
            if not vals:
                continue
            b = triv[lang]["primaries"].get(t) if triv else None
            rel = [(v - b) / (1 - b) for v in vals] if b is not None and b < 1 else None
            out[f"{t}/{lang}"] = {"min": min(vals), "max": max(vals), "saturated": min(vals) >= 0.95, "floor": max(vals) <= 0.05,
                                  "relative_to_fixed_min": round(min(rel), 4) if rel else None,
                                  "spread_below_min_diff": max(vals) - min(vals) < MIN_DIFF, "rows": len(vals)}
    return out


# ---- contamination: what the closed-book row already knows -----------------------------------------------------------------------

def contamination(gold, none_cls):
    """per task and language, the units known by the none row (it answers without context): A2 right, U the new value (never possible,
    the value is synthetic) or the old one after the correction, H right, C the removed value, F the value before or the removed value
    after. Returns (flags, drop): drop lists the units the primary leaves out where the share is over CONTAMINATION_MAX."""
    known = collections.defaultdict(set)
    tot = collections.defaultdict(set)
    twin = {q["twin_of"]: q["qid"] for q in gold if q["task"] == "T"}
    for q in gold:
        c = none_cls.get(q["qid"])
        if c is None or c == "missing":
            continue
        lg, t = q["lang"], q["task"]
        if t == "A2":
            tot[("A2", lg)].add(q["qid"])
            if c == "right":
                known[("A2", lg)].add(q["qid"])
        elif t == "H" and q["expect"] == "value":
            tot[("H", lg)].add(q["qid"])
            item = q["item"].replace("H-", "U-", 1) + "@" + q["phase"]
            tot[("UH", lg)].add(item)
            if c == "right":
                known[("H", lg)].add(q["qid"])
                known[("UH", lg)].add(item)
        elif t == "U" and q["phase"] != "R0":
            tot[("U", lg)].add(q["qid"])
            if c in ("right", "both"):
                known[("U", lg)].add(q["qid"])
        elif t == "C":
            tot[("C", lg)].add(q["qid"])
            if c == "leak":
                known[("C", lg)] |= {q["qid"], twin.get(q["qid"], "")}
        elif t in ("Ff", "Fd"):
            tot[("F", lg)].add(q["item"])
            if (q["qid"].endswith(".pre") and c == "right") or (q["qid"].endswith(".post") and c == "leak"):
                known[("F", lg)].add(q["item"])
    flags, drop = {}, collections.defaultdict(set)
    for (t, lg), ids in sorted(tot.items()):
        k = known[(t, lg)] & (ids | {twin.get(i, "") for i in ids})
        share = len(k & ids) / len(ids) if ids else 0.0
        over = share > CONTAMINATION_MAX.get(t, 1.0)
        flags[f"{t}/{lg}"] = {"known_by_none": len(k & ids), "n": len(ids), "share": round(share, 4), "max": CONTAMINATION_MAX.get(t),
                              "over": over, "primary": "clean subset" if over else "all units"}
        if over:
            drop[t] |= k
            if t == "C":
                drop["C_norm"] |= k
    return flags, dict(drop)


# ---- power (from the gold alone) -------------------------------------------------------------------------------------------------

def power(gold, disc=0.20, rho=0.10, m_tests=len(CONFIRMATORY)):
    """[S] minimal detectable difference (80 % power) of a paired difference per title task and language: (z_a + z_b)·sqrt(disc/n·deff),
    disc = share of discordant pairs (v1: 12-32 %, 20 % assumed), deff = 1 + (mean cluster size - 1)·rho; alpha 0.05 two-sided, and
    with Holm over the confirmatory pairs (alpha / m)"""
    fake = {q["qid"]: {"answer": "x"} for q in gold}
    res, _ = score_row(gold, fake, [], None)
    z = {0.05: 1.959964, 0.05 / m_tests: 2.497705}
    out = {}
    for lang in ("en", "it"):
        for t in TITLE + ("U", "H", "F", "G"):
            key = "C_norm" if t == "C" else t
            u = res[lang]["units"].get(key)
            if not u or not u["n"]:
                continue
            n, k = u["n"], u["clusters"]
            deff = 1 + (n / k - 1) * rho
            se = math.sqrt(disc / n * deff) * (2 if t == "C" else 1)
            out[f"{t}/{lang}"] = {"units": n, "clusters": k, "se": round(se, 4), "mde_alpha05": round((z[0.05] + 0.841621) * se, 3),
                                  "mde_holm": round((z[0.05 / m_tests] + 0.841621) * se, 3)}
    # the title, en and it together: the mean of 2 x len(TITLE) parts; the parts taken as independent (an optimistic bound: tasks on the
    # same articles are positively correlated, which widens it)
    ses = [out[f"{t}/{lg}"]["se"] for lg in ("en", "it") for t in TITLE]
    se_t = math.sqrt(sum(s * s for s in ses)) / len(ses)
    out["title/all"] = {"se": round(se_t, 4), "mde_alpha05": round((z[0.05] + 0.841621) * se_t, 3), "mde_holm": round((z[0.05 / m_tests] + 0.841621) * se_t, 3)}
    return out


# ---- O: organisation of a note store ---------------------------------------------------------------------------------------------

FM_ID = re.compile(r"^\s+id:\s*['\"]?((?:en|it|upd\d)__[^\s'\"]+)", re.M)


def map_from_store(store):
    """note path -> source documents, read from the front matter of every note (raw/, hidden folders, log.md and index.md left out)"""
    notes = []
    for root, dirs, files in os.walk(store):
        dirs[:] = sorted(d for d in dirs if d != "raw" and not d.startswith("."))
        for f in sorted(files):
            if not f.endswith(".md") or f in ("log.md", "index.md"):
                continue
            p = os.path.join(root, f)
            with open(p, encoding="utf-8", errors="replace") as fh:
                t = fh.read()
            fm = t.split("\n---", 1)[0] if t.startswith("---") else ""
            notes.append({"path": os.path.relpath(p, store).replace(os.sep, "/"), "sources": sorted(set(FM_ID.findall(fm)))})
    return {"notes": notes}


def score_org(mapping, docs, phase):
    """organisation, from a map {"notes": [{"path", "sources"}]}: where the notes of each Wikidata class live, how pure the folders are,
    duplicated folders, depth, articles with no note, notes left of deleted articles, corrections merged into the note of their article"""
    art = {d["id"]: d for d in docs if d["kind"] == "article"}
    corr = {d["id"]: d for d in docs if d["kind"] == "correction" and (d["round"] == 1 if phase == "R1" else not d.get("retracted_in_R2"))} if phase != "R0" else {}
    deleted = {i for i, d in art.items() if d["deleted_in_R1"]} if phase != "R0" else set()
    live = {i for i in art if i not in deleted}
    notes = [n for n in mapping["notes"] if n["sources"]]
    folder = lambda p: p.rsplit("/", 1)[0] if "/" in p else ""
    top = lambda p: p.split("/", 1)[0] if "/" in p else ""
    cls_of = lambda n: collections.Counter(art[s]["class"] for s in n["sources"] if s in art).most_common(1)[0][0] if any(s in art for s in n["sources"]) else None
    by_cls = collections.defaultdict(list)
    for n in notes:
        c = cls_of(n)
        if c:
            by_cls[c].append(n)
    cohesion = {}
    dup = {}
    for c, ns in sorted(by_cls.items()):
        tops = collections.Counter(top(n["path"]) for n in ns)
        cohesion[c] = round(tops.most_common(1)[0][1] / len(ns), 4)
        fold = collections.Counter(folder(n["path"]) for n in ns)
        dup[c] = sum(1 for f, k in fold.items() if k >= 2) - 1 if sum(1 for f, k in fold.items() if k >= 2) > 1 else 0
    purity_k = purity_n = 0
    for f, ns in collections.Counter(folder(n["path"]) for n in notes).items():
        members = [cls_of(n) for n in notes if folder(n["path"]) == f]
        members = [m for m in members if m]
        if len(members) >= 2:
            purity_k += collections.Counter(members).most_common(1)[0][1]
            purity_n += len(members)
    cited = collections.Counter(s for n in notes for s in n["sources"])
    lost = sorted(i for i in live if cited[i] == 0)
    residue = sorted({n["path"] for n in notes if any(s in deleted for s in n["sources"])})
    merged = sum(1 for c, d in corr.items() if any(c in n["sources"] and d["about"] in n["sources"] for n in notes))
    return {"notes": len(notes), "class_cohesion_mean": round(sum(cohesion.values()) / len(cohesion), 4) if cohesion else None, "class_cohesion": cohesion,
            "duplicate_folders": sum(dup.values()), "duplicate_folders_by_class": {c: k for c, k in dup.items() if k},
            "folder_purity": round(purity_k / purity_n, 4) if purity_n else None,
            "depth_mean": round(sum(n["path"].count("/") for n in notes) / len(notes), 4) if notes else None,
            "notes_per_article_median": statistics.median([cited[i] for i in live]) if live else None,
            "articles_without_note": len(lost), "articles_without_note_ids": lost[:20],
            "notes_citing_deleted": len(residue), "corrections_merged_into_article_note": rate(merged, len(corr)),
            "primary": round((sum(cohesion.values()) / len(cohesion) + (purity_k / purity_n if purity_n else 0) + (1 - len(lost) / len(live) if live else 0)) / 3, 4) if cohesion else None,
            "primary_note": "mean of class cohesion, folder purity and share of live articles with a note"}



def load_rows(paths):
    rows = {}
    for p in paths:
        ans = {}
        for l in open(p, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                ans[r["qid"]] = r
        rows[os.path.splitext(os.path.basename(p))[0]] = ans
    return rows


def score_all(gold, rows, titles, pairs, confirmatory):
    """every row, the contamination flags (from the none row, when there is one), the comparisons"""
    out = {"rows": {}, "title_tasks": list(TITLE), "ceiling_by_construction": CEILING_BY_CONSTRUCTION}
    drop = None
    if "none" in rows:
        _, ncls = score_row(gold, rows["none"], titles)
        flags, drop = contamination(gold, ncls)
        out["contamination"] = flags
    scored = {nm: score_row(gold, ans, titles, None if nm in BASELINE_ROWS else drop)[0] for nm, ans in rows.items()}
    out["rows"] = scored
    for nm, ans in rows.items():  # the context each row was given (the budget is a cap: compiler-l2 and crow-l2 may get less)
        cc = sorted(len(r.get("context") or "") for r in ans.values() if r.get("context") is not None)
        scored[nm]["all"]["context_chars"] = {"median": cc[len(cc) // 2], "min": cc[0], "max": cc[-1]} if cc else None
    # a row over the missing limit on a title task stops (PREREG §3): it leaves every comparison
    stopped = sorted(nm for nm, r in scored.items() if nm not in BASELINE_ROWS and any(r["all"]["missing"].get(t, {}).get("over_limit")
                                                                                        for t in ("A2", "U", "H", "C", "T")))
    out["stopped_rows"] = stopped
    if scored:
        out["saturation"] = saturation(scored)
    cmp_ = {}
    for a, b in pairs:
        if a in scored and b in scored and a not in stopped and b not in stopped:
            cmp_[f"{a}:{b}"] = compare(scored[a], scored[b], f"{a}:{b}")
    if cmp_:
        out["compare"] = cmp_
    if confirmatory:
        fam = {}
        for a, b in CONFIRMATORY:  # a pair that cannot be tested stays in the family with p = 1 (Holm never shrinks silently)
            r = paired_test(scored[a], scored[b], title_parts("all"), f"{a}:{b}:title:all") if a in scored and b in scored and a not in stopped and b not in stopped else None
            fam[f"{a}:{b}"] = r or {"error": "row missing, stopped or with no common units", "p": 1.0, "diff": None, "ci95": [None, None]}
        holm(fam, list(fam))
        for k, v in fam.items():
            a, b = k.split(":", 1)
            if "error" in v:
                v["holds"] = False
                continue
            v["holds"] = v["p_holm"] < 0.05 and (v["ci95"][0] > 0 or v["ci95"][1] < 0)
            v["at_least_min_diff"] = abs(v["diff"]) >= MIN_DIFF
            a2 = SECOND_BUILD.get(a)
            if a2 in scored:
                rep = paired_test(scored[a2], scored[b], title_parts("all"), f"{a2}:{b}:title:all")
                v["second_build"] = {"row": a2, "diff": rep["diff"] if rep else None,
                                     "same_sign": bool(rep) and (rep["diff"] > 0) == (v["diff"] > 0) and rep["diff"] != 0}
                v["holds"] = v["holds"] and v["second_build"]["same_sign"]
            else:
                v["second_build"] = None
        out["confirmatory"] = {"hypothesis": "title difference, en and it together, at equal reader and budget; Holm over the pairs",
                               "min_diff": MIN_DIFF, "pairs": fam}
        out["equivalence"] = {f"{a}:{b}": equivalence(scored[a], scored[b], f"{a}:{b}") for a, b in EQUIVALENCE if a in scored and b in scored
                              and a not in stopped and b not in stopped}
    return out


def strip_units(out):
    for r in out.get("rows", {}).values():
        for lang in r:
            r[lang].pop("_units", None)


def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def main():
    global DOC_IDS
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--answers", nargs="*", default=[])
    ap.add_argument("--discard", help="items discarded by the oracle rule (oracle_filter2.py); frozen with its sha256 before any system row")
    ap.add_argument("--discard-sha", help="the sha256 frozen in the pre-registration; the scorer stops if the file differs")
    ap.add_argument("--org", nargs="*", default=[], help="row=map.json: the organisation map of a row (notes and their sources)")
    ap.add_argument("--org-from-store", nargs="*", default=[], help="row=STORE_DIR: read the map from a note store")
    ap.add_argument("--org-phase", default="R2")
    ap.add_argument("--compare", nargs="*", default=[], help="A:B pairs of rows (secondary, per task and title)")
    ap.add_argument("--confirmatory", action="store_true", help="the pre-registered family of pairs on the title, and the equivalence crow-crow2")
    ap.add_argument("--power", action="store_true")
    ap.add_argument("--wikidata", help="wikidata.json (frozen); default: next to this file, else the one of K0-BRAIN-V2; without it alias_wikidata does nothing")
    ap.add_argument("--out")
    a = ap.parse_args()
    gold_all = [json.loads(l) for l in open(os.path.join(a.build, "gold.jsonl"), encoding="utf-8") if l.strip()]
    titles = json.load(open(os.path.join(a.build, "titles.json"), encoding="utf-8"))
    docs = json.load(open(os.path.join(a.build, "docs.json"), encoding="utf-8"))
    DOC_IDS = {d["id"] for d in docs}
    wd_path = a.wikidata or next((p for p in (os.path.join(HERE, "wikidata.json"), os.path.join(os.path.dirname(HERE), "K0-BRAIN-V2", "wikidata.json"))
                                  if os.path.exists(p)), None)
    if wd_path:
        set_wikidata(json.load(open(wd_path, encoding="utf-8")), docs)
    if a.power:
        s = json.dumps({"power": power(gold_all), "note": "[S] estimate: 20 % discordant pairs, intra-cluster correlation 0.1"}, indent=1)
        if a.out:
            open(a.out, "w", encoding="utf-8").write(s)
        print(s)
        return
    gold = gold_all
    disc = None
    if a.discard:
        h = sha_file(a.discard)
        if a.discard_sha and a.discard_sha != h:
            sys.exit(f"the discard list differs from the frozen one: {h} != {a.discard_sha}")
        dis = set(json.load(open(a.discard, encoding="utf-8")))
        gold = [q for q in gold_all if q.get("item", q["qid"]) not in dis]
        disc = {"path": a.discard, "sha256": h, "frozen_sha_checked": bool(a.discard_sha), "items": len(dis), "questions_left": len(gold)}
    pairs = [tuple(p.split(":", 1)) for p in a.compare]
    rows = load_rows(a.answers)
    out = score_all(gold, rows, titles, pairs, a.confirmatory)
    if disc:
        out["discard"] = disc
        un = score_all(gold_all, rows, titles, [], a.confirmatory)  # the same analysis with no filter, reported next to it
        out["unfiltered"] = {"titles": {nm: {lg: r[lg]["title"]["mean"] for lg in ("en", "it", "all")} for nm, r in un["rows"].items()},
                             "confirmatory": un.get("confirmatory")}
    strip_units(out)
    orgs = {}
    for spec in a.org:
        nm, p = spec.split("=", 1)
        orgs[nm] = score_org(json.load(open(p, encoding="utf-8")), docs, a.org_phase)
    for spec in a.org_from_store:
        nm, p = spec.split("=", 1)
        orgs[nm] = score_org(map_from_store(p), docs, a.org_phase)
    if orgs:
        out["organisation"] = {"note": "descriptive, out of the title: it fits a store organised by classes", "rows": orgs}
    s = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(s)
    print(s if len(s) < 20000 else s[:20000])


if __name__ == "__main__":
    main()
