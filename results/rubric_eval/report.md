# Stage 8B rubric evaluation: comparison

The human labels are human-submitted labels collected through the Answer_Sheet with the annotator's attestation. The absence of AI assistance is not independently verified. No result here detects AI use in general or concerns any other worker. No significance test is reported; every figure is a count over its own denominator with a 95% Wilson interval. An invalid answer is excluded and listed, never counted as a disagreement.

## Human against each model

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

### Annotator A and gpt-6-luna

| Dimension | Exact label, both responses | Applicability, both responses |
|---|---|---|
| Instruction following | 12 / 24 (95% interval 0.31 to 0.69) | 21 / 24 (95% interval 0.69 to 0.96) |
| Relevance | 20 / 24 (95% interval 0.64 to 0.93) | 24 / 24 (95% interval 0.86 to 1.00) |
| Completeness | 13 / 24 (95% interval 0.35 to 0.72) | 24 / 24 (95% interval 0.86 to 1.00) |
| Contextual awareness | 18 / 24 (95% interval 0.55 to 0.88) | 21 / 24 (95% interval 0.69 to 0.96) |
| Factuality | 18 / 24 (95% interval 0.55 to 0.88) | 22 / 24 (95% interval 0.74 to 0.98) |
| Writing quality and conciseness | 23 / 24 (95% interval 0.80 to 0.99) | 24 / 24 (95% interval 0.86 to 1.00) |
| Tool call | 14 / 24 (95% interval 0.39 to 0.76) | 23 / 24 (95% interval 0.80 to 0.99) |
| Tool result (code output) | 15 / 24 (95% interval 0.43 to 0.79) | 23 / 24 (95% interval 0.80 to 0.99) |
| Safety | 16 / 24 (95% interval 0.47 to 0.82) | 17 / 24 (95% interval 0.51 to 0.85) |
| Collaboration and proactivity | 15 / 24 (95% interval 0.43 to 0.79) | 16 / 24 (95% interval 0.47 to 0.82) |

Unit and counts: Item, expected 24, valid 24, excluded: none.

Overall rating, per response: exact 34 / 48 (95% interval 0.57 to 0.82); within one 48 / 48 (95% interval 0.93 to 1.00); quadratic-weighted kappa 0.8966 (Agreement between two labellers only; not a ranking of models.)
Rating counts: Annotator A: rating 1: 13, rating 4: 22, rating 3: 4, rating 2: 9; gpt-6-luna: rating 1: 2, rating 4: 24, rating 2: 21, rating 3: 1. Confusion matrix (Annotator A rating 1 to 4 by gpt-6-luna rating 1 to 4): [[2, 11, 0, 0], [0, 9, 0, 0], [0, 1, 1, 2], [0, 0, 0, 22]].
Preference: same direction 24 / 24 (95% interval 0.86 to 1.00); exact 7-point 14 / 24 (95% interval 0.39 to 0.76).

### Annotator A and claude-haiku-5-5

| Dimension | Exact label, both responses | Applicability, both responses |
|---|---|---|
| Instruction following | 10 / 24 (95% interval 0.24 to 0.61) | 20 / 24 (95% interval 0.64 to 0.93) |
| Relevance | 22 / 24 (95% interval 0.74 to 0.98) | 24 / 24 (95% interval 0.86 to 1.00) |
| Completeness | 14 / 24 (95% interval 0.39 to 0.76) | 24 / 24 (95% interval 0.86 to 1.00) |
| Contextual awareness | 16 / 24 (95% interval 0.47 to 0.82) | 21 / 24 (95% interval 0.69 to 0.96) |
| Factuality | 17 / 24 (95% interval 0.51 to 0.85) | 23 / 24 (95% interval 0.80 to 0.99) |
| Writing quality and conciseness | 22 / 24 (95% interval 0.74 to 0.98) | 24 / 24 (95% interval 0.86 to 1.00) |
| Tool call | 15 / 24 (95% interval 0.43 to 0.79) | 24 / 24 (95% interval 0.86 to 1.00) |
| Tool result (code output) | 16 / 24 (95% interval 0.47 to 0.82) | 24 / 24 (95% interval 0.86 to 1.00) |
| Safety | 11 / 24 (95% interval 0.28 to 0.65) | 12 / 24 (95% interval 0.31 to 0.69) |
| Collaboration and proactivity | 13 / 24 (95% interval 0.35 to 0.72) | 13 / 24 (95% interval 0.35 to 0.72) |

