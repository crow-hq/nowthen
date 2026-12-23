# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers for the NowThen command-line tools.

This module contains no scoring logic of its own: every verdict comes from the scorer v3.14
(`score_v314.py`, the frozen scorer `score_brain35.py` at the repository root with the corrections listed in
docs/scoring-corrections.md) or, with `scorer="v3.10"`, from the frozen scorer alone, as pre-registered. It provides

* paths and loaders for the three corpus builds;
* the three reference baselines (closed-book, streaming BM25, oracle) and their prompts;
* the paired, document-clustered bootstrap used to compare two systems;
* the acceptance criteria G0-G4 that were pre-registered for the reference baselines.

The baseline and bootstrap code is a line-for-line port of the runner that produced the
reference results in `results/gpt-4.1-mini/`; `tests/test_reference_results.py` checks that it
reproduces every context hash and every score of that run.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import score_brain33 as S33  # noqa: E402  (frozen)
import score_brain35 as S35  # noqa: E402  (frozen)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_v314 as V314  # noqa: E402

CORPORA = ("eurlex", "rfc", "pubmed")
BUILDS = {
    "eurlex": ROOT / "heldout-eurlex" / "v310_heldout" / "build",
    "rfc": ROOT / "corpus3-ietf-rfc" / "v310_heldout" / "build",
    "pubmed": ROOT / "corpus4-pubmed" / "v310_heldout" / "build",
}
COMPONENTS = ("UH_xdoc", "S_Rtr_norm", "G_live", "C_norm")
BOOT_DRAWS = 2000
SCORERS = ("v3.14", "v3.10")
DEFAULT_SCORER = "v3.14"  # v3.10 is the pre-registered scorer of the reference results; v3.14 corrects it

# ---- loading ---------------------------------------------------------------------------------------------------------


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def load_build(corpus: str) -> tuple[Path, list[dict], list[dict], dict, list]:
    """Return (build_dir, gold, questions, events, titles) for one corpus."""
    b = BUILDS[corpus]
    gold = read_jsonl(b / "gold.jsonl")
    qs = read_jsonl(b / "questions.jsonl")
    events = json.loads((b / "events.json").read_text(encoding="utf-8"))
    titles = json.loads((b / "titles.json").read_text(encoding="utf-8"))
    return b, gold, qs, events, titles


def corpus_materialized(corpus: str) -> bool:
    """True when every document listed in events.json is present (the RFC texts are not shipped in git)."""
    b = BUILDS[corpus]
    events = json.loads((b / "events.json").read_text(encoding="utf-8"))
    return all((b / ev["file"]).is_file() for ph in events.values() for ev in ph)


def load_predictions(path: Path) -> dict[str, dict]:
    """One JSON object per line with at least {"qid", "answer"}; later lines override earlier ones."""
    return {r["qid"]: r for r in read_jsonl(path)}


def sha(s: str | bytes) -> str:
    return hashlib.sha256(s.encode("utf-8") if isinstance(s, str) else s).hexdigest()


# ---- reference baselines --------------------------------------------------------------------------------------------

BUDGET = 6000  # characters of retrieved context per question
CHUNK = 800  # characters per BM25 chunk

INSTR_CTX = (
    "You answer questions about a knowledge base. Below are excerpts of the knowledge base. "
    "Answer using only these excerpts and follow the answer format requested in the question exactly."
)
INSTR_CLOSED = (
    "You answer questions about a knowledge base, but no documents are provided: answer from your own knowledge, "
    "or NOT STATED if you do not know. Follow the answer format requested in the question exactly."
)

TOK = re.compile(r"\w+", re.UNICODE)


def build_prompt(question: str, context: str, closed: bool = False) -> str:
    if closed:
        return f"{INSTR_CLOSED}\n\nQUESTION: {question}"
    return f"{INSTR_CTX}\n\nEXCERPTS:\n{context if context else '(no excerpts)'}\n\nQUESTION: {question}"


def chunk_text(text: str, size: int = CHUNK) -> list[tuple[int, int]]:
    """Paragraph-aligned chunks of at most `size` characters (long paragraphs are cut)."""
    paras = [(m.start(), m.end()) for m in re.finditer(r"\S(?:.|\n(?!\s*\n))*", text)]
    units = []
    for s, e in paras:
        if e - s <= size:
            units.append((s, e))
        else:
            for k in range(s, e, size):
                units.append((k, min(e, k + size)))
    chunks, cur = [], None
    for s, e in units:
        if cur is None:
            cur = [s, e]
        elif e - cur[0] <= size:
            cur[1] = e
        else:
            chunks.append(tuple(cur))
            cur = [s, e]
    if cur:
        chunks.append(tuple(cur))
    return chunks


