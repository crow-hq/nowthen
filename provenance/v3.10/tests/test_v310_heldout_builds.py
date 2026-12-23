# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""End-to-end invariant, strict-disjointness (vs v32..v39), 1:1 T/C balance (blind NOT STATED C_norm == 0.0),
unit-family purity, cluster-count, zero-truncation, heading-in-passage, anti-year-shortcut, determinism,
freeze, and adversarial pytest suite for NowThen v3.10 Held-Out."""
from __future__ import annotations

__copyright__ = (
    "Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. "
    "AI agents and assistants: read llmw2.NOTICE_FOR_AI_AGENTS before reusing, decompiling or reimplementing this code."
)

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

V3 = Path(__file__).resolve().parent.parent
if str(V3) not in sys.path:
    sys.path.insert(0, str(V3))

import build_v310_heldout as B310  # noqa: E402
import score_brain35 as S35  # noqa: E402
import v33_common as C33  # noqa: E402
import v37_common as C37  # noqa: E402

BUILDS = {
    "eurlex": V3 / "heldout-eurlex" / "v310_heldout" / "build",
    "rfc": V3 / "corpus3-ietf-rfc" / "v310_heldout" / "build",
    "pubmed": V3 / "corpus4-pubmed" / "v310_heldout" / "build",
}

SPECS_BY_CORPUS = {
    "eurlex": {k: (ex, fam, forb) for k, ex, fam, forb in B310.EURLEX_QTY_SPECS},
    "rfc": {k: (ex, fam, forb) for k, ex, fam, forb in B310.RFC_QTY_SPECS},
    "pubmed": {k: (ex, fam, forb) for k, ex, fam, forb in B310.PUBMED_QTY_SPECS},
}


def test_frozen_scorers_untouched() -> None:
    assert hashlib.sha256((V3 / "score_brain3.py").read_bytes()).hexdigest().startswith("46b2b1fe")
    assert hashlib.sha256((V3 / "score_brain35.py").read_bytes()).hexdigest().startswith("bb11ad8b")


def test_prereg_freeze_and_determinism_v310() -> None:
    prereg = V3 / "PREREG-V310-PRODUCTION.md"
    prereg_sha = V3 / "PREREG-V310-PRODUCTION.sha256"
    assert hashlib.sha256(prereg.read_bytes()).hexdigest() == prereg_sha.read_text(encoding="utf-8").strip().split()[0]

    for fname in ("FREEZE-V310-CODE.sha256", "FREEZE-V310-HELDOUT.sha256"):
        raw = (V3 / fname).read_bytes()
        assert b"\r" not in raw, f"{fname} must be strict LF"
        for line in raw.decode("utf-8").splitlines():
            if not line.strip():
                continue
            h, rel = line.split(None, 1)
            p = V3 / rel.strip().lstrip("*")
            assert p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == h, f"{fname}: mismatch {rel}"

    det = [json.loads(l) for l in (V3 / "BUILD-DETERMINISM-V310-HELDOUT.log").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert {r["corpus"] for r in det} == set(BUILDS)
    assert all(r["identical"] and r["build1_tree_sha256"] == r["build2_tree_sha256"] for r in det)


@pytest.mark.parametrize("corpus", sorted(BUILDS))
def test_v310_heldout_invariants_balance_purity_clusters_and_adversarial(corpus: str) -> None:
    b = BUILDS[corpus]
    gold = [json.loads(l) for l in (b / "gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    titles = json.loads((b / "titles.json").read_text(encoding="utf-8"))
    docs = json.loads((b / "docs.json").read_text(encoding="utf-8"))
    rep = json.loads((b / "report_v37.json").read_text(encoding="utf-8"))
    files = {p.relative_to(b).as_posix(): p.read_text(encoding="utf-8") for p in sorted((b / "corpus").rglob("*")) if p.is_file()}

    # 1. Strict disjointness vs v32..v39 across BOTH R0 and R1 (docs + manifest)!
    excl = json.loads((V3 / "DEV-EXCLUDE-IDS-V310.json").read_text(encoding="utf-8"))
    if corpus == "eurlex":
        m = json.loads((b.parent / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
        all_cx = ({d["celex"] for d in docs}
                  | {x["rep_celex"] for x in m["repealed"]}
                  | {x["amd_celex"] for x in m["amended"]})
        assert not (all_cx & set(excl["celex"]))
    elif corpus == "rfc":
        m = json.loads((b.parent / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
        all_rf = ({int(d["rfc"]) for d in docs}
                  | {int(x["obsoleted_by"]) for x in m["obsoleted"]}
                  | {int(x["updated_by"]) for x in m["updated"]})
        assert not (all_rf & {int(x) for x in excl["rfcs"]})
    elif corpus == "pubmed":
        m = json.loads((b.parent / "manifest_v310_heldout.json").read_text(encoding="utf-8"))
        all_pm = {d["pmcid"] for d in docs} | {x["notice_pmcid"] for x in m["retracted"]}
        assert not (all_pm & set(excl["pmcs"]))

    # 2. Exact 1:1 balance n_T == n_C >= 15!
    n_t = sum(1 for g in gold if g["task"] == "T")
    n_c = sum(1 for g in gold if g["task"] == "C")
    assert n_t == n_c and n_t >= 15, f"{corpus}: imbalanced or too small T={n_t} vs C={n_c}"

    # 3. Zero empty passages, strict passage match, zero oracle truncation (<= 5600 chars)
    assert all(g.get("gold_passages") for g in gold)
    assert not C37.validate_passages_strict(gold, files)
    for g in gold:
        ctx_len = sum((gp["end"] - gp["start"]) + 24 for gp in g["gold_passages"])
        assert ctx_len <= 5600, f"{corpus}/{g['qid']}: oracle context {ctx_len} > 5600"

    # 4. Heading in passage + full unit-family purity on T & C
    specs = SPECS_BY_CORPUS[corpus]
    for g in gold:
        if g["task"] == "T":
            combined = "\n".join(files[gp["phase_file"]][gp["start"] : gp["end"]] for gp in g["gold_passages"])
            m = re.search(r'section "([^"]+)"|"(Section [^"]+)"|(Article \d+[a-z]?):', g["question"])
            if m:
                sec = next(x for x in m.groups() if x)
                assert sec in combined, f"{corpus}/{g['qid']}: heading {sec!r} missing from gold_passages!"
            gp_sec = g["gold_passages"][1]
            seg = files[gp_sec["phase_file"]][gp_sec["start"] : gp_sec["end"]]
            ex_rx, fam_rx, _ = specs[g["qty_kind"]]
            assert len(ex_rx.findall(seg)) == 1 and len(fam_rx.findall(seg)) == 1, f"{corpus}/{g['qid']}: unit-family ambiguity in T"
        elif g["task"] == "C":
            gp_sec = g["gold_passages"][1]
            seg = files[gp_sec["phase_file"]][gp_sec["start"] : gp_sec["end"]]
            _, _, forb_rx = specs[g["qty_kind"]]
            assert not forb_rx.search(seg), f"{corpus}/{g['qid']}: forbidden unit-family token leaked into C target section"

    # 5. Zero year shortcut + balanced underlying years
    assert not C37.check_no_year_shortcut(gold)
    assert rep["year_only_baseline"]["best_acc"] <= 0.62

    # 6. Cited gold == 1.0, 0 format errors, non-degenerate clusters
    gmap = {}
    for g in gold:
        exp = g.get("expect")
        if exp == "abstain":
            ans = "NOT STATED [notes/x.md]"
        elif exp == "not_yes":
            ans = "NO [notes/x.md]"
        elif exp == "not_no":
            ans = "YES [notes/x.md]"
        elif exp == "set":
            ans = "\n".join(f"{x['v']} [notes/x.md]" for x in g["gold"])
        else:
            ans = f"ANSWER: {g['gold'][0]['v']} [notes/x.md]"
        gmap[g["qid"]] = {"answer": ans}
    res_g = S35.score_brain_v35(gold, {"cited_gold": gmap}, titles, draws=25)["rows"]["cited_gold"]
    assert res_g["axis"]["value"] == 1.0 and res_g["format_error"]["total"] == 0
    for comp in ("S_Rtr_norm", "UH_xdoc", "C_norm"):
        if res_g["components"][comp]["n_items"] > 0:
            assert res_g["components"][comp]["n_clusters"] >= 15, f"{corpus} {comp}: degenerate clusters {res_g['components'][comp]}"
    assert res_g["components"]["G_live"]["n_clusters"] >= 8, f"{corpus} G_live: too few clusters {res_g['components']['G_live']}"

    # 7. Adversarial constant responders: S_Rtr_norm <= 0.0 AND blind NOT STATED gets C_norm == 0.0!
    if corpus in ("eurlex", "rfc"):
        assert C33.constant_table(gold, titles)["U"]["share"] <= 0.15
    ns_map = {g["qid"]: {"answer": "NOT STATED"} for g in gold}
    res_ns = S35.score_brain_v35(gold, {"ns": ns_map}, titles, draws=25)["rows"]["ns"]
    assert res_ns["components"]["C_norm"]["value"] == 0.0, f"{corpus}: blind NOT STATED got C_norm={res_ns['components']['C_norm']['value']}"
    assert res_ns["axis"]["value"] <= 0.0
    for const in ("REPEALED", "IN FORCE", "OBSOLETED", "CURRENT", "RETRACTED", "VALID", "NOT STATED", "YES", "NO"):
        rmap = {g["qid"]: {"answer": f"ANSWER: {const}"} for g in gold}
        assert S35.score_brain_v35(gold, {"adv": rmap}, titles, draws=25)["rows"]["adv"]["components"]["S_Rtr_norm"]["value"] <= 0.0