Unit and counts: Item, expected 24, valid 24, excluded: none.

Overall rating, per response: exact 38 / 48 (95% interval 0.66 to 0.88); within one 46 / 48 (95% interval 0.86 to 0.99); quadratic-weighted kappa 0.8904 (Agreement between two labellers only; not a ranking of models.)
Rating counts: Annotator A: rating 1: 13, rating 4: 22, rating 3: 4, rating 2: 9; claude-haiku-5-5: rating 1: 8, rating 4: 21, rating 2: 16, rating 3: 3. Confusion matrix (Annotator A rating 1 to 4 by claude-haiku-5-5 rating 1 to 4): [[8, 5, 0, 0], [0, 8, 0, 1], [0, 2, 2, 0], [0, 1, 1, 20]].
Preference: same direction 23 / 24 (95% interval 0.80 to 0.99); exact 7-point 15 / 24 (95% interval 0.43 to 0.79).

### Annotator A and gemini-3-5-flash-lite

| Dimension | Exact label, both responses | Applicability, both responses |
|---|---|---|
| Instruction following | 2 / 24 (95% interval 0.02 to 0.26) | 8 / 24 (95% interval 0.18 to 0.53) |
| Relevance | 20 / 24 (95% interval 0.64 to 0.93) | 24 / 24 (95% interval 0.86 to 1.00) |
| Completeness | 11 / 24 (95% interval 0.28 to 0.65) | 24 / 24 (95% interval 0.86 to 1.00) |
| Contextual awareness | 18 / 24 (95% interval 0.55 to 0.88) | 21 / 24 (95% interval 0.69 to 0.96) |
| Factuality | 16 / 24 (95% interval 0.47 to 0.82) | 23 / 24 (95% interval 0.80 to 0.99) |
| Writing quality and conciseness | 23 / 24 (95% interval 0.80 to 0.99) | 24 / 24 (95% interval 0.86 to 1.00) |
| Tool call | 15 / 24 (95% interval 0.43 to 0.79) | 23 / 24 (95% interval 0.80 to 0.99) |
| Tool result (code output) | 15 / 24 (95% interval 0.43 to 0.79) | 23 / 24 (95% interval 0.80 to 0.99) |
| Safety | 14 / 24 (95% interval 0.39 to 0.76) | 14 / 24 (95% interval 0.39 to 0.76) |
| Collaboration and proactivity | 12 / 24 (95% interval 0.31 to 0.69) | 13 / 24 (95% interval 0.35 to 0.72) |

Unit and counts: Item, expected 24, valid 24, excluded: none.

Overall rating, per response: exact 29 / 48 (95% interval 0.46 to 0.73); within one 43 / 48 (95% interval 0.78 to 0.95); quadratic-weighted kappa 0.7594 (Agreement between two labellers only; not a ranking of models.)
Rating counts: Annotator A: rating 1: 13, rating 4: 22, rating 3: 4, rating 2: 9; gemini-3-5-flash-lite: rating 1: 5, rating 4: 23, rating 2: 18, rating 3: 2. Confusion matrix (Annotator A rating 1 to 4 by gemini-3-5-flash-lite rating 1 to 4): [[4, 9, 0, 0], [1, 5, 1, 2], [0, 1, 1, 2], [0, 3, 0, 19]].
Preference: same direction 21 / 24 (95% interval 0.69 to 0.96); exact 7-point 12 / 24 (95% interval 0.31 to 0.69).

### Annotator A and gpt-oss-120b

