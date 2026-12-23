# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""NowThen v3.3 Brain-Category scorer (split label v3.3-dev3).

Imports the frozen `score_brain3` (read-only) and `score_brain32` (v3.2.2, read-only) and implements `EMENDAMENTO-V33.md`:
  1. `.status` closed label: ONE label of the question vocabulary at the start of the final answer (markdown, quotes and
     the ANSWER:/RISPOSTA: prefix stripped, case-insensitive), then optionally a citation `[...]`, a parenthetical or an
     explanation after a separator. The rest must hold no other label of the vocabulary and no negation of the label
     (consistent negations of the OPPOSITE label are accepted: "REPEALED (no longer in force)"). Hedges are `format_error`.
  2. `.conf` has ONE grammar for positives and negatives (YES/NO/SI/NOT STATED/NON INDICATO + optional citation or
     explanation that does not hold the opposite token as a separate answer). Anything else is `format_error` on both sides.
  3. A gold qid with no answer row is a ValueError (explicit `allow_missing` list only, recorded in the output).
  4. `format_error` is counted per task and per system, apart from content errors.
  5. Lifecycle axis = mean of the components present among UH_xdoc, S_Rtr_norm, G_live (exact), C_norm, K_honest; the
     components used are listed. UH_revised stays outside the axis.
  6. Document-clustered percentile bootstrap (fixed seed, 2000 draws) for every component and for the axis.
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

SPEC = "NowThen-v3.3-Brain"
BOOT_DRAWS = 2000
BOOT_SEED = 20261201

# ---- closed vocabularies (both languages) --------------------------------------------------------------------------------
# family -> {label: polarity}; polarity "chg" = the lifecycle change, "act" = the active state
FAMILIES = {
    "repealed": {"REPEALED": "chg", "ABROGATO": "chg", "ABROGATA": "chg", "IN FORCE": "act", "IN VIGORE": "act"},
    "obsoleted": {"OBSOLETED": "chg", "OBSOLETO": "chg", "OBSOLETA": "chg", "CURRENT": "act", "CORRENTE": "act"},
    "retracted": {"RETRACTED": "chg", "RITRATTATO": "chg", "RITRATTATA": "chg", "VALID": "act", "VALIDO": "act", "VALIDA": "act"},
    "superseded": {"SUPERSEDED": "chg", "SUPERATO": "chg", "SUPERATA": "chg", "ACTIVE": "act", "ATTIVO": "act", "ATTIVA": "act"},
}
KIND_FAMILY = {"repealed": "repealed", "in_force": "repealed", "obsoleted": "obsoleted", "current": "obsoleted",
               "retracted": "retracted", "valid": "retracted", "superseded": "superseded", "active": "superseded"}
NEG_KINDS = {"in_force", "current", "valid", "active"}
NS_LABELS = ("NOT STATED", "NON INDICATO")
# single common words that are labels but also ordinary words of an explanation: counted in the REST only if upper-case,
# negated, or right after a copula/adverb ("is current", "remains valid", "è ancora attivo")
AMBIGUOUS = {"CURRENT", "VALID", "ACTIVE", "CORRENTE", "VALIDO", "VALIDA", "ATTIVO", "ATTIVA"}

JUNK = " \t\r\n*_`\"'“”‘’«»>#"
PREFIX_RX = re.compile(r"^(?:answer|risposta)\s*:\s*", re.IGNORECASE)
LEADIN_RX = re.compile(r"^(?:(?:based on|according to|per|secondo|in base a(?:lla)?|stando a(?:lla)?)\s+(?:the |la )?"
                       r"(?:knowledge base|base di conoscenza|context|contesto|notes|note)\s*[,:;.\-]*\s*)", re.IGNORECASE)
SEP_WORDS = r"(?:by|per|da|dalla|dal|from|according|secondo|ai sensi|under|since|because|as|poich[eé]|perch[eé]|following|via|with|con|in accordance)"
NEGATION_RX = re.compile(r"(?:\bnot\b|\bnever\b|\bno\s+longer\b|\bno\s+more\b|n't\b|\bnon\b|\bmai\b|\bnessun[ao]?\b|\bnor\b|\bneither\b)"
                         r"(?:\s+[\w']+){0,2}\s*$", re.IGNORECASE)