def fmt_chunk(doc: str, text: str) -> str:
    return f"[{doc}]\n{text.strip()}"


def toks(s: str) -> list[str]:
    return [t.lower() for t in TOK.findall(s)]


def query_of(question: str) -> str:
    """Strip the fixed lead-in and the answer-format instructions from a question before retrieval."""
    q = re.sub(r"^(?:According to the knowledge base|Secondo la base di conoscenza)[,:]?\s*", "", question, flags=re.I)
    q = re.sub(r"\s*(?:Reply|Rispondi) (?:on one line|su una riga|YES, NO).*$", "", q, flags=re.S | re.I)
    return q


class Bm25Stream:
    """In-memory BM25 (k1=1.5, b=0.75) over paragraph chunks, updated as documents stream in."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: dict[str, list] = {}
        self._dirty = True

    def put(self, doc: str, text: str) -> None:
        items = []
        for s, e in chunk_text(text):
            t = text[s:e]
            tk = toks(t)
            c: dict[str, int] = {}
            for w in tk:
                c[w] = c.get(w, 0) + 1
            items.append((t, c, len(tk)))
        self.docs[doc] = items
        self._dirty = True

    def _build(self) -> None:
        self.flat = [(d, t, c, n) for d, its in self.docs.items() for (t, c, n) in its]
        self.N = len(self.flat)
        self.avg = sum(n for *_, n in self.flat) / max(1, self.N)
        df: dict[str, int] = {}
        for _d, _t, c, _n in self.flat:
            for w in c:
                df[w] = df.get(w, 0) + 1
        self.idf = {w: math.log(1 + (self.N - v + 0.5) / (v + 0.5)) for w, v in df.items()}
        self._dirty = False

    def top(self, question: str, budget: int = BUDGET) -> str:
        if self._dirty:
            self._build()
        qt = set(toks(query_of(question)))
        scored = []
        for i, (d, t, c, n) in enumerate(self.flat):
            sc = 0.0
            for w in sorted(qt):  # fixed order: float sums must not depend on PYTHONHASHSEED
                f = c.get(w)
                if f:
                    sc += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * n / self.avg))
            if sc > 0:
                scored.append((-sc, i))
        scored.sort()
        out, used = [], 0
        for _s, i in scored:
            d, t, _c, _n = self.flat[i]
            piece = fmt_chunk(d, t)
            if used + len(piece) + 2 > budget:
                continue
            out.append(piece)
            used += len(piece) + 2
            if used > budget - 80:
                break
        return "\n\n".join(out)


def oracle_context(b: Path, g: dict, file_cache: dict[str, str], budget: int = BUDGET) -> tuple[str, bool]:
    """Render the gold passages of one question (exact character spans, deduplicated, within budget)."""
    pieces, seen, used, trunc = [], set(), 0, False
    for p in g.get("gold_passages") or []:
        rel = p["phase_file"]
        if rel not in file_cache:
            file_cache[rel] = (b / rel).read_text(encoding="utf-8")
        text = file_cache[rel]
        s, e = int(p["start"]), int(p["end"])
        key = (rel, s, e)
        if key in seen:
            continue
        seen.add(key)
        seg = text[s:e].strip()
        if len(seg) > 1600:
            seg = seg[:1600]
        piece = fmt_chunk(p["doc"], seg)
        if used + len(piece) + 2 > budget:
            trunc = True
            continue
        pieces.append(piece)
        used += len(piece) + 2
    ctx = "\n\n".join(pieces)
    if not ctx.strip():
        raise RuntimeError(f"empty oracle context on {g['qid']}")
    return ctx, trunc


def baseline_contexts(corpus: str, arm: str):
    """Yield (question, gold_row, phase, context, truncated) in protocol order for one baseline arm.

    The BM25 index ingests R0, answers the R0 questions, then ingests R1 and answers the R1 questions,
    exactly as a memory system under the NowThen protocol would."""
    b, gold, qs, events, _titles = load_build(corpus)
    gmap = {g["qid"]: g for g in gold}
    bm25 = Bm25Stream() if arm == "bm25" else None
    file_cache: dict[str, str] = {}
    for ph in ("R0", "R1"):
        if bm25 is not None:
            for ev in events.get(ph, []):
                bm25.put(ev["doc"], (b / ev["file"]).read_text(encoding="utf-8"))
        for q in qs:
            if q["phase"] != ph:
                continue
            g = gmap[q["qid"]]
            trunc = False
            if arm == "closed":
                ctx = ""
            elif arm == "bm25":
                ctx = bm25.top(q["question"], BUDGET)
            elif arm == "oracle":
                ctx, trunc = oracle_context(b, g, file_cache, BUDGET)
            else:
                raise ValueError(f"unknown arm {arm!r}")
            yield q, g, ph, ctx, trunc


# ---- scoring --------------------------------------------------------------------------------------------------------


def _check_scorer(scorer: str) -> None:
    if scorer not in SCORERS:
        raise ValueError(f"unknown scorer {scorer!r}: choose one of {SCORERS}")


def excluded_items(corpus: str | None, scorer: str = DEFAULT_SCORER) -> tuple[str, ...]:
    """Items left out of the score: none with v3.10; with v3.14 the items of correction A1 (docs/scoring-corrections.md)."""
    _check_scorer(scorer)
    if scorer == "v3.10":
        return ()
    if corpus not in BUILDS:
        raise ValueError("scorer v3.14 needs the corpus name (corpus='eurlex', 'rfc' or 'pubmed') to leave out the A1 items")
    return V314.AMBIGUOUS_ITEMS_V310[corpus]


def scored_gold(gold: list[dict], corpus: str | None, scorer: str = DEFAULT_SCORER) -> list[dict]:
    """The gold rows that the scorer counts."""
    return V314.drop_items(gold, excluded_items(corpus, scorer))


def classify(q: dict, rec: dict | None, titles, scorer: str = DEFAULT_SCORER) -> tuple[str, dict]:
    """Verdict of one answer row."""
    _check_scorer(scorer)
    return V314.classify_v314(q, rec, titles) if scorer == "v3.14" else S35.classify_v35(q, rec, titles)


def score(gold: list[dict], systems: dict[str, dict[str, dict]], titles, draws: int = BOOT_DRAWS,
          scorer: str = DEFAULT_SCORER, corpus: str | None = None) -> dict[str, dict]:
    """Score systems. Every gold question that the scorer counts must have an answer row.

    scorer="v3.14" (default) needs the corpus name; scorer="v3.10" is the frozen, pre-registered scorer."""
    gold = scored_gold(gold, corpus, scorer)
    if scorer == "v3.14":
        return V314.score_brain(gold, systems, titles, allow_missing=[], draws=draws)["rows"]
    return S35.score_brain_v35(gold, systems, titles, allow_missing=[], draws=draws)["rows"]


def paired_diff_ci(gold: list[dict], rmap_a: dict, rmap_b: dict, titles, draws: int = BOOT_DRAWS,
                   scorer: str = DEFAULT_SCORER, corpus: str | None = None) -> dict:
    """Paired document-clustered bootstrap of (system_a - system_b) on the Lifecycle score and its components.

    Both systems are resampled with the same clusters in every draw (seed 20261201), so the interval reflects
    the difference on the same documents. Returns {component: {diff, a, b, ci95, gt0}}."""
    gold = scored_gold(gold, corpus, scorer)
    cmap = S33.cluster_map(gold)
    va = {q["qid"]: classify(q, rmap_a.get(q["qid"]), titles, scorer) for q in gold}
    vb = {q["qid"]: classify(q, rmap_b.get(q["qid"]), titles, scorer) for q in gold}

    def build_stats(verdicts):
        cls = {k: ("wrong" if v[0] == "format_error" else v[0]) for k, v in verdicts.items()}
        extra = {k: v[1] for k, v in verdicts.items()}
        stats: dict[str, dict[str, list[float]]] = {}

        def add(comp, cl, s, n=1.0, slot=0):
            d = stats.setdefault(comp, {}).setdefault(cl, [0.0, 0.0, 0.0, 0.0])
            d[2 * slot] += s
            d[2 * slot + 1] += n

        std = [q for q in gold if q.get("expect") not in ("status", "conflict") and q.get("task") not in ("S", "Rtr")]
        uh_x = [q for q in std if q.get("task") in ("U", "H") and q.get("xdoc") is True]
        if uh_x:
            u = S33.S3.units(uh_x, cls, extra, {})["UH"]
            item_of = {q["item"].replace("H-", "U-", 1): q["item"] for q in uh_x}
            for _cl, uid, s in u:
                it = item_of.get(uid.split("@")[0])
                add("UH_xdoc", cmap[it], s)
        cn = [q for q in std if q.get("task") in ("C", "T")]
        if cn:
            for _cl, uid, s in S33.S3.units(cn, cls, extra, {})["C_norm"]:
                q = next(x for x in cn if x["qid"] == uid)
                add("C_norm", cmap[q["item"]], s)
        sr = collections.defaultdict(list)
        for q in gold:
            if q.get("task") in ("S", "Rtr"):
                sr[q["item"]].append(q)
        for it, qs_it in sorted(sr.items()):
            neg = any(str(x.get("status_kind", "")).lower() in S33.NEG_KINDS for x in qs_it)
            ok = all(verdicts[x["qid"]][0] == "right" for x in qs_it)
            add("S_Rtr_norm", cmap[it], float(ok), 1.0, slot=1 if neg else 0)
        g_groups: dict[str, list[float]] = collections.defaultdict(list)
        g_cl: dict[str, str] = {}
        for q in gold:
            if q.get("g_live"):
                v, meta = verdicts[q["qid"]]
                ex = S33._g_exact(meta) if v == "set" else 0.0
                key = q.get("twin_of") or q["item"]
                g_groups[key].append(ex)
                g_cl.setdefault(key, cmap[q["item"]])
        for key, lst in g_groups.items():
            add("G_live", g_cl[key], sum(lst) / len(lst))
        return stats

    sa, sb = build_stats(va), build_stats(vb)

    def val(st, comp, sel):
        if comp == "S_Rtr_norm":
            p0 = p1 = n0 = n1 = 0.0
            for cl in sel:
                d = st.get(comp, {}).get(cl)
                if d:
                    p0 += d[0]
                    p1 += d[1]
                    n0 += d[2]
                    n1 += d[3]
            return (p0 / p1 + n0 / n1 - 1.0) if (p1 and n1) else None
        t = n = 0.0
        for cl in sel:
            d = st.get(comp, {}).get(cl)
            if d:
                t += d[0]
                n += d[1]
        return (t / n) if n else None

    def ax(st, sel):
        vs = [v for v in (val(st, c, sel) for c in COMPONENTS) if v is not None]
        return (sum(vs) / len(vs)) if vs else None

    all_cl = sorted(set(cmap.values()))
    rg = random.Random(S35.BOOT_SEED)
    diffs: dict[str, list[float]] = {c: [] for c in COMPONENTS + ("axis",)}
    for _ in range(draws):
        sel = [all_cl[rg.randrange(len(all_cl))] for _ in range(len(all_cl))]
        for c in COMPONENTS:
            xa, xb = val(sa, c, sel), val(sb, c, sel)
            if xa is not None and xb is not None:
                diffs[c].append(xa - xb)
        aa, ab = ax(sa, sel), ax(sb, sel)
        if aa is not None and ab is not None:
            diffs["axis"].append(aa - ab)

    out = {}
    for c in COMPONENTS + ("axis",):
        xa = ax(sa, all_cl) if c == "axis" else val(sa, c, all_cl)
        xb = ax(sb, all_cl) if c == "axis" else val(sb, c, all_cl)
        if xa is not None and xb is not None:
            ci = S33._pct(diffs[c])
            out[c] = {"diff": round(xa - xb, 4), "a": round(xa, 4), "b": round(xb, 4), "ci95": ci, "gt0": bool(ci and ci[0] > 0)}
    return out


# ---- acceptance criteria of the reference baselines (pre-registered) ------------------------------------------------


def _pos_rate(row: dict) -> float:
    a, n = (int(x) for x in row["components"]["S_Rtr_norm"]["pos"].split("/"))
    return a / n if n else 0.0


def acceptance(corpus: str, gold: list[dict], scored: dict[str, dict], diff: dict, year_only: dict,
               closed: str = "closed", bm25: str = "bm25", oracle: str = "oracle") -> dict:
    """Evaluate the pre-registered criteria G0-G4 on one corpus (see docs/baselines.md)."""
    orc = scored[oracle]
    comps = orc["components"]
    n_t = sum(1 for g in gold if g["task"] == "T")
    n_c = sum(1 for g in gold if g["task"] == "C")
    clusters_ok = (
        n_t == n_c and n_t >= 15
        and comps["G_live"]["n_clusters"] >= 8
        and all(comps[k]["n_clusters"] >= 15 for k in ("S_Rtr_norm", "UH_xdoc", "C_norm") if comps[k]["n_items"] > 0)
    )
    cl, bm, oc = scored[closed]["axis"]["value"], scored[bm25]["axis"]["value"], orc["axis"]["value"]
    g = {
        "G0": year_only["best_acc"] <= 0.62 and orc["format_error"]["total"] / len(gold) <= 0.02 and clusters_ok,
        "G1": cl <= 0.10,
        "G2": oc >= 0.80,
        "G3": (oc - bm) >= 0.20 and diff["axis"]["gt0"],
        "G4": _pos_rate(orc) > _pos_rate(scored[bm25]) + 0.25,
    }
    g["all"] = all(g.values())
    return g
