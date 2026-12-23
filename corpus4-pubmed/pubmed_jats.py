# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""JATS reading, licence check, figures and correction pairs for the NowThen PubMed Central corpus (corpus 4).

Standard library only. Reads untrusted XML with xml.etree (no DTD is fetched); run it with `python -I`. No network here.
"""
__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)
import hashlib
import re
import xml.etree.ElementTree as ET

# sha256("nowthen-pubmed|" + sha256 of fields.py 719cb564...) fixed at the freeze: not recomputed from a file other agents may change
SEED = "389df1fa9955b9bf9143011aca1691689a7dcbda1fb1f27298ea89e613125fe3"
XLINK = "{http://www.w3.org/1999/xlink}href"
XMLLANG = "{http://www.w3.org/XML/1998/namespace}lang"
CC_BY = re.compile(r"^https?://(?:www\.)?creativecommons\.org/licenses/by/(?:3\.0|4\.0)(?:/|$)", re.I)
CC_ANY = re.compile(r"creativecommons\.org/(?:licenses|publicdomain)/", re.I)


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode("utf-8")).hexdigest()


def rank(s):
    return sha(f"{SEED}:{s}")


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


WS = re.compile(r"\s+")
CLEAN = [(re.compile(r"\[\s*(?:[,;–\-]\s*)*\]"), ""), (re.compile(r"\(\s*(?:[,;–\-]\s*)*\)"), ""), (re.compile(r"\s+([,.;:)])"), r"\1"),
         (re.compile(r"\(\s+"), "(")]


def nrm(s):
    """matching form: white space, quotes and dashes unified"""
    s = (s or "").replace(" ", " ").replace(" ", " ").replace(" ", " ")
    for a in "“”«»":
        s = s.replace(a, '"')
    for a in "‘’":
        s = s.replace(a, "'")
    for a in "–—−":
        s = s.replace(a, "-")
    return WS.sub(" ", s).strip()


SKIP = {"table-wrap", "table-wrap-group", "fig", "fig-group", "supplementary-material", "fn", "graphic", "inline-graphic", "media", "object-id",
        "label", "alternatives", "disp-quote-attrib", "ext-link-ignore"}


def ptext(el):
    """text of a paragraph element: citations, tables and figures left out, formulas flagged, sup/sub kept as ^ and _"""
    st = {"formula": False}
    out = []

    def walk(e):
        t = local(e.tag)
        if t in SKIP or (t == "xref" and e.get("ref-type") == "bibr"):
            return
        if t in ("inline-formula", "disp-formula", "math"):
            st["formula"] = True
            out.append(" [formula] ")
            return
        if t in ("sup", "sub"):
            # collect the inner text separately: a superscript of citations only disappears
            save = list(out)
            del out[:]
            if e.text:
                out.append(e.text)
            for c in e:
                walk(c)
                if c.tail:
                    out.append(c.tail)
            inner = "".join(out).strip()
            del out[:]
            out.extend(save)
            if inner:
                out.append(("^" if t == "sup" else "_") + inner)
            return
        if e.text:
            out.append(e.text)
        for c in e:
            walk(c)
            if c.tail:
                out.append(c.tail)

    walk(el)
    s = "".join(out)
    for rx, rep in CLEAN:
        s = rx.sub(rep, s)
    return WS.sub(" ", s).strip(), st["formula"]


def plain(el):
    return WS.sub(" ", "".join(el.itertext())).strip()


def _title_of(sec):
    for c in sec:
        if local(c.tag) == "title":
            return ptext(c)[0]
    return ""


def _units(container, label0, units, counters, in_abs):
    """paragraphs of a body or an abstract, numbered inside their section label"""

    def put(label, el):
        text, formula = ptext(el)
        if not text:
            return
        counters[label] = counters.get(label, 0) + 1
        units.append({"sec": label, "n": counters[label], "text": text, "formula": formula, "in_abs": in_abs})

    def walk(e, path):
        for c in e:
            t = local(c.tag)
            if t == "p":
                put(" / ".join(path) or label0, c)
            elif t in ("sec", "boxed-text"):
                ti = _title_of(c)
                walk(c, path + [ti] if ti else path)
            elif t in ("list", "disp-quote", "statement"):
                for p in c.iter():
                    if local(p.tag) == "p":
                        put(" / ".join(path) or label0, p)
            # everything else (table-wrap, fig, ref-list, ack, fn-group) stays out of the document

    walk(container, [label0] if in_abs else [])


def parse_article(xml_bytes):
    """-> dict, or raises ValueError (not JATS, no article)"""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ValueError(f"xml: {e}")
    art = root if local(root.tag) == "article" else next((e for e in root.iter() if local(e.tag) == "article"), None)
    if art is None:
        raise ValueError("no <article>")
    front = next((c for c in art if local(c.tag) == "front"), None)
    meta = next((c for c in (front if front is not None else []) if local(c.tag) == "article-meta"), None)
    if meta is None:
        raise ValueError("no article-meta")
    d = {"article_type": art.get("article-type", ""), "lang": art.get(XMLLANG, "")}
    ids = {}
    for e in meta:
        if local(e.tag) == "article-id":
            ids[e.get("pub-id-type", "")] = plain(e)
    pm = ids.get("pmcid") or ids.get("pmc") or ""
    pm = re.sub(r"\D", "", pm)
    d["pmcid"] = "PMC" + pm if pm else ""
    d["pmid"], d["doi"] = ids.get("pmid", ""), ids.get("doi", "")
    tg = next((e for e in meta.iter() if local(e.tag) == "article-title"), None)
    d["title"] = ptext(tg)[0] if tg is not None else ""
    # licence: the permissions of the article itself, never the references
    urls = []
    for perm in meta.iter():
        if local(perm.tag) == "permissions":
            for e in perm.iter():
                t = local(e.tag)
                if t == "license":
                    if e.get(XLINK):
                        urls.append(e.get(XLINK))
                    for x in e.iter():
                        if local(x.tag) == "license_ref" and plain(x):
                            urls.append(plain(x))
                        if local(x.tag) == "ext-link" and x.get(XLINK):
                            urls.append(x.get(XLINK))
                elif t == "license_ref" and plain(e):
                    urls.append(plain(e))
    urls = sorted(set(u.strip() for u in urls if u.strip()))
    cc = [u for u in urls if CC_ANY.search(u)]
    d["license_urls"] = urls
    d["license_ok"] = bool(cc) and all(CC_BY.match(u) for u in cc)
    d["related"] = [{"type": e.get("related-article-type", ""), "id_type": e.get("ext-link-type", "") or e.get("pub-id-type", ""),
                     "id": (e.get(XLINK) or plain(e) or "").strip()} for e in meta.iter() if local(e.tag) == "related-article"]
    pds = []
    for e in meta.iter():
        if local(e.tag) == "pub-date":
            g = {local(c.tag): plain(c) for c in e}
            def num(k):
                return int(g[k]) if g.get(k, "").isdigit() else None
            pds.append({"kind": e.get("pub-type") or e.get("date-type") or "", "y": num("year"), "m": num("month"), "d": num("day")})
    pick = None
    for pref in ("epub", "pub", "ppub", "collection"):
        pick = next((p for p in pds if p["kind"] == pref and p["y"]), None)
        if pick:
            break
    d["pubdate"] = pick or next((p for p in pds if p["y"]), None)
    units, counters = [], {}
    for ab in meta:
        if local(ab.tag) == "abstract" and ab.get("abstract-type") not in ("graphical", "teaser", "toc", "key-points", "summary") and ab.get(XMLLANG, "en")[:2] == "en":
            _units(ab, "Abstract", units, counters, True)
            break
    body = next((c for c in art if local(c.tag) == "body"), None)
    if body is not None:
        _units(body, "Main text", units, counters, False)
    d["units"] = units
    return d


def render(doc):
    """the markdown of a document: title, then sections with numbered paragraphs"""
    out = [f"# {doc['title']}", ""]
    last = None
    for u in doc["units"]:
        if u["sec"] != last:
            out += ["", "## " + u["sec"]]
            last = u["sec"]
        out.append(f"[{u['n']}] {u['text']}")
    return "\n".join(out).strip() + "\n"


# ---- figures ---------------------------------------------------------------------------------------------------------------------

UNITS = {"mg/dL": "mg/dL", "mmol/L": "mmol/L", "mg/kg": "mg/kg", "mmHg": "mmHg", "µg": "µg", "μg": "µg", "ug": "µg", "mg": "mg", "kg": "kg",
         "g": "g", "mL": "mL", "ml": "mL", "L": "L", "cm": "cm", "mm": "mm", "µm": "µm", "μm": "µm", "nm": "nm", "years": "years", "year": "years",
         "months": "months", "month": "months", "weeks": "weeks", "week": "weeks", "days": "days", "day": "days", "hours": "hours", "hour": "hours",
         "minutes": "minutes", "minute": "minutes", "min": "minutes", "Hz": "Hz", "bpm": "bpm", "°C": "°C"}
TIME = {"years", "months", "weeks", "days", "hours", "minutes"}
NOUNS = ("patients", "participants", "subjects", "children", "women", "men", "individuals", "cases", "samples", "mice", "rats", "adults", "students",
         "respondents", "studies")
_B = r"(?<![\w.,/^_+\-–−±])"
_QTY = re.compile(_B + r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?(" + "|".join(re.escape(u) for u in sorted(UNITS, key=lambda x: -len(x))) + r")(?![\w/])")
_PCT = re.compile(_B + r"(\d+(?:\.\d+)?)\s?%(?!\s*(?:CI|confidence))")
_CNT = re.compile(_B + r"(\d{1,3}(?:,\d{3})+|\d+)\s+(" + "|".join(NOUNS) + r")\b", re.I)
_NEAR = re.compile(r"\bCI\b|confidence interval|±|\+/-|\bIQR\b|\bSD\b|\bSE\b|\bp\s?[<=>]", re.I)
_RANGE_AFTER = re.compile(r"^\s?(?:%|[a-zA-Z/µμ]{0,8})?\s?(?:-|–|to\b|and\b)\s?\d")


def figures(text):
    """every figure of a paragraph: kind pct|qty|count, unit, value (digits and decimal point), position, bad (near a CI, a +/-, a range)"""
    t = nrm(text)
    res = []
    for kind, rx in (("pct", _PCT), ("qty", _QTY), ("count", _CNT)):
        for m in rx.finditer(t):
            val = m.group(1).replace(",", "")
            unit = "%" if kind == "pct" else (UNITS[m.group(2)] if kind == "qty" else m.group(2).lower())
            if kind == "qty" and unit in TIME and 1900 <= float(val) <= 2100:
                continue
            near = t[max(0, m.start() - 40):m.start()] + " " + t[m.end():m.end() + 40]
            bad = bool(_NEAR.search(near)) or bool(_RANGE_AFTER.match(t[m.end():m.end() + 14]))
            res.append({"kind": kind, "unit": unit, "value": val, "start": m.start(), "end": m.end(), "bad": bad})
    return res


def unit_combos(u):
    """{(kind, unit): figure} for the figures of a unit that are the ONLY one of their kind and unit and are not bad; formulas: none"""
    if u["formula"]:
        return {}
    by = {}
    for f in figures(u["text"]):
        by.setdefault((f["kind"], f["unit"]), []).append(f)
    return {k: v[0] for k, v in by.items() if len(v) == 1 and not v[0]["bad"]}


def value_in(text, value):
    return re.search(r"(?<![\d.,])" + re.escape(value) + r"(?![\d]|[.,]\d)", nrm(text)) is not None


def np_of(kind, unit):
    if kind == "pct":
        return "percentage"
    if kind == "count":
        return f"number of {unit}"
    return f"number of {unit}" if unit in TIME else f"quantity in {unit}"


def lookup_q(kind, unit):
    """the question proper, with no locator"""
    if kind == "pct":
        return "which percentage is mentioned?"
    if kind == "count":
        return f"how many {unit} are mentioned?"
    return f"how many {unit} are mentioned?" if unit in TIME else f"what quantity in {unit} is mentioned?"


# ---- correction notices ----------------------------------------------------------------------------------------------------------

_V = (r"(?:should\s+(?:now\s+)?(?:read|be)(?:\s+corrected\s+to)?|(?:is|was|has\s+been|have\s+been)\s+(?:corrected|changed)\s+to|"
      r"(?:is|are|was|were)\s+(?:replaced|amended)\s+(?:by|with|to))")
_QD = r"[\"“«]([^\"“”«»]{3,400}?)[\"”»]"
_QS = r"‘([^‘’]{3,400}?)’"
_P1D = re.compile(_QD + r"\s*,?\s*" + _V + r"\s*:?\s*" + _QD)
_P1S = re.compile(_QS + r"\s*,?\s*" + _V + r"\s*:?\s*" + _QS)
_FIGSTR = r"(\d[\d,]*(?:\.\d+)?\s?(?:%|" + "|".join(re.escape(u) for u in sorted(UNITS, key=lambda x: -len(x))) + r")(?![\w/]))"
_P2 = re.compile(_FIGSTR + r"\s+" + _V + r"\s*:?\s*" + _FIGSTR)


def correction_pairs(text):
    """the pairs "A should read B" of a notice, in order of appearance: dicts A, B, form, kind, unit, old, new (one figure of one kind each, values differ)"""
    raw = text.replace(" ", " ")
    found = []
    for rx, form, src in ((_P1D, "quoted", raw), (_P1S, "quoted_single", raw), (_P2, "figure", nrm(text))):
        for m in rx.finditer(src):
            found.append((m.start(), form, nrm(m.group(1)), nrm(m.group(2)), nrm(src[m.start():m.end()])))
    found.sort(key=lambda x: x[0])
    out, seen = [], set()
    for _, form, a, b, sent in found:
        fa, fb = figures(a), figures(b)
        if len(fa) != 1 or len(fb) != 1 or (fa[0]["kind"], fa[0]["unit"]) != (fb[0]["kind"], fb[0]["unit"]) or fa[0]["value"] == fb[0]["value"]:
            continue
        key = (a, b)
        if key in seen:
            continue
        seen.add(key)
        out.append({"A": a, "B": b, "form": form, "kind": fa[0]["kind"], "unit": fa[0]["unit"], "old": fa[0]["value"], "new": fb[0]["value"], "sentence": sent})
    return out


MISCONDUCT = re.compile(r"fraud|fabricat|falsif|manipulat|misconduct|plagiar|image duplication|duplicat\w+ (?:image|panel|data)|data integrity", re.I)
ERROR = re.compile(r"\berror|mistake|erroneous|unreliab|incorrect|inaccura", re.I)


def retraction_reason(text):
    if MISCONDUCT.search(text):
        return "misconduct_keywords"
    return "error_keywords" if ERROR.search(text) else "other"


MONTHS = "January February March April May June July August September October November December".split()


def fmt_date(pd):
    if not pd or not pd.get("y"):
        return None
    if pd.get("m") and pd.get("d"):
        return f"{pd['d']} {MONTHS[pd['m'] - 1]} {pd['y']}"
    if pd.get("m"):
        return f"{MONTHS[pd['m'] - 1]} {pd['y']}"
    return str(pd["y"])


# ---- admission checks (PREREG-PUBMED section 4) ------------------------------------------------------------------------------------

def reject_reason_article(d):
    """None when an article may enter the corpus, else the reason (counted)"""
    if d["lang"][:2] not in ("en", ""):
        return "language"
    if not d["license_ok"]:
        return "licence_not_cc_by"
    if not d["title"]:
        return "no_title"
    if sum(1 for u in d["units"] if not u["in_abs"]) < 8:
        return "body_under_8_paragraphs"
    return None


def figure_units(d, include_abstract=False):
    """units with at least one usable combination, and the combinations; title-value guard applied"""
    res = []
    for u in d["units"]:
        if u["in_abs"] and not include_abstract:
            continue
        cb = {k: f for k, f in unit_combos(u).items() if not value_in(d["title"], f["value"])}
        if cb:
            res.append((u, cb))
    return res


def locate_correction(orig, pair):
    """the unit of the original that holds the old value of a pair: exactly one body paragraph. -> (unit, reason)"""
    body = [u for u in orig["units"] if not u["in_abs"]]
    if pair["form"] in ("quoted", "quoted_single"):
        hit = [u for u in body if nrm(pair["A"]) in nrm(u["text"])]
    else:
        hit = [u for u in body if any((f["kind"], f["unit"], f["value"]) == (pair["kind"], pair["unit"], pair["old"]) for f in figures(u["text"]))]
    if len(hit) != 1:
        return None, ("old_not_found" if not hit else "old_in_several_paragraphs")
    u = hit[0]
    cb = unit_combos(u)
    f = cb.get((pair["kind"], pair["unit"]))
    if f is None or f["value"] != pair["old"]:
        return None, "paragraph_not_single_figure"
    if value_in(orig["title"], pair["old"]):
        return None, "old_in_title"
    if any(value_in(x["text"], pair["new"]) for x in orig["units"]) or value_in(orig["title"], pair["new"]):
        return None, "new_in_original"
    return u, None