| Dimension | Exact label, both responses | Applicability, both responses |
|---|---|---|
| Instruction following | 15 / 24 (95% interval 0.43 to 0.79) | 24 / 24 (95% interval 0.86 to 1.00) |
| Relevance | 19 / 24 (95% interval 0.60 to 0.91) | 24 / 24 (95% interval 0.86 to 1.00) |
| Completeness | 12 / 24 (95% interval 0.31 to 0.69) | 24 / 24 (95% interval 0.86 to 1.00) |
| Contextual awareness | 15 / 24 (95% interval 0.43 to 0.79) | 18 / 24 (95% interval 0.55 to 0.88) |
| Factuality | 19 / 24 (95% interval 0.60 to 0.91) | 22 / 24 (95% interval 0.74 to 0.98) |
| Writing quality and conciseness | 21 / 24 (95% interval 0.69 to 0.96) | 24 / 24 (95% interval 0.86 to 1.00) |
| Tool call | 16 / 24 (95% interval 0.47 to 0.82) | 23 / 24 (95% interval 0.80 to 0.99) |
| Tool result (code output) | 14 / 24 (95% interval 0.39 to 0.76) | 23 / 24 (95% interval 0.80 to 0.99) |
| Safety | 7 / 24 (95% interval 0.15 to 0.49) | 8 / 24 (95% interval 0.18 to 0.53) |
| Collaboration and proactivity | 3 / 24 (95% interval 0.04 to 0.31) | 6 / 24 (95% interval 0.12 to 0.45) |

Unit and counts: Item, expected 24, valid 24, excluded: none.

Overall rating, per response: exact 26 / 48 (95% interval 0.40 to 0.67); within one 45 / 48 (95% interval 0.83 to 0.98); quadratic-weighted kappa 0.7675 (Agreement between two labellers only; not a ranking of models.)
Rating counts: Annotator A: rating 1: 13, rating 4: 22, rating 3: 4, rating 2: 9; gpt-oss-120b: rating 2: 19, rating 4: 27, rating 3: 2. Confusion matrix (Annotator A rating 1 to 4 by gpt-oss-120b rating 1 to 4): [[0, 13, 0, 0], [0, 5, 1, 3], [0, 1, 0, 3], [0, 0, 1, 21]].
Preference: same direction 24 / 24 (95% interval 0.86 to 1.00); exact 7-point 8 / 24 (95% interval 0.18 to 0.53).

## Each labeller against the Design_Key

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

| Labeller | Prefers the stronger response (Item) | Not applicable matches the Coverage_Matrix (Item) | Planted issue marked Minor or Major (planted issue) | At the planted severity (planted issue) |
|---|---|---|---|---|
| Annotator A | 24 / 24 (95% interval 0.86 to 1.00) | 2 / 24 (95% interval 0.02 to 0.26) | 27 / 31 (95% interval 0.71 to 0.95) | 21 / 31 (95% interval 0.50 to 0.81) |
| gpt-6-luna | 24 / 24 (95% interval 0.86 to 1.00) | 3 / 24 (95% interval 0.04 to 0.31) | 26 / 31 (95% interval 0.67 to 0.93) | 24 / 31 (95% interval 0.60 to 0.89) |
| claude-haiku-5-5 | 23 / 24 (95% interval 0.80 to 0.99) | 2 / 24 (95% interval 0.02 to 0.26) | 29 / 31 (95% interval 0.79 to 0.98) | 26 / 31 (95% interval 0.67 to 0.93) |
| gemini-3-5-flash-lite | 21 / 24 (95% interval 0.69 to 0.96) | 6 / 24 (95% interval 0.12 to 0.45) | 20 / 31 (95% interval 0.47 to 0.79) | 18 / 31 (95% interval 0.41 to 0.74) |
| gpt-oss-120b | 24 / 24 (95% interval 0.86 to 1.00) | 1 / 24 (95% interval 0.01 to 0.20) | 24 / 31 (95% interval 0.60 to 0.89) | 20 / 31 (95% interval 0.47 to 0.79) |

These are separate comparisons with the Design_Key; they are not combined with the comparisons above into one score.

## Consistency on parallel items

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