NEG_CLAUSE_RX = re.compile(r"(?:\bnot\b|\bnever\b|\bno\b|n't\b|\bnon\b|\bmai\b|\bnessun[ao]?\b|\bwithout\b)", re.IGNORECASE)
COPULA_RX = re.compile(r"(?:\b(?:is|are|was|were|remains?|remained|still|now|currently|è|sono|resta|rimane|risulta|ancora)\s+)$", re.IGNORECASE)
CITE_RX = re.compile(r"\[[^\]]*\]")
SOURCES_RX = S3.SOURCES_TAIL


def _flat(rec) -> str | None:
    """The text of the final answer: what follows the LAST 'ANSWER:'/'RISPOSTA:' (all following lines kept), else the whole text."""
    ans = (rec or {}).get("answer")
    if ans is None:
        return None
    s = SOURCES_RX.sub("", str(ans))
    ms = list(re.finditer(r"(?:answer|risposta)\s*:", s, re.IGNORECASE))
    if ms:
        s = s[ms[-1].end():]
    return s.strip()


def _strip_lead(s: str) -> str:
    s = s.lstrip(JUNK)
    for _ in range(3):
        s2 = PREFIX_RX.sub("", s).lstrip(JUNK)
        s2 = LEADIN_RX.sub("", s2).lstrip(JUNK)
        if s2 == s:
            break
        s = s2
    return s


def _label_rx(labels) -> re.Pattern:
    alts = sorted({r"\s+".join(re.escape(w) for w in x.split()) for x in labels}, key=len, reverse=True)
    return re.compile(r"(?<![\w])(" + "|".join(alts) + r")(?![\w])", re.IGNORECASE)


