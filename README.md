<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
<p align="center">
  <img src="docs/assets/nowthen-banner.svg" alt="NowThen: a benchmark for memory brains on real document lifecycles" width="100%">
</p>

<p align="center">
  <a href="paper/nowthen-paper.pdf"><b>Paper</b></a> ·
  <a href="docs/benchmark.md"><b>Documentation</b></a> ·
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="#reference-results"><b>Results</b></a> ·
  <a href="CONTRIBUTING.md#sharing-results"><b>Submit a system</b></a> ·
  <a href="#citation"><b>Cite</b></a>
</p>

<p align="center">
  <a href="https://github.com/crow-hq/nowthen/actions/workflows/tests.yml"><img src="https://github.com/crow-hq/nowthen/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue" alt="License: AGPL-3.0-or-later"></a>
  <a href="https://doi.org/10.5281/zenodo.25561847"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25561847-1f6feb" alt="DOI: 10.5281/zenodo.25561847"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/corpora-EUR--Lex%20%C2%B7%20IETF%20RFC%20%C2%B7%20PubMed-0f172a" alt="Corpora: EUR-Lex, IETF RFC, PubMed Central">
  <img src="https://img.shields.io/badge/questions-473-f59e0b" alt="473 questions">
  <img src="https://img.shields.io/badge/scoring-deterministic%2C%20no%20LLM%20judge-10b981" alt="Deterministic scoring, no LLM judge">
</p>

# NowThen

NowThen is a benchmark for **memory brains**: systems that read a collection of documents, keep it in
memory (as an index, a knowledge base, a wiki or an agent memory) and answer questions about it with a
language model.

## What it measures

Real document collections change. Laws are repealed and amended, technical standards are obsoleted and
updated, scientific articles are retracted. The original document stays as it was; the change is announced
by a **later, separate document**: a repealing act, a new RFC, a retraction notice. A memory brain that
answers from the original alone gives answers that used to be true.

NowThen measures whether a memory brain keeps its picture of the collection current:

1. it ingests a first set of real documents (`R0`);
2. it ingests a second set (`R1`) of later documents that change the status of some of the first ones;
3. it is asked what is true *now*: is this act still in force, which RFC updated this one, which articles
   of this journal have not been retracted, and it must say `NOT STATED` when the documents do not answer.

Documents are referred to by a passage of their text, never by their identifier or date, so the system has
to find the document, find the later document that changed it, and connect the two.

<p align="center">
  <img src="docs/assets/nowthen-how.svg" alt="Example from the rfc corpus. Phase R0: the memory ingests RFC 2453, RIP Version 2 (1998). Phase R1: it ingests RFC 4822, RIPv2 Cryptographic Authentication (2007), which updates RFC 2453. Question: which RFC updates the specification whose text contains the passage 'Hedrick [1]. Some of the final editing'? Closed book answers NOT STATED, wrong; streaming BM25 answers RFC 2453, wrong: it found the passage but not the later document; oracle answers RFC 4822, right." width="100%">
</p>

A real question from the `rfc` corpus. Retrieval finds the passage in RFC 2453, but the answer is in a
later document that names RFC 2453 only by number: a memory has to have linked the two when it read RFC 4822.

## Why another benchmark

We built NowThen because the benchmarks we could use did not test this:

- **Conversation-memory benchmarks** (for example LongMemEval) test whether a memory follows a fact that
  the user restates later in a chat. The new fact replaces the old one in the same thread; there is no
  second document to link to the first.
- **Outdated-information RAG benchmarks** (for example HoH) put old and new versions of a text, built from
  Wikipedia edits, side by side in the index. They do not stream documents into a memory over time.
- **Legal and scientific datasets** on repeals, versions or retractions give the model the relevant
  passages directly, use multiple choice or classification, or score answers with an LLM judge.

NowThen combines what we needed to evaluate a memory brain: real institutional documents from three
domains, a two-phase stream into the same memory, status changes that live only in a later document, and
deterministic scoring with controls for constant answers, the publication date and the model's own knowledge.

## At a glance

| Corpus | Source | `R0` | `R1` | Questions |
|---|---|---:|---:|---:|
| `eurlex` | EU regulations and directives, 2009–2020 | 72 acts | 48 repeal and amendment notices | 147 |
| `rfc` | IETF RFCs, 1998–2019 | 72 RFCs | 48 obsoleting and updating RFCs | 182 |
| `pubmed` | PubMed Central Open Access, CC BY, 2015–2025 | 48 articles | 24 retraction notices | 144 |

Each corpus gets one **Lifecycle score**, the mean of up to four components: identifying the document that
amended or updated another one, telling changed documents from unchanged ones, listing the documents that
are still live, and answering or abstaining correctly on quantities inside sections. Scoring is
deterministic (no model as judge) and comes with document-clustered bootstrap confidence intervals.
See [docs/benchmark.md](docs/benchmark.md) and, for the corrections made to the scorer after the reference run,
[docs/scoring-corrections.md](docs/scoring-corrections.md).

## Quick start

```bash
git clone https://github.com/crow-hq/nowthen && cd nowthen
pip install -e ".[dev]"                    # Python 3.11+; no runtime dependencies

python scripts/fetch_sources.py rfc        # download the RFC texts (not redistributed) and verify them
pytest                                     # verify the release: digests, invariants, reference results
```

