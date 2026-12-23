VERSION 1.1 · DECEMBER 2026
DOI: https://doi.org/10.5281/zenodo.25561847

# NowThen: A Document-Lifecycle Benchmark for Memory Brains

**Marco Sassarini, Federico Cesarini**

## Abstract

Memory brains are systems that give a large language model (LLM) a memory of a document collection: retrieval-augmented generation pipelines, agent memories, LLM-built wikis. They are expected to stay current as the collection changes. In real collections, however, a change of status is rarely an edit of the original document: a law is repealed by a later act, an Internet standard is obsoleted by a new RFC, an article is retracted by a separate notice. A memory that answers from the original alone gives answers that used to be true. NowThen measures whether a memory brain connects such later documents to the documents they change. It streams documents from three domains (EU legal acts with notices generated from official metadata, IETF RFCs, PubMed Central articles; 312 documents, 473 questions) into one memory in two phases, then asks what is true now. Every change is stated explicitly in a later document. Status and update questions identify a document only by a verbatim passage of its text. Scoring is deterministic, and two signed components of the Lifecycle score give zero or less, in expectation, to responders that cannot tell the cases apart. According to our internal, unregistered record, the protocol and acceptance criteria were frozen before the split was drawn; the split shares no document with the development data. With gpt-4.1-mini as the reader, Lifecycle scores on the three corpora are −0.100, −0.121 and 0.000 closed-book, 0.142, 0.268 and 0.403 with streaming BM25 retrieval, and 0.956, 0.829 and 0.852 with the gold passages. Single-query BM25 recognises a changed document almost only when it happens to retrieve the later document that states the change; a second query finds that document for 112 of 117 questions, so BM25 here is a lower reference point. An audit after the run found 12 ambiguous items and flaws in answer parsing; we report results with both the frozen and the corrected scorer.

**Keywords** Benchmark · Memory brains · Retrieval-augmented generation · Document lifecycle · Knowledge updates · Evaluation methodology

## 1 Introduction

Systems that give a language model a memory take many forms. Retrieval-augmented generation (RAG) indexes documents and retrieves passages at question time [1]; agent memories store and update information across long interactions [2]; LLM wikis compile sources into notes that the model maintains [3, 4]. We call any of them a *memory brain*: a system that ingests documents over time, keeps them in a memory of its own and later answers questions about them with a language model.

Document collections change in a particular way. An EU regulation is repealed or amended by a later act, an RFC is obsoleted or updated by a later RFC, a research article is retracted by a later notice. The original is not edited: the change is announced by a separate document that has its own identifier and usually does not repeat the original's content. To answer "is this act still in force?", a memory brain must find the original, find the later document that changed it, and connect the two. A system that indexes each document on its own can retrieve the original and answer as if nothing had happened.

NowThen measures this ability. A system ingests a first set of documents (phase R0), then a second set that changes the status of some of the first ones (phase R1), into the same memory. It is then asked whether a document is still in force, current or valid, which later document amended or updated it, and which documents of a group are still live. After R0 it is also asked for quantities stated in a named section, where "NOT STATED" is the right answer if the section states none.

The paper contributes:

1. a two-phase streaming protocol and three corpora from EUR-Lex, the RFC series and PubMed Central, 312 documents and 473 questions, in which every change of status is stated in a later document (Section 3);
2. a deterministic Lifecycle score, with a proof that class-blind responders score zero or less in expectation on its two signed components, and a document-clustered paired bootstrap for comparing systems (Section 4);
3. controls for the shortcuts we know of (publication year, parametric knowledge, abstention, development data), and acceptance criteria fixed before the split was drawn (Section 5);
4. reference baselines with one reader model and an analysis of where streaming BM25 fails (Sections 6 and 7);
5. an example of a comparison between two memory systems, mem0 and our own CROW, with both scorers (Section 7.5).

NowThen is small by design (48 to 72 original documents per corpus). It tests lifecycle reasoning, not retrieval at scale.

## 2 Related work

**Conversational and agent memory.** LongMemEval evaluates chat assistants on 500 questions embedded in long histories, with knowledge updates and abstention among the abilities tested [5]. LoCoMo evaluates memory over very long conversations [6], MemoryAgentBench recasts long-context datasets into incremental interactions [2], and STALE asks whether agents revise personal memories that later evidence implicitly invalidates [7]. In these benchmarks the new information arrives in the same interaction stream. In NowThen the update is a separate document with its own identifier.

**Evolving world knowledge.** StreamingQA [8], TemporalWiki [9] and FreshQA [10] test how models follow a changing world through dated news, successive Wikipedia and Wikidata snapshots, and fast-changing facts. They ask about the state of the world; NowThen asks about the status of specific documents in a given collection.

**Outdated information in retrieval.** HoH shows that outdated passages in the retrieval source degrade RAG answers even when current information is available [11]. Stale-document poisoning studies knowledge reversals in which outdated evidence turns a correct closed-book answer into a wrong one [12]. Both study the effect of outdated passages on an answer; NowThen evaluates whether a memory built from a stream links documents across two phases.

**Legal, standards and scientific lifecycles.** Legal-Link-EU poses multiple-choice questions on changing legal authority derived from EUR-Lex [13]. TIDE asks which version of a customs instrument applies at a given date and scores answers with LLM judges [14]. Shah et al. test whether LLM judges notice that a cited RFC has been replaced [15]. Pub-Guard-LLM classifies the retraction risk of biomedical articles [16]. These works supply the relevant text, offer options or a single article to classify, or rely on LLM scoring. NowThen streams the documents into the system under test, does not hand it the evidence, and scores with fixed rules.

## 3 The benchmark

### 3.1 Protocol

Each corpus is an ordered stream of documents in two phases, listed in `events.json`. Starting from an empty memory, a system (1) ingests every R0 document in order through its normal ingestion path; (2) answers the R0 questions; (3) ingests every R1 document, in order, into the same memory; (4) answers the R1 questions. R0 documents are never edited or deleted, so a change of status can only be learnt from R1.

At inference time a system may read only the stream, its documents and the question text, which is passed unchanged because it carries the answer format. Gold answers, titles, metadata, build reports, and task and phase labels are withheld. Every question must be answered, and answering one must not add anything to the memory. A report states the reader model, its settings, the retrieval budget and the number of model calls and tokens. When systems are compared, the reader and its settings are identical, so that the comparison measures the memory and not the model.

### 3.2 Corpora

Each corpus pairs documents that later changed status with controls that did not, matched by year (Table 1).

**Table 1.** The corpora. R0 lists the original documents by their later relation; R1 the documents that state the change. Characters are those of the R0 Markdown files.

