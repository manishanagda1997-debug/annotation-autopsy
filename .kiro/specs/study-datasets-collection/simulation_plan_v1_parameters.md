# Simulation_Plan v1: parameter specification

## 1. Status and scope

- Feature: study-datasets-collection, task 24.1 (approval A19, gate G13). Consumers: tasks 24.2 to 24.9, in particular the plan file `data/simulated/plans/simulation_plan_v1.json` that task 24.2 creates.
- Requirements covered: R13.1 to R13.3, R13.9, R13.15 to R13.17, R13.19, R14.2, and the activity requirements of the `pattern-analysis` spec (Stage 5).
- This file records the fixed parameters of plan version 1. The plan file does not exist yet, and task 24.1 stays open until it exists.
- Every number below is fixed before any record is generated or any result is seen. No value is tuned afterwards. A change needs a new plan version and the owner's approval. Results of version 1 stay as they are.
- Video_Test parameters (R19) are outside this file and belong to task 26.1.

## 2. Wording rules

- The documents and every output use the terms "simulated worker" and "automation-like pattern" only.
- A pattern describes constructed records and timing. A pattern is never evidence that a person used AI, acted dishonestly or is a bot. No real worker, including the 19 flagged DICES raters, is described by any pattern.
- Source papers use words such as "spammer" and "malicious". These words appear only inside citations of section 21 and never in the plan, the records or any report.
- Durations are simulated elapsed task times in milliseconds. They are not active work times.

## 3. Common frame

| Item | Value |
|---|---|
| Dataset name | `simulated_pattern_test` |
| Public worker ID | `SIM-D-0001` and up (development group), `SIM-E-0001` and up (evaluation group) |
| Flag | `is_simulated` is `true` in every row |
| Output folder | `data/simulated/generated/<group>/` with `<group>` equal to `development` or `evaluation`. Files: `records.csv` and `ground_truth.csv` (design.md C11), and `activity_events.csv` and `activity_capture_status.csv` (sections 22 and 23) |
| Unit | all times in milliseconds, `timing_unit` is `ms` |
| Record | one record is one task of one simulated worker. Pattern definitions count records |
| Records per worker | 40 tasks, except H3 with 15 tasks |
| Rows per task | two rows, distinguished by `timing_meaning` (section 18) |
| Task catalogue | 12 families by 5 difficulty levels, 60 tasks, named `SIMT-<family 01..12>-<level 1..5>` |
| Task choice | each worker receives 8 of the 12 families at each level (40 tasks), chosen by SHA-256 ordering (section 15) |
| Presentation order | each worker's own order from SHA-256 ordering (section 15), unless a hard case fixes it |

Task positions i = 1 to n follow the presentation order.

### 3.1 Roster and group composition (same in both groups)

| Block | Members | Workers per member | Workers |
|---|---|---|---|
| Patterns T1 to T5, L1 to L3, W1, W2 | 10 | 6 | 60 |
| Activity patterns A1 to A4 | 4 | 6 | 24 |
| Plain controls C1 to C6 | 6 | 8, 16, 8, 8, 8, 8 | 56 |
| Activity controls C7 to C10 | 4 | 8 | 32 |
| Hard cases H1 to H9 | 9 | 4 | 36 |
| Activity hard cases H10 to H12 | 3 | 4 | 12 |
| Combinations K1 to K8 | 8 | 4 | 32 |
| Activity combinations K9 to K11 | 3 | 4 | 12 |
| **Total per group** | | | **264** |

The original 184 workers keep their slot keys, parameters, public IDs and records byte for byte. Each of them also receives baseline activity (Activity B0, section 24) in the activity files.

**Public IDs.** `roster_order` orders the 184 original slots exactly as before, giving `SIM-D-0001` to `SIM-D-0184` (and `SIM-E-0001` to `SIM-E-0184`). The 80 new slots are ordered by the same stream among themselves and receive `SIM-D-0185` to `SIM-D-0264` (and the `SIM-E-` equivalents). No original public ID changes.

The activity patterns are not assigned to existing workers. An A-pattern on a T, L or W worker would turn that worker into a combination, and every pattern must appear alone in its own block (R13.16).

- Each worker has an internal slot key: the block ID and a two-digit index within the block, for example `T1-01`, `C2-16`, `H8-04`, `K7-02`.
- The slot key is the only identity used for seeding (section 15). The public `SIM-` ID is a label derived from the roster order stream.
- The slot key is stored in `params_json` of `ground_truth.csv`.
- The development group and the evaluation group have the same composition. They differ in seed and in the evaluation-only parameter shifts of section 13.

## 4. Difficulty scale and label set

Difficulty levels d = 1 to 5.

| Level d | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Reference duration m(d), ms | 8,000 | 12,000 | 18,000 | 27,000 | 40,500 |
| T3 threshold 0.10·m(d), ms | 800 | 1,200 | 1,800 | 2,700 | 4,050 |
| Baseline label deviation q(d), development | 0.05 | 0.08 | 0.12 | 0.18 | 0.25 |
| Baseline label deviation q(d), evaluation (E10) | 0.08 | 0.12 | 0.18 | 0.26 | 0.35 |

- m(d) grows by a factor of 1.5 per level.
- The scale is generated from this plan. It is not read from any Study_Dataset.

**Label set:** `LBL_ALPHA`, `LBL_BRAVO`, `LBL_CHARLIE`, `LBL_DELTA`.

**Reference label:** family f has the reference label with index (f − 1) mod 4, in the order ALPHA, BRAVO, CHARLIE, DELTA. Each label is the reference of three families, so of 15 tasks. Two tasks are similar when they share a family.

## 5. Baseline generators (B0)

B0 applies to every dimension of a worker that has no pattern or control for that dimension.

**Timing B0**

- ln D = ln m(d) + ln s_w + ε.
- s_w is drawn once per worker. ε is Normal(0, σ²), drawn per record.
- Development: s_w uniform on [0.8, 1.3], σ = 0.35. Evaluation (E1, E2): s_w uniform on [0.65, 1.15], σ = 0.45.
- Gap row for the task at position i ≥ 2: G = D + pause, plus break when a break occurs.
- The pause is lognormal with median 4,000 ms and σ 1.0, capped at 600,000 ms.
- A break occurs with probability 0.05 per task. A break is lognormal with median 1,200,000 ms and σ 0.8, capped at 14,400,000 ms (4 h) in development and 18,000,000 ms (5 h) in evaluation (E9).

**Label B0:** the label equals the family reference label with probability 1 − q(d). Otherwise it is one of the other three labels, chosen uniformly.

**Reason B0:** a frame is chosen uniformly from F1 to F6. noun_a and noun_b are chosen uniformly with noun_a different from noun_b. The adjective is chosen uniformly. The label word follows the worker's actual label for the task (ALPHA gives `alpha`, and so on).

## 6. Timing patterns

D is the duration. CV is the population standard deviation of D divided by its mean, over the duration values of one worker. "Slope" is the least-squares slope of ln D on the difficulty level d. All 40 records are used unless stated.

| ID | Pattern | Generator | Definition tested by `satisfies` |
|---|---|---|---|
| T1 | Exact repeated timing | D = c for every task. c is an integer drawn once per worker from 5,000 to 20,000 (inclusive, uniform). | At least 15 records, and all D equal. |
| T2 | Repeated timing with small variation | D = round(c·(1 + u)). u is uniform on ±a, drawn per record. c is drawn as in T1. a = 0.03 in development and 0.04 in evaluation (E7). | At least 15 records, CV ≤ 0.05, and D not all equal. By construction CV ≤ a/(1 − a), which is 0.0309 (development) and 0.0417 (evaluation). |
| T3 | Impossibly fast | D = round(f·m(d)). f is uniform on [0.02, 0.08] in development and on [0.05, 0.095] in evaluation (E5), drawn per record. Lower limit 100 ms, which is never reached because the smallest value is 160 ms. | At least 90% of records have D strictly below 0.10·m(d), tested as 10·D < m(d) (section 14). |
| T4 | Timing that ignores task difficulty | ln D = ln 14,000 + ε. ε is Normal(0, 0.15²). | At least 15 records, absolute slope ≤ 0.10, and CV > 0.05. |
| T5 | Delayed batch submissions | D uses Timing B0. The worker has a batch size B, an integer. Tasks are grouped in presentation order into consecutive batches of B, the last batch possibly shorter. The gap row of the first task of a batch is a between-batch gap. Every other gap row is a within-batch gap. | At least 3 gaps ≥ 21,600,000 ms, and at least 80% of the other gaps ≤ 3,000 ms. |

T5 parameters:

| T5 parameter | Development | Evaluation (E8) |
|---|---|---|
| Batch size B | uniform integer in {8, 9, 10} | uniform integer in {8, 9, 10, 11, 12} |
| Within-batch gap | uniform on [1,000, 3,000] ms | uniform on [2,000, 3,000] ms |
| Between-batch gap | uniform on [21,600,000, 64,800,000] ms | uniform on [21,600,000, 36,000,000] ms |

With 40 tasks, B from 8 to 12 gives 3 or 4 between-batch gaps. T5 gaps are drawn independently of D, so a within-batch gap may be shorter than the recorded duration. The two are separate fields.

Every pattern other than T5 uses the baseline gap model for its gap rows.

## 7. Labelling patterns

Agreement means the share of a worker's records whose label equals the family reference label.

| ID | Pattern | Generator | Definition |
|---|---|---|---|
| L1 | Same label across many tasks | One label ℓ_w is drawn once per worker and applied to every task. | At least 15 records, and at least 95% of records share one label. |
| L2 | Random labels | Each of the four labels appears exactly n/4 times (10 each for n = 40). The order is shuffled by SHA-256 ordering with a retry salt (section 15) until agreement ≤ 0.40 and the sequence has no cycle of length 2 to 4. At most 100 salts are tried. Generation fails if none succeeds. | Equal label shares, agreement ≤ 0.40, and no k in {2, 3, 4} with label[i] = label[i − k] for all i ≥ k. |
| L3 | Fixed repeating cycle | The cycle length k is drawn from {2, 3, 4}. The cycle is an ordered choice of k distinct labels, repeated by presentation position. | At least 15 records, at least 2 distinct labels, and some k in {2, 3, 4} with label[i] = label[i − k] for all i ≥ k. |

The balanced shuffle of L2 is a deliberate simplification. Independent random draws could give skewed shares and make the definition fail by chance.

## 8. Writing patterns and reason vocabulary

Reasons are built from slot frames and word banks. No text comes from a real dataset and no AI call is made.

| Slot | Values |
|---|---|
| Frames | F1 "I chose {label_word} because the {noun_a} fits the {noun_b} rule." F2 "The {noun_a} is {adj} so {label_word} applies." F3 "{label_word} is right here since the {noun_a} follows the {noun_b}." F4 "Because the {noun_a} looks {adj}, I went with {label_word}." F5 "After checking the {noun_a} and the {noun_b}, {label_word} seems correct." F6 "The {noun_b} is {adj}, which supports {label_word}." |
| noun_a, noun_b (16) | amber, birch, cobalt, dune, ember, fjord, grove, harbor, indigo, juniper, kelp, lantern, meadow, nectar, orchard, prism |
| adj (8) | steady, narrow, bright, uneven, plain, dense, faint, regular |
| label_word (4) | alpha, bravo, charlie, delta |

A frame shows only the slots written in its text, and every frame shows exactly two of the three slots noun_a, noun_b and adj. The label word is shown by every frame.

| Frame | Shown slots |
|---|---|
| F1, F3, F5 | noun_a, noun_b |
| F2, F4 | noun_a, adj |
| F6 | noun_b, adj |

A slot that the frame does not show has no effect on the text and does not exist in the records. Comparisons for W1 use the rendered text after whitespace normalisation. Comparisons for W2 use only the two shown slots, read from the text by the frame, and never the label word.

