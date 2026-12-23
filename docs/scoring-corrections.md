<!-- Copyright 2026 Federico Cesarini, Marco Sassarini. SPDX-License-Identifier: AGPL-3.0-or-later. -->
# Scoring corrections (scorer v3.14)

The scorer frozen before the reference run, `score_brain35.py` (v3.10), stays unchanged: it is the scorer named in the
pre-registration and the one behind `results/gpt-4.1-mini/results.json` and the main tables of the paper. After the
reference run, applying it to the answers of memory systems showed verdicts that depended on the form of an answer rather than
on its content, and items with two defensible answers. `scripts/score_v314.py` is the frozen scorer with seven corrections.
It is the default of `scripts/score.py`; `--scorer v3.10` gives the frozen scorer alone.

Every correction applies to every system in the same way: no rule names a system or a corpus, and each one reads only the
answer, the question, the gold rows, `titles.json` and the corpus texts. `tests/test_scorer_v314.py` has tests for every
rule, with the v3.10 verdict next to the new one, and checks them on the released builds. The version labels follow the
internal sequence: v3.11 adds F1 to F3, v3.12 adds A1, v3.13 adds Z1, v3.14 adds U1 and T1.

## F1. G lists: identifiers outside the corpus, other spellings, exclusions

**Problem.** v3.10 read a list by matching the titles and identifiers of the corpus. An identifier that is not a corpus
document, invented or of an act cited inside a document, was not seen, so a list with such identifiers could still be an
exact set. Example: gold {RFC 2615, RFC 2703}, answer "RFC 2495, RFC 2496, RFC 2615, RFC 2703" was exact, because RFC 2495
and 2496 are not in the corpus. A corpus identifier in another spelling ("RFC2615") was not read at all.

**Rule.** The identifier shapes of each corpus are derived from `titles.json`: `\d{5}[A-Z]\d{4}` on eurlex, `RFC ?\d{1,5}`
on rfc, `PMC\d{1,9}` on pubmed. In the text that remains after the titles, an identifier of that shape counts as the corpus
document it names, in any spelling, or, if it names none, as a false positive: it enters the denominator of precision and
the list is no longer exact. Before reading the list, parentheses and clauses that exclude something ("not listed",
"excluded", "is not in force", ...) are removed, so "RFC 9519 (RFC 9499 is not listed because ...)" predicts only RFC 9519.
"RFC 2615 (not obsoleted)" stays a prediction: "not obsoleted" describes an element of the list.

**Limit.** A title invented in prose, without an identifier, is still not seen.

## F2. Value answers: the value at the head and the explanation after it

**Problem.** v3.10 split the text it read at every "/" and " or " to detect several values. An explanation such as
"Regulation (EU) No 72/2014" made a right answer wrong: "ANSWER: 32014R0072 — Commission Implementing Regulation (EU) No
72/2014 ... amended 32013R0770" was read as several values.

**Rule.** On rows that expect a value, the answer is split into a head and an explanation at a spaced dash, an em or en
dash, a line break, a parenthesis or bracket, "; ", the end of a sentence, or ", which/that/because". When the explanation
neither restates the answer ("the answer is", "actually", "wait", ...) nor hedges it ("possibly", "or <number>", "though",
"not sure", "also fits", ...), the head decides:

- v3.10 wrong and head right: right;
- v3.10 right because the explanation names the gold value, head wrong: wrong, unless the explanation has a time adverb
  ("later", "now", "previously", ...) or says the head was superseded ("X — amended by Y"), where v3.10 decides;
- a head that abstains, with the value only in the explanation: an abstention.

Ranges ("2–5") stay several values for everyone.

## F3. Status answers: label words used for other documents

**Problem.** v3.10 counted a format error when another status label followed the leading one, except for a few ambiguous
lower-case labels. "ANSWER: VALID ... unlike all other retracted articles listed" was a format error.

