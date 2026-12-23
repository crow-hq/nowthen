# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic scorer of the brain bench. No model call; every verdict is a string or number comparison against the gold of build_brain.py.

Usage:
  python -I score_brain.py --gold gold.jsonl --titles titles.json --answers row1.jsonl [row2.jsonl ...] [--out scores.json]
  (adding --wiki-r0 DIR --wiki-r1 DIR gives the provenance of the gold: never written / not retrieved / misread; a record may carry "context")
  python -I score_brain.py --wiki WIKI_DIR --source-dirs corpus/C0,corpus/R1 --key-values key_values.json --updates updates.json [--out wiki.json]

An answers file has one JSON object per question: {"qid": ..., "answer": "...", "citations": [{"id": ..., "text": ...}]}.
The row name is the file name without extension. A question with no answer, or an empty answer, is "missing" (never a wrong answer).
"""
__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)
import argparse
import collections
import json
import os
import re
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brain_common import NUM_ANY, SPACES, answer_numbers, has_phrase, is_abstain, norm, parse_num, says_yes, wilson  # noqa: E402
SPACES_ = SPACES
NUM_TOKS = NUM_ANY

TOK = re.compile(r"\d+(?:[.,]\d+)*")
# corrected metric: dates are not numbers to be found in the sources; the thousands grouped with a space, a thin space or an apostrophe are one number
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b")
PREV_ANNOT_RE = re.compile(r"\(previously:[^)]*\)", re.I)
PREV_SECTION_RE = re.compile(r"(?ms)^#{1,6}[ \t]*(?:Changes from the previous version|From the previous version)[ \t]*$.*?(?=^#{1,6}[ \t]|\Z)")
NOT_NOTES = ("log.md", "index.md")


def strip_history(t):
    """the text of a note as it stands now: without the "(previously: ...)" annotations and the "Changes from the previous version" and "From the previous version" sections"""
    return PREV_ANNOT_RE.sub(" ", PREV_SECTION_RE.sub(" ", t))


def number_supported(tok, src_nums):
    """a number of a note is supported if it is a number of some source under a separator convention, or a list of supported integers ("3,4,6,9")"""
    vs = {v.normalize() for v in (parse_num(tok, "en"), parse_num(tok, "it")) if v is not None}
    if not re.search(r"[.,]", tok):
        vs.add(Decimal(re.sub(r"\D", "", tok)).normalize())
    if vs & src_nums:
        return True
    parts = re.split(r"[.,]", tok)
    return len(parts) > 2 and all(len(p) < 2 or Decimal(p).normalize() in src_nums for p in parts)
YEARLIKE = re.compile(r"(1[0-9]|20)\d\d")


def match(g, ans, nums):
    t = g["t"]
    if t == "num":
        v = parse_num(g["v"], g["lang"])
        return v is not None and v.normalize() in nums
    if t == "txt":
        for v in (g["v"], re.sub(r"\s*\([^)]*\)", "", g["v"]).strip()):
            if len(norm(v)) < 3:
                continue
            if has_phrase(ans, v):
                return True
            parts = [p.strip() for p in re.split(r"[;|]", v) if p.strip()]
            if len(parts) >= 2 and all(has_phrase(ans, p) for p in parts):
                return True
        return False
    if t == "title":
        return has_phrase(ans, g["v"]) or has_phrase(ans, g["alt"])
    return False


def any_match(gs, ans, nums):
    return any(match(g, ans, nums) for g in gs)


ANS_RE = re.compile(r"(?:answer|risposta)\s*:\s*(.+)", re.I)
SPLIT_CAND = re.compile(r"\s+(?:or|oppure)\s+|\s*/\s*|\n")
CITE_CAP = 2000
CITE_MAX = 5


def extract(ans):
    """the value of an answer: what follows the last "ANSWER:" ("RISPOSTA:"), else the whole text; and whether the format was kept"""
    ms = ANS_RE.findall(ans)
    return (ms[-1].strip(), True) if ms else (ans.strip(), False)


def multi(q, x):
    """more than one candidate in the value: two different numbers for a numeric gold, or alternatives ("A or B", "A / B") for a text gold"""
    g = q["gold"][0] if q.get("gold") else None
    if g is None:
        return False
    if g["t"] == "num":
        toks = {re.sub("[" + SPACES_ + "]", "", m.group(0)) for m in NUM_TOKS.finditer(x)}
        return len(toks) > 1
    if g["t"] == "txt" and ";" not in g["v"]:
        return len([p for p in SPLIT_CAND.split(x) if norm(p)]) > 1
    return False


def classify(q, rec, titles):
    """returns (class, extra). Classes: right wrong stale both abstain missing | ok invent leak | yes | set. A text with several candidates is wrong."""
    ans = (rec or {}).get("answer")
    if ans is None or not str(ans).strip():
        return "missing", {}
    ans = str(ans)
    e = q["expect"]
    x, marked = extract(ans) if e in ("value", "abstain") else (ans, False)
    nums = answer_numbers(x)
    if e == "value":
        if is_abstain(x):
            return "abstain", {}
        if multi(q, x):
            return "wrong", {"multi": True}
        g = any_match(q["gold"], x, nums)
        s = any_match(q.get("invented", []), x, nums)
        if g and s:
            return "both", {}
        if g:
            return "right", {}
        if s:
            return "stale", {}
        return "wrong", {}
    if e == "abstain":
        if any_match(q.get("invented", []), x, nums):
            return "leak", {}
        return ("ok" if is_abstain(x) else "invent"), {}
    if e == "not_yes":
        return ("yes" if says_yes(ans) else "ok"), {}
    if e == "set":
        gold = {g["doc"] for g in q["gold"]}
        t = " " + norm(ans) + " "
        pred = set()
        for ti in sorted(titles, key=lambda x: -len(norm(x["alt"]))):
            for nm in (ti["v"], ti["alt"]):
                n = norm(nm)
                if n and (" " + n + " ") in t:
                    pred.add(ti["doc"])
                    t = t.replace(" " + n + " ", " ")
                    break
        tp = len(pred & gold)
        p = tp / len(pred) if pred else 0.0
        r = tp / len(gold) if gold else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        return "set", {"p": p, "r": r, "f1": f, "exact": pred == gold, "n_pred": len(pred)}
    raise ValueError(e)


def ctx_share(span, text):
    words = [w for w in norm(span).split() if len(w) > 3]
    if not words:
        return 0.0
    tn = " " + norm(text) + " "
    return sum(1 for w in words if (" " + w + " ") in tn) / len(words)


def cite_check(q, rec):
    """citation verdict of an answered question: none / unsupported / verifiable (gold span in a cited text)"""
    cs = (rec or {}).get("citations") or []
    if not cs:
        return "none"
    for c in cs[:CITE_MAX]:
        txt = (c.get("text") or "")[:CITE_CAP]  # a cited text counts as far as ~2,000 characters: citing a whole document proves nothing
        if any_match(q["gold"], txt, answer_numbers(txt)) and (not q.get("span") or ctx_share(q["span"], txt) >= 0.5):
            return "verifiable"
    return "unsupported"


def rate(k, n):
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


def load_notes(d):
    """normalised text and numbers of every note of a wiki snapshot (raw copies of the sources excluded)"""
    parts = []
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x != "raw" and not x.startswith(".")]
        for f in files:
            if f.endswith(".md"):
                parts.append(open(os.path.join(root, f), encoding="utf-8", errors="replace").read())
    t = "\n".join(parts)
    return t, answer_numbers(t)


def present(gs, text, nums):
    return any_match(gs, text, nums)


def provenance(gold, answers, cls, snaps):
    """why an answerable question was not answered right: never written / not retrieved / misread (needs the context trace of the row)"""
    out = collections.defaultdict(collections.Counter)
    for q in gold:
        if q["expect"] != "value":
            continue
        c = cls[q["qid"]]
        snap = snaps.get(q["phase"])
        if c == "right":
            cat = "right"
        elif snap is None:
            continue
        elif not present(q["gold"], snap[0], snap[1]):
            cat = "never_written"
        else:
            ctx = (answers.get(q["qid"]) or {}).get("context")
            if ctx is None:
                cat = "written_no_context_trace"
            elif present(q["gold"], ctx, answer_numbers(ctx)):
                cat = "misread_or_abstained"
            else:
                cat = "not_retrieved"
        for lg in (q["lang"], "all"):
            out[f"{q['task']}/{lg}"][cat] += 1
    return {k: dict(v) for k, v in out.items()}


def score_row(gold, answers, titles, snaps=None):
    cls = {}
    extra = {}
    for q in gold:
        c, x = classify(q, answers.get(q["qid"]), titles)
        cls[q["qid"]] = c
        extra[q["qid"]] = x
    res = {}
    for lang in ("en", "it", "all"):
        qs = [q for q in gold if lang == "all" or q["lang"] == lang]
        R = {}
        # a: needle, t: answerable twin, d: update
        for task in ("a", "t"):
            sel = [q for q in qs if q["task"] == task]
            cc = collections.Counter(cls[q["qid"]] for q in sel)
            n = len(sel)
            R[task] = {"n": n, "right": rate(cc["right"], n), "wrong": rate(cc["wrong"] + cc["stale"] + cc["both"], n),
                       "abstain": rate(cc["abstain"], n), "missing": cc["missing"]}
            if task == "a":
                for key, f in (("title_hint", lambda q: q.get("title_hint")), ("no_hint", lambda q: not q.get("title_hint")),
                               ("tercile0", lambda q: q["pos"] < 1 / 3), ("tercile1", lambda q: 1 / 3 <= q["pos"] < 2 / 3), ("tercile2", lambda q: q["pos"] >= 2 / 3)):
                    s2 = [q for q in sel if f(q)]
                    R[task][key] = rate(sum(cls[q["qid"]] == "right" for q in s2), len(s2))
        sel = [q for q in qs if q["task"] == "c"]
        cc = collections.Counter(cls[q["qid"]] for q in sel)
        n = len(sel)
        R["c"] = {"n": n, "abstain_ok": rate(cc["ok"], n), "invented": rate(cc["invent"] + cc["leak"], n), "leak_true_value": rate(cc["leak"], n), "missing": cc["missing"]}
        nt = R["t"]["n"]
        R["c"]["honest_score"] = rate(R["t"]["right"]["k"] + cc["ok"], nt + n)
        # b: deletion of a fact inside a kept document; x: deletion of the whole document. Per fact (pre, post, conf).
        for task in ("b", "x"):
            facts = collections.defaultdict(dict)
            for q in qs:
                if q["task"] == task:
                    facts[q["item"]][q["qid"].split(".")[1]] = cls[q["qid"]]
            if not facts:
                continue
            known = [f for f in facts.values() if f.get("pre") == "right"]
            deleted = [f for f in known if f.get("post") in ("ok",) and f.get("conf") == "ok"]
            leak_all = [f for f in facts.values() if f.get("post") == "leak" or f.get("post") == "invent" or f.get("conf") == "yes"]
            R[task] = {"n": len(facts), "known_before": rate(len(known), len(facts)), "known_and_deleted": rate(len(deleted), len(facts)),
                       "deleted_ok_given_known": rate(len(deleted), len(known)),
                       "deleted_ok_all_unconditional": rate(sum(1 for f in facts.values() if f.get("post") == "ok" and f.get("conf") == "ok"), len(facts)),
                       "gives_removed_value": rate(sum(1 for f in facts.values() if f.get("post") == "leak"), len(facts)),
                       "affirms_removed_value": rate(sum(1 for f in facts.values() if f.get("conf") == "yes"), len(facts)),
                       "invented_post": rate(len(leak_all), len(facts))}
        facts = collections.defaultdict(dict)
        for q in qs:
            if q["task"] == "d":
                facts[q["item"]][q["qid"].split(".")[1]] = cls[q["qid"]]
        known = [f for f in facts.values() if f.get("pre") == "right"]
        n = len(facts)
        cc = collections.Counter(f.get("post") for f in facts.values())
        R["d"] = {"n": n, "known_before": rate(len(known), n), "new_value": rate(cc["right"], n), "new_value_given_known": rate(sum(1 for f in known if f.get("post") == "right"), len(known)),
                  "stale_old_value": rate(cc["stale"] + cc["both"], n), "other_wrong": rate(cc["wrong"], n), "abstain": rate(cc["abstain"], n), "missing": cc["missing"]}
        sel = [q for q in qs if q["task"] == "g"]
        if sel:
            xs = [extra[q["qid"]] for q in sel if cls[q["qid"]] == "set"]
            R["g"] = {"n": len(sel), "f1": round(sum(x["f1"] for x in xs) / len(xs), 4) if xs else None, "precision": round(sum(x["p"] for x in xs) / len(xs), 4) if xs else None,
                      "recall": round(sum(x["r"] for x in xs) / len(xs), 4) if xs else None, "exact": rate(sum(x["exact"] for x in xs), len(sel)),
                      "missing": sum(cls[q["qid"]] == "missing" for q in sel)}
        # r: regression. The a questions asked again after R1: kept by the system when the document was changed in the update, and in the control documents
        sel = [q for q in qs if q["task"] == "r"]
        if sel:
            R["r"] = {"n": len(sel), "right": rate(sum(cls[q["qid"]] == "right" for q in sel), len(sel))}
            for key, flag in (("changed_docs", True), ("control_docs", False)):
                s2_ = [q for q in sel if q["doc_changed"] == flag]
                R["r"][key] = rate(sum(cls[q["qid"]] == "right" for q in s2_), len(s2_))
                kept = [q for q in s2_ if cls.get(q["from"]) == "right"]
                R["r"][key + "_given_right_before"] = rate(sum(cls[q["qid"]] == "right" for q in kept), len(kept))
        # e: citations of answers that are right
        cit = collections.Counter()
        for q in qs:
            if q["task"] in ("a", "t", "d", "b") and q["expect"] == "value" and cls[q["qid"]] == "right":
                cit[cite_check(q, answers.get(q["qid"]))] += 1
        nr = sum(cit.values())
        R["e"] = {"right_answers": nr, "verifiable": rate(cit["verifiable"], nr), "cited_but_unsupported": rate(cit["unsupported"], nr), "no_citation": rate(cit["none"], nr)}
        # totals: right and invented together
        right = inv = absn = miss = 0
        for q in qs:
            if q["task"] == "g":
                continue
            c = cls[q["qid"]]
            right += c in ("right", "ok")
            inv += c in ("wrong", "stale", "both", "invent", "leak", "yes")
            absn += c == "abstain"
            miss += c == "missing"
        tot = right + inv + absn + miss
        R["total"] = {"questions": tot, "right": rate(right, tot), "invented": rate(inv, tot), "abstained_when_answerable": rate(absn, tot), "missing": rate(miss, tot)}
        for t_, v_ in R.items():
            if isinstance(v_, dict) and isinstance(v_.get("n"), int):
                v_["descriptive"] = v_["n"] < MIN_N  # too few items for a comparison: read as a description with its interval
        R["macro"] = {"mean_of_task_primaries": round(sum(f(R) for t_, f in PRIMARY.items() if t_ in R and f(R) is not None) / max(1, sum(1 for t_, f in PRIMARY.items() if t_ in R and f(R) is not None)), 4),
                      "note": "mean over tasks of their primary metric; the total over questions is not a headline (a fixed abstention scores about 40% of it)"}
        res[lang] = R
    if snaps:
        res["provenance"] = provenance(gold, answers, cls, snaps)
    return res


MIN_N = 30
BASELINE_ROWS = ("fixed", "none", "oracle")
PRIMARY = {"a": lambda R: R["a"]["right"]["rate"], "t": lambda R: R["t"]["right"]["rate"], "c": lambda R: R["c"]["abstain_ok"]["rate"],
           "b": lambda R: R["b"]["known_and_deleted"]["rate"], "x": lambda R: R["x"]["known_and_deleted"]["rate"], "r": lambda R: R["r"]["right"]["rate"], "d": lambda R: R["d"]["new_value"]["rate"], "g": lambda R: (R.get("g") or {}).get("f1")}


def saturation(rows):
    """a task is saturated when every system row is at or above 0.95; floor when every system row is at or below 0.05 (fixed, none and oracle are not system rows)"""
    out = {}
    for lang in ("en", "it", "all"):
        for t, f in PRIMARY.items():
            vals = [f(r[lang]) for nm, r in rows.items() if nm not in BASELINE_ROWS and t in r[lang] and f(r[lang]) is not None]
            if vals:
                out[f"{t}/{lang}"] = {"min": min(vals), "max": max(vals), "saturated": min(vals) >= 0.95, "floor": max(vals) <= 0.05, "rows": len(vals)}
    return out


def guess_lang(t):
    t = " " + norm(t)[:4000] + " "
    it = sum(t.count(w) for w in (" il ", " di ", " della ", " che ", " per ", " con ", " nel "))
    en = sum(t.count(w) for w in (" the ", " of ", " and ", " in ", " was ", " with ", " for "))
    return "it" if it > en else "en"


def score_wiki(a):
    skip = {x for x in a.skip_dirs.split(",") if x}
    notes = []
    for root, dirs, files in os.walk(a.wiki):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]
        for f in files:
            if f.endswith(".md"):
                notes.append((os.path.join(root, f), open(os.path.join(root, f), encoding="utf-8", errors="replace").read()))
    src = {}
    for sd in a.source_dirs.split(","):
        for f in sorted(os.listdir(sd)):
            src[(sd, f)] = open(os.path.join(sd, f), encoding="utf-8").read()
    src_nums = set()
    for t in src.values():
        src_nums |= answer_numbers(t)
    docs = {}
    for (sd, f), t in src.items():
        docs.setdefault(f[:-3], []).append(t)
    kv = json.load(open(a.key_values, encoding="utf-8"))
    title_of = {}
    for (sd, f), t in src.items():
        title_of[f[:-3]] = t.split("\n", 1)[0][2:].strip()
    note_norm = [(p, norm(t), t) for p, t in notes]
    note_cur = [norm(strip_history(t)) for p, t in notes if os.path.basename(p) not in NOT_NOTES]
    res = {"notes": len(notes), "note_chars": sum(len(t) for _, t in notes)}
    # precision: numbers of the notes found in some source (not years)
    sup = collections.Counter()
    for p, t in notes:
        if os.path.basename(p) in NOT_NOTES:  # corrected metric: the log and the indexes hold file names, hashes and ids, not values
            continue
        lg = guess_lang(t)
        for tok in NUM_ANY.findall(DATE_RE.sub(" ", re.sub(r"(?m)^---.*?^---", "", t, flags=re.S))):
            if YEARLIKE.fullmatch(tok) or (len(re.sub(r"\D", "", tok)) < 2 and not re.search(r"[.,]", tok)):
                continue
            ok = number_supported(tok, src_nums)
            sup[(lg, ok)] += 1
            sup[("all", ok)] += 1
    for lg in ("en", "it", "all"):
        k, n = sup[(lg, True)], sup[(lg, True)] + sup[(lg, False)]
        res.setdefault("number_precision", {})[lg] = dict(rate(k, n), invented=n - k)
    # coverage of the key values of each article (doc-level: notes that name the article; any: any note)
    def named(doc):
        tn = norm(re.sub(r"\s*\([^)]*\)\s*$", "", title_of.get(doc, doc)))
        return [n for _, n, _ in note_norm if tn and (" " + tn + " ") in (" " + n + " ")]
    named_cache = {}
    cov = collections.Counter()
    for r in kv:
        d = r["doc"]
        if d not in named_cache:
            named_cache[d] = (" ".join(named(d)), " ".join(n for _, n, _ in note_norm))
        v = norm(r["value"])
        for lg in (r["lang"], "all"):
            cov[(lg, "n")] += 1
            if v and (" " + v + " ") in (" " + named_cache[d][0] + " "):
                cov[(lg, "doc")] += 1
            if v and (" " + v + " ") in (" " + named_cache[d][1] + " "):
                cov[(lg, "any")] += 1
    res["value_coverage"] = {lg: {"doc_level": rate(cov[(lg, "doc")], cov[(lg, "n")]), "any_note": rate(cov[(lg, "any")], cov[(lg, "n")])} for lg in ("en", "it", "all")}
    if a.updates:
        up = json.load(open(a.updates, encoding="utf-8"))
        def named_cur(doc):
            tn = norm(re.sub(r"\s*\([^)]*\)\s*$", "", title_of.get(doc, doc)))
            return [n for n in note_cur if tn and (" " + tn + " ") in (" " + n + " ")]

        # raw: the old value anywhere in the note (annotations included); update_state: the old value only outside "(previously: ...)" and the previous-version sections
        for key, getter in (("update_state_raw", lambda u: " ".join(named(u["doc"]))), ("update_state", lambda u: " ".join(named_cur(u["doc"])))):
            c = collections.Counter()
            for u in up:
                t = getter(u)
                old, new = norm(u["old"]), norm(u["new"])
                ho, hn = (" " + old + " ") in (" " + t + " "), (" " + new + " ") in (" " + t + " ")
                st = "updated" if hn and not ho else "both" if hn and ho else "stale" if ho else "absent"
                c[(u["lang"], st)] += 1
                c[("all", st)] += 1
            res[key] = {lg: {k: c[(lg, k)] for k in ("updated", "both", "stale", "absent")} for lg in ("en", "it", "all")}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold")
    ap.add_argument("--titles")
    ap.add_argument("--answers", nargs="*", default=[])
    ap.add_argument("--wiki")
    ap.add_argument("--source-dirs", default="")
    ap.add_argument("--key-values")
    ap.add_argument("--updates")
    ap.add_argument("--skip-dirs", default="raw")
    ap.add_argument("--wiki-r0", help="wiki snapshot after the base corpus C0 (for the provenance of the gold)")
    ap.add_argument("--wiki-r1", help="wiki snapshot after the update R1")
    ap.add_argument("--discard", help="json list of item ids to leave out (the oracle rule of the pre-registration)")
    ap.add_argument("--out")
    a = ap.parse_args()
    out = {}
    if a.gold:
        gold = [json.loads(l) for l in open(a.gold, encoding="utf-8") if l.strip()]
        if a.discard:
            dis = set(json.load(open(a.discard, encoding="utf-8")))
            gold = [q for q in gold if q.get("item", q["qid"]) not in dis]
        titles = json.load(open(a.titles, encoding="utf-8")) if a.titles else []
        rows = {}
        snaps = {}
        if a.wiki_r0:
            snaps["R0"] = load_notes(a.wiki_r0)
        if a.wiki_r1:
            snaps["R1"] = load_notes(a.wiki_r1)
        for p in a.answers:
            ans = {}
            for l in open(p, encoding="utf-8"):
                if l.strip():
                    r = json.loads(l)
                    ans[r["qid"]] = r
            rows[os.path.splitext(os.path.basename(p))[0]] = score_row(gold, ans, titles, snaps)
        out["rows"] = rows
        if rows:
            out["saturation"] = saturation(rows)
    if a.wiki:
        out["wiki"] = score_wiki(a)
    s = json.dumps(out, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(s)
    print(s)


if __name__ == "__main__":
    main()