| Corpus | Source | R0 documents | R1 documents | R0 median characters | Questions |
|---|---|---|---|---:|---:|
| eurlex | EU regulations and directives adopted 2009–2020 | 72: 24 later repealed, 24 in force, 24 later amended | 48 notices: 24 repeal, 24 amendment | 13,801 | 147 |
| rfc | IETF RFCs published 1998–2019 | 72: 24 later obsoleted, 24 current, 24 later updated | 48 RFCs: 24 obsoleting, 24 updating | 42,579 | 182 |
| pubmed | PubMed Central articles, CC BY, published 2015–2025 | 48: 24 later retracted, 24 controls | 24 retraction notices | 30,363 | 144 |

**eurlex.** Acts and their relations come from the Cellar of the Publications Office of the European Union [17]. The English text of each act is converted to plain text and, when longer than 45,000 characters, cut at the last line break before that length. The R1 documents are short notices *generated by the builder* from the Cellar metadata: each names the target act, the repealing or amending act and the date, and states the change in one sentence. They are not documents published by the EU, and the text of the repealing and amending acts is not included (Section 8).

**rfc.** RFCs and their relations come from the RFC Editor [18]. R1 contains the text of the 24 obsoleting and 24 updating RFCs. Page headers and front matter are removed, numbered headings become Markdown sections, and texts are capped at 55,000 characters. The header of each R1 document carries a line "Obsoletes: RFC M" or "Updates: RFC M" taken from the RFC index.

**pubmed.** Articles and retraction notices come from PubMed Central [19]. All 72 documents are CC BY 3.0 or 4.0, according to their JATS metadata. R1 contains the publishers' retraction notices, with a header line "Retracted Article: PMCID — title" that the builder resolves from the notice's metadata. Controls are articles of the same publication years, preferably from the same journals, with no retraction relation.

In every corpus the R1 document therefore states the relation explicitly. What a system has to do is connect that statement to the R0 document the question describes.

### 3.3 Tasks

All questions are in English, follow fixed templates (Appendix A) and state the answer format (Table 2).

**Table 2.** Tasks and number of questions per corpus. The S/Rtr row counts items, each of which has two questions.

| Task | Asked after | Question | Expected answer | eurlex | rfc | pubmed |
|---|---|---|---|---:|---:|---:|
| S / Rtr (items) | R1 | Current status of a document identified by an anchor, and a confirmation | Status label; YES, NO or NOT STATED | 42 | 48 | 48 |
| U | R1 | Which later document amended or updated the document identified by an anchor | CELEX or RFC number | 24 | 24 | – |
| G | R1 | List the documents of a group that are still live | Exact set of identifiers or titles | 9 | 26 | 12 |
| T | R0 | A quantity stated in a named section | Number | 15 | 18 | 18 |
| C | R0 | Same template, on a section that never mentions the unit | NOT STATED | 15 | 18 | 18 |
| Total questions | | | | 147 | 182 | 144 |

**Anchors.** S/Rtr and U questions refer to a document only through its anchor, one verbatim passage of 7 to 10 words from its body. The passage occurs, character for character, in exactly one document of the corpus and contains no year, document identifier or quotation mark. Among up to 25 candidates from the first 40 paragraphs, the builder takes the one whose words are rarest in the corpus. Compared word by word, ignoring line breaks, case and punctuation, 12 anchors also occur in a second document; the corrected scorer leaves these items out (Section 4.5).

**S/Rtr: status.** Every positive document (later repealed, obsoleted or retracted) and every control that received an anchor becomes an item with two questions: one asks for a status label, the other for a confirmation, phrased positively ("is still IN FORCE (not repealed)?"). Half of the items are positives and half controls: 21 and 21 on eurlex, where three documents of each group received no anchor, and 24 and 24 on the other corpora. The task is called S on eurlex and rfc and Rtr on pubmed.

**U: which later document.** One question per amended act or updated RFC asks for the identifier of the amending act or updating RFC. The 24 answers of each corpus are pairwise distinct. On rfc, 3 of the 24 identifiers are also cited in some R0 text, in one case in the document the question asks about.

**G: live sets.** Documents are grouped into disjoint buckets: adoption year and act type on eurlex, publication year on rfc (R1 RFCs included), journal on pubmed. A bucket becomes a question when it has 1 to 5 live documents on eurlex, or 1 to 8 on the other corpora, and its gold passages fit the oracle budget. The answer must be exactly the set of live documents.

**T and C: reading and abstention.** These questions name a document and a section and ask for a quantity stated there (for example days or euro on eurlex, octets or seconds on rfc, patients or mg on pubmed). The right answer to a T question is the value stated with the unit, not the number of mentions: "within 30 days" gives 30. The builder selects T sections in which it finds one quantified mention of the unit family, with a non-zero value, and C sections in which it finds none, and draws the same number of both. A later check found three T questions whose section states more than one value (T-en-004 and T-en-015 on rfc, T-en-011 on pubmed); the corrected scorer accepts each of them (Section 4.5). They are asked after R0 and test precise reading and calibrated abstention, not lifecycle reasoning.

**Gold passages.** Every question carries the character spans that contain its evidence: for S/Rtr and U, the header and anchor of the R0 document and the beginning of the R1 document that changes it (for controls, three unrelated R1 documents); for G, the headers of the bucket's documents and the openings of the R1 documents that changed any of them; for T and C, the header and the named section, plus, for C, a section of another document that does mention the unit. Every span is checked against the text, and the oracle context of every question stays under 5,600 characters. Each passage is cut at 1,600 characters when rendered; this shortens 13 passages of T and C questions (8 on rfc, 5 on pubmed) and removes the gold number from two of them (Section 7.4).

## 4 Scoring

### 4.1 Answer parsing

No model judges the answers. A status answer must start with a status label; a sentence such as "The act has been repealed." is a format error. A confirmation is read as YES, NO or NOT STATED and may include an explanation. A U answer must name one identifier, the right one. A G answer is read as a set of identifiers (on pubmed, titles or PMCIDs) and must equal the gold set. A T answer must give the number, optionally with its unit. On C, "NOT STATED" and explicit statements that the knowledge base does not say are abstentions, and any number counts as invented. Bracketed citations are removed before matching, so systems that cite their sources are not penalised. An empty or unparseable answer is scored as wrong and also counted as a format error.

### 4.2 Components and the Lifecycle score

Each question type gives one component, and the Lifecycle score is their average. Two components are plain shares of right answers; the other two are shifted so that guessing earns nothing.

```math
UH_xdoc = right U answers / all U questions
G_live = lists that match exactly / all G questions
S_Rtr_norm = (right positives / all positives) + (right controls / all controls) − 1
C_norm = 2 × (right T answers + abstentions on C) / (all T and C questions) − 1
```

- UH_xdoc: how often the system names the later document that amended or updated the original.
- G_live: how often it lists exactly the documents of a group that are still live.
- S_Rtr_norm: whether it tells changed documents (*positives*) from unchanged ones (*controls*). An item is right only if both of its questions are right (Table 3). This is Youden's J [20].
- C_norm: whether it reports a quantity that is stated and abstains when none is.