| ID | Pattern | Generator | Definition |
|---|---|---|---|
| W1 | Same reason copied | One reason is drawn once per worker. Its label word is drawn at random and is not tied to the label. It is used verbatim on every task. | At least 15 records, and at least 95% identical after whitespace normalisation. |
| W2 | Template with small word changes | One frame, a base value for each of its two shown slots, and a label word are drawn once per worker. When the frame shows two nouns, the two base nouns differ. The label word stays fixed. Each record changes exactly one of the two shown slots to a different word of the bank and keeps the other at its base value. The changed slot comes from the draw of `reason_edit`, except that the record at presentation position 1 changes the first shown slot and the record at position 2 changes the second shown slot. The replacement word differs from the base word of that slot and, when the frame shows two nouns, from the base word of the other noun slot. | At least 15 records, one frame throughout, at least 2 distinct reasons, and a template (one value for each shown slot, each value taken from the worker's own records) such that every record equals the template in at least 1 of the 2 shown slots. Only the shown slots are compared. The label word is not compared. |

**Why W2 holds by construction.**

- Every record keeps one shown slot at its base value, so it equals the template of the two base values in at least one shown slot.
- Both base values appear in the worker's own records. The record at position 1 changes the first shown slot and therefore holds the base value of the second. The record at position 2 changes the second shown slot and therefore holds the base value of the first.
- The records at positions 1 and 2 differ, because each has a replacement word in a different slot, so there are at least 2 distinct reasons.
- The frame is fixed per worker, and a worker has 40 records.

A W1 worker has one distinct reason, so W1 never meets W2. A W2 worker meets W1 only if at least 38 of its 40 records are identical. The probability is below 1e-39 per worker (at most 780·(1/14)³⁷, because one record has at most a 1/14 chance of repeating a given text), and the guard of section 16 tests it.

The Broder resemblance (Jaccard overlap of word sets) is reported as a descriptive measure of reason similarity. It has no threshold.

## 9. Plain controls

Each control changes one dimension. The other dimensions use B0. Plain controls meet none of the fourteen pattern definitions (T1 to T5, L1 to L3, W1, W2 and A1 to A4).

| ID | Control | Parameters, development | Parameters, evaluation | Workers |
|---|---|---|---|---|
| C1 | Fast but legitimate timing | s_w uniform on [0.30, 0.45]. σ = 0.35. Truncated draw with floor factor 0.12 (section 14). | s_w uniform on [0.20, 0.30] (E3). σ = 0.45 (E1). Floor factor 0.10 (E13). | 8 |
| C2 | Normal pauses (neutral baseline) | Timing B0. | Timing B0 with the shifts E1, E2 and E9. | 16 |
| C3 | Natural timing variation | s_w uniform on [0.7, 1.4]. σ = 0.55. | s_w uniform on [0.6, 1.6] (E4). σ = 0.55. | 8 |
| C4 | Repeated standard phrases | Pool of 3 standard reasons per worker. Each is a frame, nouns and an adjective, and the frames in a pool are all distinct. The label word follows the label. Reuse probability 0.5. Otherwise a fresh Reason B0. | Pool of 2 (E11). Reuse probability 0.7 (E11). | 8 |
| C5 | Permitted templates | Frame F3 for all reasons. noun_a and noun_b drawn freely over the full noun bank (16 nouns), with noun_a different from noun_b. The label word follows the label. | Noun bank reduced to the first 8 nouns (amber to harbor), in the listed order (E12). | 8 |
| C6 | Consistent labels on similar tasks | The label equals the family reference with probability 0.95, independent of difficulty. Otherwise one of the other three labels, uniformly. | Same as development. | 8 |

## 10. Hard cases

A hard case is a legitimate-worker scenario whose records meet a pattern definition on purpose (R13.19). A hard case meets exactly its listed definition and no other. Hard cases are never changed to avoid the overlap, and they are reported apart from plain controls. Each hard case has 4 workers per group. Dimensions not named use B0.

| ID | Hard case | Overlaps | Parameters |
|---|---|---|---|
| H1 | Fast expert | T3 | Truncated draw with an upper bound (section 14). Raw median factor 0.05·m(d) in development and 0.07·m(d) in evaluation (E6). σ = 0.35. Upper bound 0.095·m(d), so every record is strictly below the T3 threshold. |
| H2 | Timer-paced routine | T2 | D = round(c·(1 + u)), u uniform on ±0.045, c as in T1. Same in both groups. |
| H3 | Uniform-truth batch | L1 | Only the 15 tasks whose family reference label is one label, drawn once per worker. Labels equal the reference with no noise. |
| H4 | Cyclic task order | L3 | 40 tasks, chosen as 2 of the 3 families of each reference label at every level (10 tasks per label). Presented in an order whose reference labels cycle ALPHA, BRAVO, CHARLIE, DELTA. Labels equal the reference with no noise. |
| H5 | Narrow permitted template | W2 | Frame F3, which shows noun_a and noun_b. A set of 4 nouns is drawn once per worker. The two base nouns are distinct nouns of the set. Each record changes exactly one of the two shown nouns to a different noun of the set that differs from the base noun of the other slot, and keeps the other at its base value. Positions 1 and 2 change the first and the second slot, as in W2. The label word stays fixed. Meets W2 by the construction of section 8, and meets W1 only with probability below 1e-19 per worker (at most 780·(1/4)³⁷). |
| H6 | Mandated single phrase | W1 | One instructed reason used verbatim on every task. Same mechanics as W1. |
| H7 | Shift-upload worker | T5 | B = 10. Between-batch gap uniform on [21,600,000, 43,200,000] ms. Within-batch gap uniform on [1,000, 3,000] ms. Same in both groups. |
| H8 | Time-limit auto-submit | T1 | The platform records the time limit as every duration. D = L for all tasks. L is drawn once per worker from {10,000, 15,000, 20,000} ms. Meets T1 only: T2 needs unequal values and T4 needs CV > 0.05. |
| H9 | Fixed time-box review | T4 | A review procedure requires the same time on every item. ln D = ln T_box + ε, ε Normal(0, 0.14²). T_box is drawn once per worker from {9,000, 14,000, 20,000} ms. Meets T4 only. |

L2 has no hard case. T1, T4 and the other patterns without a listed overlap are covered by H8, H9 and the rows above. L2 stays without one because no plausible legitimate scenario meets its definition.

H2, H5, H6 and H7 are statistically close to their pattern generators. They set a floor on false alerts that one signal alone cannot remove.

## 11. Signal combinations

A combination worker uses each listed pattern generator for its dimension. Other dimensions use B0. Each combination worker meets exactly the listed definitions.

| ID | Signals |
|---|---|
| K1 | T1 + L1 |
| K2 | T2 + W2 |
| K3 | T3 + L2 |
| K4 | T3 + W1 |
| K5 | L1 + W1 |
| K6 | L3 + W2 |
| K7 | T5 + L1 + W2 |
| K8 | T4 + L2 + W1 |

Each pattern appears alone in its own block of 6 workers (section 3.1). Combinations have 4 workers each.

## 12. Ground-truth meaning

- `pattern_id` holds the block ID: T1 to W2, C1 to C6, H1 to H9 or K1 to K8.
- `signals` holds the pattern definitions the worker is intended to meet, separated by `;`. Examples: `T3;L2` for K3, `T3` for H1, and empty for plain controls.
- `group` is `development` or `evaluation`.
- `params_json` holds every drawn parameter, the slot key, the retry counts per dimension and the L2 salt used.

## 13. Development and evaluation parameter blocks

The plan holds two blocks, `development` and `evaluation`, with identical keys. `generate_group` reads the block of its group. Both blocks are stored as canonical JSON (sorted keys, 2-space indent, LF, trailing newline). `test_plan_parameter_blocks_frozen` compares the SHA-256 of each canonical block with a constant stored in the test.

The evaluation block applies pre-declared shifts that make the evaluation group a harder and more honest test than the development group.

| # | Parameter | Development | Evaluation | Why the evaluation test is harder |
|---|---|---|---|---|
| E1 | Baseline timing spread σ (Timing B0, C1, C2) | 0.35 | 0.45 | The fast tail of legitimate workers grows, so rules tuned to the development spread give more false alerts. |
| E2 | Baseline speed multiplier s_w (Timing B0, C2) | U[0.8, 1.3] | U[0.65, 1.15] | Legitimate workers are faster overall and sit closer to fast patterns. |
| E3 | C1 speed multiplier s_w | U[0.30, 0.45] | U[0.20, 0.30] | Legitimate fast workers move toward the T3 region. |
| E4 | C3 speed multiplier s_w (σ stays 0.55) | U[0.7, 1.4] | U[0.6, 1.6] | More spread between legitimate workers. |
| E5 | T3 factor f | U[0.02, 0.08] | U[0.05, 0.095] | Impossibly fast durations sit just under the 0.10·m(d) threshold. A threshold tuned on development, such as 0.09, misses them. The maximum is 760 ms at level 1, below 800 ms. |
| E6 | H1 raw median factor | 0.05·m(d) | 0.07·m(d) | The hard case follows the T3 shift. It stays inside T3 because its upper bound of 0.095·m(d) is unchanged. |
| E7 | T2 variation a | ±0.03 | ±0.04 | The CV moves closer to the 0.05 bound. A rule tuned to the development CV misses it. H2 stays at ±0.045. |
| E8 | T5 batch size B | {8, 9, 10} | {8, 9, 10, 11, 12} | More varied batches. |
| E8 | T5 within-batch gap | U[1,000, 3,000] ms | U[2,000, 3,000] ms | The gap is closer to the fast end of legitimate gaps. |
| E8 | T5 between-batch gap | U[21.6 M, 64.8 M] ms | U[21.6 M, 36 M] ms | Long gaps sit closer to the 6 h bound. |
| E9 | Legitimate break cap | 14.4 M ms (4 h) | 18 M ms (5 h) | Legitimate long breaks look more like batch gaps. |
| E10 | Label deviation q(d), levels 1 to 5 | 0.05, 0.08, 0.12, 0.18, 0.25 | 0.08, 0.12, 0.18, 0.26, 0.35 | Legitimate labels are noisier and look more like random labels. |
| E11 | C4 pool size and reuse probability | 3 and 0.5 | 2 and 0.7 | Legitimate repetition is heavier. |
| E12 | C5 noun bank | 16 nouns | 8 nouns | With fewer nouns, legitimate templated reasons repeat noun pairs more often and look more alike. |
| E13 | C1 floor factor | 0.12·m(d) | 0.10·m(d) | Legitimate fast records reach the exact T3 threshold. The gap between T3 and C1 shrinks from 0.095 to 0.12 down to 0.095 to 0.10. |

**Not shifted:**

- T4 and H9: the T4 slope bound of 0.10 has a margin of about 6 standard errors at σ = 0.15, so a wider σ would make T4 fail its own definition.
- C3 σ, which stays at 0.55 for the same reason.
- T1, L1 to L3, W1, W2, C6, H2 to H4, H6 to H9, the group composition and the stream rule.

A shift that pushes a plain control into a pattern, or makes a pattern stop meeting its definition, is revised before any record is generated. A hard case is never changed to avoid its overlap.

## 14. Truncated draws, rounding and the integer T3 rule

**Normal functions.** Φ uses `math.erfc`. Φ⁻¹ uses bisection on Φ over [−10, 10] with a fixed 80 iterations. A standard normal draw from two uniforms uses Box–Muller: z = sqrt(−2·ln(1 − u1))·cos(2π·u2).

**Lower-truncated draw (C1).** ε is Normal(0, σ²) truncated to ε ≥ a, so a duration cannot go below the floor.

- a = ln(φ_C1 / s_w), with floor factor φ_C1 (0.12 in development, 0.10 in evaluation).
- p0 = Φ(a/σ). ε = σ·Φ⁻¹(p0 + u·(1 − p0)), with one uniform u per record from stream `timing_noise`, index = task ID.
- D = m(d)·s_w·exp(ε), so D ≥ φ_C1·m(d). The draw count stays fixed at one per record, and no value piles up at the floor.

**Upper-truncated draw (H1).** ε is Normal(0, σ²) truncated to ε ≤ b.

- b = ln(0.095 / r), with r the raw median factor (0.05 in development, 0.07 in evaluation).
- p1 = Φ(b/σ). ε = σ·Φ⁻¹(u·p1), with one uniform u per record.
- D = r·m(d)·exp(ε), so D ≤ 0.095·m(d).

**Rounding.** Every duration and gap is rounded to an integer millisecond with Python `round()` (half to even) on the float value. All 0.10·m(d) values are integers, and the floating-point error (about 1e-13 ms) is far below the 0.5 ms needed to round across an integer.

**Integer T3 rule.** A record is strictly below the T3 threshold when 10·D < m(d), with D the rounded integer duration. `satisfies("T3")` uses this integer test and never compares against the float product 0.10·m(d).

| Level d | T3 threshold | C1 minimum, evaluation (floor 0.10) | C1 minimum, development (floor 0.12) | T3 maximum, evaluation (round(0.095·m)) | Gap to C1 minimum, evaluation (ms) | H1 rounded cap |
|---|---|---|---|---|---|---|
| 1 | 800 | 800 | 960 | 760 | 40 | 760 |
| 2 | 1,200 | 1,200 | 1,440 | 1,140 | 60 | 1,140 |
| 3 | 1,800 | 1,800 | 2,160 | 1,710 | 90 | 1,710 |
| 4 | 2,700 | 2,700 | 3,240 | 2,565 | 135 | 2,565 |
| 5 | 4,050 | 4,050 | 4,860 | 3,848 | 202 | 3,848 |

- The level 5 value 3,848 is round(3,847.5) under half-to-even rounding. Only the exact bound reaches it, which has probability zero. Values below the bound round to at most 3,847.
- No C1 record is strictly below the T3 threshold at any level, in either group. A C1 worker therefore never has 90% of records below it.
- In evaluation the margin between the C1 minimum and the T3 threshold is exactly 0 ms. Only the strict inequality keeps C1 outside T3. The integer rule, the guard of section 16 and `test_c1_never_below_threshold` protect this. A nonzero margin would need a floor factor above 0.10, for example 0.101.
- The share of rounded C1 records at the floor cell is at most about 1.8e-4 (level 1, s_w = 0.20) and smaller at other levels. The share of rounded H1 records at the level 1 cap is about 6e-4 in evaluation and 1.4e-4 in development.
- At s_w = 0.25 and σ = 0.45, about 3.1% of C1 records fall between 0.10 and 0.12·m(d), spread continuously.

## 15. Seeds and random streams

### 15.1 Seeds

| Seed | Group | Purpose |
|---|---|---|
| 410731 | Simulated_Development_Group | Builds the data on which detection rules are set and tuned in Stage 5. |
| 958264 | Simulated_Evaluation_Group | Tests the frozen rules once. It is never used to tune. |

- The seeds are different integers. They do not clash with the seeds of the committed plans (20261123 and 20261124).
- Each seed controls exactly the random operations listed in section 15.3, for its own group only. No operation uses both seeds, and no operation is unseeded.
- Distinct seeds alone do not prove independent streams. The tests of section 19 show independence from the outputs.

### 15.2 Stream rule

- Key = SHA-256 of the UTF-8 text `sim-v1|<seed>|<stream>|<slot key or ->|<index>`.
- The first 8 bytes of the digest, read as a big-endian integer, seed one `random.Random` for that stream and index.
- Only `random()` is used. An integer choice among n values is floor(u·n). Normal draws use Box–Muller (section 14).
- Selections and shuffles use SHA-256 ordering as in design decision D5: the items are sorted by the SHA-256 of `<stream key text>|<item>`, and the first k are taken. They use no `random.choice`, `random.shuffle` or `random.gauss`, whose algorithms may differ between Python versions.
- Every record-level stream consumes a fixed number of draws, whatever the parameters, so that changing a probability cannot shift later draws.
- The slot key is the internal roster key (section 3.1). The public `SIM-` ID plays no part in seeding, so adding or removing a worker never changes the records of another worker.
- Every worker-level stream key contains the worker's slot key. The task ID or the presentation position is the index inside that worker's stream, never the whole scope.
- The slot key `-` is reserved for an operation shared by the whole group. Plan v1 has no such operation.
- Two workers on the same task therefore receive independent draws, and adding or removing a worker leaves every other worker's records unchanged.

### 15.3 Streams and the random operations they control

| Stream | Scope and index | Operations controlled | Draws |
|---|---|---|---|
| `roster_order` | per slot key, index 0 | SHA-256 ordering of the 184 original slots of a group, then separately of the 80 activity slots, which gives the public `SIM-` number (section 3.1) | 0 (ordering) |
| `task_choice` | worker, index = level (1 to 5); H3 label at index 0 | Which 8 of 12 families per level. H4 picks 2 of the 3 families of each reference label. H3 draws its single reference label | ordering |
| `task_order` | worker, index 0 | Presentation order of the tasks. H4 fixes the label cycle and orders by SHA-256 within each label | ordering |
| `param:<name>` | worker, index 0, one stream per parameter | c, s_w, B, L, T_box, ℓ_w, k, cycle labels, base reason, base template, label word, phrase pool, H5 noun set, within and between gap parameters of H7 | per parameter |
| `timing_noise` | worker, index = task ID | ε of timing (2 draws), u of the truncated draws of C1 and H1 (1 draw), u and f draws of T2 and T3 | 1 or 2 |
| `pause` | worker, index = position | Pause (2 draws), break indicator (1) and break length (2) | 5 |
| `batch_gap` | worker, index = position | Within-batch gap (1) and between-batch gap (1) | 2 |
| `label_noise` | worker, index = task ID | Deviation indicator (1) and replacement label (1) | 2 |
| `label_shuffle` | worker, index = retry salt | L2 balanced order | ordering |
| `reason_pick` | worker, index = position | frame, noun_a, noun_b (chosen among the other nouns by one draw), adjective, one reserved draw | 5 |
| `reason_edit` | worker, index = position | W2 and H5 choice of the changed shown slot (1) and index of the replacement word among the allowed words (1). The forced slots at positions 1 and 2 override the first draw, which is still consumed | 2 |
| `phrase_reuse` | worker, index = position | C4 reuse indicator and pool index | 2 |
| `act_param:<name>` | worker, index 0, one stream per parameter | activity parameters drawn once per worker | per parameter |
| `act_events` | worker, index = task ID | the auxiliary draws of section 24 (24 slots), then four draws for each key interval | 512 reserved per task (at most 284 used) |

**Draw budget.** The longest reason that the six frames and word banks can produce has 66 characters, and the shortest has 35 (computed over every frame, noun pair, adjective and label word). A task therefore has at most 65 key intervals, which use at most 260 draws, plus 24 auxiliary slots, so the generator uses at most 284 draws for a task. The stream reserves 512 draws per task: the generator uses what it needs, discards the rest, and the stream always advances by exactly 512 draws. The next task therefore receives the same stream values whatever the reason length of the task before it.

**Dimensions.** The guard of section 16 redraws only the streams of one dimension.

| Dimension | Streams |
|---|---|
| timing | the timing `param:` streams, `timing_noise`, `pause`, `batch_gap` |
| label | the label `param:` streams, `label_noise`, `label_shuffle` |
| writing | the writing `param:` streams, `reason_pick`, `reason_edit`, `phrase_reuse` |
| activity | the `act_param:` streams, `act_events` |
| structure (never redrawn) | `roster_order`, `task_choice`, `task_order` |

**Independence of the dimensions.** Changing a timing parameter leaves the label and reason columns byte-identical. Changing a label parameter leaves timing and reasons identical. Changing a writing parameter leaves timing and labels identical. One dependency is real. Timing medians depend on the difficulty level, which depends on `task_choice`. Changing `task_choice` therefore changes durations, but it changes no `timing_noise` draw, because those draws are keyed by task ID.

## 16. Definition guard (D-6) and retry reporting

### 16.1 Guard

After the records of a worker are generated, the generator evaluates all fourteen pattern definitions on them (T1 to T5, L1 to L3, W1, W2, A1 to A4).

- A pattern worker, a combination worker or a hard-case worker must meet exactly its listed definitions.
- A plain control and a baseline dimension must meet none of the fourteen definitions.
- On a mismatch, only the streams of the dimension that the offending definition belongs to are redrawn. The redraw appends the next retry salt of that dimension to the stream name, written `<stream>#r<k>` with k = 1, 2, and so on.
- The maximum is 20 retries per worker in total. Generation fails when it is exceeded.
- A retry reacts to definitions only, never to detection results.
- The structure streams are never redrawn.
- This makes R13.13 and R13.19 hold by construction and keeps the streams independent, because only one dimension is redrawn.

### 16.2 Retry reporting

- `generate_group` returns a retry summary built from the ground truth. `render_retry_table(ground_truth)` renders it.
- `simulate_workers.py` and every evaluation report print it.
- The table has one row for every plain control (C1 to C10), pattern (T1 to W2 and A1 to A4), hard case (H1 to H12) and combination (K1 to K11). Each row shows:
  - the number of workers in the block;
  - the number of workers with at least one retry;
  - the total number of retries;
  - the maximum number of retries of any worker;
  - the retries by dimension (timing, label, writing, activity).
- A second list shows the retry count by dimension for every worker with at least one retry, identified by slot key.
- A block with no retries still prints, with zeros. A report without the table is invalid.
- `params_json` keeps the per-worker retry count as well.

### 16.3 One-percent rule

The 88 plain controls (C1 to C10) are the denominator. Any retry among them in an evaluation report is above 1% (one retry is 1.14%) and triggers a proposal to revise the evaluation shifts. The rule is applied literally.

## 17. Definition checks under the evaluation values

Slope standard error = σ/√80 = σ/8.944. The true slope of a human duration is ln 1.5 = 0.405. The CV of the m(d) mix alone is about 0.55.

### 17.1 The ten patterns meet their definitions

| Pattern | Result | Reason |
|---|---|---|
| T1 | Holds | All durations are equal by construction. |
| T2 | Holds | CV ≤ 0.0417 by construction. At least 2 distinct values are practically certain. |
| T3 | Holds | The maximum f is 0.095, so every record is strictly below 0.10·m(d). |
| T4 | Holds | The slope bound is 5.96 SE at σ = 0.15 (about 2.5e-9 per worker). CV > 0.05 is about 5.9 SE. |
| T5 | Holds | B from 8 to 12 gives 3 or 4 long gaps of at least 21.6 M ms. Every other gap is at most 3,000 ms. |
| L1, L3 | Hold | Deterministic by construction. |
| L2 | Holds | The generator retries its shuffle until agreement ≤ 0.40 and no short cycle. |
| W1 | Holds | Deterministic by construction. |
| W2 | Holds by construction | Every record keeps one shown slot at its base value, both base values appear in the worker's own records, and the records at positions 1 and 2 differ (section 8). Only the two shown slots are compared. |

### 17.2 Plain controls stay outside the ten T, L and W definitions

| Control | Against | Margin or guarantee |
|---|---|---|
| C1 | T3 | Deterministic. The support floor equals the threshold and the test is strict (section 14). |
| C1 | T4 | Truncation only reduces the spread of ε. The margin is 6.22 SE at s_w = 0.30 (about 5e-10 per worker) and 6.85 SE at s_w = 0.20. |
| C1 | T2 | CV of the m(d) mix is about 0.55 against the bound 0.05. |
| C1 | T1 | Durations are rounded to integer milliseconds, so equal values are possible. The guard detects an accidental match and redraws the timing dimension. |
| C1 | T5 | Breaks are capped at 18 M ms, below the 21.6 M ms long gap that T5 needs. |
| C2, C4, C5, C6 | T4 | σ = 0.45 gives 6.06 SE, about 7e-10 per worker. |
| C3 | T4 | σ = 0.55 gives 4.96 SE, about 3.5e-7 per worker and 2.8e-6 per group. This is the weakest margin and the guard retries it if it occurs. |
| C2, C3 | T2 | CV is at least 0.5. |
| C2, C3 | T5 | Breaks are capped at 18 M ms. |
| C2, C3 | T3 | The record-level probability is at most 5.6e-4, and 90% of records would be needed. |
| C4 | W1 | At least 95% identical reasons would be needed. Impossible in practice. |
| C4 | W2 | One frame throughout needs about 0.4⁴⁰ = 1e-16, because the pool frames are distinct. |
| C5 | W2 | Frame F3 shows noun_a and noun_b, so W2 needs a template (A\*, B\*) of nouns from the worker's own records such that all 40 records have noun_a = A\* or noun_b = B\*. For one template the chance that a record qualifies is 2/N − 1/(N(N−1)), with N nouns. N = 8 (evaluation) gives 0.2321 and 0.2321⁴⁰ = 2.4e-26. N = 16 (development) gives 0.1208 and 0.1208⁴⁰ = 1.9e-37. A union bound over the N(N−1) templates gives at most 1.3e-24 per worker (evaluation, 56 templates) and 4.6e-35 per worker (development, 240 templates). The label word is not compared. The guard retries it if it occurs. |
| C6 | L1 | Generated labels, not reference labels, decide L1. The guard detects an accidental match and redraws the label dimension. |
| C6 | L2, L3 | Agreement is about 0.95 with a random task order. The probability is negligible. |
| B0 labels | L2 | L2 needs agreement ≤ 0.40 against about 0.80 at the evaluation q(d), about 6.3 SE. |

Development margins are larger where σ is smaller. A development σ of 0.35 gives 7.8 SE for T4.

H1 to H9 stay inside their patterns on purpose, and none is changed to avoid that.

## 18. Output files and record format

`records.csv` columns: `dataset_id`, `worker_id`, `is_simulated`, `task_id`, `difficulty`, `label`, `reason`, `timing_value`, `timing_unit`, `timing_meaning`.

- Each task gives a duration row with `timing_meaning` equal to `simulated_duration_ms`.
- From the second task onward, each task also gives a gap row with `timing_meaning` equal to `simulated_submission_gap_ms`.
- Both rows of a task carry the same `task_id`, `difficulty`, `label` and `reason`.
- No function pools or compares timing values across different `timing_meaning` values (design decision D15).
- A logical task is one worker completing one task, identified by (`worker_id`, `task_id`). A physical row is one stored measurement of a task. Each logical task has a duration row and, from the second task, a gap row.
- Label and writing analyses use unique logical tasks only. Timing analyses select one `timing_meaning` and never mix the two.
- Two new files: `activity_events.csv` (section 22) and `activity_capture_status.csv` (section 23). Both join to logical tasks on (`worker_id`, `task_id`).

`ground_truth.csv` columns: `worker_id`, `group`, `signals`, `pattern_id`, `params_json` (section 12). It is a separate file and is not part of the simulated worker records.

## 19. Tests

### 19.1 Task 24.2 (plan models, random source, draws)

- `test_plan_requires_integer_seed`: missing, non-integer and bool seeds are refused (R14.2).
- `test_stream_key_golden`: the derived integers for a fixed list of keys equal constants stored in the test.
- `test_streams_independent_of_other_streams`: draws of stream B are identical whether stream A has drawn 0 or 10,000 values first.
- `test_streams_uncorrelated`: for fixed keys, the Pearson correlation of the first 10,000 draws of two different streams, and of the same stream under two slot keys, is below 0.05 in absolute value. The keys are fixed, so the result is deterministic.
- `test_no_global_random_use`: a static scan finds no use of the global `random` functions, `numpy.random`, `hash()` or set-order iteration in `simulation/`.
- `test_plan_parameter_blocks_frozen`: the SHA-256 of each canonical parameter block equals a constant in the test.
- `test_truncated_draw_golden`: fixed (u, a, σ) inputs give ε constants stored in the test.
- `test_truncated_draw_never_below_floor`: ε ≥ a for every u in [0, 1).
- `test_truncated_draw_monotone`: ε does not decrease as u increases.
- `test_truncated_draw_upper_golden` and `test_truncated_draw_upper_monotone`: the same checks for the upper-bound draw of H1, with ε ≤ b.

### 19.2 Generator-level tests (written in the task that creates the generator: 24.3 for T3, 24.4 for C1 and H1; re-run over both blocks by 24.6)

- `test_c1_no_float_atom`: over 10,000 fixed-key C1 draws, the unrounded float durations contain no repeated value and none equal to the floor. Rounded durations are not tested for repeats, because integer rounding repeats values by chance.
- `test_c1_rounded_floor_share`: after rounding, the share of records equal to the level floor is at most 0.005.
- `test_c1_never_below_threshold`: for s_w in {0.20, 0.25, 0.30}, every level and u in {0, a tiny value, 0.5, the largest float below 1}, the integer test 10·D < m(d) is false in the evaluation block. In the development block D ≥ 0.12·m(d).
- `test_h1_no_float_atom`, `test_h1_rounded_cap_share`: the same two checks for H1, with the share at the rounded cap at most 0.005.
- `test_h1_always_in_t3`: for u in {0, a tiny value, 0.5, the largest float below 1} at every level, 10·D < m(d).
- `test_t3_uses_integer_rule`: a planted record with D = 800 at level 1 is not strictly below the threshold, and one with D = 799 is.
- `test_w2_changes_exactly_one_shown_slot` (24.3): for fixed-key W2 workers over all six frames and both blocks, every record differs from the base in exactly one shown slot and equals it in the other.
- `test_w2_forced_positions` (24.3): the record at position 1 changes the first shown slot and the record at position 2 changes the second, so the two records differ.
- `test_w2_holds_by_construction` (24.3): for 1,000 fixed-key W2 workers per block, covering all six frames, the W2 definition holds, the retry count is zero, and both base values appear in the worker's own records.
- `test_w2_noun_slots_distinct` (24.3): when the frame shows two nouns, every record has two different nouns.
- `test_w2_definition_planted_cases` (24.3): planted workers show that the definition fails for a second frame, for fewer than 15 records, for one distinct reason, and for a record that changes both shown slots against every candidate template. A worker whose records differ only in the label word still has its shown slots compared and not the label word.
- `test_h5_meets_w2_by_construction` (24.4): for 1,000 fixed-key H5 workers per block, F3 is used throughout, all nouns come from the worker's set of 4, the two nouns in a record differ, the W2 definition holds, and the retry count is zero.
- `test_reason_edit_fixed_draw_count` (24.3): `reason_edit` consumes exactly 2 draws per position whatever the slot, including the forced positions 1 and 2.
- `test_c5_never_meets_w2` (24.4): for 1,000 fixed-key C5 workers per block, none of the fourteen definitions is met and the retry count is zero.

### 19.3 Task 24.6 (generation level)

All tests run on the plan seeds with small perturbations.

- **Timing perturbation:** changing a timing parameter leaves every label and reason column byte-identical for every worker.
- **Label perturbation:** changing a label parameter leaves every timing and reason column identical.
- **Writing perturbation:** changing a writing parameter leaves every timing and label column identical.
- **Draw alignment:** changing a probability parameter, such as the break probability, leaves all other draws identical.
- **Roster:** adding or removing one slot leaves every other worker's records identical, compared by slot key.
- **Seed only:** swapping the two seeds changes every stream's output for every worker.
- **Guard isolation:** a retry in one dimension leaves the other dimensions of that worker identical.
- `test_retry_table_in_report` (tasks 24.5, 24.6 and 24.8): a planted fixture forces retries. The rendered report contains the block totals, the per-worker counts and the explicit zero rows. A report without the table is invalid.

### 19.4 Activity dimension tests (task 24.3 for A1 to A4 and the event format, 24.4 for C7 to C10 and H10 to H12, re-run over both blocks by 24.6)

- Original public IDs and records of the 184 workers are byte-identical with and without the 80 new workers.
- Every worker-level stream key contains the slot key; two workers on the same task receive different draws; removing a worker leaves every other worker's rows byte-identical in all three output files.
- Fixed advancement: the stream advances by exactly 512 draws for every task. The next task receives identical stream values after the longest possible reason (66 characters), the shortest (35) and an A1 task with no typing.
- Each activity pattern meets its definition alone and in K9 to K11; each activity control meets none of the fourteen definitions; H10 to H12 meet exactly their listed definitions.
- Short tasks: for D of 160, 333, 999, 1,000, 1,999, 2,000, 4,999 and 5,000 ms, every fallback path of the short-task table runs, no random range is invalid, no event falls outside [0, D], and the stream advances by 512 draws. From 5,000 ms the output matches the normal behaviour.
- Integer times: the tests check the stored integer `at_ms` values, not the drawn values. For every boundary duration and every pattern, `seq` starts at 0 and counts up by 1, `at_ms` never decreases, every event other than `task_start` and `submit` lies in [0, D − G], every capped range holds after conversion, and an empty integer range takes its fallback.
- k = 0: A1, A4 and H11 tasks, and a task with one typed character, write no `key_interval` event and never call the fitting rule's division.
- Fitting rule: on the stored integers, every interval is at least 1 ms and their sum is at most the integer window W = D − G − R, for 65 intervals in an 88 ms window, for a window that needs no scaling, and at D = 2,000 ms for C9 and C10 (at least 400 ms).
- Continuous draws: every stored typing interval of Activity B0, A3, C8 and H12 is an integer of at least 1 ms, and a draw u is never 1.
- T3, H1 and K9 workers meet no activity definition other than those listed for them.
- Event timing at the boundaries: for D of 160, 1,000, 3,000, 7,500 and 40,500 ms and the extreme parameter values of Activity B0, A1, A2, C9 and H10, every event lies in [0, D], `task_start` is at 0, `submit` is at D, `at_ms` never decreases, and every Activity B0 focus return falls before the end of the reading phase.
- A4: a task with an `application_switch` event never counts, and a task whose application-switch status is `unsupported` is decided on the other signals only, with application switching reported as unavailable.
- C7 has at most one paste per task, and each C7 paste follows a `copy`. C9 produces tab events, not focus events.
- Event format: any field for text, key identity, clipboard contents, application name or window title is refused; `source` and `is_simulated` agree; `application_switch` appears only from `desktop_collector` or `import`.
- Capture status: one row per logical task and signal, and status consistent with events and source.
- `test_logical_tasks_counted_once`: a 40-task worker gives 79 physical rows, 40 logical tasks to every label and writing function, and 40 durations and 39 gaps to the timing functions.
- `test_detectors_never_read_ground_truth`, `test_predictions_independent_of_ground_truth` and `test_join_refuses_changed_predictions` (section 25).

## 20. Edits to design.md and tasks.md (applied when task 24.2 builds the plan)

Each edit is applied only when task 24.2 builds the plan. R17.3 forbids other edits to these files.

**E-1 (fourteen patterns).** design.md C11, bullet beginning "The committed `data/simulated/plans/simulation_plan_v1.json`":

- BEFORE: `defines the nine automation-like patterns (R13.1)`
- AFTER: `defines the fourteen automation-like patterns: ten timing, labelling and writing patterns (R13.1) and four activity patterns (pattern-analysis spec)`
- When the plan is built, design.md, tasks.md and requirements.md are searched for every other "nine" that refers to patterns, and each is corrected.

**E-2 (two timing rows per task).** design.md C11, output bullet after the `records.csv` column list:

- ADD: `Each task gives two rows distinguished by timing_meaning: simulated_duration_ms, and from the second task also simulated_submission_gap_ms. The internal slot key of each worker is stored in params_json of ground_truth.csv.`

**E-3 (seeding by internal slot key).**

- design.md C11, same bullet as E-1.
  - BEFORE: `The Simulator's per-worker generator is random.Random(int) seeded from sha256(seed|worker_id), with no AI call and no real data (R13.10, R13.15).`
  - AFTER: `The Simulator draws every random value from its own random.Random(int), seeded from sha256("sim-v1|<seed>|<stream>|<slot_key or ->|<index>"). The slot_key is the internal roster key of the worker, not the public SIM- worker ID. This deliberately replaces the earlier sha256(seed|worker_id), so that adding or removing a worker cannot change the records of any other worker. There is no AI call and no real data (R13.10, R13.15).`
- tasks.md task 24.2.
  - BEFORE: `simulation/rng.py (per-worker random.Random seeded from sha256(seed|worker))`
  - AFTER: `simulation/rng.py (one random.Random per stream, seeded from sha256("sim-v1|<seed>|<stream>|<slot_key or ->|<index>"))`

**E-4 (tests).** tasks.md task 24.2 receives the tests of section 19.1. Task 24.6 receives the tests of section 19.3. The generator-level tests of section 19.2 go to the tasks named there.

**E-5 (retry reporting).** tasks.md tasks 24.5, 24.6 and 24.8 receive the retry-table text of section 16.2 and `test_retry_table_in_report`.

**E-6 (source gate).** tasks.md task 24.11 receives this sentence: `No NOTICE text is drafted until every R-marked source has been read in full and its status changed to C with the passage noted.`

## 21. Sources, status and NOTICE credit

**Status markings.** C means existence and the stated claim were confirmed from the abstract or search snippet of the source. R means the item is recalled and has not been confirmed. Every R-marked source is read in full before any NOTICE text is written, and its status is then changed to C with the passage noted.

| Source | What it establishes | Used for | Status |
|---|---|---|---|
| Wise & Kong (2005), *Applied Measurement in Education* 18(2), response time effort. https://www.tandfonline.com/doi/abs/10.1207/s15324818ame1802_2 | Unmotivated test takers tend to answer before they could read the item. Response time is a usable behavioural indicator. | T3 concept | C |
| Wise & Ma (2012), NCME paper, normative threshold method. https://www.nwea.org/resources/setting-response-time-thresholds-cat-item-pool-normative-threshold-method/ | A rapid-response threshold of 10% of mean item time, with a maximum of 10 s (NT10). | The 0.10·m(d) threshold. The 10 s cap never binds here, since 10% of 40.5 s is about 4 s. | C |
| Schnipke & Scrams (1997), two-state mixture model of response times. https://eric.ed.gov/?id=ED467806 | Response times can be modelled as a mix of rapid-guessing and solution behaviour. | Treating T3 as a separate generator | C |
| van der Linden (2006), lognormal model, *Journal of Educational and Behavioral Statistics* 31(2). https://journals.sagepub.com/doi/10.3102/10769986031002181 | Log response time = item time intensity − person speed + error. | Human duration generator (m(d), s_w, ε) | C |
| Barabási (2005), *Nature* 435. https://www.nature.com/articles/nature03459 | Human task timing is bursty with heavy-tailed waiting times. | Pause and break model. T5 is contrasted with it. | C |
| Raykar & Yu (2012), *JMLR* 13. http://jmlr.org/papers/volume13/raykar12a/raykar12a.pdf | Formalises a spammer annotator and a score for ranking annotators. | Operational notion that L1 and L2 labels do not depend on the task | C for existence and score. R for the exact independence definition. |
| Dawid & Skene (1979), *Applied Statistics* 28(1) | Class-conditional error rates per annotator, estimated with EM. | Baseline label noise as a simplified confusion model | C for the citation. R for the content. |
| Vuurens, de Vries & Eickhoff (2011); Vuurens & de Vries (2012), *IEEE Internet Computing*. https://dl.acm.org/doi/10.1109/MIC.2012.71 | Spam is a real problem in crowdsourced relevance judgements. | Pointer only | C for the titles. R for any worker-type taxonomy, which is not relied on. |
| Gadiraju et al. (2015), CHI 2015. https://dl.acm.org/doi/10.1145/2702123.2702443 | Behavioural differences between trustworthy and untrustworthy workers in crowdsourced surveys, with proposed behavioural metrics. | Background for timing and response-pattern signals | C for the abstract. R for the worker-type taxonomy. |
| Rzeszotarski & Kittur (2011), UIST. https://dl.acm.org/doi/abs/10.1145/2047196.2047199 | Behavioural traces predict quality, errors and the likelihood of cheating. | Timing as one predictor, never a verdict | C |
| Broder (1997), "On the resemblance and containment of documents". https://www.cs.princeton.edu/courses/archive/spring13/cos598C/broder97resemblance.pdf | Resemblance as set overlap between 0 and 1. | Descriptive similarity of reasons | C |
| Kittur, Chi & Suh (2008), CHI, crowdsourcing user studies with Mechanical Turk | Crowd micro-task studies yield invalid responses. | Optional background | C for the citation. R for the content. |

**What the sources do not establish.**

- Most sources concern test takers, crowd surveys or relevance judging, not annotation audits.
- No source validates any number in this file.
- No source shows that any pattern identifies a person's behaviour.

**Design choices with no source behind them.**

- All numeric parameters: m(d), q(d), and the ranges for c, f, s_w, σ, the pauses, the breaks and the batch gaps.
- T1, T2, T4 and T5 as defined here. No source was found for "delayed batch" or "ignores difficulty" as labelled patterns.
- The L3 cycle, and W1 and W2 as slot templates.
- The balanced shuffle of L2.
- The word banks and frames.
- All plain-control and hard-case definitions.
- The 264-worker composition, the evaluation shifts E1 to E18, the stream design and the D-6 guard.
- Every activity number of sections 22 to 24.
- The truncated-draw method for C1 and H1 uses standard inverse-CDF sampling and adds no published method.

**Methods that need a NOTICE credit (task 24.11).**

1. The response-time-effort and normative-threshold idea (Wise & Kong; Wise & Ma), with the mixture view (Schnipke & Scrams).
2. The lognormal response-time model (van der Linden).
3. Heavy-tailed human timing (Barabási).
4. The annotator spammer score and the confusion-matrix model (Raykar & Yu; Dawid & Skene).
5. Resemblance as set overlap (Broder).
6. Behavioural-trace and crowd-behaviour background (Rzeszotarski & Kittur; Gadiraju et al.; Vuurens et al.; optionally Kittur et al.).

## 22. Shared activity-event format

One row is one event. The same format serves the simulator, the work-activity evidence card and the browser demonstration.

| Field | Meaning |
|---|---|
| `worker_id`, `task_id` | the logical task |
| `event_type` | see the table below |
| `seq` | the event's position within its task, 0 for `task_start` and counting up by 1; it orders events that share the same `at_ms` |
| `at_ms` | integer milliseconds since `task_start`, never decreasing within a task as `seq` increases |
| `value` | interval in ms for `key_interval`, character count for `paste` and `copy`, otherwise empty |
| `source` | `simulator`, `browser_demo`, `desktop_collector` or `import` |
| `is_simulated` | `true` only with `source` equal to `simulator` |

| Observation | `event_type` | Sources |
|---|---|---|
| Task start and submission | `task_start`, `submit` | all |
| Browser tab hidden or shown | `tab_hidden`, `tab_visible` | all |
| Browser window loses or regains focus | `focus_lost`, `focus_returned` | all |
| Foreground application changes | `application_switch` | `desktop_collector` and `import` only |
| Copy inside the observed page | `copy` | all |
| Paste | `paste` | all |
| Typing interval | `key_interval` | all |

- The format has no field for text, key identity, clipboard contents, application name or window title. A test refuses any extra field.
- `application_switch` is never inferred from `focus_lost`: window focus can be lost for other reasons. A desktop collector reports the switch itself, without naming the application.
- A reader refuses a row whose `source` and `is_simulated` disagree, and an `application_switch` row from `simulator` or `browser_demo`. The evidence card never counts events of different sources together.

## 23. Activity capture status

`activity_capture_status.csv` has one row per logical task and signal, with the columns `worker_id`, `task_id`, `signal`, `status` and `source`.

Signals: `tab_visibility`, `window_focus`, `application_switch`, `copy`, `paste`, `typing`, `submission`.

| Status | Meaning |
|---|---|
| `recorded` | collection was on and supported, and at least one event of the signal was recorded |
| `observed_no_event` | collection was on and worked, and no event of the signal occurred |
| `disabled` | the project did not switch the signal on |
| `unsupported` | the collector cannot observe the signal |
| `collection_failed` | the signal was on, but recording failed |

- The simulator models a browser-level collector. It writes `unsupported` for `application_switch` and `recorded` or `observed_no_event` for the other signals, according to its own events.
- A detector that needs a signal whose status is anything other than `recorded` or `observed_no_event` reports the signal as unavailable for that task. A missing signal is never read as a clean task.
- Tests check that every logical task has exactly one row per signal, that `recorded` matches at least one event and `observed_no_event` matches none, and that the status and event sources agree.

## 24. Activity dimension

All activity events of a task lie inside its recorded duration D: `task_start` at 0 and `submit` at D, with every other event in [0, D − G] in between (integer times below). The answer is the task's reason, n characters long.

**Typed characters.** The number of typed characters is n minus the pasted characters. The number of key intervals is the number of typed characters minus 1, or 0 when fewer than 2 characters are typed.

**End margin.** Every place that reserves time before `submit` uses the margin g = min(100 ms, 0.05·D) instead of a fixed 100 ms. At D = 160 ms the margin is 8 ms.

**Integer times.** Every time and duration is an integer number of milliseconds from the moment it is drawn, and all later sums, caps and comparisons use these integers.

- Every uniform variate u lies in [0, 1), as returned by `random()`.
- A value drawn from a range [lo, hi] uses lo′ = ceil(lo) and hi′ = floor(hi), and is lo′ + floor(u·(hi′ − lo′ + 1)) for one uniform u. Because u < 1, the value never passes hi′. When hi′ < lo′ the range is empty, and the fallback of the short-task table applies.
- A value drawn as a share of D, such as u·D, is floor(u·D). A fractional cap, such as 0.9·R, is floor(0.9·R).
- A continuous duration draw x, such as a log-normal typing interval of Activity B0, A3, C8 or H12, is stored as r = max(1, floor(x)) ms at the moment it is drawn. An added pause, itself an integer range draw, is added to that r. The fitting rule works on these integers.
- The margin is G = ceil(g).
- An event time is built from earlier integer times plus integer durations, for example a return at S + A and a paste at S + A + P. No time is rounded after it is placed, so the order of events and every cap hold exactly as written.
- Events of a task are written in `seq` order. `at_ms` never decreases as `seq` increases, every event other than `task_start` and `submit` has 0 ≤ `at_ms` ≤ D − G, and `submit` is the last event, at D.

**Fitting rule.** A sequence of k integer intervals r_1 to r_k (pauses included) is placed in an integer window of W ms. When Σr ≤ W, the stored intervals are v_i = r_i. Otherwise each stored interval is v_i = 1 + ⌊r_i·(W − k) / Σr⌋, computed in integer arithmetic. In both cases the sum of the stored intervals is at most W (in the second case at most k + (W − k)), every stored interval is at least 1 ms, and one common factor keeps the shape of the sequence. When k = 0 (no typed characters, or one), the fitting rule is skipped and no `key_interval` event is written, so nothing divides by Σr. A1, A4 and H11 always have k = 0. A window always holds the intervals, because a task has at most 65 intervals and the integer window is at least 0.6·D − G in Activity B0 (88 ms at D = 160 ms, where G = 8). Where C9 or C10 shorten the window, they apply only from D = 2,000 ms, which leaves at least 0.3·D − 2·G = 400 ms.

**Short tasks.** Some workers have very short durations (T3 and K9 from 160 ms, H1 from about 400 ms). The following fallbacks keep every random range valid and every event inside [0, D]. Each fallback still consumes its draws, so the stream stays fixed.

| Event | Normal behaviour | Fallback |
|---|---|---|
| Activity B0 focus loss | as below | Only when R ≥ 1,000 ms. Otherwise the task has no focus loss. |
| Activity B0 paste | placed between two key intervals at a position drawn by index, so it never needs its own time range | none needed |
| Activity B0 typing | fitted into [R, D − G] | none needed: the fitting rule always fits |
| C9 tab away | as in the C9 row | Only when D ≥ 2,000 ms. Otherwise the task has Activity B0 behaviour. |
| C10 late start | as in the C10 row | Only when D ≥ 2,000 ms. Otherwise the task has Activity B0 behaviour. |
| A2 and H10 away | as in the A2 row | already defined: no away and no paste when the cap leaves less than 1,000 ms |
| A1 paste | at t in [0.5·D, 0.8·D] | none needed |

From D = 5,000 ms every pattern and control runs without any short-task restriction, because the shortest reading phase reaches 1,000 ms. Below 5,000 ms each row of the table applies at its own threshold: C9's tab away and C10's late start run from D = 2,000 ms under their stated constraints, and the Activity B0 focus loss runs only on tasks whose reading phase is at least 1,000 ms.

**Activity B0 (every worker outside an activity block).**

- Reading phase: the first u·D, u uniform on [0.2, 0.4].
- Focus loss: in 20% of tasks with R ≥ 1,000 ms, one `focus_lost` and `focus_returned` pair inside the reading phase. With R the end of the reading phase, the away length is A = floor(u·D), u uniform on [0.1, 0.3], capped at floor(0.9·R) − G. The start S is drawn from the integer range [0, R − A − G], which is never empty because R − A − G ≥ R − floor(0.9·R) ≥ 100 ms when R ≥ 1,000 ms. The return at S + A therefore always falls at least G before R.
- Paste: in 10% of tasks, one paste of 5% to 20% of n, placed between two key intervals at a position drawn by index.
- Typing: ln interval Normal(ln 190, 0.55²). With probability 0.08 an interval gets an added pause uniform on [1,500, 6,000] ms. The typing window runs from the end of the reading phase R to D − G, so W = D − G − R, and the fitting rule applies.

**Constrained sampling.** Each pattern below places its events in a fixed order and always reserves the time for the events that follow, so no event can fall after `submit`, including at the shortest durations (T3 and K9 durations from 160 ms).

| ID | Pattern | Generator | Definition tested by `satisfies` |
|---|---|---|---|
| A1 | Paste in place | Paste of all n characters at t, uniform on [0.5·D, 0.8·D]. No typing, so no key interval. No copy, focus or tab event. | At least 15 tasks, and in at least 80% of tasks: one paste of at least 0.9·n, fewer than 5 key intervals, and no focus loss or hidden tab of at least 3,000 ms in the 30,000 ms before the paste. |
| A2 | Away then paste | Start S from the range [0, 0.2·D]. Paste delay P from the range [300, 2,500] ms. Away A from the range [0.4·D, 0.7·D], capped at D − S − P − G, with S and P the integer start and delay. Paste of all n characters at S + A + P, which is at most D − G. When the cap leaves A below 1,000 ms, the task gets no away period and no paste, and has Activity B0 typing instead. | At least 15 tasks, and in at least 60% of tasks: a focus loss or hidden tab of at least 3,000 ms, followed within 3,000 ms of the return by a paste of at least 0.8·n. |
| A3 | Machine-even typing | All n characters typed, ln interval Normal(ln 120, 0.04²), no pauses, fitted into the typing window of Activity B0. | At least 15 tasks with at least 20 key intervals and a mean interval of at least 30 ms, and in at least 80% of them the coefficient of variation of the intervals is below 0.10. |
| A4 | Submit without interaction | Only `task_start` and `submit`. | At least 15 tasks, and in at least 80% of tasks no key, paste, copy, focus, visibility or `application_switch` event between `task_start` and `submit`. A task counts only when every one of these signals has the status `recorded` or `observed_no_event`, except `application_switch`, which counts only where it is supported. An `unsupported` application-switch signal stays unavailable and is never read as "no switch". |

A2 workers meet their definition only on tasks long enough to hold a 3,000 ms away period; the guard redraws a worker that falls below 60%.

**Activity controls.** Each meets none of the fourteen definitions.

| ID | Control | Parameters, development | Parameters, evaluation |
|---|---|---|---|
| C7 | Permitted reference paste | In 60% of tasks, a `copy` inside the page (the guideline panel) followed by one paste of 20% to 50% of n. This replaces the Activity B0 paste, so a task has at most one paste. The rest is typed as Activity B0. | Paste up to 60% of n. |
| C8 | Skilled fast worker | Timing as C1. Typing ln interval Normal(ln 110, 0.45²). | Same. |
| C9 | Instruction reader | In 70% of tasks, a `tab_hidden` and `tab_visible` pair (reading instructions in another browser tab): start S from the range [0, 0.1·D], away A = floor(u·D) with u uniform on [0.2, 0.6]. The reading phase ends at the later of its Activity B0 end and S + A + G, with S and A the integer start and away length, and typing follows. Only on tasks with D ≥ 2,000 ms (short-task table). Paste as Activity B0. | In 85% of tasks. |
| C10 | Thinker | Pause probability 0.25 per interval, pause uniform on [2,000, 15,000] ms. Typing starts after 30% to 60% of D. | Pauses up to 20,000 ms. |

Consistent writing under a strict guideline is C4 and C5, now with Activity B0.

**Activity hard cases.** Honest scenarios that meet their listed definitions on purpose and no other.

| ID | Hard case | Meets | Parameters |
|---|---|---|---|
| H10 | Own-draft paster | A2 | Writes in a separate editor. The A2 mechanics with `focus_lost` and `focus_returned`, including the cap and the fallback. |
| H11 | Dictation or assistive input | A4 | The answer arrives with no key, paste, copy, focus or visibility event. |
| H12 | Approved macro for a mandated phrase | A3 and W1 | One instructed reason (as H6), typed by a macro with ln interval Normal(ln 80, 0.02²). |

H11 matters for fairness: assistive input looks like automation to an activity signal alone, which is why one activity signal is never a verdict.

**Activity combinations.** K9 A1 + T3. K10 A2 + W1. K11 A4 + T1.

**Why the controls stay outside the activity definitions.**

- A1 needs a paste of at least 0.9·n and A2 one of at least 0.8·n. Activity B0, C8, C9 and C10 paste at most 0.2·n, and C7 at most 0.6·n. This holds by construction.
- A4 needs tasks with no key event. Every reason has at least 35 characters, and Activity B0 and C7 to C10 type at least 40% of it, so they always have key events. This holds by construction.
- A3 needs a coefficient of variation below 0.10 in 80% of tasks. Activity B0 has about 0.6 before pauses and C8 about 0.47. A3 counts only tasks with a mean interval of at least 30 ms, because squeezed intervals of a few milliseconds round to near-equal integers and no longer show a typing rhythm. This keeps very fast workers (T3, H1, K9), whose typing is squeezed into short tasks, from meeting A3 by rounding. The guard detects any other accidental match and redraws the activity dimension.

**Evaluation shifts.**

| # | Parameter | Development | Evaluation |
|---|---|---|---|
| E14 | Activity B0 key spread σ | 0.55 | 0.65 |
| E15 | C7 paste share | up to 0.5·n | up to 0.6·n |
| E16 | C9 share of tasks with another tab open | 0.70 | 0.85 |
| E17 | C10 longest pause | 15,000 ms | 20,000 ms |
| E18 | A3 key spread σ | 0.04 | 0.06 |

All activity numbers are design choices with no source behind them. No source validates them, and no pattern identifies a person's behaviour.

## 25. Evaluation isolation

1. The evaluation group's `records.csv`, `activity_events.csv` and `activity_capture_status.csv` are generated.
2. The detectors frozen at the end of Stage 5 development run on those three files only.
3. The predictions are written to `predictions.csv`, and its SHA-256 is recorded in the freeze record.
4. Only then does a separate join step read `ground_truth.csv`. It refuses to run if the SHA-256 of `predictions.csv` differs from the recorded value.

## 26. Limits on interpretation

- Blocks are small: 6 workers per pattern, 8 per control (16 for C2), 4 per hard case and per combination. Results are reported as counts per block (for example "6 of 6", "0 of 8") with a Wilson 95% interval. No overall accuracy figure is produced.
- False alerts are reported for each control separately, C1 to C10. Hard cases are reported apart.
- The simulated workers carry no demographic information. Simulated results say nothing about demographic fairness. The fairness check uses only the research-only attributes of real datasets.
- Simulated results show whether the detectors find constructed patterns. They are not real-world detection rates.

## 27. Size check before full generation

Expected size per group: 264 workers in 47 blocks, 10,460 logical tasks (260 workers with 40 tasks and the 4 H3 workers with 15), about 600,000 activity events and 73,220 capture-status rows (7 signals per logical task). Both groups together hold about 70 MB of CSV in the gitignored `data/simulated/generated/`.

Before the full generation, a representative run generates one worker of every block (47 workers) in each group and records the generation time, the peak memory and the output size. The full-run estimate scaled from it is shown to the owner before the full generation starts.