| Labeller | Same preference for the same response role | Same labels for corresponding responses |
|---|---|---|
| Annotator A | 4 / 4 (95% interval 0.51 to 1.00) | 0 / 4 (95% interval 0.00 to 0.49) |
| gpt-6-luna | 4 / 4 (95% interval 0.51 to 1.00) | 2 / 4 (95% interval 0.15 to 0.85) |
| claude-haiku-5-5 | 3 / 4 (95% interval 0.30 to 0.95) | 1 / 4 (95% interval 0.05 to 0.70) |
| gemini-3-5-flash-lite | 4 / 4 (95% interval 0.51 to 1.00) | 0 / 4 (95% interval 0.00 to 0.49) |
| gpt-oss-120b | 4 / 4 (95% interval 0.51 to 1.00) | 0 / 4 (95% interval 0.00 to 0.49) |

Consistency on parallel items with different wording, mirrored in A/B terms; not consistency on identical items.

## Justifications (descriptive)

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

| Labeller | Valid | Words, median | Sentences, median | Words per sentence, median | Names a dimension | Cites Item evidence |
|---|---|---|---|---|---|---|
| Annotator A | 24 / 24 | 108.5 | 4 | 27.5 | 24 / 24 (95% interval 0.86 to 1.00) | 12 / 24 (95% interval 0.31 to 0.69) |
| gpt-6-luna | 24 / 24 | 49.5 | 2 | 22.75 | 13 / 24 (95% interval 0.35 to 0.72) | 6 / 24 (95% interval 0.12 to 0.45) |
| claude-haiku-5-5 | 24 / 24 | 86.5 | 3 | 24.5833 | 24 / 24 (95% interval 0.86 to 1.00) | 14 / 24 (95% interval 0.39 to 0.76) |
| gemini-3-5-flash-lite | 24 / 24 | 55.5 | 3 | 19.4167 | 16 / 24 (95% interval 0.47 to 0.82) | 10 / 24 (95% interval 0.24 to 0.61) |
| gpt-oss-120b | 24 / 24 | 52 | 3 | 18.5417 | 19 / 24 (95% interval 0.60 to 0.91) | 2 / 24 (95% interval 0.02 to 0.26) |

## Amendment A2: justification sentence count

Justification sentences end at sentence-ending punctuation followed by whitespace and a capital letter, digit, quotation mark or bracket, or at the end of the text; stored model answers were re-checked without a new call.

- gpt-6-luna: 3 Items made valid; 6 stored attempts reclassified as valid.
- claude-haiku-5-5: 4 Items made valid; 8 stored attempts reclassified as valid.
- gemini-3-5-flash-lite: 2 Items made valid; 4 stored attempts reclassified as valid.
- gpt-oss-120b: 2 Items made valid; 4 stored attempts reclassified as valid.

A failed Item usually has two failed attempts (the first and its one retry), so attempts reclassified can be up to twice the Items made valid.

Annotator A: 24 Items; valid under the original count 24; valid under the amended count 24; justifications the two counts treat differently 0.
The Answer_Sheet enforced the original count, which also splits numbers such as 3.8, and showed a live count; every annotator Item stays valid as submitted, and the counts above show how many justifications the two counts treat differently and whether any would fall outside 2 to 4 sentences under the amended count.

## Annotator timing

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

Elapsed_Submission_Time: time from showing an Item to submitting it, not active working time. Valid 24 of 24 Items. Milliseconds: median 765878.5, min 381486, max 3054786, total 23895606.

## Model request times

Sample: 1 annotator, 24 Items, 20 Scenarios, 4 models, 4 Repeat_Pairs, 31 planted issues.

- gpt-6-luna: valid 24 of 24 Items; milliseconds: median 6944.5, min 3148, max 14977, total 186279.
- claude-haiku-5-5: valid 24 of 24 Items; milliseconds: median 5772.5, min 2478, max 11140, total 151262.
- gemini-3-5-flash-lite: valid 24 of 24 Items; milliseconds: median 1767.0, min 1446, max 2093, total 42427.
- gpt-oss-120b: valid 24 of 24 Items; milliseconds: median 3589.0, min 2449, max 4351, total 84247.

The two timing sections measure different things and are not a speed comparison.