**Why subtract 1.** A system that calls every document changed gets all the positives right and all the controls wrong: 1 + 0 − 1 = 0. The same holds for one that calls every document unchanged, 0 + 1 − 1 = 0. Only a system that tells the two apart scores above zero, and a perfect one scores 1. C_norm works in the same way: always abstaining is right on C and wrong on T, half of the questions, and 2 × ½ − 1 = 0.

**Example.** On eurlex, BM25 names 7 of 24 amending acts (UH_xdoc = 0.292), gets no list exactly right (G_live = 0), is right on 5 of 21 positives and 19 of 21 controls (S_Rtr_norm = 0.238 + 0.905 − 1 = 0.143) and on 17 of 30 T and C questions (C_norm = 2 × 0.567 − 1 = 0.133). Its Lifecycle score is (0.292 + 0 + 0.143 + 0.133) / 4 = 0.142.

The average is unweighted and covers the components that exist on a corpus: four on eurlex and rfc, three on pubmed, which has no U questions. UH_xdoc and G_live range from 0 to 1, S_Rtr_norm and C_norm from −1 to 1. Because the components differ between corpora, the score of one corpus should not be compared with that of another.

The Lifecycle score is not a pure measure of lifecycle reasoning, because C_norm measures reading and some G buckets contain only live documents. A reader that ignores every change of status but reads perfectly scores 0.361 on eurlex, 0.346 on rfc and 0.333 on pubmed, which is above BM25 on the first two. The components should therefore be read next to the score. Without C_norm, the mean of the remaining components is 0.145, 0.136 and 0.354 for BM25 and 0.963, 0.827 and 0.917 for the oracle.

**Table 3.** Answers counted right on S/Rtr items. Abstaining is right on the questions where the change cannot be asserted, never on the status of a positive.

| Item | Status question | Confirmation question |
|---|---|---|
| Positive (repealed, obsoleted, retracted) | REPEALED / OBSOLETED / RETRACTED | NO or NOT STATED |
| Control (in force, current, valid) | IN FORCE / CURRENT / VALID, or NOT STATED | YES or NOT STATED |

### 4.3 What uninformed responders score

A score is useful only if a system that has learned nothing about the changes cannot earn points. Two properties guarantee this on the two shifted components; Appendix D gives the proofs.

**Proposition 1.** A system that answers in the same way for changed and unchanged documents has an expected S_Rtr_norm of at most 0. The reason is that no answer is right in both cases: whatever it gains on the positives it loses on the controls.

**Proposition 2.** A system that abstains equally often on T and C questions has an expected C_norm of at most 0. Every abstention that is right on C is wrong on T, and there are as many T as C questions. The balance matters: with 24 C and 7 T questions, for example, always answering NOT STATED would earn C_norm = 2 × 24/31 − 1 = 0.548.

**Remaining credit.** UH_xdoc and G_live have no such shift, but every U question and every G question of a corpus has a different right answer. A system that repeats one fixed answer can therefore be right on at most one of each, which is worth at most 0.038 on eurlex, 0.020 on rfc and 0.028 on pubmed. With the frozen scorer, "NOT STATED" everywhere scores 0, and nine other constant answers score −0.5 (eurlex, rfc) or −0.667 (pubmed). These results cover systems that ignore whether a document changed, not every possible strategy.

### 4.4 Uncertainty and comparisons

Questions about the same document are not independent. The scorer puts two items in the same cluster when they involve a common document, transitively; a G item involves every document of its bucket. This gives 43 clusters on eurlex, 26 on rfc and 23 on pubmed (Table B2 counts them by component). To see how much a score depends on the documents that happened to be chosen, we draw the clusters again at random, with repetition, and recompute the score each time (a bootstrap). Confidence intervals are 95% percentile intervals [21] from 2,000 resamples of clusters with replacement, with a fixed seed; in every resample each component is recomputed from the pooled items of the drawn clusters. To compare two systems, the **paired** bootstrap resamples the same clusters for both and reports the interval of the difference. We read a difference as established only when its interval excludes zero. Intervals of components are not adjusted for multiple comparisons.

### 4.5 Corrections after the reference run

After the reference run, we applied the scorer to the answers of memory systems on the same split. Auditing the verdicts showed cases that depended on the form of an answer rather than its content, and items with two defensible answers. The repository therefore adds a corrected scorer, v3.14, which the scoring script uses by default. The frozen scorer, v3.10, is unchanged and produces every number in this paper unless v3.14 is named. The corrections apply to every system alike:

- **F1, G lists.** An identifier that is not a corpus document now counts as a false positive, other spellings of corpus identifiers are read, and identifiers named only to exclude them are ignored.
- **F2, values.** An answer followed by an explanation is judged on the value it gives, not on other values or separators in the explanation.
- **F3, status.** A label word that describes other documents ("unlike all other retracted articles") is no longer read as a hedge.
- **A1, ambiguous items.** The 12 items (23 questions) whose anchor also occurs word for word in a second document are left out. On rfc, 11 anchors of obsoleted RFCs also occur in the RFC that obsoletes them, so both OBSOLETED and CURRENT are defensible. On eurlex, the anchor of one U question is a fixed formula that occurs in five other acts. Accepting both readings would reward a responder that always answers CURRENT and YES; leaving the items out keeps Proposition 1. The positive S items on rfc fall from 24 to 13, and the U questions on eurlex from 24 to 23.
- **Z1, zero on C.** "How many days are mentioned?" about a section that mentions none can truthfully be answered "0". v3.14 counts a plain zero as a correct abstention on the 48 of 51 C questions with this wording; the other three ask for a dose in mg.
- **U1, lists on U.** v3.10 also accepted a list of identifiers that contains the right one. A responder that lists every identifier it has read in R1 got full marks on U and, with NOT STATED elsewhere, a Lifecycle score of 0.250. v3.14 counts such lists as wrong.
- **T1, several values.** On the three T questions whose section states two values ("perhaps 2-5 minutes", "apatinib 425 and 500mg", 64 and 16K bits), either value or both are right.

On the reference answers only A1 and T1 change the scores (Table 6b); T1 changes one BM25 and one oracle answer on rfc and on pubmed, so it leaves the differences as they are. U1 and T1 were added after a review of this paper, F1 to Z1 before it. With v3.14, "NOT STATED" everywhere still scores 0, every other constant string tested scores below zero, and the template-level bound on eurlex becomes 0.039. The repository documents each rule with examples and tests.

## 5 Construction and controls

### 5.1 Selection and building

Selection is deterministic: candidates that pass the filters are ordered by the SHA-256 digest of a fixed salt and their identifier, and taken in that order. The main filters are:

- **eurlex**: repealed acts are recorded in Cellar as repealed by a later act (at most three per year and act type); in-force controls are matched one to one by act type and year (within two years in the one case with no candidate left); amended acts are in force, and each amending act is used once; texts have 3,000 to 180,000 characters.
- **rfc**: R0 documents are IETF-stream RFCs of 8 to 55 pages; an obsoleted or updated RFC is changed by exactly one later RFC, itself not obsoleted, that cites it in its first 3,000 characters; controls are neither obsoleted nor updated and match the publication years of the obsoleted RFCs.
- **pubmed**: each retraction notice points to exactly one retracted article; articles are CC BY, were published 2015–2025, and have at least two named sections and 4,500 to 140,000 characters of text.

The builder was run twice on each corpus and produced identical file trees. A script re-downloads the sources, checks each against the SHA-256 recorded at collection, rebuilds the corpora and compares every output file with the frozen digests. In December 2026 a complete new download of all three corpora matched.

### 5.2 Shortcuts and how they are blocked

Table 4 lists the shortcuts we designed against. NowThen was developed on earlier splits of the same three sources; every identifier used in any of them (1,740 CELEX numbers, 490 RFC numbers and 3,963 PMCIDs) is excluded from this split, in R0 and in R1.

**Table 4.** Shortcuts and controls. Numbers are given for eurlex, rfc and pubmed.

| Shortcut | Control | Evidence |
|---|---|---|
| Guessing the status from the date | Positives and controls matched by year; no year in S/Rtr questions or anchors | Best year rule: 0.524, 0.500, 0.500 |
| Answering from parametric knowledge | Documents identified only by anchors from their body | Closed-book Lifecycle: −0.100, −0.121, 0.000 |
| Always abstaining | n_T = n_C; abstaining is wrong on the status of positives | Lifecycle of "NOT STATED" everywhere: 0 |
| Always answering "changed" | Controls are half of every S/Rtr set | E[S_Rtr_norm] ≤ 0 for any class-blind policy (Proposition 1) |
| Reusing development data | Identifiers of all development splits excluded | 0 shared identifiers, R0 and R1 |
| Truncated or empty evidence | Gold passages checked against the text; oracle context ≤ 5,600 characters | 0 empty contexts, 0 over budget; 13 passages cut at 1,600 characters (Section 7.4) |

### 5.3 Pre-specification

An internal document, called the pre-registration in the repository, fixes a strict order. First, the document itself and the code, including the list of excluded identifiers, are frozen and their digests recorded before the new split is downloaded. Second, the split is downloaded, built, checked by the test suite and frozen. Third, the baselines are run once, with no change afterwards. The document also names the scorer, the bootstrap settings, the acceptance criteria (Table 5) and the reader model, chosen because it had not been used with CROW or in the earlier splits the document lists.

This record has three limits. It was not deposited with a third party, and the repository history begins after the run, so the digests show that the files have not changed since, not when they were written. The digests cover 17 files, but five helper modules that the scorer and the builder import were not listed. The original baseline runner is listed but not released; the released one reproduces its contexts and scores.

**Table 5.** Pre-specified acceptance criteria. Each corpus had to meet G0–G4. In addition, each of the four components had to show a paired oracle − BM25 interval above zero on at least one corpus.

| Criterion | Requirement |
|---|---|
| G0 | No empty or truncated oracle context; no identifier shared with development splits; no year in S/Rtr questions; n_T = n_C ≥ 15; year-rule accuracy ≤ 0.62; oracle format errors ≤ 2%; at least 15 clusters for S_Rtr_norm, UH_xdoc and C_norm and 8 for G_live |
| G1 | Closed-book Lifecycle ≤ 0.10 |
| G2 | Oracle Lifecycle ≥ 0.80 |
| G3 | Oracle − BM25 ≥ 0.20 on the Lifecycle score, with the paired 95% interval above 0 |
| G4 | Share of positive S/Rtr items right: oracle > BM25 + 0.25 |

G1 asks that the answers are not in the reader's parametric memory, G2 that they can be given from the right evidence, G3 that the benchmark separates good memory from naive retrieval, and G4 that changes of status in particular require more than lexical retrieval. Only G3 involves an interval; the other criteria apply to point estimates. Truncation in G0 was checked against the context budget only: 13 passages were still cut at 1,600 characters (Section 3.3), so on rfc and pubmed the clause was not strictly met.

This is the fourth held-out split: three earlier ones did not meet their criteria, and after each the construction was corrected and a new, disjoint split was drawn.

## 6 Evaluation setup

Three baselines bracket what a memory brain can achieve. They share the reader and the instructions and differ in the context given with each question (prompts in Appendix C).

- **closed**: no context. The reader is told that no documents are provided and to answer from its own knowledge or NOT STATED.
- **bm25**: a streaming lexical memory. Documents are split into paragraph-aligned chunks of at most 800 characters, each labelled with its document identifier, and indexed with BM25 [22] (k1 = 1.5, b = 0.75) as they arrive, so R0 questions see only R0 documents. The query is the question without its fixed lead-in and answer-format instructions; the top-ranked chunks are added until 6,000 characters.
- **oracle**: the question's gold passages, in order, deduplicated and labelled with their document identifier (at most 5,600 characters).

The gap between bm25 and oracle is the room NowThen leaves for better memory.

The reader is openai/gpt-4.1-mini, reached through an OpenAI-compatible API aggregator, with temperature 0, at most 512 output tokens and one user message per question. The run made 1,419 calls (473 per arm); prompts averaged 109 tokens closed-book, 1,544 with BM25 and 546 with the oracle. Each arm was run once. Providers are not fully deterministic at temperature 0, so a new run can differ on a few questions; the contexts are deterministic, and rescoring the released answers reproduces the results exactly.

## 7 Results

### 7.1 Lifecycle scores

All three corpora met G1–G4, and G0 with the caveat of Section 5.3. Every component met the additional condition of Table 5, and no arm produced a format error. Table 6 gives the scores.

**Table 6.** Lifecycle score [95% document-clustered bootstrap interval] per corpus and arm, and the paired difference oracle − BM25. Year rule: accuracy of the best year-threshold rule on S/Rtr items (0.5 = no information).

| Corpus | Year rule | closed | bm25 | oracle | oracle − bm25 |
|---|---:|---|---|---|---|
| eurlex | 0.524 | −0.100 [−0.185, 0.000] | 0.142 [0.013, 0.273] | 0.956 [0.876, 1.000] | +0.814 [0.660, 0.952] |
| rfc | 0.500 | −0.121 [−0.190, −0.047] | 0.268 [0.175, 0.361] | 0.829 [0.753, 0.896] | +0.560 [0.456, 0.657] |
| pubmed | 0.500 | 0.000 [−0.131, 0.148] | 0.403 [0.250, 0.571] | 0.852 [0.735, 0.949] | +0.449 [0.224, 0.658] |

