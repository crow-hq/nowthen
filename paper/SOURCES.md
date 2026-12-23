# Sources of the numbers in the NowThen paper

Every number in `nowthen-paper.md` comes from one of the files below. Paths are relative to the repository root.
Abbreviations:

- **RJ** = `results/gpt-4.1-mini/results.json` (scores, intervals, paired differences, criteria, usage); **RM** = `results/gpt-4.1-mini/REPORT.md` (the same, rounded).
- **RJ13** = `results/gpt-4.1-mini/results-v3.14.json` and `REPORT-v3.14.md`: the same with the corrected scorer v3.14 (`scripts/score_v314.py`).
- **PN** = `paper/analysis/paper_numbers.json`, written by `python paper/analysis/paper_numbers.py` from the corpus builds, the reference answers and the two scorers. Its keys `stats`, `constant_responders`, `bm25_evidence` and `v3.14` are per corpus, under `corpora.<corpus>`; `usage` and `dev_exclude_counts` are top level.
- **RB** = `paper/analysis/robustness.json`, written by `python paper/analysis/robustness.py`.
- **ANS** = `results/gpt-4.1-mini/<arm>/<corpus>.jsonl` (per-question answers of the reference run).
- **B** = the corpus builds: `heldout-eurlex/v310_heldout/build/`, `corpus3-ietf-rfc/v310_heldout/build/`, `corpus4-pubmed/v310_heldout/build/` (`events.json`, `questions.jsonl`, `gold.jsonl`, `report_v37.json`).
- **PROV** = `provenance/v3.10/` (`PREREG-V310-PRODUCTION.md` and `.sha256`, `EMENDAMENTO-V310.md`, `FREEZE-V310-CODE.sha256`, `FREEZE-V310-HELDOUT.sha256`, `BUILD-DETERMINISM-V310-HELDOUT.log`).
- **DOCS** = `docs/benchmark.md`, `docs/construction.md`, `docs/baselines.md`, `docs/evaluation.md`, `docs/reproducibility.md`, `NOTICE`.

## Abstract and Introduction

| Number or claim | Source |
|---|---|
| 312 documents (72+48, 72+48, 48+24) | PN `corpora.*.stats.documents`; B `events.json` |
| 473 questions (147, 182, 144) | PN `stats.questions`; B `report_v37.json` `questions_total` |
| Closed −0.100, −0.121, 0.000; BM25 0.142, 0.268, 0.403; oracle 0.956, 0.829, 0.852 | RJ `corpora.*.scored.*.axis.value`; RM |
| Oracle − BM25 positive on every corpus (paired interval above 0) | RJ `paired_oracle_minus_bm25.axis.ci95` |
| BM25 right on changed documents mostly when the change statement is retrieved | PN `bm25_evidence` (Table 9) |
| 48 to 72 R0 documents per corpus | PN `stats.documents.R0` |
| 12 items with an anchor also in a second document; corrected scorer (Table 6b): BM25 0.145, 0.316, 0.421, oracle 0.956, 0.853, 0.870 | PN `v3.14.excluded_items`, `v3.14.verdicts_changed_on_kept_rows`; RJ13 `corpora.*.scored.*.axis.value` |

## Section 3 (benchmark)

| Number or claim | Source |
|---|---|
| Table 1: R0/R1 composition (24/24/24, 24/24) | DOCS `benchmark.md` (Corpora); B `gold.jsonl` `status_kind` |
| Table 1: adoption/publication years 2009–2020, 1998–2019, 2015–2025 | PN `stats.date_range.R0` |
| Table 1: median R0 characters 13,801; 42,579; 30,363 | PN `stats.characters.R0.median` |
| EUR-Lex texts cut at the last line break before 45,000 characters | `build_v310_heldout.py` (EUR-Lex builder: `if len(full) > 45000`) |
| RFC texts capped at 55,000 characters; filters | DOCS `construction.md` |
| All 72 PubMed documents CC BY 3.0 or 4.0 | DOCS `construction.md`, `NOTICE`; `corpus4-pubmed/v310_heldout/manifest_v310_heldout.json` |
| Table 2 counts (42/48/48 items; U 24/24; G 9/26/12; T = C 15/18/18) | PN `stats.questions_by_phase_task`, `stats.S_items_by_kind`; RJ `n_items` |
| Anchors 7 to 10 words, 38 to 89 characters, no year | PN `stats.anchors` (38–84, 38–67, 39–89); rules in `v37_common.py` (`_YEAR_RX`, anchor extraction) |
| 21 and 21 items on eurlex (three documents per group without anchor) | PN `stats.S_items_by_kind`; `build_v310_heldout.py` (S items skip documents without anchor) |
| U answers pairwise distinct; G gold sets pairwise distinct | PN `stats.U_distinct_gold_ids`, `stats.G_distinct_gold_sets` |
| G live-set sizes 1–5 (eurlex), 1–8 (rfc), 2 (pubmed) | PN `stats.G_live_per_question_min_max`; rules in DOCS `construction.md` |
| Unit families; T/C candidate rules; 320 characters | DOCS `construction.md`; `build_v310_heldout.py` |
| Gold passages; oracle context ≤ 5,600 characters | DOCS `construction.md`; G0 in RJ `criteria` |
| Passages cut at 1,600 characters: 13 (8 rfc, 5 pubmed); gold number after the cut on rfc T-en-018 and pubmed T-en-002 | `scripts/nowthen_common.py` `oracle_context`; PN `oracle_passage_cut` |
| 3 of 24 rfc U answers also cited in an R0 text (one in the asked document) | PN `u_ids_cited_in_r0` |
| C sections at least 300 characters (320 on rfc) | `build_v310_heldout.py` (`len(seg) >= 300` / `>= 320`) |
| Anchor choice among up to 25 candidates from the first 40 paragraphs | `v37_common.py` (`extract_clean_body_anchors`) |
| Question templates (Appendix A) | B `questions.jsonl` |
| Anchors unique character for character; 12 also occur word for word in a second document | PN `v3.14.excluded_items.*.verbatim_elsewhere` (empty for all 12) and `v3.14.excluded_items` |

