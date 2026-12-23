---
name: Results of a system
about: Share the results of a memory system evaluated on NowThen
labels: results
---

**System**

- Name and version (link if public):
- Reader model and settings (temperature, max tokens):
- Retrieval or context budget:

**Scores** (output of `scripts/score.py`, one block per corpus; scorer version: v3.14 / v3.10)

| Corpus | Lifecycle [95% CI] | UH_xdoc | S_Rtr_norm | G_live | C_norm | Format errors |
|---|---|---|---|---|---|---|
| eurlex | | | | | | |
| rfc | | | | | | |
| pubmed | | | | | | |

**Paired difference against `results/gpt-4.1-mini/bm25`** (if the reader is gpt-4.1-mini)

**Cost**: model calls, prompt and completion tokens.

**Answers**: link to the JSONL answer files, so that the scores can be checked.

- [ ] The system read only `events.json`, the documents it lists and the question text (see docs/evaluation.md).