Run your system on each corpus following the [protocol](docs/evaluation.md): ingest `R0`, answer the `R0`
questions, ingest `R1` into the same memory, answer the `R1` questions. Write one line per question,
`{"qid": ..., "answer": ...}`, then score:

```bash
python scripts/score.py --corpus eurlex --predictions my_system/eurlex.jsonl \
    --baseline results/gpt-4.1-mini/bm25/eurlex.jsonl
```

## Reference results

<p align="center">
  <img src="docs/assets/nowthen-results.svg" alt="Lifecycle score with gpt-4.1-mini as reader, with 95% confidence intervals. EUR-Lex: closed −0.100, BM25 0.142, oracle 0.956. IETF RFC: closed −0.121, BM25 0.268, oracle 0.829. PubMed: closed 0.000, BM25 0.403, oracle 0.852." width="100%">
</p>

Lifecycle score with `openai/gpt-4.1-mini` as the reader. `closed`: no documents; `bm25`: streaming BM25
retrieval, 6,000 characters of context; `oracle`: the gold passages of each question.

| Corpus | `closed` | `bm25` | `oracle` | `oracle` − `bm25` [95% CI] |
|---|---:|---:|---:|---|
| `eurlex` | −0.100 | 0.142 | 0.956 | +0.814 [0.660, 0.952] |
| `rfc` | −0.121 | 0.268 | 0.829 | +0.560 [0.456, 0.657] |
| `pubmed` | 0.000 | 0.403 | 0.852 | +0.449 [0.224, 0.658] |

These are the results with the frozen scorer, v3.10. The default scorer, v3.14, leaves out 12 items
whose anchor also occurs in a second document and corrects six rules; on these answers it gives
`bm25` 0.145, 0.316 and 0.421 and `oracle` 0.956, 0.853 and 0.870.

The gap between `bm25` and `oracle` is the room a memory brain has to improve on single-query retrieval. A second
BM25 query built from the first document found retrieves the statement of the change for 112 of 117 questions, so
`bm25` is a lower reference point, not a strong baseline. Read the components next to the score: one of them measures
reading, not lifecycle reasoning. Settings,
per-component results, acceptance criteria and limitations: [docs/baselines.md](docs/baselines.md).

Section 7.5 of the [paper](paper/nowthen-paper.pdf) shows, as an example, how two memory systems, mem0 and our own CROW, are
compared on the same questions; their answers are in `results/memory-systems/`.

## Documentation

| Document | Content |
|---|---|
| [docs/benchmark.md](docs/benchmark.md) | Design, question types, the Lifecycle score and its components |
| [docs/evaluation.md](docs/evaluation.md) | Evaluation protocol, rules, answer formats, scoring and comparing systems |
| [docs/scoring-corrections.md](docs/scoring-corrections.md) | The corrections of the scorer v3.14 and their effect on the reference results |
| [docs/data-format.md](docs/data-format.md) | Files and fields of each corpus |
| [docs/construction.md](docs/construction.md) | Source selection, question generation, checks |
| [docs/baselines.md](docs/baselines.md) | Reference baselines, results, acceptance criteria, limitations |
| [docs/reproducibility.md](docs/reproducibility.md) | Verifying the release, rebuilding from sources, re-running the baselines, repository map |
| [paper/nowthen-paper.pdf](paper/nowthen-paper.pdf) | The paper: design, construction, scoring, baselines and limitations, with a source for every number ([paper/](paper/)) |

## Contributing

Bug reports, questions and results of new systems are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
Results are shared through an issue template that asks for the answer files, so every score can be checked.

## Citation

NowThen is described in the paper [*NowThen: A Document-Lifecycle Benchmark for Memory Brains*](paper/nowthen-paper.pdf)
(version 1.1, December 2026), published on Zenodo: [doi.org/10.5281/zenodo.25561847](https://doi.org/10.5281/zenodo.25561847). Its source is in [paper/](paper/).

```bibtex
@misc{sassarini2026nowthen,
  title        = {NowThen: A Document-Lifecycle Benchmark for Memory Brains},
  author       = {Sassarini, Marco and Cesarini, Federico},
  year         = {2026},
  publisher    = {Zenodo},
  version      = {1.1},
  doi          = {10.5281/zenodo.25561847},
  url          = {https://doi.org/10.5281/zenodo.25561847}
}
```

To cite the benchmark data or code, add the version (1.1.0) and the address of this repository. Citation metadata is
also in [CITATION.cff](CITATION.cff).

## Licence

Code and benchmark materials: [AGPL-3.0-or-later](LICENSE). The paper: CC BY 4.0. The EUR-Lex and PubMed Central texts keep
their own terms (EU reuse decision 2011/833/EU; CC BY 3.0/4.0); the RFC texts are not redistributed and are
downloaded from rfc-editor.org on demand. Details in [NOTICE](NOTICE).

---

<p align="center">
  <img src="docs/assets/nowthen-logo.svg" alt="NowThen logo" width="56"><br>
  <sub>NowThen is made by the authors of <a href="https://github.com/crow-hq/llm-wiki-v2">CROW</a>, Marco Sassarini and Federico Cesarini.</sub>
</p>