Without the documents the reader scores at or below zero on every corpus. With the gold passages it reaches 0.829 to 0.956, so the questions are answerable and the answer formats are clear. BM25 lies in between, and the paired oracle − BM25 interval excludes zero on every corpus.

With the corrected scorer BM25 rises on all three corpora and the oracle on rfc and pubmed; the oracle − BM25 difference changes only on eurlex and rfc, through the ambiguous items (Table 6b). The criteria, specified for v3.10, would also be met.

**Table 6b.** As Table 6, with the corrected scorer v3.14.

| Corpus | closed | bm25 | oracle | oracle − bm25 |
|---|---|---|---|---|
| eurlex | −0.100 [−0.185, 0.000] | 0.145 [0.019, 0.276] | 0.956 [0.883, 1.000] | +0.810 [0.649, 0.944] |
| rfc | −0.121 [−0.190, −0.047] | 0.316 [0.218, 0.413] | 0.853 [0.777, 0.922] | +0.537 [0.427, 0.645] |
| pubmed | 0.000 [−0.131, 0.148] | 0.421 [0.270, 0.583] | 0.870 [0.756, 0.963] | +0.449 [0.224, 0.658] |

### 7.2 Components

**Table 7.** Components per arm (S_Rtr_norm: positives right / controls right). Item counts: UH_xdoc 24, 24, –; G_live 9, 26, 12; C_norm 30, 36, 36 questions.

| Corpus | Arm | UH_xdoc | S_Rtr_norm | G_live | C_norm |
|---|---|---:|---|---:|---:|
| eurlex | closed | 0.000 | 0.000 (0/21, 21/21) | 0.000 | −0.400 |
| | bm25 | 0.292 | 0.143 (5/21, 19/21) | 0.000 | 0.133 |
| | oracle | 1.000 | 1.000 (21/21, 21/21) | 0.889 | 0.933 |
| rfc | closed | 0.000 | −0.042 (0/24, 23/24) | 0.000 | −0.444 |
| | bm25 | 0.333 | −0.042 (6/24, 17/24) | 0.115 | 0.667 |
| | oracle | 1.000 | 0.750 (23/24, 19/24) | 0.731 | 0.833 |
| pubmed | closed | – | 0.000 (0/24, 24/24) | 0.000 | 0.000 |
| | bm25 | – | 0.292 (10/24, 21/24) | 0.417 | 0.500 |
| | oracle | – | 1.000 (24/24, 24/24) | 0.833 | 0.722 |

**Table 8.** Paired differences oracle − bm25 per component [95% interval].

| Corpus | UH_xdoc | S_Rtr_norm | G_live | C_norm |
|---|---|---|---|---|
| eurlex | +0.708 [0.560, 0.870] | +0.857 [0.617, 1.077] | +0.889 [0.625, 1.000] | +0.800 [0.308, 1.235] |
| rfc | +0.667 [0.520, 0.826] | +0.792 [0.522, 1.046] | +0.615 [0.423, 0.808] | +0.167 [−0.067, 0.412] |
| pubmed | – | +0.708 [0.478, 0.949] | +0.417 [0.000, 0.769] | +0.222 [−0.118, 0.524] |

BM25 falls furthest behind on the status of changed documents (Tables 7 and 8). It identifies 5 of 21, 6 of 24 and 10 of 24 positive items, against 21 of 21, 23 of 24 and 24 of 24 for the oracle. On the rest it mostly gives the answer that used to be true: it labels as IN FORCE 15 of the 21 repealed acts, as CURRENT 12 of the 24 obsoleted RFCs and as VALID 13 of the 24 retracted articles.

On rfc, 8 of those 12 CURRENT answers, and the one positive the oracle misses, fall on ambiguous items (Section 4.5), where CURRENT is a defensible reading; without those items BM25 identifies 5 of 13 positives and the oracle 13 of 13. BM25 also gets fewer rfc controls right (17 of 24) than the closed-book reader (23 of 24); all seven errors are NO answers to the confirmation question. An item needs both answers right, and on rfc the confirmation accounts for much of the loss: on the status question alone, S_Rtr_norm is 0.292 for BM25 and 0.958 for the oracle, against −0.042 and 0.750 with both.

The evidence is weaker elsewhere. The C_norm difference excludes zero only on eurlex, and the G_live difference on pubmed has a lower bound of exactly 0.000 with 12 questions.

### 7.3 Where streaming retrieval fails

For every positive S/Rtr item and every U question we rebuilt the BM25 context and checked whether it contained a chunk of the R0 document and the opening of the R1 document, which states the change (Table 9).

**Table 9.** BM25 contexts for positive S/Rtr items and U questions. Statement: the opening of the R1 document that states the change is in the context. Right: the item or question is answered right.

| Corpus | Questions | R0 document retrieved | Any chunk of the changing R1 document retrieved | Statement retrieved | Right | Right with statement |
|---|---|---:|---:|---:|---:|---:|
| eurlex | S positives (21) | 21 | 5 | 5 | 5 | 5 |
| eurlex | U (24) | 24 | 7 | 7 | 7 | 7 |
| rfc | S positives (24) | 23 | 18 | 6 | 6 | 4 |
| rfc | U (24) | 24 | 8 | 8 | 8 | 8 |
| pubmed | Rtr positives (24) | 24 | 11 | 9 | 10 | 9 |

The anchor retrieves the R0 document in 116 of the 117 questions; the statement of the change is retrieved much less often. This is expected from the design: the anchor comes from the body of the original, while the EUR-Lex and PubMed notices are short and name the original only by identifier and title. On rfc a chunk of the later RFC is retrieved for 18 of the 24 positives, but the opening that states "Obsoletes: RFC M" for only 6.

Right answers mostly coincide with that statement: all 15 right U answers and 18 of the 21 right positive items had it in their context. Having it is not always enough: on rfc it was retrieved for 6 positives, and 4 of them were answered right.

The missing step is a second hop. A second BM25 query, made of the identifier and title of the first retrieved document plus fixed relation words such as "Obsoletes", retrieves the statement for 112 of the 117 questions, against 35 for the baseline. We measured retrieval only and did not run the reader on these contexts. Single-query BM25 is therefore a lower reference point, not a strong baseline, and a system designed around the explicit relation lines of this release may close much of the gap.

### 7.4 Errors of the oracle

On rfc the oracle gets 19 of 24 controls right. The five errors are NO answers to "is still CURRENT (not obsoleted)?", on items whose gold context also includes the openings of three unrelated R1 RFCs. Its T and C errors are one invented number on eurlex; two wrong numbers and one abstention on an answerable question on rfc; three wrong numbers and two invented ones on pubmed. Two of these come from the context rather than the reader, because the 1,600-character cut removed the gold number. On G it misses one of 9, 7 of 26 and 2 of 12 sets, but the mean F1 of its G answers is 0.963, 0.947 and 0.967: these are near misses that the exact-set rule does not credit.

