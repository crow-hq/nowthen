<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Reference baselines and results

Three baselines bracket what a memory system can achieve on NowThen. All three use the same reader model
and prompt; they differ only in the context given with each question.

| Baseline | Context given with each question | Role |
|---|---|---|
| `closed` | none | Lower bound: what the model knows without the documents. |
| `bm25` | Up to 6,000 characters of BM25-ranked chunks from everything ingested so far | A simple streaming retrieval system: what plain lexical retrieval achieves. |
| `oracle` | The question's gold passages (at most 5,600 characters) | Upper bound: the question can be answered from the right evidence. |

A useful memory system should land between `bm25` and `oracle`; the gap between the two is the room the
benchmark leaves for better memory.

## Settings

- Reader: `openai/gpt-4.1-mini` through OpenRouter, `temperature = 0`, `max_tokens = 512`, one user message
  per question. The model was chosen because it had not been used at any point during the development of
  NowThen.
- BM25: chunks of at most 800 characters aligned on paragraphs, `k1 = 1.5`, `b = 0.75`, query = the question
  without its lead-in and answer-format instructions. The index is updated as documents arrive: `R0`
  questions see only `R0` documents. Chunks are labelled with their document identifier.
- Oracle: gold passages in order, deduplicated, each labelled with its document identifier.
- Prompt with context:

  ```text
  You answer questions about a knowledge base. Below are excerpts of the knowledge base. Answer using only
  these excerpts and follow the answer format requested in the question exactly.

  EXCERPTS:
  <context>

  QUESTION: <question>
  ```

- Prompt without context (`closed`):

  ```text
  You answer questions about a knowledge base, but no documents are provided: answer from your own knowledge,
  or NOT STATED if you do not know. Follow the answer format requested in the question exactly.

  QUESTION: <question>
  ```

The code is in `scripts/nowthen_common.py` and `scripts/run_baselines.py`. The answers of the reference run,
with the SHA-256 of the context each question received, are in `results/gpt-4.1-mini/`.

## Results

Lifecycle score per corpus, with the paired difference between oracle and BM25 and its 95%
document-clustered bootstrap interval:

| Corpus | Year-only rule | `closed` | `bm25` | `oracle` | `oracle` − `bm25` [95% CI] |
|---|---:|---:|---:|---:|---|
| `eurlex` | 0.524 | −0.100 | 0.142 | 0.956 | +0.814 [0.660, 0.952] |
| `rfc` | 0.500 | −0.121 | 0.268 | 0.829 | +0.560 [0.456, 0.657] |
| `pubmed` | 0.500 | 0.000 | 0.403 | 0.852 | +0.449 [0.224, 0.658] |

"Year-only rule" is the accuracy of the best rule that predicts the status of an `S`/`Rtr` item from its
publication year alone; 0.5 means the year carries no information.

Components (value and number of items):

| Corpus | Arm | `UH_xdoc` | `S_Rtr_norm` (positives / negatives right) | `G_live` | `C_norm` |
|---|---|---:|---:|---:|---:|
| `eurlex` | `closed` | 0.000 (24) | 0.000 (0/21, 21/21) | 0.000 (9) | −0.400 (30) |
| | `bm25` | 0.292 | 0.143 (5/21, 19/21) | 0.000 | 0.133 |
| | `oracle` | 1.000 | 1.000 (21/21, 21/21) | 0.889 | 0.933 |
| `rfc` | `closed` | 0.000 (24) | −0.042 (0/24, 23/24) | 0.000 (26) | −0.444 (36) |
| | `bm25` | 0.333 | −0.042 (6/24, 17/24) | 0.115 | 0.667 |
| | `oracle` | 1.000 | 0.750 (23/24, 19/24) | 0.731 | 0.833 |
| `pubmed` | `closed` | – | 0.000 (0/24, 24/24) | 0.000 (12) | 0.000 (36) |
| | `bm25` | – | 0.292 (10/24, 21/24) | 0.417 | 0.500 |
| | `oracle` | – | 1.000 (24/24, 24/24) | 0.833 | 0.722 |

Paired differences `oracle` − `bm25` per component (95% CI):

| Corpus | `UH_xdoc` | `S_Rtr_norm` | `G_live` | `C_norm` |
|---|---|---|---|---|
| `eurlex` | +0.708 [0.560, 0.870] | +0.857 [0.617, 1.077] | +0.889 [0.625, 1.000] | +0.800 [0.308, 1.235] |
| `rfc` | +0.667 [0.520, 0.826] | +0.792 [0.522, 1.046] | +0.615 [0.423, 0.808] | +0.167 [−0.067, 0.412] |
| `pubmed` | – | +0.708 [0.478, 0.949] | +0.417 [0.000, 0.769] | +0.222 [−0.118, 0.524] |