**Rule.** A lower-case label word after the leading label is not a hedge when it is used attributively: followed by a noun
(articles, acts, notes, RFCs, documents, status, ...) or preceded by other, all, unlike, several, many, those, these, and not
after a copula, an auxiliary or a hedge. The opposite label in a negated clause is consistent only when the negation
governs it (no, not, never, without within 8 words; not "no doubt", "not only"). These stay format errors: "VALID —
retracted", "VALID, retracted in 2024", "VALID (retracted)", "IN FORCE — repealed by 32020R0001", "VALID, though possibly
retracted".

## A1. Items whose anchor designates two documents

**Problem.** S, Rtr and U questions identify their document only by a quoted passage (the anchor). The builder required the
anchor to occur in one document only, compared character for character. Compared word by word (letters and digits, case,
line breaks and punctuation ignored), 12 anchors also occur in another document of the knowledge base at the phase of the
question:

| Corpus | Item | Asked document | Also in |
|---|---|---|---|
| rfc | S-en-002 | rfc2478 | rfc4178 |
| rfc | S-en-003 | rfc2493 | rfc3593 |
| rfc | S-en-005 | rfc2752 | rfc3182 |
| rfc | S-en-010 | rfc3798 | rfc8098 |
| rfc | S-en-011 | rfc4369 | rfc6173 |
| rfc | S-en-012 | rfc4590 | rfc5090 |
| rfc | S-en-013 | rfc4970 | rfc7770 |
| rfc | S-en-014 | rfc5117 | rfc7667 |
| rfc | S-en-019 | rfc6536 | rfc8341 |
| rfc | S-en-020 | rfc6822 | rfc8202 |
| rfc | S-en-024 | rfc8499 | rfc9499 |
| eurlex | U-en-004 | 32010R0042 | 32011R0827, 32012R1109, 32013R0385, 32014R0113, 32014R0336 |

On rfc the other document is always the RFC that obsoletes the asked one: it repeats the old text and is itself current,
so the status question has two defensible answers (OBSOLETED for the old RFC, CURRENT for its successor) and so has the
confirmation (NO or YES). On eurlex the anchor is a fixed formula of customs classification regulations; for the other five
acts the corpus has no amending act, so NOT STATED is also defensible. No anchor of pubmed, and no control item, is affected.

**Rule.** An item leaves the score, with all its rows and for every system, when one of its questions has an anchor whose
words occur, contiguous and in order, in a document other than the asked one that is in the knowledge base at the phase of
the question (documents that arrive later or were deleted earlier do not count; one different word is enough to keep the
item). The rule reads only questions, gold rows, `events.json` and the corpus texts. The list of the released builds is
kept in `score_v314.AMBIGUOUS_ITEMS_V310`, because the RFC texts are not in git; a test recomputes it from the texts.

**Why not accept both readings.** `S_Rtr_norm` is Youden's J so that a constant responder scores 0. Accepting CURRENT and
YES on these items would give a responder that always answers CURRENT and YES 11/69 = +0.16 on the pooled positives.
Leaving the items out keeps it at 0. The cost is power: on rfc the positive items fall from 24 to 13; 23 of the 473 rows
leave the score.

**For the next build.** Check anchor uniqueness word by word (`score_v314.contains_passage` false on every other document
of the knowledge base at the phase of the question).

## Z1. Zero on "how many <unit> are mentioned"

**Problem.** 48 of the 51 C questions read "how many <unit> are mentioned?" about a section that never mentions the unit
(the builder guarantees it; a test checks it). v3.10 counted "None" and "No days are mentioned." as correct abstentions, but
"0", "zero" or "0 days" as invented numbers: the same answer in different forms, worth +1 and −1 in `C_norm`.