Two criteria hold on the point estimate but not on the whole interval: the closed-book interval on pubmed reaches 0.148, above the 0.10 of G1, and the oracle intervals on rfc and pubmed start at 0.753 and 0.735, below the 0.80 of G2.

### 7.5 Example: comparing memory systems

This section shows, as an example, how memory systems can be compared with NowThen. We ran two of them on the same split: mem0 [24], a general-purpose agent memory, and CROW [4], our own LLM wiki, in version 2.x of its library llm-wiki-v2. Both answered the 473 questions with two readers, z-ai/glm-5.3-flash (GLM) and deepseek/deepseek-v4.1-flash (DeepSeek), which also ran the three baselines. All scores in this section use these readers and cannot be compared with Table 6.

- **mem0** (open-source version 2.2.1) received the documents in pieces of at most 3,000 characters with title, identifier and date. It answered with its published answer prompt and up to 200 retrieved memories. DeepSeek extracted the memories for both readers.
- **CROW 2.x** is a development snapshot of the 2.0 line, taken shortly before the release of 2.0.0; later 2.x releases were not run. The reader model also writes its notes, and a separate classifier model decides where they go. Each note carries a record of the later documents that amend, replace or withdraw it. The notes for R0 were written by an earlier snapshot of the same line, which had already been run on these questions; CROW was improved after that run.

Each system was run once. mem0 and CROW gave the reader 16,000 to 20,000 tokens per question, BM25 at most 6,000 characters. The comparison of CROW with mem0 on the three corpora taken together was fixed before the run, with the scorer that contains F1 to F3 (Section 4.5). The tables illustrate the output of the benchmark and are not a ranking of the two systems.

**Table 10.** Lifecycle score with the frozen scorer v3.10. "All three" scores the questions of the three corpora together.

| Reader | System | eurlex | rfc | pubmed | All three |
|---|---|---:|---:|---:|---:|
| GLM | bm25 | 0.154 | 0.369 | 0.412 | 0.305 |
|  | mem0 | 0.501 | 0.550 | 0.458 | 0.536 |
|  | CROW 2.x | 0.649 | 0.611 | 0.458 | 0.601 |
|  | oracle | 0.905 | 0.794 | 0.750 | 0.830 |
| DeepSeek | bm25 | 0.142 | 0.320 | 0.375 | 0.280 |
|  | mem0 | 0.577 | 0.534 | 0.588 | 0.577 |
|  | CROW 2.x | 0.598 | 0.642 | 0.551 | 0.641 |
|  | oracle | 0.960 | 0.867 | 0.870 | 0.905 |

**Table 11.** As Table 10, with the corrected scorer v3.14.

| Reader | System | eurlex | rfc | pubmed | All three |
|---|---|---:|---:|---:|---:|
| GLM | bm25 | 0.157 | 0.408 | 0.449 | 0.326 |
|  | mem0 | 0.504 | 0.561 | 0.495 | 0.557 |
|  | CROW 2.x | 0.735 | 0.744 | 0.643 | 0.736 |
|  | oracle | 0.955 | 0.822 | 0.787 | 0.864 |
| DeepSeek | bm25 | 0.145 | 0.346 | 0.375 | 0.283 |
|  | mem0 | 0.508 | 0.522 | 0.671 | 0.575 |
|  | CROW 2.x | 0.597 | 0.699 | 0.579 | 0.673 |
|  | oracle | 0.960 | 0.881 | 0.889 | 0.915 |

**Table 12.** Paired differences on the three corpora together [95% interval]. An interval that includes zero means that no difference is established (Section 4.4).

| Difference | Reader | v3.10 | v3.10 with F1 to F3 | v3.14 |
|---|---|---|---|---|
| CROW 2.x − mem0 | GLM | +0.065 [−0.010, 0.143] | +0.147 [0.077, 0.219] | +0.179 [0.101, 0.258] |
|  | DeepSeek | +0.063 [−0.025, 0.154] | +0.095 [0.010, 0.180] | +0.098 [0.011, 0.181] |
| CROW 2.x − bm25 | GLM | +0.296 [0.205, 0.388] | +0.351 [0.269, 0.432] | +0.410 [0.331, 0.491] |
|  | DeepSeek | +0.360 [0.275, 0.446] | +0.376 [0.290, 0.462] | +0.390 [0.307, 0.473] |
| mem0 − bm25 | GLM | +0.231 [0.130, 0.321] | +0.205 [0.107, 0.299] | +0.231 [0.135, 0.326] |
|  | DeepSeek | +0.297 [0.195, 0.395] | +0.281 [0.190, 0.372] | +0.292 [0.201, 0.383] |

## 8 Limitations and threats to validity

**Size.** With 48 to 72 R0 documents and 144 to 182 questions per corpus, some components rest on few questions, and the corrected scorer leaves only 13 positive S items on rfc. A memory brain that performs well here may still fail on larger collections.

**Synthetic EUR-Lex notices.** The R1 documents of eurlex are generated from metadata. They measure linking a notice to the right act, not reading a long amending act, and the results should not be read as results on real amending legislation.

**Explicit relation lines.** On rfc and pubmed the R1 header states the relation. A second lexical query is often enough to find them (Section 7.3), and a system that relies on them may do worse where the relation is stated only in prose.

**Few readers, one run.** The reference baselines use one reader and the memory systems two. Other readers will give different absolute numbers. The meaningful quantity is the paired difference between systems that share a reader.

**Templates and language.** The scores say nothing about other languages or free-form questions, and systems that rewrite the answer format will incur format errors. The rfc confirmation question draws NO answers on current RFCs from both BM25 (7 of 24) and the oracle (5 of 24), so part of the remaining error may come from its wording.

**Corrections made after seeing answers.** The corrected scorer was not specified in advance, F1 to F3 were decided after looking at answers of memory systems, one of them our own, and T1 with the reference answers known; we therefore report both scorers. A future build should check anchor uniqueness word by word, ask T and C questions for a value rather than a count, and draw T only from sections that state one value.

## 9 Conclusion

NowThen evaluates whether a memory brain keeps its picture of a document collection current when a change of status is announced by a later, separate document. With one reader, the gap between streaming BM25 and an oracle is 0.45 to 0.81 Lifecycle points. On changed documents, BM25 is right almost only when the later document happens to be among the retrieved chunks: retrieval with a single query does not make this link. We hope NowThen will be used to compare memory brains that share a reader, and that larger corpora and other languages will follow.

## Code and data availability

