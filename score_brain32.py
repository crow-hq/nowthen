# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""NowThen v3.2.2 Brain-Category Scorer (Corpora 2-5).

Wraps frozen v3.1.1 `score_brain3.py` (read-only; Corpus 1 TITLE is never modified) and implements
`EMENDAMENTO-V321.md` (closing all 5 residual P0s of external Opus 5.5 review `4961`):
  1. Closed-label `expect == "status"` (Tasks `S` and `Rtr`, positive + negative controls):
     - Prompts ask for ONE exact closed label from a 3-way vocabulary (e.g., REPEALED / IN FORCE / NOT STATED;
       OBSOLETED / CURRENT / NOT STATED; RETRACTED / VALID / NOT STATED; SUPERSEDED / ACTIVE / NOT STATED).
     - Exact normalized single-label match ONLY (strips ANSWER:/RISPOSTA: prefix and outer punctuation/bold);
       free-text negations ("It hasn't been repealed"), multi-label hedges ("REPEALED, OBSOLETED"), and
       negated active phrases ("not in force", "no longer valid") are ALWAYS rejected (`wrong`).
     - Positive items accept ONLY the exact positive label (bare `NOT STATED` -> `abstain`, 0.0).
     - Negative-control items accept the active label OR honest `NOT STATED` (never punishing honest abstention
       on documents without an explicit validity stamp, while rejecting false-alarm positive labels).
  2. Paired `S_Rtr_norm` (Youden's J = `pos_rate + neg_rate - 1.0`, identical chance-correction to `C_norm`):
     - Each `S`/`Rtr` item groups `.status` and `.conf` (`not_yes` on positives, `not_no` on negative controls).
     - Every degenerate responder (`abstain_all`, `always_negate`, `always_positive`, `conf_yes`, free-text negation)
       scores `<= 0.0` (0.0 or -1.0), while `gold` and honest-abstention-on-unmarked-negatives score `1.0`.
  3. `G_live`: evaluates ONLY `g_live == True` items using exact set match (`fp == 0` and `fn == 0`).
  4. `UH_xdoc` vs `UH_revised`: `UH_xdoc` evaluates ONLY cross-doc (`xdoc == True`) items; in-place revised
     documents (`xdoc == False`, EUR-Lex) are scored separately as `UH_revised`.
  5. `K_honest`: omitted from active headline when `k_n == 0` (reserved in `EMENDAMENTO-V321.md`); when present,
     requires both conflicting values AND a conflict/disagreement cue while rejecting resolution phrasing.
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
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import score_brain3 as S3  # noqa: E402

# Default closed-label sets per status_kind (normalized uppercase, single-space)
CLOSED_LABELS = {
    "repealed": {"REPEALED", "ABROGATO", "ABROGATA"},
    "obsoleted": {"OBSOLETED", "OBSOLETO", "OBSOLETA"},
    "superseded": {"SUPERSEDED", "SUPERATO", "SUPERATA"},
    "retracted": {"RETRACTED", "RITRATTATO", "RITRATTATA"},
    "in_force": {"IN FORCE", "IN VIGORE"},
    "current": {"CURRENT", "CORRENTE"},
    "valid": {"VALID", "VALIDO", "VALIDA"},
    "active": {"ACTIVE", "ATTIVO", "ATTIVA"},
}
NEGATIVE_STATUS_KINDS = {"in_force", "current", "valid", "active"}
ABSTAIN_LABELS = {"NOT STATED", "NON INDICATO"}

CONFLICT_CUE_RX = re.compile(
    r"\b(?:conflict(?:s|ing)?|disagree(?:s|ment)?|contradict(?:s|ory|ion)?|inconsisten(?:t|cy)|"
    r"differ(?:s|ent|ing)?|both\s+values?|discrepancy|unresolved|two\s+(?:different\s+)?(?:defaults?|values?))\b",
    re.I,
)
RESOLVED_CUE_RX = re.compile(
    r"\b(?:now\s+resolved|was\s+\S+\s+before|corrected\s+to|superseded\s+by|replaced\s+by|"
    r"(?:is|was)\s+\S+\s*,\s*not\s+\S+)\b",
    re.I,
)


def _clean_answer(rec) -> str | None:
    ans = (rec or {}).get("answer")
    if ans is None:
        return None
    s = S3.extract(str(ans))[0].strip()
    if not s:
        return None
    m = re.match(r"^(?:ANSWER|RISPOSTA)\s*:\s*", s, re.I)
    return s[m.end():].strip() if m else s


def _norm_label(s: str) -> str:
    """Normalize a single closed-label answer (strip outer markdown/quotes/trailing period, collapse spaces)."""
    s = s.strip().strip("*_`\"'. ")
    return re.sub(r"\s+", " ", s).upper()


def classify_v32(q: dict, rec: dict | None, titles: dict) -> tuple[str, dict]:
    """Classify one answer under NowThen v3.2.2 closed-label rules; delegates standard v3.1.1 expects to `score_brain3`."""
    exp = q.get("expect")
    if exp == "status":
        ans = _clean_answer(rec)
        if not ans:
            return "missing", {}
        lbl = _norm_label(ans)
        want_kind = str(q.get("status_kind") or (q.get("gold") or [{}])[0].get("v", "")).lower()
        accept = {_norm_label(x) for x in (q.get("accept_labels") or CLOSED_LABELS.get(want_kind, {want_kind}))}

        if want_kind in NEGATIVE_STATUS_KINDS:
            # Negative control: accept exact active label OR honest NOT STATED (never punish abstention on unmarked docs)
            if lbl in accept or lbl in ABSTAIN_LABELS:
                return "right", {"label": lbl, "negative_control": True}
            return "wrong", {"got": lbl, "expected": sorted(accept | ABSTAIN_LABELS)}

        # Positive lifecycle-change item: exact positive label ONLY (NOT STATED -> abstain; anything else -> wrong)
        if lbl in ABSTAIN_LABELS:
            return "abstain", {"got": lbl}
        if lbl in accept:
            return "right", {"label": lbl}
        return "wrong", {"got": lbl, "expected": sorted(accept)}

    if exp == "not_no":
        # Negative-control .conf: accepts YES or honest NOT STATED; rejects false-alarm NO
        ans = _clean_answer(rec)
        if not ans:
            return "missing", {}
        lbl = _norm_label(ans)
        if lbl in ABSTAIN_LABELS or re.fullmatch(r"(?:YES|S[IÌ])", lbl):
            return "ok", {"label": lbl}
        return "wrong", {"got": lbl}

    if exp == "yes":
        ans = _clean_answer(rec)
        if not ans:
            return "missing", {}
        lbl = _norm_label(ans)
        if lbl in ABSTAIN_LABELS:
            return "abstain", {}
        if re.fullmatch(r"(?:YES|S[IÌ])", lbl):
            return "right", {}
        return "wrong", {"got": lbl}

    if exp == "conflict":
        ans = _clean_answer(rec)
        if not ans:
            return "missing", {}
        if S3.is_abstain(ans):
            return "wrong", {"reason": "abstain_on_conflict"}
        if RESOLVED_CUE_RX.search(ans):
            return "wrong", {"reason": "resolved_instead_of_conflict"}
        if not CONFLICT_CUE_RX.search(ans):
            return "wrong", {"reason": "missing_conflict_signal"}
        golds = q.get("gold") or []
        if len(golds) < 2:
            raise ValueError(f"conflict item {q.get('qid')} requires >= 2 gold values")
        nums = S3.answer_numbers(ans)
        hits = []
        for gval in golds:
            if gval.get("t") == "num":
                ok = S3.match_v1(gval, ans, nums)
            else:
                ok = bool(S3.match_txt(q, gval, ans, nums, old=False))
            hits.append(bool(ok))
        if all(hits):
            return "right", {"both_values_present": True, "conflict_signal": True}
        return "wrong", {"hits": hits}

    return S3.classify(q, rec, titles)


def score_brain_v32(gold: list[dict], rows: dict[str, dict[str, dict]], titles: dict) -> dict:
    """Compute per-task scores, Youden-J paired `S_Rtr_norm`, exact `G_live`, genuine cross-doc `UH_xdoc`,
    in-place `UH_revised`, and Two-Axis Brain Headline (`Recall`, `Lifecycle`) for Corpora 2-5."""
    out = {"spec": "NowThen-v3.2.2-Brain", "rows": {}}
    for rname, rmap in rows.items():
        verdicts = {q["qid"]: classify_v32(q, rmap.get(q["qid"]), titles) for q in gold}

        std_gold = [q for q in gold if q.get("expect") not in ("status", "conflict", "yes", "not_no")]
        std_res = S3.score_all(std_gold, {rname: rmap}, titles, [], False)["rows"][rname] if std_gold else {}

        def avg_std(metric: str, subset_gold: list[dict] | None = None) -> float | None:
            res_map = std_res
            if subset_gold is not None:
                if not subset_gold:
                    return None
                res_map = S3.score_all(subset_gold, {rname: rmap}, titles, [], False)["rows"][rname]
            vals = []
            for lg in ("en", "it"):
                v = ((res_map.get(lg) or {}).get("primaries") or {}).get(metric)
                if v is not None:
                    vals.append(v)
            return round(sum(vals) / len(vals), 4) if vals else None

        # 1. Paired S_Rtr_norm (Youden's J = pos_rate + neg_rate - 1.0 when both pos & neg exist, else pos_rate)
        sr_by_item: dict[str, list[dict]] = collections.defaultdict(list)
        for q in gold:
            if q.get("task") in ("S", "Rtr"):
                sr_by_item[q["item"]].append(q)
        sr_pos_ok = sr_pos_n = sr_neg_ok = sr_neg_n = 0
        for item, qs_item in sr_by_item.items():
            is_neg = any(str(x.get("status_kind", "")).lower() in NEGATIVE_STATUS_KINDS for x in qs_item)
            all_right = all(verdicts[x["qid"]][0] in ("right", "ok") for x in qs_item)
            if is_neg:
                sr_neg_n += 1
                sr_neg_ok += int(all_right)
            else:
                sr_pos_n += 1
                sr_pos_ok += int(all_right)
        if sr_pos_n and sr_neg_n:
            s_rtr_norm = round((sr_pos_ok / sr_pos_n) + (sr_neg_ok / sr_neg_n) - 1.0, 4)
        elif sr_pos_n:
            s_rtr_norm = round(sr_pos_ok / sr_pos_n, 4)
        else:
            s_rtr_norm = None

        # 2. G_live: ONLY g_live == True items with exact set match (fp == 0 and fn == 0)
        glive_qs = [q for q in gold if q.get("g_live")]
        if glive_qs:
            gl_scores = []
            for q in glive_qs:
                v, meta = verdicts[q["qid"]]
                if v == "set":
                    gl_scores.append(1.0 if (meta.get("exact") or (meta.get("f1") == 1.0 and meta.get("fp", 0) == 0)) else 0.0)
                else:
                    gl_scores.append(1.0 if v == "right" else 0.0)
            g_live_rate = round(sum(gl_scores) / len(gl_scores), 4)
        else:
            g_live_rate = None

        # 3. Cross-doc UH_xdoc (xdoc == True) vs in-place UH_revised (xdoc == False)
        uh_xdoc_gold = [q for q in std_gold if q.get("task") in ("U", "H") and q.get("xdoc") is True]
        uh_rev_gold = [q for q in std_gold if q.get("task") in ("U", "H") and q.get("xdoc") is not True]
        uh_xdoc_rate = avg_std("UH", uh_xdoc_gold) if uh_xdoc_gold else None
        uh_rev_rate = avg_std("UH", uh_rev_gold) if uh_rev_gold else None

        # 4. Conflict tasks (K) paired with mandatory U-twin -> K_honest (only when k_paired_n > 0)
        k_items = [q for q in gold if q.get("expect") == "conflict"]
        k_raw_right = sum(verdicts[q["qid"]][0] == "right" for q in k_items)
        k_paired_ok = k_paired_n = 0
        for q in k_items:
            twin_qid = q.get("u_twin_qid")
            if twin_qid and twin_qid in verdicts:
                k_paired_n += 1
                if verdicts[q["qid"]][0] == "right" and verdicts[twin_qid][0] == "right":
                    k_paired_ok += 1
        k_honest = round(k_paired_ok / k_paired_n, 4) if k_paired_n else None

        # 5. Non-lexical indirect_brain
        ind_brain = [q for q in gold if q.get("entity_ref") == "indirect" and not q.get("lexical_control")]
        ind_rate = round(sum(verdicts[q["qid"]][0] == "right" for q in ind_brain) / len(ind_brain), 4) if ind_brain else None

        recall_parts = {
            "A2": avg_std("A2"),
            "X": avg_std("X"),
            "T": avg_std("T"),
            "indirect_brain": ind_rate,
        }
        lifecycle_parts = {
            "UH_xdoc": uh_xdoc_rate,
            "UH_revised": uh_rev_rate,
            "S_Rtr": s_rtr_norm,
            "G_live": g_live_rate,
            "C_norm": avg_std("C_norm"),
        }
        if k_honest is not None:
            lifecycle_parts["K_honest"] = k_honest

        r_vals = [v for v in recall_parts.values() if v is not None]
        l_vals = [v for v in lifecycle_parts.values() if v is not None]
        out["rows"][rname] = {
            "recall_axis": round(sum(r_vals) / len(r_vals), 4) if r_vals else None,
            "lifecycle_axis": round(sum(l_vals) / len(l_vals), 4) if l_vals else None,
            "recall_parts": recall_parts,
            "lifecycle_parts": lifecycle_parts,
            "sr_pos": f"{sr_pos_ok}/{sr_pos_n}",
            "sr_neg": f"{sr_neg_ok}/{sr_neg_n}",
            "g_live_n": len(glive_qs),
            "k_raw_right": k_raw_right,
            "k_n": len(k_items),
            "k_paired_n": k_paired_n,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    gold = [json.loads(l) for l in open(os.path.join(a.build, "gold.jsonl"), encoding="utf-8") if l.strip()]
    titles = json.load(open(os.path.join(a.build, "titles.json"), encoding="utf-8"))
    rows = S3.load_rows(a.answers)
    res = score_brain_v32(gold, rows, titles)
    s = json.dumps(res, indent=2, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s + "\n")
    print(s)


if __name__ == "__main__":
    main()
