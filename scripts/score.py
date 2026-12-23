# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Score a system's answers on one NowThen corpus, optionally against a second system.

The answers file has one JSON object per line with at least "qid" and "answer"; every question of the
corpus must be answered. Scores come from the scorer v3.14 (scripts/score_v314.py: the frozen scorer
score_brain35.py with the corrections of docs/scoring-corrections.md); --scorer v3.10 gives the frozen,
pre-registered scorer alone.

Examples:
  python scripts/score.py --corpus eurlex --predictions my_system/eurlex.jsonl
  python scripts/score.py --corpus eurlex --predictions my_system/eurlex.jsonl \
      --baseline results/gpt-4.1-mini/bm25/eurlex.jsonl --json scores.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nowthen_common as NC  # noqa: E402


def _ci(ci) -> str:
    return f"[{ci[0]:.3f}, {ci[1]:.3f}]" if ci else "[n/a]"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", required=True, choices=NC.CORPORA)
    ap.add_argument("--predictions", required=True, type=Path, help="JSONL answers of the system to score")
    ap.add_argument("--baseline", type=Path, help="JSONL answers of a second system for a paired comparison")
    ap.add_argument("--json", type=Path, help="write the full result as JSON")
    ap.add_argument("--scorer", choices=NC.SCORERS, default=NC.DEFAULT_SCORER,
                    help="v3.14 (default, corrected) or v3.10 (frozen, pre-registered)")
    a = ap.parse_args()

    _b, gold, _qs, _ev, titles = NC.load_build(a.corpus)
    systems = {"system": NC.load_predictions(a.predictions)}
    if a.baseline:
        systems["baseline"] = NC.load_predictions(a.baseline)
    unknown = sorted(set(systems["system"]) - {g["qid"] for g in gold})
    if unknown:
        print(f"warning: {len(unknown)} answers have a qid that is not in {a.corpus}: {unknown[:5]}", file=sys.stderr)
    try:
        scored = NC.score(gold, systems, titles, scorer=a.scorer, corpus=a.corpus)
    except ValueError as e:
        sys.exit(f"error: {e}")

    excluded = NC.excluded_items(a.corpus, a.scorer)
    out = {"corpus": a.corpus, "scorer": a.scorer, "excluded_items": list(excluded), "scored": scored}
    print(f"NowThen / {a.corpus} / scorer {a.scorer}" + (f" ({len(excluded)} ambiguous items left out)" if excluded else "") + "\n")
    for name, row in scored.items():
        ax = row["axis"]
        print(f"{name}: Lifecycle {ax['value']:+.3f} {_ci(ax['ci95'])}   format errors: {row['format_error']['total']}")
        print(f"  {'component':10s} {'value':>7s}  {'95% CI':17s} {'n':>4s} {'clusters':>8s}")
        for comp in NC.COMPONENTS:
            c = row["components"][comp]
            if c["value"] is None:
                continue
            extra = f"   pos {c['pos']}, neg {c['neg']}" if comp == "S_Rtr_norm" else ""
            print(f"  {comp:10s} {c['value']:+7.3f}  {_ci(c['ci95']):17s} {c['n_items']:4d} {c['n_clusters']:8d}{extra}")
        print()
    if a.baseline:
        diff = NC.paired_diff_ci(gold, systems["system"], systems["baseline"], titles, scorer=a.scorer, corpus=a.corpus)
        out["paired_system_minus_baseline"] = diff
        print("Paired difference system - baseline (document-clustered bootstrap, 2,000 draws)")
        for comp, d in diff.items():
            name = "Lifecycle" if comp == "axis" else comp
            print(f"  {name:10s} {d['diff']:+7.3f}  {_ci(d['ci95'])}{'  > 0' if d['gt0'] else ''}")
    if a.json:
        a.json.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