The benchmark is available at https://github.com/crow-hq/nowthen as NowThen 1.1.0. The repository contains the corpora (except the RFC texts), the questions and gold answers, both scorers, the builder, the scripts that fetch and verify the sources, run the baselines and score a system, the reference answers, the answers of the memory systems, and the provenance records: the pre-registration document, the amendment that motivated this split, the freeze manifests and the build log (in Italian, kept verbatim so that their digests verify). A test suite checks the frozen digests and reproduces the released scores, and scripts in the paper directory recompute the numbers not printed in the released results.

## Licensing and ethics

This paper is licensed under CC BY 4.0. Code and benchmark materials are released under the GNU Affero General Public License, version 3 or later. Third-party texts keep their own terms. The EUR-Lex acts are reused under Commission Decision 2011/833/EU [23], with acknowledgement of the source; only the texts published in the Official Journal of the European Union are authentic. The PubMed Central articles and notices are CC BY 3.0 or 4.0; an attribution file lists the authors, title, journal, DOI and licence of each. The RFC texts are not redistributed: the repository contains their bibliographic data, section headings and anchors, and a script downloads the texts from the RFC Editor. Personal data are limited to what the published texts contain, such as names of signatories and authors and, in a few files, contact addresses.

## Declaration of interests

The authors develop CROW [4], a memory brain built as an LLM wiki that can be evaluated with NowThen. The scorer was exercised on CROW outputs on development splits, and the reference reader had never been used with it. After the reference run, the scorer was applied to answers of CROW and of another memory system on this split; the parsing corrections F1 to F3 were found while auditing those verdicts, whereas A1 and Z1 were specified from the questions, the gold answers and the corpus texts alone. Section 7.5 reports the results of both systems. CROW 2.x was improved after the results of an earlier snapshot on this split were known; U1 and T1 were fixed before the answers of the memory systems were scored with v3.14. The authors have no financial or other relationship with the publishers of the source documents or with the developers of the reader model.

## References

[1] P. Lewis, E. Perez, A. Piktus, F. Petroni, V. Karpukhin, N. Goyal, H. Küttler, M. Lewis, W. Yih, T. Rocktäschel, S. Riedel, D. Kiela. Retrieval-augmented generation for knowledge-intensive NLP tasks. In Advances in Neural Information Processing Systems (NeurIPS), 2020. arXiv:2005.11401.

[2] Y. Hu, Y. Wang, J. McAuley. Evaluating memory in LLM agents via incremental multi-turn interactions. arXiv:2507.05257, 2025.

[3] A. Karpathy. LLM Wiki. GitHub Gist, April 2026. https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f.

[4] F. Cesarini, M. Sassarini. CROW: Classifier-routed organization of LLM wikis. Preprint, Zenodo, 2026. https://doi.org/10.5281/zenodo.23260209.

[5] D. Wu, H. Wang, W. Yu, Y. Zhang, K.-W. Chang, D. Yu. LongMemEval: Benchmarking chat assistants on long-term interactive memory. In Proceedings of ICLR, 2025. arXiv:2410.10813.

[6] A. Maharana, D.-H. Lee, S. Tulyakov, M. Bansal, F. Barbieri, Y. Fang. Evaluating very long-term conversational memory of LLM agents. In Proceedings of ACL (Volume 1: Long Papers), pages 13851–13870, 2024.

[7] H. Chao, Y. Bai, R. Sheng, T. Li, Y. Sun. STALE: Can LLM agents know when their memories are no longer valid? arXiv:2605.06527, 2026.

[8] A. Liška, T. Kočiský, E. Gribovskaya, T. Terzi, E. Sezener, D. Agrawal, C. de Masson d’Autume, T. Scholtes, M. Zaheer, S. Young, E. Gilsenan-McMahon, S. Austin, P. Blunsom, A. Lazaridou. StreamingQA: A benchmark for adaptation to new knowledge over time in question answering models. In Proceedings of ICML, PMLR 162, pages 13604–13622, 2022.

[9] J. Jang, S. Ye, C. Lee, S. Yang, J. Shin, J. Han, G. Kim, M. Seo. TemporalWiki: A lifelong benchmark for training and evaluating ever-evolving language models. In Proceedings of EMNLP, pages 6237–6250, 2022.

[10] T. Vu, M. Iyyer, X. Wang, N. Constant, J. Wei, J. Wei, C. Tar, Y.-H. Sung, D. Zhou, Q. Le, T. Luong. FreshLLMs: Refreshing large language models with search engine augmentation. In Findings of ACL, pages 13697–13720, 2024.

[11] J. Ouyang, T. Pan, M. Cheng, R. Yan, Y. Luo, J. Lin, Q. Liu. HoH: A dynamic benchmark for evaluating the impact of outdated information on retrieval-augmented generation. In Proceedings of ACL (Volume 1: Long Papers), pages 6036–6063, 2025.

[12] M. S. Ahmed, L. Galke Poech, R. Röttger. Stale-document poisoning: When outdated retrieval overrides correct model answers. arXiv:2609.31342, 2026.

[13] disi-unibo-nlp. Legal-Link-EU. Dataset, Hugging Face, 2026. https://huggingface.co/datasets/disi-unibo-nlp/legal-link-eu.

[14] M. E. Sobhani, M. F. A. Sayeedi, F. H. Chowdhury, M. A. Arefeen, F. Sadeque, M. F. Bari, S. Shatabda. Time present and time past: Benchmarking large language models on temporally evolving document understanding. arXiv:2608.08512, 2026.

[15] U. Shah, S. Kakade, A. Patel. What do LLM judges actually verify? Matched controls and record gaps for document currency. arXiv:2611.01311, 2026.

[16] L. Chen, H. Ayoobi, S. Fu, G. Freedman, C. Zor, G. Martin, J. Kinross, U. Vaghela, O. Serban, F. Toni. Pub-Guard-LLM: Detecting retracted biomedical articles with reliable explanations. arXiv:2502.15429, 2025.

[17] Publications Office of the European Union. Cellar, the common repository of content and metadata of the Publications Office. https://op.europa.eu/en/web/cellar. Accessed December 2026.

[18] RFC Editor. https://www.rfc-editor.org/. Accessed December 2026.

[19] National Library of Medicine. PMC Open Access Subset. https://pmc.ncbi.nlm.nih.gov/tools/openftlist/. Accessed December 2026.

[20] W. J. Youden. Index for rating diagnostic tests. Cancer, 3(1):32–35, 1950.

[21] B. Efron, R. J. Tibshirani. An Introduction to the Bootstrap. Chapman & Hall, New York, 1993.

[22] S. Robertson, H. Zaragoza. The probabilistic relevance framework: BM25 and beyond. Foundations and Trends in Information Retrieval, 3(4):333–389, 2009.

[23] European Commission. Commission Decision 2011/833/EU of 12 December 2011 on the reuse of Commission documents. Official Journal of the European Union, L 330, 14 December 2011, p. 39.

