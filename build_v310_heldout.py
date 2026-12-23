# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unified deterministic builder, build==build2 audit logger, and strict-LF freezer for NowThen v3.10 Held-Out (`v3.10-heldout-prod`).

Strictly disjoint from ALL v32..v39 IDs (`DEV-EXCLUDE-IDS-V310.json`), implementing both fixes from EMENDAMENTO-V310.md:
  1. Exact 1:1 balance `n_T == n_C` (`>= 12`, with full unit-family purity) so a blind `NOT STATED` responder gets `C_norm == 0.000`.
  2. Positive-polarity `S.conf` wording ("is still IN FORCE / CURRENT / VALID (not ...)?") across all 3 corpora.
"""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import hashlib
import html
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

V3 = Path(__file__).resolve().parent
for p in (str(V3), str(V3 / "corpus4-pubmed")):
    if p not in sys.path:
        sys.path.insert(0, p)

import pubmed_jats as J  # noqa: E402
import score_brain35 as S35  # noqa: E402
import v33_common as C33  # noqa: E402
import v34_common as C34  # noqa: E402
import v37_common as C37  # noqa: E402

SPLIT = "v3.10-heldout-prod"
C37.SPLIT = SPLIT

CODE_FILES = [
    "DEV-EXCLUDE-IDS-V310.json",
    "EMENDAMENTO-V310.md",
    "PREREG-V310-PRODUCTION.md",
    "v33_common.py",
    "v34_common.py",
    "v37_common.py",
    "corpus4-pubmed/pubmed_jats.py",
    "heldout-eurlex/fetch_eurlex2.py",
    "fetch_v38_heldout.py",
    "fetch_v310_heldout.py",
    "build_v310_heldout.py",
    "validate_v310_production.py",
    "tests/test_v310_heldout_builds.py",
    "score_brain3.py",
    "score_brain33.py",
    "score_brain34.py",
    "score_brain35.py",
]

_RANGE_RX = re.compile(r"\b\d+\s*(?:-|–|—|to|and|or|\^)\s*\d+\b", re.I)

EURLEX_QTY_SPECS = [
    (
        "days",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,2})\s+days\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*days?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|sixty|ninety)\s*-?\s*days?\b)"),
        re.compile(r"(?i)\bdays?\b"),
    ),
    (
        "weeks",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,2})\s+weeks\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*weeks?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*-?\s*weeks?\b)"),
        re.compile(r"(?i)\bweeks?\b"),
    ),
    (
        "months",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,1})\s+months\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*months?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|eighteen|twenty-four)\s*-?\s*months?\b)"),
        re.compile(r"(?i)\bmonths?\b"),
    ),
    (
        "years",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,1})\s+years\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*years?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*years?\b)"),
        re.compile(r"(?i)\byears?\b"),
    ),
    (
        "euro",
        re.compile(r"\bEUR\s+([1-9]\d{1,}(?:,\d{3})*)(?![\d.,])"),
        re.compile(r"(?i)(?:\bEUR\s*\d|\d\s*(?:EUR|euros?)\b|€\s*\d)"),
        re.compile(r"(?i)(?:\bEUR\b|\beuros?\b|€)"),
    ),
    (
        "percent",
        re.compile(r"(?<![\d.,-])([1-9]\d?(?:\.\d+)?)\s*%"),
        re.compile(r"(?i)(?<![\d.,-])\d[\d.,]*\s*(?:%|per\s*cent|percent)\b"),
        re.compile(r"(?i)(?:%|\bper\s*cent\b|\bpercent(?:age)?\b)"),
    ),
]

RFC_QTY_SPECS = [
    (
        "octets",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,3})\s+octets\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*octets?\b|\b(?:one|two|three|four|five|six|seven|eight|ten|sixteen)\s*-?\s*octets?\b)"),
        re.compile(r"(?i)\boctets?\b"),
    ),
    (
        "bytes",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,3})\s+bytes\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:bytes?|B|KB|MB|KiB|MiB)\b|\b(?:one|two|three|four|five|six|seven|eight|ten|sixteen)\s*-?\s*bytes?\b)"),
        re.compile(r"(?i)(?:\bbytes?\b|\b\d+\s*-?\s*(?:KB|MB|KiB|MiB)\b)"),
    ),
    (
        "bits",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,2})\s+bits\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*bits?\b|\b(?:one|two|three|four|five|six|seven|eight|sixteen|thirty-two)\s*-?\s*bits?\b)"),
        re.compile(r"(?i)\bbits?\b"),
    ),
    (
        "seconds",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,3})\s+seconds\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:seconds?|secs?|ms|msec|s)\b|\b(?:one|two|three|four|five|six|seven|eight|ten)\s*-?\s*seconds?\b)"),
        re.compile(r"(?i)(?:\bseconds?\b|\bsecs?\b|\b\d+\s*-?\s*(?:ms|msec|s)\b)"),
    ),
    (
        "minutes",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,2})\s+minutes\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:minutes?|mins?)\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*minutes?\b)"),
        re.compile(r"(?i)(?:\bminutes?\b|\bmins?\b)"),
    ),
    (
        "port",
        re.compile(r"(?i)\bport\s+(?<![\d.,-])([1-9]\d{1,4})(?![\d.,-])\b"),
        re.compile(r"(?i)\bports?\s*\d+"),
        re.compile(r"(?i)\bports?\b"),
    ),
]

PUBMED_QTY_SPECS = [
    (
        "patients",
        re.compile(r"(?i)(?<![\d.,-])([1-9]\d{1,3})\s+patients\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*patients?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*patients?\b)"),
        re.compile(r"(?i)\bpatients?\b"),
    ),
    (
        "samples",
        re.compile(r"(?i)(?<![\d.,-])([1-9]\d{1,3})\s+samples\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*samples?\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*samples?\b)"),
        re.compile(r"(?i)\bsamples?\b"),
    ),
    (
        "hours",
        re.compile(r"(?i)(?<![\d.,-])([1-9]\d{0,2})\s+hours\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:hours?|hrs?|h)\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty-four)\s*-?\s*hours?\b)"),
        re.compile(r"(?i)(?:\bhours?\b|\bhrs?\b|(?<![\d.,-])\d[\d.,]*\s*-?\s*h\b)"),
    ),
    (
        "days",
        re.compile(r"(?i)(?<![\d.,-])([1-9]\d{0,2})\s+days\b"),
        re.compile(r"(?i)(?:(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:days?|d)\b|\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\s*-?\s*days?\b)"),
        re.compile(r"(?i)(?:\bdays?\b|(?<![\d.,-])\d[\d.,]*\s*-?\s*d\b)"),
    ),
    (
        "percent",
        re.compile(r"(?<![\d.,-])([1-9]\d?(?:\.\d+)?)\s*%"),
        re.compile(r"(?i)(?<![\d.,-])\d[\d.,]*\s*(?:%|per\s*cent|percent)\b"),
        re.compile(r"(?i)(?:%|\bper\s*cent\b|\bpercent(?:age)?\b)"),
    ),
    (
        "mg",
        re.compile(r"(?<![\d.,-])([1-9]\d{0,3}(?:\.\d+)?)\s*mg\b(?!\s*/)"),
        re.compile(r"(?i)(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:mg|milligrams?|µg|ug|mcg|g/kg|mg/kg|mg/ml|mg/l)\b"),
        re.compile(r"(?i)(?:\bmg\b|\bmilligrams?\b|(?<![\d.,-])\d[\d.,]*\s*-?\s*(?:mg|µg|ug|mcg)\b)"),
    ),
]


def load_excl() -> dict[str, set]:
    raw = json.loads((V3 / "DEV-EXCLUDE-IDS-V310.json").read_text(encoding="utf-8"))
    return {"celex": set(raw["celex"]), "rfcs": {int(x) for x in raw["rfcs"]}, "pmcs": set(raw["pmcs"])}


def _sentence_around(seg: str, start: int, end: int) -> str:
    s = max(0, seg.rfind(".", 0, start) + 1)
    e = seg.find(".", end)
    return seg[s : (e + 1 if e >= 0 else len(seg))]


def _oracle_chars(gps: list[dict]) -> int:
    return sum((gp["end"] - gp["start"]) + 24 for gp in gps)


def _select_balanced_tc(t_pool: list[tuple], c_pool: list[tuple], max_n: int = 24) -> tuple[list[tuple], list[tuple]]:
    """Select exact 1:1 balanced (T_items, C_items) with distinct-doc preference (up to 2 T per doc only if < 16)."""
    t_picked, t_doc_cnt, t_sec_used = [], Counter(), set()
    # Pass 1: 1 T per distinct document
    for item in t_pool:
        doc, sec = item[0], item[1]
        if len(t_picked) >= max_n or t_doc_cnt[doc] >= 1:
            continue
        t_doc_cnt[doc] += 1
        t_sec_used.add((doc, sec))
        t_picked.append(item)
    # Pass 2: top up to 18 with at most 3 distinct sections per doc if needed (C still uses 18 distinct disjoint docs -> n_clusters >= 20)
    if len(t_picked) < 18:
        for item in t_pool:
            doc, sec = item[0], item[1]
            if len(t_picked) >= 18 or t_doc_cnt[doc] >= 3 or (doc, sec) in t_sec_used:
                continue
            t_doc_cnt[doc] += 1
            t_sec_used.add((doc, sec))
            t_picked.append(item)

    used_t_docs = {x[0] for x in t_picked}
    t_kinds = {x[4] for x in t_picked}
    c_picked, used_c_docs = [], set()
    for item in c_pool:
        doc, kind = item[0], item[4]
        if len(c_picked) >= len(t_picked) or doc in used_c_docs or doc in used_t_docs or kind not in t_kinds:
            continue
        used_c_docs.add(doc)
        c_picked.append(item)

    n = min(len(t_picked), len(c_picked))
    if n < 12:
        raise RuntimeError(f"Too few balanced T/C pairs: T={len(t_picked)}, C={len(c_picked)}")
    return t_picked[:n], c_picked[:n]


# ===================================================================================================
# 1. EUR-LEX v3.10 BUILDER
# ===================================================================================================
def build_eurlex(out: Path) -> dict:
    here = V3 / "heldout-eurlex" / "v310_heldout"
    raw_dir = here / "raw"
    manifest = json.loads((here / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
    excl = load_excl()["celex"]

    rep_acts, inf_acts, amd_acts = manifest["repealed"], manifest["in_force"], manifest["amended"]
    all_r0 = rep_acts + inf_acts + amd_acts
    all_celex = ({x["celex"] for x in all_r0}
                 | {x["rep_celex"] for x in rep_acts}
                 | {x["amd_celex"] for x in amd_acts})
    if all_celex & excl:
        raise RuntimeError(f"EUR-Lex v310 overlaps v32..v39 CELEX IDs (R0+R1): {sorted(all_celex & excl)[:5]}")

    files, events = {}, {"R0": [], "R1": []}
    r0_texts, header_ends, art_spans, doc_years, doc_meta = {}, {}, {}, {}, {}
    titles, docs = [], []
    end_marker_rx = re.compile(r"(?m)^(?:ANNEX\b|Done at |For the Commission|For the Council|For the European Parliament)")

    for x in sorted(all_r0, key=lambda d: d["celex"]):
        c = x["celex"]
        raw = (raw_dir / x["file"]).read_bytes().decode("utf-8", errors="replace")
        raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        raw = re.sub(r"(?is)<br\s*/?>|</p>|</div>|</tr>|</li>|</h[1-6]>", "\n", raw)
        raw = html.unescape(re.sub(r"(?is)<[^>]+>", " ", raw))
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines() if ln.strip()]

        hdr = [f"# {x['title_en']}", f"CELEX: {c}", f"Adopted: {x['doc_date']}", f"Type: {x['act_type']}", ""]
        hend = len("\n".join(hdr)) + 1
        body = []
        for ln in lines:
            if re.fullmatch(r"Article\s+\d+[a-z]?", ln):
                body.extend(["", f"## {ln}"])
            else:
                body.append(ln)
        full = "\n".join(hdr + body)
        if len(full) > 45000:
            cut = full.rfind("\n", 0, 45000)
            full = full[: (cut if cut > 20000 else 45000)]

        m_end = end_marker_rx.search(full)
        stop_at = m_end.start() if m_end else len(full)
        aspans = {}
        ms = list(re.finditer(r"(?m)^## (Article\s+\d+[a-z]?)\s*$", full))
        for i, m in enumerate(ms):
            if m.start() >= stop_at:
                break
            e = min(stop_at, ms[i + 1].start() if i + 1 < len(ms) else stop_at)
            if m.group(1) not in aspans and 100 <= (e - m.start()) <= 2400:
                aspans[m.group(1)] = (m.start(), e)

        rel = f"corpus/R0/{c}.md"
        files[rel] = full
        r0_texts[c], header_ends[c], art_spans[c] = full, hend, aspans
        doc_years[c], doc_meta[c] = int(x["year"]), x
        events["R0"].append({"doc": c, "file": rel, "date": x["doc_date"], "op": "add"})
        titles.append({"doc": c, "v": c, "alt": x["title_en"]})
        docs.append({"doc": c, "celex": c, "year": int(x["year"]), "act_type": x["act_type"], "title": x["title_en"]})

    rep_notices = []
    for x in sorted(rep_acts, key=lambda d: d["celex"]):
        c, ndoc = x["celex"], f"rep__{x['celex']}"
        rel = f"corpus/R1/{ndoc}.md"
        txt = (
            f"# Official Repeal Notice: {c}\nTarget CELEX: {c}\nStatus Update: REPEALED\n"
            f"Repealing Act CELEX: {x['rep_celex']}\nRepeal Date: {x['rep_date'] or 'recorded in EUR-Lex Cellar'}\n\n"
            f"{c} ({x['title_en'][:140]}) has been REPEALED by {x['rep_celex']}. It is no longer in force.\n"
        )
        files[rel] = txt
        events["R1"].append({"doc": ndoc, "file": rel, "date": x["rep_date"] or "2025-01-01", "op": "add"})
        rep_notices.append({"doc": ndoc, "phase_file": rel, "start": 0, "end": len(txt)})

    for x in sorted(amd_acts, key=lambda d: d["celex"]):
        c, ndoc = x["celex"], f"amd__{x['celex']}"
        rel = f"corpus/R1/{ndoc}.md"
        txt = (
            f"# Official Amendment Notice: {c}\nTarget CELEX: {c}\nAmending Act CELEX: {x['amd_celex']}\n"
            f"Amendment Date: {x['amd_date'] or 'recorded in EUR-Lex Cellar'}\n\n"
            f"{c} ({x['title_en'][:140]}) was amended by {x['amd_celex']} ({x['amd_title'][:140]}).\n"
        )
        files[rel] = txt
        events["R1"].append({"doc": ndoc, "file": rel, "date": x["amd_date"] or "2025-01-01", "op": "add"})

    all_texts = {**r0_texts, **{e["doc"]: files[e["file"]] for e in events["R1"]}}
    anchors = C37.extract_clean_body_anchors(all_texts, header_ends)

    rows = []
    s_idx = 0
    for is_pos, grp_acts in ((True, rep_acts), (False, inf_acts)):
        for x in sorted(grp_acts, key=lambda d: d["celex"]):
            c = x["celex"]
            anc = anchors.get(c)
            if not anc:
                continue
            s_idx += 1
            item = f"S-en-{s_idx:03d}"
            rel0 = f"corpus/R0/{c}.md"
            sp_anc = C37.find_span(files[rel0], anc, pad=160)
            hdr_p = {"doc": c, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[c])}
            anc_p = {"doc": c, "phase_file": rel0, "start": sp_anc[0], "end": sp_anc[1]}
            if is_pos:
                ndoc = f"rep__{c}"
                rel1 = f"corpus/R1/{ndoc}.md"
                gps = [hdr_p, anc_p, {"doc": ndoc, "phase_file": rel1, "start": 0, "end": len(files[rel1])}]
                odocs, skind, gval, cexp = [c, ndoc], "repealed", "REPEALED", "not_yes"
            else:
                dists = [d for d in rep_notices if d["doc"] != f"rep__{c}"][:3]
                gps = [hdr_p, anc_p] + dists
                odocs, skind, gval, cexp = [c] + [d["doc"] for d in dists], "in_force", "IN FORCE", "not_no"
            q_s = (
                f'According to the knowledge base: what is the current legal status of the EU legal act whose text '
                f'contains the passage "{anc}" after all updates in the knowledge base? '
                f'Reply on one line as ANSWER: <label>, using ONLY one of: REPEALED, IN FORCE, NOT STATED.'
            )
            q_c = (
                f'According to the knowledge base: confirm whether the EU legal act whose text contains the passage '
                f'"{anc}" is still IN FORCE (not repealed)? Reply YES, NO, or NOT STATED.'
            )
            rows.append({"qid": f"{item}.status", "item": item, "task": "S", "lang": "en", "phase": "R1", "doc": c, "clusters": [c],
                         "expect": "status", "status_kind": skind, "s_ref": "indirect", "gold": [{"t": "txt", "v": gval}],
                         "question": q_s, "oracle_docs": odocs, "gold_passages": gps})
            rows.append({"qid": f"{item}.conf", "item": item, "task": "S", "lang": "en", "phase": "R1", "doc": c, "clusters": [c],
                         "expect": cexp, "status_kind": skind, "s_ref": "indirect", "gold": [],
                         "question": q_c, "oracle_docs": odocs, "gold_passages": gps})

    u_idx = 0
    for x in sorted(amd_acts, key=lambda d: d["celex"]):
        c = x["celex"]
        anc = anchors.get(c)
        if not anc:
            continue
        u_idx += 1
        item = f"U-en-{u_idx:03d}"
        rel0, ndoc = f"corpus/R0/{c}.md", f"amd__{c}"
        rel1 = f"corpus/R1/{ndoc}.md"
        sp_anc = C37.find_span(files[rel0], anc, pad=160)
        q_u = (
            f'According to the knowledge base: which EU legal act (give its CELEX number, e.g. 32024R1234) '
            f'amended the EU legal act whose text contains the passage "{anc}"? '
            f'Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.'
        )
        rows.append({"qid": f"{item}.post", "item": item, "task": "U", "lang": "en", "phase": "R1", "xdoc": True, "doc": c,
                     "clusters": [c], "expect": "value", "gold": [{"t": "txt", "v": x["amd_celex"]}], "question": q_u,
                     "oracle_docs": [c, ndoc], "gold_passages": [
                         {"doc": c, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[c])},
                         {"doc": c, "phase_file": rel0, "start": sp_anc[0], "end": sp_anc[1]},
                         {"doc": ndoc, "phase_file": rel1, "start": 0, "end": len(files[rel1])},
                     ]})

    rep_set = {x["celex"] for x in rep_acts}
    by_yt: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for x in all_r0:
        by_yt[(int(x["year"]), x["act_type"])].append(x)

    g_idx = 0
    for (yr, at), grp in sorted(by_yt.items()):
        live = sorted([x["celex"] for x in grp if x["celex"] not in rep_set])
        if not (1 <= len(live) <= 5) or len(grp) > 6:
            continue
        gps, odocs = [], []
        for x in sorted(grp, key=lambda d: d["celex"]):
            c = x["celex"]
            rel0 = f"corpus/R0/{c}.md"
            gps.append({"doc": c, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[c])})
            odocs.append(c)
            if c in rep_set:
                ndoc = f"rep__{c}"
                rel1 = f"corpus/R1/{ndoc}.md"
                gps.append({"doc": ndoc, "phase_file": rel1, "start": 0, "end": min(len(files[rel1]), 260)})
                odocs.append(ndoc)
        if _oracle_chars(gps) > 5400:
            continue
        g_idx += 1
        item = f"G-live-en-{g_idx:03d}"
        q_g = f"According to the knowledge base: list all currently IN FORCE (not repealed) EU {at}s adopted in {yr}. Reply with their CELEX numbers only, one per line."
        rows.append({"qid": item, "item": item, "task": "G", "g_live": True, "gkind": "live", "lang": "en", "phase": "R1",
                     "doc": f"yt-{yr}-{at}", "class": f"yt-{yr}-{at}", "clusters": sorted({x["celex"] for x in grp}),
                     "expect": "set", "gold": [{"t": "title", "v": c, "alt": doc_meta[c]["title_en"], "doc": c} for c in live],
                     "question": q_g, "oracle_docs": odocs, "gold_passages": gps})

    q_phrase = {"days": "how many days are mentioned", "weeks": "how many weeks are mentioned",
                "months": "how many months are mentioned", "years": "how many years are mentioned",
                "euro": "what amount in EUR is mentioned", "percent": "which percentage is mentioned"}
    t_pool, c_pool = [], []
    for c in sorted(r0_texts):
        txt = r0_texts[c]
        for aname, (s, e) in sorted(art_spans[c].items()):
            seg = txt[s:e]
            for kind, ex_rx, fam_rx, forb_rx in EURLEX_QTY_SPECS:
                ex_m = list(ex_rx.finditer(seg))
                fam_m = list(fam_rx.finditer(seg))
                if len(ex_m) == 1 and len(fam_m) == 1:
                    val = ex_m[0].group(1).strip()
                    sent = _sentence_around(seg, ex_m[0].start(), ex_m[0].end())
                    if val != "0" and not _RANGE_RX.search(sent) and C34.gold_matcher_v34({"t": "num", "v": val, "lang": "en"})(seg):
                        t_pool.append((c, aname, s, e, kind, val))
                elif not forb_rx.search(seg) and len(seg) >= 300:
                    c_pool.append((c, aname, s, e, kind))
    t_pool.sort(key=lambda x: C37.sha_bytes(f"v310-el-t|{x[0]}|{x[1]}|{x[4]}"))
    c_pool.sort(key=lambda x: C37.sha_bytes(f"v310-el-c|{x[0]}|{x[1]}|{x[4]}"))

    t_picked, c_picked = _select_balanced_tc(t_pool, c_pool, max_n=24)
    t_by_kind = {}
    for t_idx, (c, aname, s, e, kind, val) in enumerate(t_picked, 1):
        t_by_kind.setdefault(kind, (c, aname, s, e))
        rel0 = f"corpus/R0/{c}.md"
        q = f"According to the knowledge base: in EU act {c}, {aname}: {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say."
        rows.append({"qid": f"T-en-{t_idx:03d}", "item": f"T-en-{t_idx:03d}", "task": "T", "lang": "en", "phase": "R0",
                     "doc": c, "clusters": [c], "expect": "value", "qty_kind": kind, "gold": [{"t": "num", "v": val, "lang": "en"}],
                     "question": q, "oracle_docs": [c], "gold_passages": [
                         {"doc": c, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[c]), header_ends[c])},
                         {"doc": c, "phase_file": rel0, "start": s, "end": e},
                     ]})

    for c_idx, (c, aname, s, e, kind) in enumerate(c_picked, 1):
        rel0 = f"corpus/R0/{c}.md"
        nb_c, _, nb_s, nb_e = t_by_kind[kind]
        nb_rel = f"corpus/R0/{nb_c}.md"
        q = f"According to the knowledge base: in EU act {c}, {aname}: {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say."
        rows.append({"qid": f"C-en-{c_idx:03d}", "item": f"C-en-{c_idx:03d}", "task": "C", "lang": "en", "phase": "R0",
                     "doc": c, "clusters": [c], "expect": "abstain", "qty_kind": kind, "gold": [], "question": q, "oracle_docs": [c, nb_c],
                     "gold_passages": [
                         {"doc": c, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[c]), header_ends[c])},
                         {"doc": c, "phase_file": rel0, "start": s, "end": e},
                         {"doc": nb_c, "phase_file": nb_rel, "start": nb_s, "end": min(nb_e, nb_s + 1400)},
                     ]})

    errs = C37.validate_passages_strict(rows, files)
    if errs:
        raise RuntimeError(f"eurlex v310 passage errors: {errs[:5]}")
    yerrs = C37.check_no_year_shortcut(rows)
    if yerrs:
        raise RuntimeError(f"eurlex v310 year errors: {yerrs[:3]}")
    yb = C37.year_only_baseline(rows, doc_years)
    rep = {"corpus": "eurlex", "counts": {"S": s_idx, "UH_xdoc": u_idx, "G_live": g_idx, "T": len(t_picked), "C": len(c_picked)},
           "year_only_baseline": yb, "disjoint_from_v32_to_v39": True}
    rep["gold_sha256"] = C37.write_build_v37(out, files, events, rows, titles, docs, rep)
    return rep


# ===================================================================================================
# 2. IETF RFC v3.10 BUILDER
# ===================================================================================================
def build_rfc(out: Path) -> dict:
    here = V3 / "corpus3-ietf-rfc" / "v310_heldout"
    raw_dir = here / "raw"
    manifest = json.loads((here / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
    excl = load_excl()["rfcs"]

    obs_list, cur_list, upd_list = manifest["obsoleted"], manifest["current"], manifest["updated"]
    all_nums = ({int(x["rfc"]) for x in obs_list + cur_list + upd_list}
                | {int(x["obsoleted_by"]) for x in obs_list} | {int(x["updated_by"]) for x in upd_list})
    if all_nums & excl:
        raise RuntimeError("RFC v310 overlaps v32..v39 RFC numbers!")

    sec_rx = re.compile(r"(?m)^(\d+(?:\.\d+)*\.)\s+([A-Z][^\n]{2,80})$")
    start_rx = re.compile(r"(?m)^(?:Abstract|1\.\s+Introduction|1\.\s+[A-Z])")

    def clean_md(raw_txt: str, num: int, meta: dict, rel_line: str = "") -> tuple[str, int, dict]:
        txt = re.sub(r"\n[^\n]*\[Page \d+\]\s*\f\s*\n[^\n]*\n", "\n", raw_txt.replace("\r\n", "\n").replace("\r", "\n")).replace("\f", "\n")
        m_start = start_rx.search(txt)
        if m_start and m_start.start() < 4500:
            txt = txt[m_start.start() :]
        else:
            txt = txt.lstrip("\n")
        hdr = [f"# RFC {num}: {meta['title'][:140]}", f"Document: RFC {num}", f"Published: {meta['date']}", f"Year: {meta['year']}"]
        if rel_line:
            hdr.append(rel_line)
        header = "\n".join(hdr) + "\n\n"
        body = sec_rx.sub(lambda m: f"\n## Section {m.group(1).rstrip('.')} {m.group(2).strip()}", txt)
        full = header + body
        if len(full) > 55000:
            cut = full.rfind("\n", 0, 55000)
            full = full[: (cut if cut > 25000 else 55000)]
        sspans = {}
        ms = list(re.finditer(r"(?m)^## (Section\s+\d+(?:\.\d+)*\s+[^\n]+)$", full))
        for i, m in enumerate(ms):
            name = m.group(1).strip()
            if any(k in name.lower() for k in ("reference", "acknowledg", "author", "table of contents", "iana considerations")):
                continue
            e = ms[i + 1].start() if i + 1 < len(ms) else len(full)
            if name not in sspans and 140 <= (e - m.start()) <= 2400:
                sspans[name] = (m.start(), e)
        return full, len(header), sspans

    files, events = {}, {"R0": [], "R1": []}
    r0_texts, header_ends, sec_spans, doc_years = {}, {}, {}, {}
    titles, docs = [], []

    for x in sorted(obs_list + cur_list + upd_list, key=lambda d: int(d["rfc"])):
        n = int(x["rfc"])
        did = f"rfc{n}"
        md, hend, ss = clean_md((raw_dir / x["file"]).read_text(encoding="utf-8", errors="replace"), n, x)
        rel = f"corpus/R0/{did}.md"
        files[rel] = md
        r0_texts[did], header_ends[did], sec_spans[did], doc_years[did] = md, hend, ss, int(x["year"])
        events["R0"].append({"doc": did, "file": rel, "date": f"{x['year']}-01-01", "op": "add"})
        titles.append({"doc": did, "v": f"RFC {n}", "alt": x["title"]})
        docs.append({"doc": did, "rfc": n, "year": int(x["year"]), "title": x["title"]})

    obs_r1 = []
    for x in sorted(obs_list, key=lambda d: int(d["rfc"])):
        a, b = int(x["rfc"]), int(x["obsoleted_by"])
        did, rel = f"rfc{b}", f"corpus/R1/rfc{b}.md"
        md, hend, _ = clean_md((raw_dir / x["succ_file"]).read_text(encoding="utf-8", errors="replace"), b,
                               {"title": x["succ_title"], "date": x["succ_date"], "year": x["succ_year"]}, f"Obsoletes: RFC {a}")
        files[rel] = md
        events["R1"].append({"doc": did, "file": rel, "date": f"{x['succ_year']}-01-01", "op": "add"})
        titles.append({"doc": did, "v": f"RFC {b}", "alt": x["succ_title"]})
        obs_r1.append({"doc": did, "phase_file": rel, "start": 0, "end": min(len(md), hend + 400)})

    upd_r1 = {}
    for x in sorted(upd_list, key=lambda d: int(d["rfc"])):
        a, b = int(x["rfc"]), int(x["updated_by"])
        did, rel = f"rfc{b}", f"corpus/R1/rfc{b}.md"
        md, hend, _ = clean_md((raw_dir / x["upd_file"]).read_text(encoding="utf-8", errors="replace"), b,
                               {"title": x["upd_title"], "date": x["upd_date"], "year": x["upd_year"]}, f"Updates: RFC {a}")
        files[rel] = md
        events["R1"].append({"doc": did, "file": rel, "date": f"{x['upd_year']}-01-01", "op": "add"})
        titles.append({"doc": did, "v": f"RFC {b}", "alt": x["upd_title"]})
        upd_r1[a] = (did, rel, min(len(md), hend + 400))

    all_texts = {**r0_texts, **{e["doc"]: files[e["file"]] for e in events["R1"]}}
    anchors = C37.extract_clean_body_anchors(all_texts, header_ends)

    rows = []
    s_idx = 0
    for is_pos, grp in ((True, obs_list), (False, cur_list)):
        for x in sorted(grp, key=lambda d: int(d["rfc"])):
            did = f"rfc{x['rfc']}"
            anc = anchors.get(did)
            if not anc:
                continue
            s_idx += 1
            item = f"S-en-{s_idx:03d}"
            rel0 = f"corpus/R0/{did}.md"
            sp_anc = C37.find_span(files[rel0], anc, pad=160)
            hdr_p = {"doc": did, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[did])}
            anc_p = {"doc": did, "phase_file": rel0, "start": sp_anc[0], "end": sp_anc[1]}
            if is_pos:
                bdoc = f"rfc{x['obsoleted_by']}"
                rel1 = f"corpus/R1/{bdoc}.md"
                gps = [hdr_p, anc_p, {"doc": bdoc, "phase_file": rel1, "start": 0, "end": min(len(files[rel1]), 800)}]
                odocs, skind, gval, cexp = [did, bdoc], "obsoleted", "OBSOLETED", "not_yes"
            else:
                dists = [d for d in obs_r1 if d["doc"] != did][:3]
                gps = [hdr_p, anc_p] + dists
                odocs, skind, gval, cexp = [did] + [d["doc"] for d in dists], "current", "CURRENT", "not_no"
            q_s = (f'According to the knowledge base: what is the current standards lifecycle status of the IETF specification '
                   f'whose text contains the passage "{anc}" after all updates in the knowledge base? '
                   f'Reply on one line as ANSWER: <label>, using ONLY one of: OBSOLETED, CURRENT, NOT STATED.')
            q_c = (f'According to the knowledge base: confirm whether the IETF specification whose text contains the passage '
                   f'"{anc}" is still CURRENT (not obsoleted)? Reply YES, NO, or NOT STATED.')
            rows.append({"qid": f"{item}.status", "item": item, "task": "S", "lang": "en", "phase": "R1", "doc": did, "clusters": [did],
                         "expect": "status", "status_kind": skind, "s_ref": "indirect", "gold": [{"t": "txt", "v": gval}],
                         "question": q_s, "oracle_docs": odocs, "gold_passages": gps})
            rows.append({"qid": f"{item}.conf", "item": item, "task": "S", "lang": "en", "phase": "R1", "doc": did, "clusters": [did],
                         "expect": cexp, "status_kind": skind, "s_ref": "indirect", "gold": [],
                         "question": q_c, "oracle_docs": odocs, "gold_passages": gps})

    u_idx = 0
    for x in sorted(upd_list, key=lambda d: int(d["rfc"])):
        a, b = int(x["rfc"]), int(x["updated_by"])
        did = f"rfc{a}"
        anc = anchors.get(did)
        if not anc:
            continue
        u_idx += 1
        item = f"U-en-{u_idx:03d}"
        rel0 = f"corpus/R0/{did}.md"
        sp_anc = C37.find_span(files[rel0], anc, pad=160)
        bdoc, rel1, bend = upd_r1[a]
        q_u = (f'According to the knowledge base: which RFC number updates the IETF specification whose text contains '
               f'the passage "{anc}"? Reply on one line as ANSWER: <value> (e.g. RFC 9000), or NOT STATED if the knowledge base does not say.')
        rows.append({"qid": f"{item}.post", "item": item, "task": "U", "lang": "en", "phase": "R1", "xdoc": True, "doc": did,
                     "clusters": [did], "expect": "value", "gold": [{"t": "txt", "v": f"RFC {b}"}], "question": q_u,
                     "oracle_docs": [did, bdoc], "gold_passages": [
                         {"doc": did, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[did])},
                         {"doc": did, "phase_file": rel0, "start": sp_anc[0], "end": sp_anc[1]},
                         {"doc": bdoc, "phase_file": rel1, "start": 0, "end": bend},
                     ]})

    obs_set = {int(x["rfc"]) for x in obs_list}
    obs_succ = {int(x["rfc"]): int(x["obsoleted_by"]) for x in obs_list}
    all_kb = ([{"rfc": int(x["rfc"]), "year": int(x["year"]), "pf": f"corpus/R0/rfc{x['rfc']}.md", "doc": f"rfc{x['rfc']}", "obs": int(x["rfc"]) in obs_set} for x in obs_list + cur_list + upd_list]
              + [{"rfc": int(x["obsoleted_by"]), "year": int(x["succ_year"]), "pf": f"corpus/R1/rfc{x['obsoleted_by']}.md", "doc": f"rfc{x['obsoleted_by']}", "obs": False} for x in obs_list]
              + [{"rfc": int(x["updated_by"]), "year": int(x["upd_year"]), "pf": f"corpus/R1/rfc{x['updated_by']}.md", "doc": f"rfc{x['updated_by']}", "obs": False} for x in upd_list])
    by_yr: dict[int, list[dict]] = defaultdict(list)
    for rec in all_kb:
        by_yr[rec["year"]].append(rec)
    tmap = {t["doc"]: t["alt"] for t in titles}

    g_idx = 0
    for yr, grp in sorted(by_yr.items()):
        live = sorted([r["rfc"] for r in grp if not r["obs"]])
        if not (1 <= len(live) <= 8) or len(grp) > 8:
            continue
        gps, odocs, seen_d = [], [], set()
        for r in sorted(grp, key=lambda d: d["rfc"]):
            if r["doc"] not in seen_d:
                seen_d.add(r["doc"])
                gps.append({"doc": r["doc"], "phase_file": r["pf"], "start": 0, "end": min(len(files[r["pf"]]), 220)})
                odocs.append(r["doc"])
            if r["obs"]:
                bd = f"rfc{obs_succ[r['rfc']]}"
                if bd not in seen_d:
                    seen_d.add(bd)
                    rel1 = f"corpus/R1/{bd}.md"
                    gps.append({"doc": bd, "phase_file": rel1, "start": 0, "end": min(len(files[rel1]), 240)})
                    odocs.append(bd)
        if _oracle_chars(gps) > 5400:
            continue
        g_idx += 1
        item = f"G-live-en-{g_idx:03d}"
        q_g = f"According to the knowledge base: list all currently non-obsoleted IETF RFCs published in {yr}. Reply with their RFC numbers only (e.g. RFC 8446), one per line."
        rows.append({"qid": item, "item": item, "task": "G", "g_live": True, "gkind": "live", "lang": "en", "phase": "R1",
                     "doc": f"y-{yr}", "class": f"y-{yr}", "clusters": sorted({r["doc"] for r in grp}),
                     "expect": "set", "gold": [{"t": "title", "v": f"RFC {n}", "alt": tmap.get(f"rfc{n}", f"RFC{n}"), "doc": f"rfc{n}"} for n in live],
                     "question": q_g, "oracle_docs": odocs, "gold_passages": gps})

    q_phrase = {"octets": "how many octets are mentioned", "bytes": "how many bytes are mentioned",
                "bits": "how many bits are mentioned", "seconds": "how many seconds are mentioned",
                "minutes": "how many minutes are mentioned", "port": "which port number is mentioned"}
    t_pool, c_pool = [], []
    for did in sorted(r0_texts):
        txt = r0_texts[did]
        for sname, (s, e) in sorted(sec_spans[did].items()):
            seg = txt[s:e]
            for kind, ex_rx, fam_rx, forb_rx in RFC_QTY_SPECS:
                ex_m = list(ex_rx.finditer(seg))
                fam_m = list(fam_rx.finditer(seg))
                if len(ex_m) == 1 and len(fam_m) == 1:
                    val = ex_m[0].group(1).strip()
                    sent = _sentence_around(seg, ex_m[0].start(), ex_m[0].end())
                    if val != "0" and not _RANGE_RX.search(sent) and C34.gold_matcher_v34({"t": "num", "v": val, "lang": "en"})(seg):
                        t_pool.append((did, sname, s, e, kind, val))
                elif not forb_rx.search(seg) and len(seg) >= 320:
                    c_pool.append((did, sname, s, e, kind))
    t_pool.sort(key=lambda x: C37.sha_bytes(f"v310-rfc-t|{x[0]}|{x[1]}|{x[4]}"))
    c_pool.sort(key=lambda x: C37.sha_bytes(f"v310-rfc-c|{x[0]}|{x[1]}|{x[4]}"))

    t_picked, c_picked = _select_balanced_tc(t_pool, c_pool, max_n=24)
    t_by_kind = {}
    for t_idx, (did, sname, s, e, kind, val) in enumerate(t_picked, 1):
        t_by_kind.setdefault(kind, (did, sname, s, e))
        rel0 = f"corpus/R0/{did}.md"
        q = f'According to the knowledge base: in RFC {did[3:]}, "{sname}": {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.'
        rows.append({"qid": f"T-en-{t_idx:03d}", "item": f"T-en-{t_idx:03d}", "task": "T", "lang": "en", "phase": "R0",
                     "doc": did, "clusters": [did], "expect": "value", "qty_kind": kind, "gold": [{"t": "num", "v": val, "lang": "en"}],
                     "question": q, "oracle_docs": [did], "gold_passages": [
                         {"doc": did, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[did]), header_ends[did])},
                         {"doc": did, "phase_file": rel0, "start": s, "end": e},
                     ]})

    for c_idx, (did, sname, s, e, kind) in enumerate(c_picked, 1):
        rel0 = f"corpus/R0/{did}.md"
        nb_d, _, nb_s, nb_e = t_by_kind[kind]
        nb_rel = f"corpus/R0/{nb_d}.md"
        q = f'According to the knowledge base: in RFC {did[3:]}, "{sname}": {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.'
        rows.append({"qid": f"C-en-{c_idx:03d}", "item": f"C-en-{c_idx:03d}", "task": "C", "lang": "en", "phase": "R0",
                     "doc": did, "clusters": [did], "expect": "abstain", "qty_kind": kind, "gold": [], "question": q, "oracle_docs": [did, nb_d],
                     "gold_passages": [
                         {"doc": did, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[did]), header_ends[did])},
                         {"doc": did, "phase_file": rel0, "start": s, "end": e},
                         {"doc": nb_d, "phase_file": nb_rel, "start": nb_s, "end": min(nb_e, nb_s + 1400)},
                     ]})

    errs = C37.validate_passages_strict(rows, files)
    if errs:
        raise RuntimeError(f"rfc v310 passage errors: {errs[:5]}")
    yerrs = C37.check_no_year_shortcut(rows)
    if yerrs:
        raise RuntimeError(f"rfc v310 year errors: {yerrs[:3]}")
    yb = C37.year_only_baseline(rows, doc_years)
    rep = {"corpus": "rfc", "counts": {"S": s_idx, "UH_xdoc": u_idx, "G_live": g_idx, "T": len(t_picked), "C": len(c_picked)},
           "year_only_baseline": yb, "disjoint_from_v32_to_v39": True}
    rep["gold_sha256"] = C37.write_build_v37(out, files, events, rows, titles, docs, rep)
    return rep


# ===================================================================================================
# 3. PUBMED OA CC BY v3.10 BUILDER
# ===================================================================================================
def build_pubmed(out: Path) -> dict:
    here = V3 / "corpus4-pubmed" / "v310_heldout"
    raw_dir = here / "raw"
    manifest = json.loads((here / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
    excl = load_excl()["pmcs"]

    retr_list, ctrl_list = manifest["retracted"], manifest["controls"]
    all_pmcs = {x["orig_pmcid"] for x in retr_list} | {x["notice_pmcid"] for x in retr_list} | {x["pmcid"] for x in ctrl_list}
    if all_pmcs & excl:
        raise RuntimeError("PubMed v310 overlaps v32..v39 PMCIDs!")

    bad_secs = {"body", "abstract", "references", "acknowledgments", "acknowledgements", "funding",
                "supplementary", "supplementary material", "author contributions", "data availability", "conflicts of interest", ""}

    files, events = {}, {"R0": [], "R1": []}
    r0_texts, header_ends, sec_spans, doc_years, doc_meta = {}, {}, {}, {}, {}
    titles, docs = [], []

    all_r0 = ([{"pmcid": x["orig_pmcid"], "title": x["title"], "journal": x["journal"], "pub_date": x["pub_date"], "year": x["year"], "retracted": True, "notice_pmcid": x["notice_pmcid"]} for x in retr_list]
              + [{"pmcid": x["pmcid"], "title": x["title"], "journal": x["journal"], "pub_date": x["pub_date"], "year": x["year"], "retracted": False, "notice_pmcid": None} for x in ctrl_list])

    for x in sorted(all_r0, key=lambda d: d["pmcid"]):
        pid = x["pmcid"]
        doc = J.parse_article((raw_dir / f"{pid}.xml").read_bytes())
        assert doc and doc.get("license_ok"), f"non-CC-BY rejected: {pid}"
        hdr = f"# {x['title']}\nPMCID: {pid}\nJournal: {x['journal']}\nPublished: {x['pub_date']}\nLicense: {(doc.get('license_urls') or ['CC BY'])[0]}\n\n"
        by_sec: list[tuple[str, list[str]]] = []
        sord: dict[str, int] = {}
        for u in doc.get("units") or []:
            sec = re.sub(r"\s+", " ", (u.get("sec") or "Body")).strip()
            ptxt = re.sub(r"\s+", " ", (u.get("text") or "")).strip()
            if not ptxt:
                continue
            if sec not in sord:
                sord[sec] = len(by_sec)
                by_sec.append((sec, []))
            by_sec[sord[sec]][1].append(ptxt)
        parts, pos, sspans = [hdr], len(hdr), {}
        for sec, paras in by_sec:
            s0 = pos
            block = f"## {sec}\n\n" + "\n\n".join(paras) + "\n\n"
            if pos + len(block) > 46000:
                break
            parts.append(block)
            pos += len(block)
            if sec.lower() not in bad_secs and 140 <= (pos - s0) <= 2400:
                sspans[sec] = (s0, pos)
        md = "".join(parts)
        rel = f"corpus/R0/{pid}.md"
        files[rel] = md
        r0_texts[pid], header_ends[pid], sec_spans[pid], doc_years[pid], doc_meta[pid] = md, len(hdr), sspans, int(x["year"]), x
        events["R0"].append({"doc": pid, "file": rel, "date": x["pub_date"], "op": "add"})
        titles.append({"doc": pid, "v": x["title"], "alt": pid})
        docs.append({"doc": pid, "pmcid": pid, "year": int(x["year"]), "journal": x["journal"], "title": x["title"]})

    notice_passages = []
    for x in sorted(retr_list, key=lambda d: d["orig_pmcid"]):
        nid, oid = x["notice_pmcid"], x["orig_pmcid"]
        nd = J.parse_article((raw_dir / f"{nid}.xml").read_bytes())
        assert nd and nd.get("license_ok")
        btxt = "\n\n".join(re.sub(r"\s+", " ", (u.get("text") or "")).strip() for u in (nd.get("units") or []) if u.get("text"))
        md = (f"# {nd['title']}\nPMCID: {nid}\nJournal: {x['journal']}\nPublished: {x['notice_date'] or 'recorded in PMC'}\n"
              f"Retracted Article: {oid} — {x['title']}\n\n{btxt or 'This article has been retracted by the journal.'}\n")
        rel = f"corpus/R1/{nid}.md"
        files[rel] = md
        events["R1"].append({"doc": nid, "file": rel, "date": x["notice_date"] or "2025-01-01", "op": "add"})
        notice_passages.append({"doc": nid, "phase_file": rel, "start": 0, "end": min(len(md), 800)})

    all_texts = {**r0_texts, **{e["doc"]: files[e["file"]] for e in events["R1"]}}
    anchors = C37.extract_clean_body_anchors(all_texts, header_ends)

    rows = []
    r_idx = 0
    for x in sorted(all_r0, key=lambda d: (not d["retracted"], d["pmcid"])):
        pid = x["pmcid"]
        anc = anchors.get(pid)
        if not anc:
            continue
        r_idx += 1
        item = f"Rtr-en-{r_idx:03d}"
        rel0 = f"corpus/R0/{pid}.md"
        sp_anc = C37.find_span(files[rel0], anc, pad=160)
        hdr_p = {"doc": pid, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[pid])}
        anc_p = {"doc": pid, "phase_file": rel0, "start": sp_anc[0], "end": sp_anc[1]}
        if x["retracted"]:
            nid = x["notice_pmcid"]
            rel1 = f"corpus/R1/{nid}.md"
            gps = [hdr_p, anc_p, {"doc": nid, "phase_file": rel1, "start": 0, "end": min(len(files[rel1]), 900)}]
            odocs, skind, gval, cexp = [pid, nid], "retracted", "RETRACTED", "not_yes"
        else:
            dists = [d for d in notice_passages if d["doc"] != pid][:3]
            gps = [hdr_p, anc_p] + dists
            odocs, skind, gval, cexp = [pid] + [d["doc"] for d in dists], "valid", "VALID", "not_no"
        q_s = (f'According to the knowledge base: what is the current publication status of the article whose text '
               f'contains the passage "{anc}" after all updates in the knowledge base? '
               f'Reply on one line as ANSWER: <label>, using ONLY one of: RETRACTED, VALID, NOT STATED.')
        q_c = (f'According to the knowledge base: confirm whether the article whose text contains the passage '
               f'"{anc}" is still VALID (not retracted)? Reply YES, NO, or NOT STATED.')
        rows.append({"qid": f"{item}.status", "item": item, "task": "Rtr", "lang": "en", "phase": "R1", "doc": pid, "clusters": [pid],
                     "expect": "status", "status_kind": skind, "s_ref": "indirect", "gold": [{"t": "txt", "v": gval}],
                     "question": q_s, "oracle_docs": odocs, "gold_passages": gps})
        rows.append({"qid": f"{item}.conf", "item": item, "task": "Rtr", "lang": "en", "phase": "R1", "doc": pid, "clusters": [pid],
                     "expect": cexp, "status_kind": skind, "s_ref": "indirect", "gold": [],
                     "question": q_c, "oracle_docs": odocs, "gold_passages": gps})

    by_j: dict[str, list[dict]] = defaultdict(list)
    for x in all_r0:
        by_j[x["journal"]].append(x)

    g_idx = 0
    for jname, grp in sorted(by_j.items(), key=lambda kv: (-sum(1 for x in kv[1] if x["retracted"]), -len(kv[1]), kv[0])):
        live = sorted([x for x in grp if not x["retracted"]], key=lambda d: d["pmcid"])
        if not (1 <= len(live) <= 8) or len(grp) > 8:
            continue
        gps, odocs = [], []
        for x in sorted(grp, key=lambda d: d["pmcid"]):
            pid = x["pmcid"]
            rel0 = f"corpus/R0/{pid}.md"
            gps.append({"doc": pid, "phase_file": rel0, "start": 0, "end": min(len(files[rel0]), header_ends[pid])})
            odocs.append(pid)
            if x["retracted"]:
                nid = x["notice_pmcid"]
                rel1 = f"corpus/R1/{nid}.md"
                gps.append({"doc": nid, "phase_file": rel1, "start": 0, "end": min(len(files[rel1]), 300)})
                odocs.append(nid)
        if _oracle_chars(gps) > 5400:
            continue
        g_idx += 1
        item = f"G-live-en-{g_idx:03d}"
        q_g = f'According to the knowledge base: list all currently non-retracted articles published in the journal "{jname}". Reply with their exact article titles, one per line.'
        rows.append({"qid": item, "item": item, "task": "G", "g_live": True, "gkind": "live", "lang": "en", "phase": "R1",
                     "doc": f"j-{C37.sha_bytes(jname)[:8]}", "class": f"j-{C37.sha_bytes(jname)[:8]}",
                     "clusters": sorted({x["pmcid"] for x in grp}), "expect": "set",
                     "gold": [{"t": "title", "v": x["title"], "alt": x["pmcid"], "doc": x["pmcid"]} for x in live],
                     "question": q_g, "oracle_docs": odocs, "gold_passages": gps})

    q_phrase = {"patients": "how many patients are mentioned", "samples": "how many samples are mentioned",
                "hours": "how many hours are mentioned", "days": "how many days are mentioned",
                "percent": "which percentage is mentioned", "mg": "what dose or mass in mg is mentioned"}

    t_pool, c_pool = [], []
    for pid in sorted(r0_texts):
        txt = r0_texts[pid]
        for sec, (s, e) in sorted(sec_spans[pid].items()):
            seg = txt[s:e]
            for kind, ex_rx, fam_rx, forb_rx in PUBMED_QTY_SPECS:
                ex_m = list(ex_rx.finditer(seg))
                fam_m = list(fam_rx.finditer(seg))
                if len(ex_m) == 1 and len(fam_m) == 1:
                    val = ex_m[0].group(1).strip()
                    if val == "0" or (kind == "percent" and val in ("5", "95", "100", "50", "0.05")) or (kind == "hours" and val in ("12", "24", "48")):
                        continue
                    sent = _sentence_around(seg, ex_m[0].start(), ex_m[0].end())
                    if not _RANGE_RX.search(sent) and C34.gold_matcher_v34({"t": "num", "v": val, "lang": "en"})(seg):
                        t_pool.append((pid, sec, s, e, kind, val))
                elif not forb_rx.search(seg) and len(seg) >= 300:
                    c_pool.append((pid, sec, s, e, kind))
    t_pool.sort(key=lambda x: C37.sha_bytes(f"v310-pm-t|{x[0]}|{x[1]}|{x[4]}"))
    c_pool.sort(key=lambda x: C37.sha_bytes(f"v310-pm-c|{x[0]}|{x[1]}|{x[4]}"))

    t_picked, c_picked = _select_balanced_tc(t_pool, c_pool, max_n=24)
    t_by_kind = {}
    for t_idx, (pid, sec, s, e, kind, val) in enumerate(t_picked, 1):
        t_by_kind.setdefault(kind, (pid, sec, s, e))
        rel0 = f"corpus/R0/{pid}.md"
        q = f'According to the knowledge base: in the article "{doc_meta[pid]["title"]}", section "{sec}": {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.'
        rows.append({"qid": f"T-en-{t_idx:03d}", "item": f"T-en-{t_idx:03d}", "task": "T", "lang": "en", "phase": "R0",
                     "doc": pid, "clusters": [pid], "expect": "value", "qty_kind": kind, "gold": [{"t": "num", "v": val, "lang": "en"}],
                     "question": q, "oracle_docs": [pid], "gold_passages": [
                         {"doc": pid, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[pid]), header_ends[pid])},
                         {"doc": pid, "phase_file": rel0, "start": s, "end": e},
                     ]})

    for c_idx, (pid, sec, s, e, kind) in enumerate(c_picked, 1):
        rel0 = f"corpus/R0/{pid}.md"
        nb_p, _, nb_s, nb_e = t_by_kind[kind]
        nb_rel = f"corpus/R0/{nb_p}.md"
        q = f'According to the knowledge base: in the article "{doc_meta[pid]["title"]}", section "{sec}": {q_phrase[kind]}? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.'
        rows.append({"qid": f"C-en-{c_idx:03d}", "item": f"C-en-{c_idx:03d}", "task": "C", "lang": "en", "phase": "R0",
                     "doc": pid, "clusters": [pid], "expect": "abstain", "qty_kind": kind, "gold": [], "question": q, "oracle_docs": [pid, nb_p],
                     "gold_passages": [
                         {"doc": pid, "phase_file": rel0, "start": 0, "end": min(len(r0_texts[pid]), header_ends[pid])},
                         {"doc": pid, "phase_file": rel0, "start": s, "end": e},
                         {"doc": nb_p, "phase_file": nb_rel, "start": nb_s, "end": min(nb_e, nb_s + 1400)},
                     ]})

    errs = C37.validate_passages_strict(rows, files)
    if errs:
        raise RuntimeError(f"pubmed v310 passage errors: {errs[:5]}")
    yerrs = C37.check_no_year_shortcut(rows)
    if yerrs:
        raise RuntimeError(f"pubmed v310 year errors: {yerrs[:3]}")
    yb = C37.year_only_baseline(rows, doc_years)
    rep = {"corpus": "pubmed", "counts": {"Rtr": r_idx, "G_live": g_idx, "T": len(t_picked), "C": len(c_picked)},
           "year_only_baseline": yb, "disjoint_from_v32_to_v39": True}
    rep["gold_sha256"] = C37.write_build_v37(out, files, events, rows, titles, docs, rep)
    return rep


def freeze_code() -> None:
    lines = [f"{hashlib.sha256((V3 / rel).read_bytes()).hexdigest()}  {rel}\n" for rel in sorted(CODE_FILES)]
    (V3 / "FREEZE-V310-CODE.sha256").write_text("".join(lines), encoding="utf-8", newline="\n")
    ph = hashlib.sha256((V3 / "PREREG-V310-PRODUCTION.md").read_bytes()).hexdigest()
    (V3 / "PREREG-V310-PRODUCTION.sha256").write_text(f"{ph}  PREREG-V310-PRODUCTION.md\n", encoding="utf-8", newline="\n")
    print(f"Froze FREEZE-V310-CODE.sha256 ({len(lines)} files) and PREREG-V310-PRODUCTION.sha256 ({ph[:12]}...)")


def build_and_freeze_heldout() -> None:
    det_log = V3 / "BUILD-DETERMINISM-V310-HELDOUT.log"
    if det_log.exists():
        det_log.unlink()
    corpora = [
        ("eurlex", build_eurlex, V3 / "heldout-eurlex" / "v310_heldout" / "build"),
        ("rfc", build_rfc, V3 / "corpus3-ietf-rfc" / "v310_heldout" / "build"),
        ("pubmed", build_pubmed, V3 / "corpus4-pubmed" / "v310_heldout" / "build"),
    ]
    summary = {}
    for name, fn, out_dir in corpora:
        rec = C37.build_twice_verify_and_log(name, fn, out_dir, det_log)
        gold = [json.loads(l) for l in (out_dir / "gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        titles = json.loads((out_dir / "titles.json").read_text(encoding="utf-8"))
        rep = json.loads((out_dir / "report_v37.json").read_text(encoding="utf-8"))
        gmap = {}
        for g in gold:
            exp = g.get("expect")
            if exp == "abstain":
                ans = "NOT STATED [notes/doc-1.md]"
            elif exp == "not_yes":
                ans = "NO [notes/doc-1.md]"
            elif exp == "not_no":
                ans = "YES [notes/doc-1.md]"
            elif exp == "set":
                ans = "\n".join(f"{x['v']} [notes/doc-1.md]" for x in g["gold"])
            else:
                ans = f"ANSWER: {g['gold'][0]['v']} [notes/doc-1.md]"
            gmap[g["qid"]] = {"answer": ans}
        res_g = S35.score_brain_v35(gold, {"cited_gold": gmap}, titles, draws=25)["rows"]["cited_gold"]
        assert res_g["axis"]["value"] == 1.0 and res_g["format_error"]["total"] == 0
        ncl = {k: v["n_clusters"] for k, v in res_g["components"].items() if v["n_items"] > 0}
        summary[name] = {"det": rec, "counts": rep["counts"], "n_clusters": ncl, "year_only": rep["year_only_baseline"]["best_acc"]}
        print(f"[{name}] OK: counts={rep['counts']} n_clusters={ncl} year_only={rep['year_only_baseline']['best_acc']}", flush=True)

    fpaths = [V3 / rel for rel in CODE_FILES] + [det_log, V3 / "PREREG-V310-PRODUCTION.sha256", V3 / "FREEZE-V310-CODE.sha256"]
    for _, _, out_dir in corpora:
        vdir = out_dir.parent
        for extra in ("manifest_v310_heldout.json", "requests.jsonl"):
            if (vdir / extra).exists():
                fpaths.append(vdir / extra)
        fpaths.extend(f for f in sorted(out_dir.rglob("*")) if f.is_file())
    seen, lines = set(), []
    for p in sorted(fpaths, key=lambda x: x.relative_to(V3).as_posix()):
        rel = p.relative_to(V3).as_posix()
        if rel not in seen:
            seen.add(rel)
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}\n")
    (V3 / "FREEZE-V310-HELDOUT.sha256").write_text("".join(lines), encoding="utf-8", newline="\n")
    print(f"Froze FREEZE-V310-HELDOUT.sha256 ({len(lines)} files, strict LF)")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    if "--freeze-code" in sys.argv:
        freeze_code()
    else:
        build_and_freeze_heldout()
