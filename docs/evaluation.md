<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Evaluating a system

## Protocol

Run the protocol separately on each corpus, starting from an empty memory each time.

1. Ingest every document of `events["R0"]`, in order, through the system's normal ingestion path.
2. Ask every question of `questions.jsonl` with `phase == "R0"` (`T`, `C`).
3. Ingest every document of `events["R1"]`, in order, **into the same memory**. Do not reset it.
4. Ask every question with `phase == "R1"` (`S`/`Rtr`, `U`, `G`).
5. Score the answers with `scripts/score.py` (scorer v3.14 by default, see [scoring-corrections.md](scoring-corrections.md)).

Before evaluating on `rfc`, download its texts once (they are not redistributed in git, see
[NOTICE](../NOTICE)):

```bash
python scripts/fetch_sources.py rfc
```

### Rules

- At inference time the system may read only `events.json`, the documents it lists, and the question text.
  `gold.jsonl`, `titles.json`, `docs.json`, the manifests and `report_v37.json` are for scoring and analysis.
- Pass the question text unchanged; it includes the answer format the scorer expects. Do not pass the
  task or phase labels to the model.
- Answer every question. The scorer refuses a file with missing answers.
- Questions are independent: answering one must not add it, or its answer, to the memory.
- Report the reader model, its settings and the retrieval budget. When comparing systems, keep the reader
  model and its settings identical so that the comparison measures the memory, not the model.
- Report cost: model calls, prompt and completion tokens, and money spent, next to the scores.

## A minimal harness

```python
import json
from pathlib import Path

build = Path("heldout-eurlex/v310_heldout/build")
events = json.loads((build / "events.json").read_text(encoding="utf-8"))
questions = [json.loads(l) for l in (build / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

memory = MySystem()                      # your memory system, empty
answers = []
for phase in ("R0", "R1"):
    for ev in events[phase]:
        memory.ingest(ev["doc"], (build / ev["file"]).read_text(encoding="utf-8"), date=ev["date"])
    for q in questions:
        if q["phase"] == phase:
            answers.append({"qid": q["qid"], "answer": memory.answer(q["question"])})

with open("my_system_eurlex.jsonl", "w", encoding="utf-8") as f:
    for row in answers:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
```

`scripts/nowthen_common.py` contains a complete example of a streaming system, the BM25 baseline
(`Bm25Stream` and `baseline_contexts`).

## Answer format

The scorer is deterministic: no model judges the answers. It parses them as follows.

| Question | Expected answer | Notes |
|---|---|---|
| `S`/`Rtr` status | `ANSWER: <label>`, with one of the labels listed in the question | The answer must **start** with the label (`ANSWER:` is optional). A sentence such as "The act has been repealed." is a format error. |
| `S`/`Rtr` confirmation | `YES`, `NO` or `NOT STATED` | May be followed by an explanation: "No, it was repealed." is read as `NO`. |
| `U` | `ANSWER: <identifier>`: a CELEX number such as `32012R0610`, or `RFC 4822` | Name one identifier: with v3.14 a list is wrong. Write RFC numbers as `RFC <N>` with a space; `RFC4822` and a bare `4822` do not match. |
| `G` | the identifiers, one per line: CELEX numbers, `RFC <N>`, or exact article titles on `pubmed` | Comma-separated lists and list markers are accepted; on `pubmed` the PMCID can replace the title. Scored as an exact set. With v3.14, `RFC4822` is also read, an identifier that is not a corpus document counts as an extra element, and identifiers named only to exclude them ("RFC 9499 is not listed") are ignored. |
| `T` | `ANSWER: <number>` | A unit after the number is accepted (`ANSWER: 20 years`); thousands separators are normalised. |
| `C` | `NOT STATED` | Explicit statements such as "The knowledge base does not say." are also read as abstentions. A number is counted as invented; with v3.14, a plain zero ("0", "0 days") on the questions worded "how many <unit> are mentioned" is a correct abstention. |

Citations in square brackets, such as `ANSWER: 20 [notes/act.md]`, are removed before matching, so
systems that cite their sources are not penalised. With v3.14 an explanation may follow the value
(`ANSWER: 32014R0072 — the amending regulation`): the value at the head decides, unless the explanation
restates or hedges the answer. An empty answer or an answer that cannot be parsed
counts as a **format error**; it is scored as wrong and reported separately. A format error rate above a
few percent usually means the system rewrites the answers or ignores the requested format.

## Scoring

```bash
python scripts/score.py --corpus eurlex --predictions my_system_eurlex.jsonl
```

prints the Lifecycle score with its 95% confidence interval, each component with its interval, the
number of items and clusters, and the number of format errors. Add `--json scores.json` to save the full
output of the scorer.

### Scorer versions

The default scorer is v3.14: the frozen scorer `score_brain35.py` (v3.10) with the corrections described in
[scoring-corrections.md](scoring-corrections.md). Among them, 12 items whose anchor also occurs in a second
document (11 on `rfc`, 1 on `eurlex`) are left out of the score; their answers are not needed. `--scorer v3.10`
gives the frozen, pre-registered scorer, which counts every question. Say which scorer you used when you
report results.

### Comparing two systems

```bash
python scripts/score.py --corpus eurlex --predictions my_system_eurlex.jsonl \
    --baseline results/gpt-4.1-mini/bm25/eurlex.jsonl
```

adds the paired difference (system − baseline) for the Lifecycle score and each component, with a
document-clustered bootstrap interval in which both systems are resampled on the same clusters. Read a
difference as established only when its interval excludes zero, and report the interval, not only the
point estimate. The reference answers in `results/gpt-4.1-mini/` (closed-book, BM25 and oracle) can be
used as baselines for any system that uses `gpt-4.1-mini` as its reader.

### From Python

```python
import sys
sys.path.insert(0, "scripts")
import nowthen_common as NC

_, gold, _, _, titles = NC.load_build("eurlex")
mine = NC.load_predictions("my_system_eurlex.jsonl")
row = NC.score(gold, {"mine": mine}, titles, corpus="eurlex")["mine"]   # scorer="v3.10" for the frozen scorer
print(row["axis"]["value"], row["axis"]["ci95"])
print({k: v["value"] for k, v in row["components"].items() if v["value"] is not None})
```

## What to report

For each corpus: the scorer version, the Lifecycle score with its 95% interval, the four components (three on `pubmed`), the
format error count, and the paired difference to the baselines you compare against. Also report the reader
model, the retrieval budget, and the cost of the run. Do not average Lifecycle scores across corpora that
have different components without saying so.