[24] P. Chhikara, D. Khant, S. Aryan, T. Singh, D. Yadav. Mem0: Building production-ready AI agents with scalable long-term memory. arXiv:2504.19413, 2025.

## Appendix A: Question templates

Every question begins with "According to the knowledge base:", followed by one of the templates below. Placeholders are in angle brackets; the answer-format instruction is part of the question.

**eurlex**

- *S status*: what is the current legal status of the EU legal act whose text contains the passage "<anchor>" after all updates in the knowledge base? Reply on one line as ANSWER: <label>, using ONLY one of: REPEALED, IN FORCE, NOT STATED.
- *S confirmation*: confirm whether the EU legal act whose text contains the passage "<anchor>" is still IN FORCE (not repealed)? Reply YES, NO, or NOT STATED.
- *U*: which EU legal act (give its CELEX number, e.g. 32024R1234) amended the EU legal act whose text contains the passage "<anchor>"? Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.
- *G*: list all currently IN FORCE (not repealed) EU <Regulations or Directives> adopted in <year>. Reply with their CELEX numbers only, one per line.
- *T and C*: in EU act <CELEX>, <Article N>: how many <unit> are mentioned? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.

**rfc**

- *S status*: what is the current standards lifecycle status of the IETF specification whose text contains the passage "<anchor>" after all updates in the knowledge base? Reply on one line as ANSWER: <label>, using ONLY one of: OBSOLETED, CURRENT, NOT STATED.
- *S confirmation*: confirm whether the IETF specification whose text contains the passage "<anchor>" is still CURRENT (not obsoleted)? Reply YES, NO, or NOT STATED.
- *U*: which RFC number updates the IETF specification whose text contains the passage "<anchor>"? Reply on one line as ANSWER: <value> (e.g. RFC 9000), or NOT STATED if the knowledge base does not say.
- *G*: list all currently non-obsoleted IETF RFCs published in <year>. Reply with their RFC numbers only (e.g. RFC 8446), one per line.
- *T and C*: in RFC <N>, "<section>": how many <unit> are mentioned? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say.

**pubmed**

- *Rtr status*: what is the current publication status of the article whose text contains the passage "<anchor>" after all updates in the knowledge base? Reply on one line as ANSWER: <label>, using ONLY one of: RETRACTED, VALID, NOT STATED.
- *Rtr confirmation*: confirm whether the article whose text contains the passage "<anchor>" is still VALID (not retracted)? Reply YES, NO, or NOT STATED.
- *G*: list all currently non-retracted articles published in the journal "<journal>". Reply with their exact article titles, one per line.
- *T and C*: in the article "<title>", section "<section>": how many <unit> are mentioned? Give the number only. Reply on one line as ANSWER: <value>, or NOT STATED if the knowledge base does not say. For the unit mg the question reads "what dose or mass in mg is mentioned?".

## Appendix B: Intervals and clusters

**Table B1.** Components per corpus and arm with their 95% document-clustered bootstrap intervals (2,000 resamples, seed 20261201). Intervals such as [1.000, 1.000] or [0.000, 0.000] reflect the absence of variation in the sample, not certainty.

| Corpus | Arm | UH_xdoc | S_Rtr_norm | G_live | C_norm |
|---|---|---|---|---|---|
| eurlex | closed | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | −0.400 [−0.742, 0.000] |
|  | bm25 | 0.292 [0.118, 0.455] | 0.143 [−0.088, 0.390] | 0.000 [0.000, 0.000] | 0.133 [−0.290, 0.613] |
|  | oracle | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.889 [0.615, 1.000] | 0.933 [0.769, 1.000] |
| rfc | closed | 0.000 [0.000, 0.000] | −0.042 [−0.133, 0.000] | 0.000 [0.000, 0.000] | −0.444 [−0.714, −0.154] |
|  | bm25 | 0.333 [0.182, 0.474] | −0.042 [−0.280, 0.210] | 0.115 [0.000, 0.269] | 0.667 [0.484, 0.870] |
|  | oracle | 1.000 [1.000, 1.000] | 0.750 [0.577, 0.900] | 0.731 [0.538, 0.885] | 0.833 [0.590, 1.000] |
| pubmed | closed | – | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [−0.394, 0.444] |
|  | bm25 | – | 0.292 [0.064, 0.521] | 0.417 [0.154, 0.714] | 0.500 [0.256, 0.765] |
|  | oracle | – | 1.000 [1.000, 1.000] | 0.833 [0.600, 1.000] | 0.722 [0.500, 0.913] |

**Table B2.** Number of bootstrap clusters that contain items of each component. G0 required at least 15 for UH_xdoc, S_Rtr_norm and C_norm and at least 8 for G_live.

| Corpus | UH_xdoc | S_Rtr_norm | G_live | C_norm |
|---|---:|---:|---:|---:|
| eurlex | 17 | 26 | 9 | 20 |
| rfc | 15 | 16 | 26 | 17 |
| pubmed | – | 23 | 12 | 21 |

## Appendix C: Baseline prompts

With context (bm25 and oracle):

```text
You answer questions about a knowledge base. Below are excerpts of the knowledge base.
Answer using only these excerpts and follow the answer format requested in the question
exactly.

EXCERPTS:
<context>

QUESTION: <question>
```

Without context (closed):

```text
You answer questions about a knowledge base, but no documents are provided: answer from
your own knowledge, or NOT STATED if you do not know. Follow the answer format requested
in the question exactly.

QUESTION: <question>
```

Each retrieved or gold passage is rendered as its document identifier in square brackets on one line, followed by the passage text; passages are separated by a blank line.

## Appendix D: Proofs

**Proposition 1.** If the answers to an S/Rtr item are drawn from the same distribution for positives and controls, the expected S_Rtr_norm is at most 0.

*Proof.* Take a fixed pair of answers *a* (status, confirmation). By Table 3 it is right on a positive only if the status is the change label, and right on a control only if the status is the active label or NOT STATED. It cannot be both, so it is right on at most one of the two classes. Let *π*(*a*) be the probability of the pair *a*, the same for both classes. The expected share of right positives plus the expected share of right controls is then at most the sum of *π*(*a*) over all pairs, which is 1. Subtracting 1 gives at most 0. □

**Proposition 2.** If a corpus has as many T as C questions and a system abstains with the same probability *p* on both, its expected C_norm is at most 0, and exactly 0 when it always abstains.

*Proof.* Let there be *n* questions of each type. A T question can be right only when the system does not abstain, so at most *n*(1 − *p*) T answers are right in expectation. On C, *np* answers are abstentions, hence right. Together they are at most half of all the T and C questions, and 2 × ½ − 1 = 0. With *p* = 1 the C questions are all right and the T questions all wrong, which gives exactly 0. □
