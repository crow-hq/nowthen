# Copyright 2026 Federico Cesarini, Marco Sassarini
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the NowThen reference baselines (closed-book, streaming BM25, oracle) with any chat model.

The model is reached through an OpenAI-compatible /chat/completions endpoint (OpenRouter by default).
Answers are written to <out>/<arm>/<corpus>.jsonl and the run can be resumed: questions that already
have a row are skipped. When every arm has answered every corpus, the script scores the run and
writes <out>/results.json and <out>/REPORT.md with the pre-registered scorer v3.10, and
<out>/results-v3.14.json and <out>/REPORT-v3.14.md with the corrected scorer v3.14.

Examples:
  export OPENROUTER_API_KEY=...
  python scripts/run_baselines.py --model openai/gpt-4.1-mini --out runs/gpt-4.1-mini
  python scripts/run_baselines.py --report-only --out results/gpt-4.1-mini
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nowthen_common as NC  # noqa: E402

ARMS = ("closed", "bm25", "oracle")


class Client:
    def __init__(self, base_url: str, api_key: str, model: str, max_tokens: int):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key, self.model, self.max_tokens = api_key, model, max_tokens
        self.lock = threading.Lock()
        self.usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}

    def chat(self, prompt: str) -> tuple[str, dict, int]:
        data = json.dumps({
            "model": self.model,
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        t0 = time.time()
        last = ""
        for att in range(4):
            try:
                req = urllib.request.Request(self.url, data=data, headers={
                    "Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=90) as r:
                    body = json.loads(r.read().decode("utf-8"))
                txt = ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                usage = body.get("usage") or {}
                with self.lock:
                    self.usage["calls"] += 1
                    self.usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
                    self.usage["completion_tokens"] += int(usage.get("completion_tokens") or 0)
                    self.usage["cost_usd"] += float(usage.get("cost") or 0.0)
                return txt.strip(), usage, int((time.time() - t0) * 1000)
            except Exception as e:  # network errors and 5xx: retry with backoff
                last = str(e)
                time.sleep(2 * (att + 1))
        raise RuntimeError(f"model call failed after 4 attempts: {last[:200]}")


def run_arm(client: Client, arm: str, corpus: str, out: Path, workers: int) -> None:
    _b, _gold, _qs, _ev, titles = NC.load_build(corpus)
    out_path = out / arm / f"{corpus}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = set(NC.load_predictions(out_path)) if out_path.exists() else set()

    work = []
    for q, g, ph, ctx, trunc in NC.baseline_contexts(corpus, arm):
        if q["qid"] in done:
            continue
        if arm == "oracle" and trunc:
            raise RuntimeError(f"truncated oracle context on {corpus}/{q['qid']}")
        work.append((q, g, ph, ctx, trunc))
    if not work:
        print(f"{arm:7s} {corpus:7s} nothing to do", flush=True)
        return

    def one(item):
        q, g, ph, ctx, trunc = item
        ans, usage, ms = client.chat(NC.build_prompt(q["question"], ctx, closed=(arm == "closed")))
        verdict, _meta = NC.S35.classify_v35(g, {"answer": ans}, titles)
        return {
            "qid": q["qid"], "task": q["task"], "phase": ph, "system": arm, "model": client.model,
            "context_sha256": NC.sha(ctx), "context_chars": len(ctx), "oracle_trunc": trunc,
            "answer": ans, "verdict": verdict, "format_error": verdict == "format_error",
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "cost_usd": usage.get("cost"), "ms": ms,
        }

    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex, out_path.open("a", encoding="utf-8", newline="\n") as f:
        for n, row in enumerate(ex.map(one, work), 1):
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            if n % 40 == 0 or n == len(work):
                print(f"{arm:7s} {corpus:7s} {n:4d}/{len(work)} ({int(time.time() - t0)}s)", flush=True)


def _fmt_comp(c: dict, srtr: bool = False) -> str:
    if c["value"] is None:
        return "-"
    if srtr:
        return f"{c['value']:.3f} (pos {c['pos']}, neg {c['neg']})"
    return f"{c['value']:.3f} (n={c['n_items']})"


REPORT_FILES = {"v3.10": ("results.json", "REPORT.md"), "v3.14": ("results-v3.14.json", "REPORT-v3.14.md")}


def report(out: Path, model: str | None, usage: dict | None, scorer: str = "v3.10") -> dict:
    data = {"model": model, "usage": usage, "corpora": {}}  # results.json (v3.10) keeps its released layout
    if scorer != "v3.10":
        data = {"model": model, "usage": usage, "scorer": scorer, "corpora": {}}
    lines = [f"# NowThen reference baselines: `{model}`\n"]
    if scorer != "v3.10":
        lines.append(f"Scorer {scorer} (docs/scoring-corrections.md). The criteria G0-G4 were pre-registered for the scorer v3.10 "
                     "(REPORT.md); here they are descriptive.\n")
    lines += ["| corpus | year-only | closed | bm25 | oracle | oracle - bm25 [95% CI] | G0 | G1 | G2 | G3 | G4 |",
              "|---|---:|---:|---:|---:|---|---|---|---|---|---|"]
    per = []
    for corpus in NC.CORPORA:
        b, gold, _qs, _ev, titles = NC.load_build(corpus)
        rows = {a: NC.load_predictions(out / a / f"{corpus}.jsonl") for a in ARMS}
        scored = NC.score(gold, rows, titles, scorer=scorer, corpus=corpus)
        diff = NC.paired_diff_ci(gold, rows["oracle"], rows["bm25"], titles, scorer=scorer, corpus=corpus)
        yb = json.loads((b / "report_v37.json").read_text(encoding="utf-8"))["year_only_baseline"]
        gates = NC.acceptance(corpus, NC.scored_gold(gold, corpus, scorer), scored, diff, yb)
        data["corpora"][corpus] = {"year_only_baseline": yb, "scored": scored, "paired_oracle_minus_bm25": diff, "criteria": gates}
        if scorer != "v3.10":
            data["corpora"][corpus]["excluded_items"] = list(NC.excluded_items(corpus, scorer))
        ax = {a: scored[a]["axis"]["value"] for a in ARMS}
        ci = diff["axis"]["ci95"]
        lines.append(f"| {corpus} | {yb['best_acc']:.3f} | {ax['closed']:.3f} | {ax['bm25']:.3f} | {ax['oracle']:.3f} | "
                     f"{diff['axis']['diff']:+.3f} [{ci[0]:.3f}, {ci[1]:.3f}] | "
                     + " | ".join("pass" if gates[k] else "FAIL" for k in ("G0", "G1", "G2", "G3", "G4")) + " |")
        per.append(f"\n## {corpus}\n")
        per.append("| arm | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | format errors |")
        per.append("|---|---|---|---|---|---|---:|")
        for a in ARMS:
            r = scored[a]
            c = r["components"]
            lo, hi = r["axis"]["ci95"]
            per.append(f"| {a} | {r['axis']['value']:.3f} [{lo:.3f}, {hi:.3f}] | {_fmt_comp(c['UH_xdoc'])} | "
                       f"{_fmt_comp(c['S_Rtr_norm'], True)} | {_fmt_comp(c['G_live'])} | {_fmt_comp(c['C_norm'])} | "
                       f"{r['format_error']['total']} |")
        per.append("\nPaired difference oracle - bm25 (document-clustered bootstrap, 2,000 draws):\n")
        per.append("| component | oracle | bm25 | diff | 95% CI |")
        per.append("|---|---:|---:|---:|---|")
        for k, v in diff.items():
            per.append(f"| {k} | {v['a']:.3f} | {v['b']:.3f} | {v['diff']:+.3f} | [{v['ci95'][0]:.3f}, {v['ci95'][1]:.3f}] |")
    lines += per
    if usage:
        lines.append(f"\nModel calls: {usage['calls']:,}; prompt tokens: {usage['prompt_tokens']:,}; "
                     f"completion tokens: {usage['completion_tokens']:,}; cost: ${usage['cost_usd']:.4f}.")
    res_name, rep_name = REPORT_FILES[scorer]
    (out / res_name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (out / rep_name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return data


def usage_from_rows(out: Path) -> dict:
    u = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
    for p in sorted(out.glob("*/*.jsonl")):
        for r in NC.read_jsonl(p):
            u["calls"] += 1
            u["prompt_tokens"] += int(r.get("prompt_tokens") or 0)
            u["completion_tokens"] += int(r.get("completion_tokens") or 0)
            u["cost_usd"] += float(r.get("cost_usd") or 0.0)
    u["cost_usd"] = round(u["cost_usd"], 6)
    return u


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", help="model id at the endpoint, e.g. openai/gpt-4.1-mini")
    ap.add_argument("--base-url", default="https://openrouter.ai/api/v1", help="OpenAI-compatible API base URL")
    ap.add_argument("--api-key-env", default="OPENROUTER_API_KEY", help="environment variable that holds the API key")
    ap.add_argument("--out", required=True, type=Path, help="output directory")
    ap.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    ap.add_argument("--corpora", nargs="+", choices=NC.CORPORA, default=list(NC.CORPORA))
    ap.add_argument("--max-tokens", type=int, default=512)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report-only", action="store_true", help="only score existing answers and write the report")
    a = ap.parse_args()

    missing = [c for c in a.corpora if not NC.corpus_materialized(c)]
    if missing:
        sys.exit(f"corpus texts missing for {missing}: run  python scripts/fetch_sources.py rfc  first")

    if not a.report_only:
        if not a.model:
            sys.exit("--model is required")
        key = os.environ.get(a.api_key_env, "").strip()
        if not key:
            sys.exit(f"set the API key in ${a.api_key_env}")
        client = Client(a.base_url, key, a.model, a.max_tokens)
        for arm in a.arms:
            for corpus in a.corpora:
                run_arm(client, arm, corpus, a.out, a.workers)

    if all((a.out / arm / f"{c}.jsonl").exists() for arm in ARMS for c in NC.CORPORA):
        model = a.model
        if model is None:
            first = NC.read_jsonl(next(iter(sorted(a.out.glob("*/*.jsonl")))))
            model = first[0].get("model") if first else None
        for scorer in ("v3.10", "v3.14"):
            report(a.out, model, usage_from_rows(a.out), scorer)
    else:
        print("not every arm/corpus has answers yet: report skipped")


if __name__ == "__main__":
    main()