## Section 4 (scoring)

| Number or claim | Source |
|---|---|
| Parsing rules, citation stripping, thousands separators | DOCS `evaluation.md`; `score_brain35.py`, `score_brain34.py`, `score_brain33.py` |
| Table 3 (answers counted right) | DOCS `benchmark.md`; `score_brain33.py` `classify_v33` |
| Component definitions; Lifecycle = mean of components present | DOCS `benchmark.md`; `score_brain33.py` `score_row_v33` |
| Proposition 1 and 2 | Proofs in Appendix D of the paper; checked numerically in PN `constant_responders` |
| 24 C and 7 T questions: C_norm 0.548 | Computed from the formula of Section 4.2 |
| Template-constant bounds 0.038, 0.020, 0.028 | Computed from n_U = 24 and n_G = 9, 26, 12 (PN `stats`) |
| Single-string constants: 0 for NOT STATED, −0.5 / −0.667 for nine others; template policies 0 | PN `constant_responders` |
| Year rule 0.524, 0.500, 0.500 | RJ `year_only_baseline.best_acc`; B `report_v37.json` |
| No year in S/Rtr questions | PN `stats.S_questions_with_year` = 0 |
| U lists: Lifecycle 0.250 with v3.10 (Section 4.5) | RB `*.v3.10.u_list` (0 with v3.14) |
| Change-blind reader 0.361, 0.346, 0.333; means without C_norm (Section 4.2) | RB `*.v3.10.change_blind`, `*.v3.10.without_c_norm` |
| Clusters 43, 26, 23 | PN `stats.clusters_all_items` |
| 2,000 resamples, seed 20261201, percentile interval | `score_brain33.py` (`BOOT_DRAWS`, `BOOT_SEED`, `_pct`); `scripts/nowthen_common.py` `paired_diff_ci` |
| Section 4.5: rules F1, F2, F3, A1, Z1, U1, T1 and their examples | `scripts/score_v314.py`; `docs/scoring-corrections.md`; `tests/test_scorer_v314.py` |
| Section 4.5: 11 rfc and 1 eurlex A1 items, 23 questions; rfc positives 24 to 13, eurlex U 24 to 23 | PN `v3.14.excluded_items`, `v3.14.excluded_rows` (1, 22, 0); RJ13 `S_Rtr_norm.pos`, `UH_xdoc.n_items` |
| Section 4.5: Z1 on 48 of 51 C questions | PN `v3.14.z1_questions` (15, 18, 15) |
| Section 4.5: F1, F2, F3, Z1 and U1 change no verdict of the reference answers | PN `v3.14.verdicts_changed_on_kept_rows` (only T1: T-en-004 on rfc, T-en-011 on pubmed) |
| Section 4.5: constants with v3.14 (0; −0.667 to −0.25 with "ANSWER: 0"; template policies 0); bound 0.039 on eurlex | PN `v3.14.constant_responders`; (1/23 + 1/9)/4 |

## Section 5 (construction and controls)

| Number or claim | Source |
|---|---|
| Deterministic selection by SHA-256 of salt and identifier; filters | DOCS `construction.md`; `fetch_v310_heldout.py` |
| Two builds with identical trees | PROV `BUILD-DETERMINISM-V310-HELDOUT.log` |
| Sources of all three corpora downloaded again (December 2026); every rebuilt file matches its frozen digest | `python scripts/fetch_sources.py eurlex rfc pubmed` (prints "rebuild matches the frozen release" per corpus: eurlex 128 files, pubmed 80 files; rfc checked by the test below with the 120 RFC texts installed); `tests/test_release_integrity.py::test_frozen_files_are_byte_identical` |
| eurlex controls matched by act type and year, within two years when no same-year candidate is left (used once) | `fetch_v310_heldout.py` (offsets −1, 1, −2, 2); `heldout-eurlex/v310_heldout/manifest_v310_heldout.json` |
| 8–55 pages applies to R0 RFCs | `fetch_v310_heldout.py` |
| 1,740 CELEX, 490 RFC, 3,963 PMCIDs excluded | PN `dev_exclude_counts`; `DEV-EXCLUDE-IDS-V310.json` |
| Table 4 evidence values | RJ (year rule, closed-book), PN (constants), RJ `criteria.G0` |
| Five imported helper modules not listed in the freeze | `FREEZE-V310-CODE.sha256` against the imports of `score_brain35.py` and `build_v310_heldout.py` |
| Pre-registration order; 17 files frozen before download; 362 after build | PROV `PREREG-V310-PRODUCTION.md` (translated), `FREEZE-V310-CODE.sha256` (17 lines), `FREEZE-V310-HELDOUT.sha256` (362 lines) |
| Table 5 criteria G0–G4 and the global condition | PROV `PREREG-V310-PRODUCTION.md` section 3; `scripts/nowthen_common.py` `acceptance` |