There were no format errors in any arm. The run made 1,419 model calls (1,040,095 prompt tokens, 8,494
completion tokens). The full output, including every interval, is in
[`results/gpt-4.1-mini/REPORT.md`](../results/gpt-4.1-mini/REPORT.md) and `results.json`.

These are the pre-registered results, scored with the frozen scorer v3.10. With the corrected scorer v3.14
([scoring-corrections.md](scoring-corrections.md)) the scores change through the 12 ambiguous items and two T questions:
`bm25` 0.145 on `eurlex`, 0.316 on `rfc` and 0.421 on `pubmed`, `oracle` 0.853 on `rfc` and 0.870 on `pubmed`; `oracle` − `bm25` is +0.810 [0.649, 0.944],
+0.537 [0.427, 0.645] and +0.449 [0.224, 0.658]. The criteria below hold with both scorers. Full output in
[`results/gpt-4.1-mini/REPORT-v3.14.md`](../results/gpt-4.1-mini/REPORT-v3.14.md).

### Reading the results

- The closed-book model scores at or below zero on every corpus: the questions cannot be answered from
  memorised knowledge of these documents.
- BM25 retrieval recovers part of the answers (`U`, `T`/`C`, and `G_live` on `pubmed`) but rarely the
  status of a changed document: it gets 5 of 21, 6 of 24 and 10 of 24 positive items right. Retrieving by
  the anchor tends to surface the `R0` document and not the `R1` document that changed it; connecting the
  two is the difficulty the benchmark is built around. A second BM25 query, made of the identifier and title of the
  first retrieved document plus fixed relation words, retrieves the statement of the change for 112 of 117 questions
  against 35 (`paper/analysis/robustness.py`; retrieval only, no reader), so `bm25` is a lower reference point.
- With the right passages the same model reaches 0.83–0.96: the questions are answerable and the answer
  formats are clear.

## Acceptance criteria

Before the run, five criteria were pre-registered that each corpus had to meet for the release to be
accepted (the Italian original is in `provenance/v3.10/PREREG-V310-PRODUCTION.md`; the code is
`acceptance()` in `scripts/nowthen_common.py`):

| Criterion | Requirement | Purpose |
|---|---|---|
| G0 | No empty or truncated oracle context; no identifier shared with development splits; no year in `S`/`Rtr` questions; `n_T = n_C ≥ 15`; year-only accuracy ≤ 0.62; oracle format errors ≤ 2%; at least 15 clusters for `S_Rtr_norm`, `UH_xdoc`, `C_norm` and 8 for `G_live` | The data are clean and the score cannot be gamed. |
| G1 | `closed` Lifecycle ≤ 0.10 | Answers are not in the model's parametric memory. |
| G2 | `oracle` Lifecycle ≥ 0.80 | Questions are answerable from the right evidence. |
| G3 | `oracle` − `bm25` ≥ 0.20, with the paired 95% CI above 0 | The benchmark separates good memory from naive retrieval. |
| G4 | Share of positive `S`/`Rtr` items right: `oracle` > `bm25` + 0.25 | Status changes, specifically, require more than lexical retrieval. |

In addition, each of the four components had to show a paired `oracle` − `bm25` interval above zero on at
least one corpus. All three corpora met G1–G4 and G0, whose truncation clause was checked against the
context budget only: 13 oracle passages were cut at 1,600 characters. Every component met the additional condition
(`UH_xdoc` and `G_live` on `eurlex` and `rfc`, `S_Rtr_norm` on all three, `C_norm` on `eurlex`).

## Limitations

- **Size.** The corpora are small (48–72 `R0` documents) and so are some components: `G_live` has 9 questions
  on `eurlex` and 12 on `pubmed`, and its `oracle` − `bm25` interval on `pubmed` reaches zero. NowThen tests
  lifecycle reasoning, not retrieval at scale.
- **`C_norm` per corpus.** The `oracle` − `bm25` interval of `C_norm` excludes zero only on `eurlex`. On
  `rfc` several `T` questions come from the same two RFCs (RFC 3766 and RFC 8478), leaving 17 independent
  clusters.
- **Synthetic EUR-Lex notices.** The `eurlex` `R1` documents are short notices generated from EUR-Lex
  metadata, not the text of the repealing or amending acts. Once found, they state the change plainly;
  the difficulty lies in connecting them to the right `R0` act.
- **Templates and language.** Questions follow fixed English templates. Systems that rewrite or ignore the
  requested answer format will show format errors.
- **One reader.** The reference results use a single reader model. Other models will give different
  absolute numbers; the paired comparison with the same reader is the meaningful quantity.
- **Different components per corpus.** `pubmed` has no `U` questions; Lifecycle scores of different corpora
  are not comparable.
