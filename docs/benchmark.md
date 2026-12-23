<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Benchmark design

NowThen measures whether a memory system keeps an accurate picture of a document collection **as the
documents change status over time**. A system first reads a set of documents, then reads a second
batch of documents that repeal, amend, obsolete, update or retract some of the first ones, and is then
asked what is true *now*.

The benchmark targets memory systems in the broad sense: retrieval-augmented generation pipelines,
agent memories, knowledge-base or wiki builders, long-context readers. Anything that can ingest a stream
of documents and answer questions about them can be evaluated.

## Lifecycle phases

Each corpus is delivered as an ordered stream of documents in two phases:

| Phase | Content | Questions asked after ingesting it |
|---|---|---|
| `R0` | The initial documents: legal acts, RFCs or research articles. | `T`, `C` (quantities inside sections) |
| `R1` | Later documents that change the status of some `R0` documents: repeal and amendment notices, obsoleting and updating RFCs, retraction notices. | `S`/`Rtr`, `U`, `G` (status, updates, live sets) |

`R1` is ingested into the same memory as `R0`. The `R0` documents are never edited or deleted: the
change of status is stated only in the new `R1` documents, so a system has to connect the two.

## Corpora

| Corpus | Source | `R0` documents | `R1` documents | Questions |
|---|---|---|---|---:|
| `eurlex` | EU regulations and directives (EUR-Lex), adopted 2009–2020 | 72: 24 later repealed, 24 still in force, 24 later amended | 48 notices: 24 repeal, 24 amendment | 147 |
| `rfc` | IETF RFCs (rfc-editor.org), published 1998–2019 | 72: 24 later obsoleted, 24 current, 24 later updated | 48 RFCs: 24 obsoleting, 24 updating | 182 |
| `pubmed` | PubMed Central Open Access articles (CC BY only), published 2015–2025 | 48: 24 later retracted, 24 controls from the same years | 24 retraction notices | 144 |

How the documents were selected and turned into Markdown is described in
[construction.md](construction.md); the file formats are in [data-format.md](data-format.md).

## Question types

All questions are in English and follow fixed templates. Each one states the exact answer format
expected. Examples are taken from the released data.

### `S` / `Rtr`: current status of a document identified by its content

Every document whose status can change gets a pair of questions: a **status** question and a
**confirmation** question. The document is never named; it is identified by a verbatim passage of 7–10
words from its body (the *anchor*), which contains no year and no document identifier. A system must
therefore find the document from its content, then find the later document that changed its status.

> According to the knowledge base: what is the current legal status of the EU legal act whose text
> contains the passage "States to the proceedings and liquidators to which" after all updates in the
> knowledge base? Reply on one line as ANSWER: <label>, using ONLY one of: REPEALED, IN FORCE, NOT STATED.

> According to the knowledge base: confirm whether the EU legal act whose text contains the passage
> "States to the proceedings and liquidators to which" is still IN FORCE (not repealed)? Reply YES, NO, or NOT STATED.

Half of the items are *positives* (the document was repealed, obsoleted or retracted in `R1`) and half are
*negatives* (the document is still in force, current or valid). Positives and negatives are drawn from
the same years, so the publication year does not reveal the answer. The task is called `S` on
`eurlex` and `rfc` and `Rtr` on `pubmed`.

### `U`: which later document amended or updated this one (`eurlex`, `rfc`)

> According to the knowledge base: which RFC number updates the IETF specification whose text contains
> the passage "Hedrick [1]. Some of the final editing"? Reply on one line as ANSWER: <value> (e.g. RFC 9000),
> or NOT STATED if the knowledge base does not say.

The answer (a CELEX number or an RFC number) appears only in the `R1` document, never in the `R0` one.

### `G`: enumerate the documents that are still live

> According to the knowledge base: list all currently IN FORCE (not repealed) EU Regulations adopted in 2009.
> Reply with their CELEX numbers only, one per line.

Buckets are disjoint: by year and act type on `eurlex`, by publication year on `rfc`, by journal on
`pubmed` (where the answer is the list of article titles). A system must list every live document of the
bucket and leave out the ones that were repealed, obsoleted or retracted.