## Sections 6 and 7 (setup and results)

| Number or claim | Source |
|---|---|
| Reader settings (temperature 0, 512 tokens), BM25 k1 = 1.5, b = 0.75, 800-character chunks, 6,000-character budget | `scripts/nowthen_common.py`; DOCS `baselines.md`; PROV pre-registration (model and settings) |
| 1,419 calls | RJ `usage` |
| Prompt tokens per call 109, 1,544, 546 | PN `usage` |
| Contexts rebuilt for all 1,419 questions; rescoring reproduces results | `tests/test_reference_results.py` |
| Table 6, Table 7, Table 8, Table B1, Table B2 | RJ `corpora.*.scored`, `paired_oracle_minus_bm25`, `n_clusters`; RM |
| Table 6b; G0–G4 and the component condition with v3.14 | RJ13 `corpora.*.scored.*.axis`, `paired_oracle_minus_bm25`, `criteria` |
| rfc: 8 of the 12 CURRENT answers of BM25 and the oracle's missed positive are A1 items; BM25 5 of 13, oracle 13 of 13 | PN `v3.14.reference_on_excluded` (bm25 `status_answers` CURRENT 8; oracle CURRENT 1, 10 of 11 items right); RJ13 `S_Rtr_norm.pos` |
| Closed-book answers NOT STATED to every status question on eurlex and pubmed | ANS `closed/eurlex.jsonl`, `closed/pubmed.jsonl` |
| BM25 labels IN FORCE 15/21, CURRENT 12/24, VALID 13/24 positives; seven NO confirmations on rfc controls | ANS `bm25/*.jsonl` with `gold.jsonl` `status_kind` |
| Table 9 | PN `bm25_evidence` |
| Oracle errors: 5 NO confirmations on rfc controls; T/C errors; G_live F1 0.963, 0.947, 0.967 | ANS `oracle/*.jsonl`; RJ `G_live_mean_f1` |
| Oracle intervals on rfc and pubmed start at 0.753 and 0.735 | RJ `corpora.*.scored.oracle.axis.ci95` |
| S_Rtr_norm on the status question alone, rfc: 0.292 and 0.958 | RB `rfc.v3.10.status_only` |
| Second BM25 query: statement retrieved for 112 of 117 questions, against 35 | RB `*.second_query` (45 + 44 + 23; 12 + 14 + 9) |
| All criteria met; component condition (UH_xdoc and G_live on eurlex and rfc, S_Rtr_norm on all, C_norm on eurlex) | RJ `criteria`, `paired_oracle_minus_bm25.*.gt0` |

## Back matter

| Claim | Source |
|---|---|
| Licences (AGPL-3.0-or-later; Decision 2011/833/EU; CC BY 3.0/4.0; RFC texts not redistributed) | `LICENSE`, `NOTICE` |
| Authors, DOI and licence of the PubMed Central texts | `corpus4-pubmed/ATTRIBUTION.md` |
| T questions whose section states several values (Sections 3.3 and 4.5) | Named sections of `T-en-004` and `T-en-015` (rfc) and `T-en-011` (pubmed) in B |
| Reader not used in earlier NowThen splits listed in the pre-registration nor with CROW | PROV `PREREG-V310-PRODUCTION.md` section 2 |
| Scorer exercised on CROW outputs during development | `score_brain35.py` module docstring |
| How the corrections of Section 4.5 were found | `docs/scoring-corrections.md` (Provenance) |

## Memory systems (Section 7.5)

| Claim | Source |
|---|---|
| Tables 10, 11 and 12 | `paper/analysis/memory_systems.json` (from `results/memory-systems/`; `tests/test_memory_systems.py` checks Tables 10 and 11) |
| Settings of the two systems, plan of the run, tokens per question | Records of the authors' runs, not released |

## References

Each reference was checked against its official page in December 2026: arXiv abstract pages for [2], [5], [7], [12], [14], [15], [16] (and [1], [8], [9] for titles and authors); ACL Anthology for [6], [9], [10], [11]; PMLR for [8]; the Hugging Face dataset page and API for [13]; the Zenodo record for [4]; the GitHub Gist page for [3]; the publisher's PDF front page for [22] (Foundations and Trends in IR 3(4):333–389, DOI 10.1561/1500000019); Crossref for [20]; a review in Psychometrika 63(1), 1998, for [21]; the Official Journal text in Cellar for [23]; the arXiv record for [24]; the service pages for [17], [18], [19].