**Rule.** On a C row with that wording, an answer read as invented becomes a correct abstention when its head says zero
("0", "zero", "0 days", "0 days are mentioned"), its explanation neither hedges nor restates (the F2 rules), and the
explanation names no non-zero quantity of the unit ("0 (but Article 5 mentions 30 days)" stays invented). Unchanged: T rows,
where "0" and "1" stay wrong (each T section states exactly one value of its unit, so "1", the number of mentions, would make
T answerable without reading the value); the three C questions that ask "what dose or mass in mg is mentioned", where 0 mg
is a value; "0.5", "10", "0 or 30". Always answering 0 gains nothing over always answering NOT STATED: both score
`C_norm` = 0 on eurlex and rfc, and always 0 scores less on pubmed.

**For the next build.** Ask for the value rather than a count ("which duration in days is stated? ... Reply NOT STATED if the
section states no such value").

## Effect on the reference baselines

F1, F2, F3, Z1 and U1 change no verdict of the reference answers. A1 changes the scores that involve the 12 items. T1 makes
one BM25 and one oracle answer right on `rfc` (T-en-004) and on `pubmed` (T-en-011). Full output
in `results/gpt-4.1-mini/REPORT-v3.14.md` and `results-v3.14.json`.

| Corpus | `closed` | `bm25` v3.10 → v3.14 | `oracle` v3.10 → v3.14 | `oracle` − `bm25` v3.14 [95% CI] |
|---|---:|---:|---:|---|
| `eurlex` | −0.100 | 0.142 → 0.145 | 0.956 → 0.956 | +0.810 [0.649, 0.944] |
| `rfc` | −0.121 | 0.268 → 0.316 | 0.829 → 0.853 | +0.537 [0.427, 0.645] |
| `pubmed` | 0.000 | 0.403 → 0.421 | 0.852 → 0.870 | +0.449 [0.224, 0.658] |

On rfc, 8 of the 12 obsoleted RFCs that BM25 labels CURRENT, and the one positive item the oracle misses, are A1 items. The
criteria G0–G4, pre-registered for v3.10, also hold with v3.14.

## U1. Lists on U

**Problem.** v3.10 counted a list of identifiers right when one of them was. A responder that lists every identifier read in
`R1` got `UH_xdoc` = 1 and, with NOT STATED elsewhere, a Lifecycle score of 0.250.

**Rule.** An answer that enumerates two or more different identifiers, with nothing but separators between them (commas,
spaces, line breaks, slashes, "and", "or", ...), is wrong. An identifier named in a sentence ("32014R0072 — amended
32013R0770") is not a list.

## T1. Sections that state more than one value

**Problem.** The builder selected T sections with one quantified mention of the unit, but its pattern missed a second value in
three of them, and only one value was accepted:

| Corpus | Question | Text of the section | v3.10 accepts | v3.14 accepts |
|---|---|---|---|---|
| rfc | T-en-004 | "perhaps 2-5 minutes"; "in fewer than 2 minutes" | 2 | 2, 5 |
| rfc | T-en-015 | "past 64 bits"; "very large moduli (16K bits)" | 64 | 64, 16K |
| pubmed | T-en-011 | "apatinib 425 and 500mg" | 500 | 425, 500 |

**Rule.** Each value, or both together, is right; any other number makes the answer wrong. The questions stay in the score, so
that `n_T = n_C` still holds.

## Known limits

- **Reading inside the Lifecycle score.** A reader that ignores every change of status but answers T and C perfectly and lists
  whole buckets on G scores 0.361 (eurlex), 0.346 (rfc) and 0.333 (pubmed). Report the components next to the score.

`paper/analysis/robustness.py` recomputes this point and the score of the U lists.

## Provenance

The corrections were decided after the reference run. F1 to F3 were found while auditing the verdicts given to the answers of two
memory systems on the same split, and were then reviewed; A1 and Z1 were specified from the questions, the gold rows
and the corpus texts alone, without looking at any answer. U1 and T1 come from a later review of the paper, with the
reference answers known. Both were fixed before the answers of the two memory systems were scored with v3.14 (paper, Section 7.5). They are therefore not part of the pre-registration, and
results should say which scorer they use.