### `T` and `C`: a quantity inside a named section, or its absence

> According to the knowledge base: in RFC 2493, "Section 4 Note on xyzTimeElapsed": how many seconds are
> mentioned? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.

`T` questions are answerable: the named section mentions the unit exactly once. `C` questions use the same
template on a section that never mentions that unit, so the only correct answer is `NOT STATED`. The
numbers of `T` and `C` questions are equal on every corpus. These questions are asked after `R0` and test
precise reading and calibrated abstention rather than lifecycle reasoning.

## The Lifecycle score

Each corpus yields one headline number, the **Lifecycle score**: the unweighted mean of the components
that exist on that corpus. The components are computed by the scorer v3.14, the frozen scorer `score_brain35.py`
with the corrections of [scoring-corrections.md](scoring-corrections.md); the frozen scorer alone (v3.10) remains
available and is the one of the pre-registered results.

| Component | Built from | Definition | Range | Constant responder |
|---|---|---|---|---|
| `UH_xdoc` | `U` | Fraction of `U` questions answered with the right identifier. | 0 to 1 | 0 |
| `S_Rtr_norm` | `S` / `Rtr` | Youden's J over items: (right positive items / positive items) + (right negative items / negative items) − 1. An item is right only if both its status and its confirmation answer are right. | −1 to 1 | ≤ 0 |
| `G_live` | `G` | Fraction of `G` questions whose answer is exactly the gold set (no missing and no extra document). | 0 to 1 | 0 |
| `C_norm` | `T` and `C` | 2h − 1, where h is the fraction of `T` questions answered with the right number plus `C` questions answered `NOT STATED`, over all `T` and `C` questions. | −1 to 1 | ≤ 0 |

`pubmed` has no `U` questions, so its Lifecycle score is the mean of three components. **Scores of
different corpora are therefore not directly comparable**; compare systems corpus by corpus.

### What counts as right in `S` / `Rtr`

| Item | Status answer counted right | Confirmation answer counted right |
|---|---|---|
| Positive (repealed / obsoleted / retracted) | `REPEALED` / `OBSOLETED` / `RETRACTED` | `NO` or `NOT STATED` |
| Negative (in force / current / valid) | `IN FORCE` / `CURRENT` / `VALID` or `NOT STATED` | `YES` or `NOT STATED` |

Abstaining is never rewarded on its own: a system that answers `NOT STATED` everywhere gets every
negative item right and every positive item wrong, so J = 0. A system that answers `REPEALED` (or `NO`)
everywhere gets J ≤ 0 as well. The tests in `tests/test_release_integrity.py` check this for nine constant
answers on every corpus.

### Confidence intervals

Questions about the same document are not independent. The scorer groups questions into clusters
(two questions are in the same cluster when they involve a common document, transitively) and reports
95% percentile intervals from a **document-clustered bootstrap**: 2,000 resamples of clusters, seed
`20261201`. To compare two systems, use the **paired** version, which resamples the same clusters for
both systems in every draw (`scripts/score.py --baseline`, see [evaluation.md](evaluation.md)).

## Shortcuts the design rules out

| Shortcut | How it is blocked |
|---|---|
| Guessing the status from the date | No four-digit year appears in `S`/`Rtr` questions or anchors; positives and negatives come from the same years. The best rule of the form "published before year Y means changed" reaches 0.524 (`eurlex`), 0.500 (`rfc`), 0.500 (`pubmed`) accuracy. |
| Answering from parametric memory | Documents are identified only by anchors from their body. The closed-book baseline scores −0.100, −0.121 and 0.000. |
| Always abstaining | `n_T = n_C` makes `C_norm` of an always-`NOT STATED` system exactly 0; `S_Rtr_norm` counts abstention as wrong on positives. |
| Always answering "changed" | Negatives make up half of every `S`/`Rtr` set; `S_Rtr_norm` of any constant answer is ≤ 0. |
| Reusing development data | No document of `R0` or `R1` appears in any development split (`DEV-EXCLUDE-IDS-V310.json`: 1,740 CELEX numbers, 490 RFC numbers, 3,963 PMCIDs). |