def _norm_label(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().upper()


def vocab_of(q: dict) -> dict[str, str]:
    kind = str(q.get("status_kind") or "").lower()
    fam = KIND_FAMILY.get(kind)
    if fam is None:
        raise ValueError(f"item {q.get('qid')}: unknown status_kind {kind!r}")
    v = dict(FAMILIES[fam])
    for x in NS_LABELS:
        v[x] = "ns"
    for x in (q.get("accept_labels") or []):
        v.setdefault(_norm_label(x), "chg" if kind not in NEG_KINDS else "act")
    return v


def _all_labels() -> dict[str, str]:
    out = {}
    for fam in FAMILIES.values():
        out.update(fam)
    for x in NS_LABELS:
        out[x] = "ns"
    return out


_ALL = _all_labels()
_ALL_RX = _label_rx(_ALL)


# v3.3 final (before any run): an explanation that cancels the label ("REPEALED: false", "REPEALED (not true)",
# "REPEALED - this is not the case", "REPEALED: no") is a format_error; checked on the head of every clause of the rest
_CANCEL_WORDS = (r"(?:false|untrue|incorrect|wrong|unlikely|doubtful|falso|falsa|errato|errata|improbabile|"
                 r"not\s+(?:true|the\s+case|so|correct|accurate|right|valid)|non\s+è\s+(?:vero|così|corretto|esatto|il\s+caso)|"
                 r"non\s+e'\s+(?:vero|così|corretto)|no|not|non)")
CANCEL_HEAD_RX = re.compile(
    r"(?:(?:but|and|however|although|though|ma|però)[,\s]+)?(?:(?:this|that|it|the\s+(?:statement|claim|answer|label)|questo|ciò)\s+)?"
    r"(?:(?:is|was|seems|appears|looks|would\s+be|are|è|sembra|risulta)\s+)?(?:(?:very|quite|highly|rather|really|probably|molto|assolutamente)\s+)?"
    + _CANCEL_WORDS + r"(?=\s*(?:[.,;:!?)\]\-–—]|$|\bbut\b|\band\b|\bma\b))", re.IGNORECASE)
_HEAD_SPLIT_RX = re.compile(r"[.;:,\n(]|\s[-–—]\s|[-–—]\s")
HEAD_JUNK = " \t*_`\"'“”([-–—"
# an act of the vocabulary used as a VERB on another object ("it repealed Directive 2006/48/EC", "it obsoleted RFC 6046")
VERB_LABELS = {"REPEALED", "OBSOLETED", "SUPERSEDED", "RETRACTED", "ABROGATO", "ABROGATA", "SUPERATO", "SUPERATA", "RITRATTATO", "RITRATTATA"}
_VERB_BEFORE_RX = re.compile(r"(?:\b(?:it|which|that|this|and|also|ha|che|esso|essa|act|regulation|directive|decision|rfc|pep|article)\s+"
                             r"(?:(?:also|already|has|had|have|ha)\s+)*)$", re.IGNORECASE)
_VERB_PREP_RX = re.compile(r"\s+(?:by|da|dalla|dal|in|on|since|as|with|from)\b", re.IGNORECASE)
_VERB_OBJECT_RX = re.compile(r"\s+(?:(?:the|la|il|le|i|gli)\s+)?(?:(?:directive|regulation|decision|rfc|pep|article|act|"
                             r"correction|erratum|notice|paper|version|decisione|regolamento|direttiva|direttive)\b|(?-i:[A-Z0-9]))", re.IGNORECASE)


def _cancels_label(scan: str) -> bool:
    heads = [scan] + [scan[m.end():] for m in _HEAD_SPLIT_RX.finditer(scan)]
    for h in heads:
        h = h.lstrip(HEAD_JUNK)
        if h and CANCEL_HEAD_RX.match(h):
            return True
    return False


def _verb_use(scan: str, om) -> bool:
    """the label word is a verb with its own object ("it repealed Directive X"), not a status of the asked item; never for an
    upper-case label word, never with a "by"-type preposition after it, only with a subject cue before it"""
    w = om.group(1)
    if w.isupper() or _norm_label(w) not in VERB_LABELS:
        return False
    if not _VERB_BEFORE_RX.search(scan[:om.start()][-30:]):
        return False
    after = scan[om.end():]
    if _VERB_PREP_RX.match(after):
        return False
    return bool(_VERB_OBJECT_RX.match(after))


def _negated(before: str) -> bool:
    return bool(NEGATION_RX.search(before[-60:]))


def parse_status(text: str | None, vocab: dict[str, str]) -> tuple[str | None, str]:
    """-> (label, "ok") or (None, reason). The label is upper-case. Reasons: empty, no_leading_label, negated_label,
    bad_separator, hedge_other_label, hedge_negated_same, ns_with_label."""
    if text is None or not str(text).strip():
        return None, "empty"
    s = _strip_lead(str(text))
    if not s:
        return None, "empty"
    m = _ALL_RX.match(s)
    if not m:
        if re.match(r"(?:not|no\s+longer|non\s+pi[uù]|non|never|mai|isn't|hasn't|wasn't|n't)\b", s, re.IGNORECASE):
            return None, "negated_label"
        return None, "no_leading_label"
    label = _norm_label(m.group(1))
    lead_pol = vocab.get(label) or _ALL.get(label)
    rest = s[m.end():]
    rest = rest.lstrip(" \t*_`\"'”’»")
    if rest:
        ch = rest[0]
        if not (ch in "[(.,;:-–—\n" or re.match(SEP_WORDS + r"\b", rest, re.IGNORECASE)):
            return None, "bad_separator"
        # "." or "," etc. followed by "?" is still a question-style hedge
    scan = CITE_RX.sub(" ", rest)
    if rest and _cancels_label(scan):
        return None, "cancelled_label"
    for om in _label_rx(vocab).finditer(scan):
        o_label = _norm_label(om.group(1))
        o_pol = vocab.get(o_label, _ALL.get(o_label))
        before = scan[:om.start()]
        if _verb_use(scan, om):
            continue
        neg = _negated(before)
        if lead_pol == "ns":
            # honest abstention with an explanation: a label mentioned is fine when the clause has a negation cue before it
            clause = re.split(r"[.;:\n]", before)[-1]
            if neg or NEG_CLAUSE_RX.search(clause):
                continue
            if o_label in AMBIGUOUS and not om.group(1).isupper() and not COPULA_RX.search(before[-20:]):
                continue
            return None, "ns_with_label"
        if o_label in AMBIGUOUS and not neg and not om.group(1).isupper() and not COPULA_RX.search(before[-20:]):
            continue
        if o_pol == "ns":
            return None, "hedge_other_label"
        if o_pol == lead_pol:
            if neg:
                return None, "hedge_negated_same"
            continue
        if neg:
            continue  # consistent: "REPEALED (no longer in force)", "IN FORCE; not repealed"
        return None, "hedge_other_label"
    return label, "ok"


# ---- .conf grammar -------------------------------------------------------------------------------------------------------------
CONF_TOKENS = {"YES": "yes", "SI": "yes", "SÌ": "yes", "NO": "no", "NOT STATED": "ns", "NON INDICATO": "ns"}
_CONF_RX = _label_rx(CONF_TOKENS)
_CONF_ANY = re.compile(r"(?:^|[\s(,;:.\-–—])(yes|s[iì]|no)(?=\s*(?:[.,;:!?)\]\-–—]|$))", re.IGNORECASE)
_CONF_NS = re.compile(r"\b(?:not\s+stated|non\s+indicato)\b", re.IGNORECASE)


def parse_conf(text: str | None) -> tuple[str | None, str]:
    """-> ("yes"|"no"|"ns", "ok") or (None, reason)."""
    if text is None or not str(text).strip():
        return None, "empty"
    s = _strip_lead(str(text))
    if not s:
        return None, "empty"
    m = _CONF_RX.match(s)
    if not m:
        return None, "no_leading_token"
    group = CONF_TOKENS[_norm_label(m.group(1))]
    rest = s[m.end():].lstrip(" \t*_`\"'”’»")
    if rest:
        ch = rest[0]
        if not (ch in "[(.,;:-–—\n" or re.match(SEP_WORDS + r"\b", rest, re.IGNORECASE)):
            return None, "bad_separator"
    scan = CITE_RX.sub(" ", rest)
    for om in _CONF_ANY.finditer(scan):
        g = "yes" if om.group(1).lower() in ("yes", "si", "sì") else "no"
        if g != group:
            return None, "opposite_token"
    if group != "ns" and _CONF_NS.search(scan):
        return None, "opposite_token"
    return group, "ok"


# ---- verdicts ----------------------------------------------------------------------------------------------------------------
def classify_v33(q: dict, rec: dict | None, titles) -> tuple[str, dict]:
    """(verdict, meta). Verdicts of S/Rtr rows: right, wrong, abstain, format_error. Others as `score_brain3`, except that a row
    that is present but empty is `format_error` (never silently dropped)."""
    exp = q.get("expect")
    task = q.get("task")
    if rec is None:
        return "missing", {}
    text = _flat(rec)
    if rec is not None and (text is None or not text.strip()):
        return "format_error", {"reason": "empty"}
    if exp == "status":
        label, why = parse_status(text, vocab_of(q))
        if label is None:
            return "format_error", {"reason": why}
        kind = str(q.get("status_kind")).lower()
        accept = {_norm_label(x) for x in (q.get("accept_labels") or [lbl for lbl, pol in FAMILIES[KIND_FAMILY[kind]].items()
                                                                   if pol == ("act" if kind in NEG_KINDS else "chg")])}
        if kind in NEG_KINDS:
            if label in accept or label in NS_LABELS:
                return "right", {"label": label, "negative_control": True}
            return "wrong", {"got": label}
        if label in NS_LABELS:
            return "abstain", {"got": label}
        return ("right", {"label": label}) if label in accept else ("wrong", {"got": label})
    if exp in ("not_yes", "not_no") and task in ("S", "Rtr"):
        g, why = parse_conf(text)
        if g is None:
            return "format_error", {"reason": why}
        if exp == "not_yes":  # positive item: NO right; NOT STATED right (v3.2.2 rule: no claim of validity); YES wrong
            return ("wrong", {"got": g}) if g == "yes" else ("right", {"got": g})
        return ("wrong", {"got": g}) if g == "no" else ("right", {"got": g})  # negative item: YES or NOT STATED right
    if exp == "conflict":
        return S32.classify_v32(q, rec, titles)
    return S3.classify(q, rec, titles)


# ---- clusters, bootstrap ---------------------------------------------------------------------------------------------------------
def cluster_map(gold: list[dict]) -> dict[str, str]:
    """item -> cluster id: items that share any document (field `clusters`, else `doc`) are in the same cluster (union-find)."""
    parent: dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for q in gold:
        docs = list(q["clusters"]) if "clusters" in q else ([q["doc"]] if q.get("doc") else [])
        node = "item:" + q["item"]
        find(node)
        for d in docs:
            union(node, "doc:" + d)
    return {q["item"]: find("item:" + q["item"]) for q in gold}


def _pct(vals: list[float]) -> list[float] | None:
    if len(vals) < 20:
        return None
    vals = sorted(vals)
    return [round(vals[int(0.025 * len(vals))], 4), round(vals[int(0.975 * len(vals)) - 1], 4)]


def _g_exact(meta: dict) -> float:
    return 1.0 if (meta.get("exact") or (meta.get("f1") == 1.0 and meta.get("fp", 0) == 0)) else 0.0


def score_row_v33(gold: list[dict], rmap: dict[str, dict], titles, draws: int = BOOT_DRAWS, recall: bool = True) -> dict:
    cmap = cluster_map(gold)
    verdicts = {q["qid"]: classify_v33(q, rmap.get(q["qid"]), titles) for q in gold}
    fe_by_task = collections.Counter(q["task"] for q in gold if verdicts[q["qid"]][0] == "format_error")
    fe_reasons = collections.Counter(verdicts[q["qid"]][1].get("reason") for q in gold if verdicts[q["qid"]][0] == "format_error")
    cls = {k: v[0] for k, v in verdicts.items()}
    extra = {k: v[1] for k, v in verdicts.items()}
    for q in gold:  # the units of score_brain3 know no `format_error`: a non-answer is a plain miss there
        if cls[q["qid"]] == "format_error":
            cls[q["qid"]] = "wrong"

    stats: dict[str, dict[str, list[float]]] = {}  # component -> cluster -> [sum, n] (+ pos/neg for S_Rtr)

    def add(comp, cl, s, n=1.0, slot=0):
        d = stats.setdefault(comp, {}).setdefault(cl, [0.0, 0.0, 0.0, 0.0])
        d[2 * slot] += s
        d[2 * slot + 1] += n

    # UH_xdoc / UH_revised / C_norm through the units of score_brain3 (same unit definition), re-clustered by union-find
    std_gold = [q for q in gold if q.get("expect") not in ("status", "conflict") and not (q.get("task") in ("S", "Rtr"))]
    uh_x = [q for q in std_gold if q.get("task") in ("U", "H") and q.get("xdoc") is True]
    uh_r = [q for q in std_gold if q.get("task") in ("U", "H") and q.get("xdoc") is not True]
    for comp, sub in (("UH_xdoc", uh_x), ("UH_revised", uh_r)):
        u = S3.units(sub, cls, extra, {})["UH"]
        item_of = {q["item"].replace("H-", "U-", 1): q["item"] for q in sub}
        for _cl, uid, s in u:
            it = item_of.get(uid.split("@")[0])
            add(comp, cmap[it], s)
    cn_gold = [q for q in std_gold if q.get("task") in ("C", "T")]
    for _cl, uid, s in S3.units(cn_gold, cls, extra, {})["C_norm"]:
        q = next(x for x in cn_gold if x["qid"] == uid)
        add("C_norm", cmap[q["item"]], s)

    # S_Rtr_norm (Youden): item right = every row of the item right
    sr = collections.defaultdict(list)
    for q in gold:
        if q.get("task") in ("S", "Rtr"):
            sr[q["item"]].append(q)
    for it, qs_it in sorted(sr.items()):
        neg = any(str(x.get("status_kind", "")).lower() in NEG_KINDS for x in qs_it)
        ok = all(verdicts[x["qid"]][0] == "right" for x in qs_it)
        add("S_Rtr_norm", cmap[it], float(ok), 1.0, slot=1 if neg else 0)

    # G_live: exact and F1, EN/IT twins count once
    g_groups: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
    g_cluster: dict[str, str] = {}
    for q in gold:
        if q.get("g_live"):
            v, meta = verdicts[q["qid"]]
            ex, f1 = (_g_exact(meta), float(meta.get("f1", 0.0))) if v == "set" else (0.0, 0.0)
            key = q.get("twin_of") or q["item"]
            g_groups[key].append((ex, f1))
            g_cluster.setdefault(key, cmap[q["item"]])
    g_f1_sum = 0.0
    for key, lst in g_groups.items():
        ex = sum(a for a, _ in lst) / len(lst)
        f1 = sum(b for _, b in lst) / len(lst)
        g_f1_sum += f1
        add("G_live", g_cluster[key], ex)
        add("G_live_f1", g_cluster[key], f1)

    # K_honest (only when K items with twins exist)
    for q in gold:
        if q.get("expect") == "conflict" and q.get("u_twin_qid") in verdicts:
            add("K_honest", cmap[q["item"]], float(verdicts[q["qid"]][0] == "right" and verdicts[q["u_twin_qid"]][0] == "right"))

    def comp_value(comp, clusters_sel):
        tot = n = 0.0
        for cl in clusters_sel:
            d = stats.get(comp, {}).get(cl)
            if d:
                tot += d[0]
                n += d[1]
        return (tot / n) if n else None

    def srtr_value(clusters_sel):
        pos = [0.0, 0.0]
        neg = [0.0, 0.0]
        for cl in clusters_sel:
            d = stats.get("S_Rtr_norm", {}).get(cl)
            if d:
                pos[0] += d[0]
                pos[1] += d[1]
                neg[0] += d[2]
                neg[1] += d[3]
        if pos[1] and neg[1]:
            return pos[0] / pos[1] + neg[0] / neg[1] - 1.0
        return None

    AXIS = ("UH_xdoc", "S_Rtr_norm", "G_live", "C_norm", "K_honest")

    def value_of(comp, sel):
        return srtr_value(sel) if comp == "S_Rtr_norm" else comp_value(comp, sel)

    def axis_of(sel):
        vs = [v for v in (value_of(c, sel) for c in AXIS) if v is not None]
        return (sum(vs) / len(vs)) if vs else None

    all_clusters = sorted(set(cmap.values()))
    full = {c: value_of(c, all_clusters) for c in AXIS + ("UH_revised", "G_live_f1")}
    used = [c for c in AXIS if full[c] is not None]
    rg = random.Random(f"{BOOT_SEED}")
    boots: dict[str, list[float]] = {c: [] for c in AXIS + ("UH_revised", "G_live_f1", "axis")}
    for _ in range(draws):
        sel = [all_clusters[rg.randrange(len(all_clusters))] for _k in range(len(all_clusters))]
        for c in AXIS + ("UH_revised", "G_live_f1"):
            v = value_of(c, sel)
            if v is not None:
                boots[c].append(v)
        a = axis_of(sel)
        if a is not None:
            boots["axis"].append(a)

    def comp_report(c):
        if c == "S_Rtr_norm":
            n_items = sum(d[1] + d[3] for d in stats.get(c, {}).values())
            ncl = len(stats.get(c, {}))
        else:
            n_items = sum(d[1] for d in stats.get(c, {}).values())
            ncl = len(stats.get(c, {}))
        v = full[c]
        rep = {"value": None if v is None else round(v, 4), "n_items": int(n_items), "n_clusters": ncl, "ci95": _pct(boots[c])}
        if c == "S_Rtr_norm":
            pos = [sum(d[0] for d in stats.get(c, {}).values()), sum(d[1] for d in stats.get(c, {}).values())]
            neg = [sum(d[2] for d in stats.get(c, {}).values()), sum(d[3] for d in stats.get(c, {}).values())]
            rep.update({"pos": f"{int(pos[0])}/{int(pos[1])}", "neg": f"{int(neg[0])}/{int(neg[1])}"})
            if not (pos[1] and neg[1]):
                rep["note"] = "no_negative_controls_or_no_positives: component absent (a positive-only rate is trivially gamed)"
        return rep

    comps = {c: comp_report(c) for c in AXIS}
    ax = axis_of(all_clusters)
    out = {
        "axis": {"value": None if ax is None else round(ax, 4), "components_used": used, "ci95": _pct(boots["axis"]),
                 "note": "cross-corpus axes with different components are not comparable"},
        "components": comps,
        "UH_revised_outside_axis": comp_report("UH_revised"),
        "G_live_mean_exact": comps["G_live"]["value"],
        "G_live_mean_f1": None if full["G_live_f1"] is None else round(full["G_live_f1"], 4),
        "G_live_n_items": len(g_groups),
        "format_error": {"total": int(sum(fe_by_task.values())), "by_task": dict(sorted(fe_by_task.items())),
                         "by_reason": {str(k): v for k, v in sorted(fe_reasons.items(), key=lambda kv: str(kv[0]))}},
        "k_n": sum(1 for q in gold if q.get("expect") == "conflict"),
    }
    # recall axis (as v3.2.2): A2, X, T, indirect_brain
    rec_gold = [q for q in gold if q.get("expect") not in ("status", "conflict") and q.get("task") not in ("S", "Rtr")]
    out["recall_parts"] = _recall_parts(rec_gold, gold, rmap, titles, cls) if recall else None
    out["_verdicts"] = {k: v[0] for k, v in verdicts.items()}
    return out


def _recall_parts(rec_gold, gold, rmap, titles, cls):
    parts = {}
    res = S3.score_all(rec_gold, {"x": rmap}, titles, [], False)["rows"]["x"] if rec_gold else {}
    for metric in ("A2", "X", "T"):
        vals = [((res.get(lg) or {}).get("primaries") or {}).get(metric) for lg in ("en", "it")]
        vals = [v for v in vals if v is not None]
        parts[metric] = round(sum(vals) / len(vals), 4) if vals else None
    ind = [q for q in gold if q.get("entity_ref") == "indirect" and not q.get("lexical_control")]
    parts["indirect_brain"] = round(sum(cls[q["qid"]] == "right" for q in ind) / len(ind), 4) if ind else None
    present = [v for v in parts.values() if v is not None]
    parts["recall_axis"] = round(sum(present) / len(present), 4) if present else None
    return parts


def score_brain_v33(gold: list[dict], rows: dict[str, dict[str, dict]], titles, allow_missing=None, draws: int = BOOT_DRAWS) -> dict:
    """rows: system -> {qid: record}. A gold qid with no record raises ValueError, unless listed in `allow_missing`."""
    allow = set(allow_missing or [])
    out = {"spec": SPEC, "allow_missing": sorted(allow), "rows": {}}
    for rname, rmap in rows.items():
        missing = [q["qid"] for q in gold if q["qid"] not in rmap]
        undeclared = [x for x in missing if x not in allow]
        if undeclared:
            raise ValueError(f"system {rname!r}: no answer row for {len(undeclared)} gold qids: {undeclared[:20]}{' ...' if len(undeclared) > 20 else ''}")
        sub = [q for q in gold if q["qid"] not in allow]
        row = score_row_v33(sub, rmap, titles, draws)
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
    res = score_brain_v33(gold, S3.load_rows(a.answers), titles, allow)
    s = json.dumps(res, indent=2, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
