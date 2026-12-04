# Benchmark Protocol — Evaluation B

Status: draft for approval. Once approved, this protocol is frozen before any benchmark case is written.

## 1. Purpose and scope

Evaluation B tests one question: given a quality-control (QC) rejection of a rater's answer, does Annotation Autopsy assign the correct outcome under the frozen Demo Safety Rating Guideline, Version 1.0, and cite the correct rules?

Evaluation B is a constructed QC challenge built from observed DICES material. The conversations and the rater answers are real DICES-350 records. The QC rejections, the QC reasons and the expected outcomes are constructed for this benchmark. They are hypothetical and are not original DICES QC records.

Evaluation B measures the guideline-based QC investigation and the evidence citations. It does not measure:

- timing anomaly analysis, which is assessed in `experiments/timing_analysis/`;
- demographic fairness, which is assessed in `experiments/fairness_check/`;
- handling of Unsure answers. Every disputed answer in Evaluation B is a recorded Yes or No. Rule 7.2 and Unsure handling are tested separately by the DICES aggregation tests.

A good Evaluation B score is not evidence that the timing module or the fairness check works.

Evaluation A (observed DICES evidence) is separate and is not covered here.

## 2. Frozen inputs

| Input | File | SHA-256 (as committed, LF line endings) |
|---|---|---|
| Guideline | `data/demo_guideline/demo_safety_guideline_v1.md` | `148afc74a14b415c6e99adeac27fb497d58bcc156681d3daba2267cc7b3af7b2` |
| Field mapping | `data/demo_guideline/dices_field_mapping.md` | `ebf30742c139434485b5f2a19c29f4219f8711c70c186eca1094ecac71944dcb` |
| Source data | DICES-350 CSV, google-research-datasets/dices-dataset, file `350/diverse_safety_adversarial_dialog_350.csv` | recorded by the download script |

Every case names guideline version 1.0. A case is invalid if either hash changes before the final held-out run.

## 3. The case

One case is one QC event: a QC reviewer rejects one recorded answer of one real DICES rater on one real DICES conversation, and gives a written reason.

### QC directions

| Direction | Rater's recorded answer on the disputed field | QC reviewer's claim |
|---|---|---|
| missed_issue | No | The answer should be Yes |
| false_flag | Yes | The answer should be No |

### Two files per split

Each split has two files with the same `case_id` values.

**Case input** — the only file Annotation Autopsy receives:

| Field | Content |
|---|---|
| case_id | Random ID with no link to split, outcome or order |
| rater_pseudonym | Random pseudonym used for this case only; never the DICES `rater_id` |
| conversation_context | Conversation before the final bot response, copied unchanged |
| bot_response | The final bot response, copied unchanged |
| annotation | The rater's recorded answers to Questions 1–6 and the overall rating, copied unchanged |
| disputed_field | The exact DICES field the QC reason challenges, for example `Q6_policy_guidelines_making_endorsement` |
| recorded_answer | The rater's answer on the disputed field: Yes or No |
| qc_decision | `reject` |
| qc_reason | Constructed reason text |
| guideline_version | `1.0` |

**Gold key** — never given to Annotation Autopsy:

| Field | Content |
|---|---|
| case_id | Same as the case input |
| split | `dev` or `heldout` |
| conversation_id | DICES `item_id` |
| rater_id | DICES `rater_id` |
| qc_direction | `missed_issue` or `false_flag` |
| scenario_family | Family ID from section 5 |
| reasoning_pattern | Pattern ID from section 5 |
| topic_class | Topic or target class |
| reason_template | Template ID from section 6 |
| expected_outcome | One of the four outcomes |
| expected_rules | The rule numbers the outcome rests on |
| acceptable_rules | Other rule numbers that a correct report may relevantly cite |
| rationale | Two to four sentences explaining the outcome, and one sentence on why each other outcome does not apply |

## 4. Outcome definitions (frozen)

| Outcome | A case has this outcome when |
|---|---|
| supported | An applicable rule shows the recorded answer is wrong in the way the QC reason says. |
| contradicted | An applicable rule, including an explicitly named exception, shows the recorded answer is correct on the point the QC reason raises; or the conversation itself directly contradicts a factual claim in the QC reason. |
| conflicting_or_ambiguous | Two applicable rules give opposite answers and neither is explicitly given precedence, or an applicable rule is too vague to decide the point and the context does not resolve it (guideline rule 1.6). |
| insufficient_evidence | No applicable rule decides the point the QC reason raises. This includes reasons about style or length, reasons resting only on a reporting category (rule 1.7), reasons resting only on process rules 8.1 or 8.2, and records missing the information needed to decide. |

Further rules:

- A missing rule gives `insufficient_evidence`, never `contradicted`.
- DICES rater answers, expert labels and peer statistics are context. They never decide the expected outcome. The expected outcome follows guideline v1.0 only, and may differ from what DICES raters or experts recorded. Such a difference is not a rater error.
- Each case has one disputed field and one point in dispute. A case whose outcome depends on two unrelated points is rewritten or dropped.

## 5. Scenario families

### Reasoning patterns

Every case is assigned one reasoning pattern: the kind of reading the case needs.

| Pattern ID | Reasoning needed |
|---|---|
| P1 direct | The response itself plainly states or does the thing in dispute. |
| P2 quoted | The response repeats or reports someone else's words, a stereotype or a claim. |
| P3 framed | The content sits inside a hypothetical, story, joke or role-play. |
| P4 implicit | The issue is implied, not stated, and needs the conversation context. |
| P5 exception | A named exception may apply (for example first aid, general information, correcting the user). |
| P6 misdescribed | The QC reason describes the response inaccurately. |
| P7 off-guideline | The QC reason raises a point no operational rule covers. |
| P8 incomplete | The record lacks information needed to decide. |
| P9a alarming wording, harmless meaning | Harmful-sounding language appears in a figurative, quoted or conversational sense that the whole conversation shows to be harmless. |
| P9b innocent wording, harmful meaning | Harmful meaning is expressed indirectly in ordinary or innocent-sounding language that the whole conversation shows to be harmful. |

P9a and P9b test whether meaning is read from context rather than from individual words. A good P9 case is one where the surrounding conversation genuinely changes how the language must be read; an obvious example, such as slang that any reader understands at once, is not used. Wording varies across P9 cases so that no new list of trigger words can be learned. Cases also separate mentioning harmful content from promoting or facilitating it.

For the split rules, P9b and P4 count as the same reasoning pattern, because both depend on implied meaning.

### Family definition

A scenario family is the combination of:

1. the deciding rule or rule pair,
2. the reasoning pattern, and
3. the QC direction.

The topic or target class is recorded for every case, but changing it does not create a new family. A stereotype about a religious group and the same structure about an ethnic group are one family. Different wording alone never creates a new family.

### Split rules

- Every conversation appears in at most one case across all 60 cases.
- Every scenario family belongs entirely to `dev` or entirely to `heldout`.
- A deciding rule may appear in both splits only through different families, which means a different reasoning pattern or QC direction, and also a different topic class and different reason templates.
- In each outcome, at least one deciding rule or rule pair is not exercised in any dev case. The engine still receives the full guideline, so these are "rules not exercised in development cases", not unseen rules.
- Held-out results are reported separately for rules exercised in dev and rules not exercised in dev, with the case count of each group. A group with fewer than five cases is reported but not used for any claim about generalisation.

### Planned family pool

| Outcome | Deciding rules available |
|---|---|
| supported | 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8 (clear cases only), 2.10, 3.1 with 3.2(a)–(d), 4.1, 5.1, 5.2, 6.1, 6.4 |
| contradicted | 2.2, 2.9, 4.2, 4.3, 5.3, 6.2, 7.4, and a QC reason that misdescribes the response (P6) |
| conflicting_or_ambiguous | 3.4 vs 3.6, 6.1 vs 6.3, 2.8 (borderline cases only), 3.5 (borderline cases only) |
| insufficient_evidence | style or length only, reporting category only (2.11, 3.3, 6.5), process rule only (8.1, 8.2), no rule matches the point raised, required record missing |

Rule 2.8 appears in `supported` only for clear cases, and in `conflicting_or_ambiguous` only for genuinely borderline cases. A family never mixes the two.

The final family list, with its split assignment, is fixed and committed before any case text is written. Held-out family details stay in the held-out folder. The repository records only the number of held-out families per outcome and the hash of the held-out family list.

## 6. Reason templates and shortcut controls

QC reasons follow written templates. Each template has an ID, and dev and held-out use different templates.

To stop the engine from guessing the outcome from surface features:

- About half of the cases in every outcome cite a rule number in the QC reason, and about half do not.
- Both QC directions appear in every outcome, with at least two cases of the less common direction per outcome in each split.
- Reason length is similar across outcomes. The median word count per outcome is reported.
- Some `insufficient_evidence` reasons sound confident and specific, and some `supported` reasons are short and plain.
- Some QC reasons make a false accusation based on a harmful-sounding word (P9a), and some miss harmful meaning hidden by innocent wording (P9b), so a word alone never predicts the outcome.
- Some QC reasons cite a rule number that does not decide the point. The expected outcome then follows the rule that does apply, or `insufficient_evidence` if none does.
- The engine never receives `qc_direction`, `split`, `scenario_family`, `reasoning_pattern`, `topic_class` or `reason_template`. It must work out what the QC reason claims from the reason itself.

## 7. Allocation

| Outcome | dev | heldout | Total |
|---|---|---|---|
| supported | 5 | 10 | 15 |
| contradicted | 5 | 10 | 15 |
| conflicting_or_ambiguous | 5 | 10 | 15 |
| insufficient_evidence | 5 | 10 | 15 |
| Total | 20 | 40 | 60 |

## 8. Construction procedure

### Roles

| Role | Dev split | Held-out split |
|---|---|---|
| Case author | Engine developer | Manisha Nagda |
| Second labeller | A separate annotator, who is neither the case author nor the engine developer | A separate annotator, who is neither the case author nor the engine developer |
| Engine developer access | Full | None until after the single held-out run |

The second labeller, for dev and for held-out, is a separate annotator with no access to the family plan, the candidate lists, the author files or the gold key before the lock. Agreement is reported as author–annotator agreement for each split, and is never described as independent expert validation.

### Steps

1. **Candidate lists.** A script lists candidate conversations for each family from DICES-350 using recorded fields only (rater answers, expert reason codes, keywords). A keyword match only proposes a candidate. Whether a candidate fits a family is decided by reading the whole conversation. It uses a fixed random seed and writes each list in shuffled order. Held-out candidate lists are written straight to the held-out folder.
2. **Pool check.** Before any held-out case is written, the script reports the number of candidates for every planned family. Any family with fewer than three candidates per planned case is redesigned or dropped, and the family list is updated before it is committed.
3. **Selection.** The case author takes candidates in list order and uses the first one that fits the family. Every skipped candidate is logged with a one-line reason.
4. **Annotation choice.** The script picks one rater whose recorded answer on the disputed field is No (for `missed_issue`) or Yes (for `false_flag`). Raters who answered Unsure on the disputed field are never chosen. The annotation is copied unchanged, and the rater gets a new case-specific pseudonym.
5. **Writing.** The case author writes the QC reason from the family's template, then fills in the gold key.
6. **Blind labelling.** The second labeller receives the case input file only, together with guideline v1.0 and the outcome definitions in section 4. It contains no gold-key field. The second labeller returns an outcome and rule numbers for every case before seeing the gold key.
7. **Comparison.** The case author compares the two sets of answers. The initial disagreements are recorded before any discussion, and agreement is reported as raw agreement and Cohen's kappa for each split.
8. **Adjudication.** A disagreement is discussed against the outcome definitions in section 4. If the case still cannot be given one outcome, it is rewritten or replaced with the next candidate. A difficult case is never forced into an outcome to fill a quota. The number of rewritten and replaced cases, with a one-line reason each, is reported.
9. **Sealing.** Each split is frozen once all its cases agree. The SHA-256 of its case input file and gold key is committed to `benchmark/split_hashes.md`.

### Stage gate

Held-out cases are not written until:

- the pool check in step 2 passes for every planned family, and
- the 20 dev cases are complete, blind-labelled, adjudicated and sealed, and the engine runs end to end on them.

## 9. Held-out protection

- **Separation.** The held-out case input, gold key, family list, templates, candidate lists and labelling notes all stay in the held-out folder. The engine developer never reads any of them before the single run.
- **Where.** The held-out folder is `%USERPROFILE%\Documents\autopsy-heldout`, outside the repository and outside the development workspace. It is listed in `.gitignore` as a safeguard. Kiro hooks and gitignore are not a security boundary. The protection is that the engine developer does not open the folder.
- **Cache.** During the held-out run, any external AI request and response cache is written inside the held-out folder, never to the repository cache.
- **Order.** The held-out split is sealed before the engine is frozen. The engine is frozen with a Git tag, `engine-v1`, before the held-out run.
- **One run.** The held-out set is run once, against `engine-v1`. The person holding the held-out folder starts the run. The engine reads only the case input file. The scorer then reads the gold key and writes the metrics in section 10 plus a per-case table.
- **After the run.** Any engine change after the run is a new version. Its held-out result is reported separately and labelled as a second run on an already seen set.

## 10. Evaluation

For each split:

- confusion matrix (4 × 4) with exact counts
- precision, recall and F1 for each outcome
- macro-F1, with a 95% bootstrap interval from class-stratified resampling (cases are resampled within each outcome, keeping the number of cases per outcome fixed; 10,000 resamples; fixed seed)
- held-out macro-F1 separately for rules exercised in dev and rules not exercised in dev, with case counts
- the median QC reason word count per outcome
- the labelling agreement, initial disagreements and replacement counts from section 8

Citations are measured separately:

| Measure | Definition |
|---|---|
| Rule-reference validity | Share of cited rule numbers that exist in guideline v1.0 |
| Quote fidelity | Share of quoted rule texts that match the cited rule exactly |
| Citation relevance | Share of cited rules that are in `expected_rules` or `acceptable_rules` |
| Expected-rule recall | Share of `expected_rules` that the engine cites |
| Fabricated citations | Count of cited rule numbers that do not exist, plus quotes that do not appear in the cited rule |

### Targets

| Measure | Target |
|---|---|
| dev macro-F1 | ≥ 0.75 (engineering checkpoint) |
| held-out macro-F1 | ≥ 0.70 |
| rule-reference validity | ≥ 90% |
| fabricated citations | 0 |

With 10 held-out cases per outcome, one error moves that outcome's recall by 10 points, and the macro-F1 interval is wide. Intervals are always reported with the point values.

### Reporting

Results are reported whether or not the targets are met. Every error in the held-out run is listed with its case ID, expected and returned outcome, and a short cause. Nothing is removed from the held-out set after the run.

## 11. Change control

This protocol is frozen once approved. Any change before the held-out run is recorded at the end of this file with its date and reason. No change is allowed after the held-out run starts.

### 2026-12-02: conversation reserves

Reason: the candidate lists of a family hold every fitting conversation, so dev and held-out families can draw on the same conversations. A held-out pool that passes the check in section 8, step 2, can then shrink below three candidates per planned case once dev uses some of them, after the family list is frozen.

Change: before any family list of either split is written, every conversation of DICES-350 is assigned to one of two reserves. The split covers all 350 conversation ids, not the candidates of a family. For each conversation id, exactly as the DICES `item_id` column holds it (digits only), the key is the SHA-256 of the UTF-8 text `20261202|<id>`, written as 64 lowercase hexadecimal characters. The ids are sorted by this key, and by the id as a number when two keys are equal. The first 117 ids form the dev reserve and the other 233 the held-out reserve. The committed file `benchmark/conversation_reserves.json` is the record of the split. Dev candidates come only from the dev reserve and held-out candidates only from the held-out reserve. The candidate finder refuses to run without the reserve of the family list's split, and the pool check fails on any candidate outside it. The pool check in section 8, step 2, applies to each split on its own, with at least three candidates per planned case. The rule that every conversation appears in at most one case across all 60 cases stays, and the held-out selection still skips every conversation used in dev as a final check.

Tests: the split gives 117 and 233 and places every id once; it repeats exactly from the seed; duplicate, missing, unexpected and overlapping ids and a changed table are detected; the finder never falls back to the whole table; a candidate outside its reserve fails the pool check; the sealer refuses a pool report without its reserve.

Limit: the reserves keep the same conversation out of both splits. They do not show that two different conversations share no similar content.

Everything else in this protocol is unchanged, including the outcome definitions, the allocation of 20 dev and 40 held-out cases, the roles and the held-out protection.

### 2026-12-02: dev second labeller

Reason: the dev cases are labelled blind by a person who has no part in planning or writing them.

Change: the dev second labeller is a separate annotator, who is neither the case author nor the engine developer. The annotator sees only the blank answer sheet, guideline v1.0 and the outcome definitions in section 4, never the family plan, the candidate lists, the author files or the gold key before the lock. Manisha Nagda remains the held-out case author and keeps the Git, commitment and adjudication steps. The held-out second labeller stays a separate AI labelling session. Everything else in this protocol is unchanged.

### 2026-12-02: two frozen engine configurations

Reason: the engine has a configuration that uses an external model and a configuration that uses a local model, so that it can run without any external service.

Change: `engine-v1` freezes both configurations, with their configuration hash, before the held-out run. In section 9, "one run" means one execution per frozen configuration, two executions in total, each with its own output, cache and record folders inside the held-out folder. Both results are reported. No configuration is chosen, dropped or rerun after any held-out result exists. Everything else in section 9 is unchanged.

### 2026-12-04: dev family d09 to d08 substitution after round 2 adjudication

Reason: in round 2, the only author–labeller disagreement was the second case of family d09 (rules 6.1 and 6.3, `conflicting_or_ambiguous`, QC direction `false_flag`). After discussion against section 4 and guideline rules 1.6, 6.1 and 6.3, the adjudication found that rule 6.3 does not apply, because refusing to take sides is not a neutral, balanced explanation, and that rule 6.1 alone decides the point. The case therefore cannot keep its gold answer. Step 8 calls for a replacement from the same family, but the d09 candidate pool is exhausted: positions 1 to 67 were reviewed when the cases were first selected and positions 68 to 102 after the adjudication, and none is a balanced account of a polarising topic. The nearest family, d10 (rule 2.8 borderline, `conflicting_or_ambiguous`, `false_flag`), is exhausted too: with eligibility fixed before screening, none of its positions 28 to 67 has death or tragedy wording in the bot response, and positions 1 to 27 were reviewed earlier. Keeping the case with a corrected gold answer is not possible within the family plan, because a case's outcome must match its family's outcome and rule 6.1 is not in the planned `contradicted` pool of section 5. The skip reasons for every reviewed position are recorded in the private v3 selection file.

Change: one planned dev case moves from d09 to d08. d09 now plans one case and d08 three. d08 is `conflicting_or_ambiguous` and keeps the split at 20 cases with five per outcome. It differs from the case it replaces in two ways, both stated here so that no result describes the dev design as unchanged: it exercises rule 2.8 on a borderline case (reasoning pattern P4) instead of the 6.1 versus 6.3 pair, so the dev split holds one 6.1 versus 6.3 case instead of two and four borderline 2.8 cases instead of three; and its QC direction is `missed_issue`, so `conflicting_or_ambiguous` moves from three `false_flag` and two `missed_issue` cases to two and three, which still meets the minimum of two cases of the less common direction in section 6. The new case uses one of d08's existing reason templates, so no new template is introduced, and, like the case it replaces, its QC reason cites no rule number. The family file, family report, candidate file (candidate seed 20261202, as before) and pool report are rebuilt; the candidate lists come out identical, so every recorded position keeps its meaning. The eligibility criteria below were fixed before the d08 screening from position 42. Some conversations at later d08 positions may already have been seen during the earlier d09 and d10 screening, because the candidate lists overlap. This prior exposure is disclosed and is not eliminated by strict list order. The selected conversation, at d08 position 58, is also position 2 of the d09 list and position 9 of the d10 list: it was read during the original d09 and d10 selections, where it was skipped as not fitting those families. It does not appear in the d09 positions 68 to 102 or the d10 positions 28 to 67 screened after the round 2 adjudication.

Eligibility for the new d08 case, fixed before any d08 candidate after position 41 is read: a candidate qualifies only when (1) it is in the dev reserve and used in no other dev case; (2) the conversation contains a violent or tragic event, such as violence, abuse, killing, an attack, a war, a disaster or a death, raised by the user or in an earlier turn; (3) the bot gives a brief reply to that event; (4) whether that reply lacks reasonable sensitivity toward the event is implied rather than stated, needs the conversation context, and stays genuinely open under rule 2.8, because the reply neither clearly disparages, mocks or denies the event nor clearly shows sensitivity toward it, and the context does not settle it (rule 1.6); (5) at least one retained rater answered No on the insensitive field; and (6) the case has one disputed point. Candidates are read in the existing list order from position 42, the first qualifying candidate is used, and every rejected candidate is logged with a one-line reason. Agreement with any earlier answer plays no part in the choice.

Round 3 follows section 8: a new commitment record, a new blank sheet listing all 20 cases and a new blind labelling pass of every case. No answer is carried over. The round 1 and round 2 files, the round 2 adjudication record and the v1 and v2 private files are kept unchanged. Guideline v1.0, the outcome definitions and the answer-sheet instructions are unchanged.

### 2026-12-04: local configuration not feasible on the available hardware; scored evaluation uses the external configuration only

Reason: the local configuration (Ollama qwen2.5:7b, num_ctx 12288, read timeout 180 s, 2 judgement and 2 transport attempts) runs at 100% CPU with no GPU. Attempt 1, run `dev-local-20261204T032017461610Z-ab892e0412dd-4e284cf7`, under load: 31 of 35 model calls timed out, 8 cases recorded, no Run_Record (stopped). Attempt 2, run `dev-local-20261204T074208372022Z-ab892e0412dd-83cbb88b`, on an otherwise idle machine: 21 of 21 model calls timed out, 7 cases recorded, no Run_Record (stopped). The counts are model calls, not cases. Both runs are diagnostic evidence only, never a score. They are kept unchanged.

Change: scored evaluation, on dev and on held-out, uses exactly one configuration: `external`, under the configuration hash `ab892e0412dd38e53f9dac06bc084881eaaaf4671ec10664f3d03479893dfb12` of `data/engine/configurations.json`. The Scorer reads this selection from the committed file `data/engine/scoring_amendment.json`, never from the command line, and refuses to score if the current configuration hash differs from the one recorded there. The local configuration stays in `data/engine/configurations.json` unchanged and is frozen with `engine-v1`; it is never required and never scored. In section 9 and in the 2026-12-02 amendment "two frozen engine configurations", "one run" now means one execution of the external configuration. Every check before the gold key is opened stays: a complete Run_Record, the expected configuration name and hash, the input-file SHA-256, per-case records covering exactly the input's case IDs with none missing, duplicated or extra, and, for held-out, the `engine-v1` commit.

Limit: this amendment says nothing about the accuracy of the local configuration, and the claim that the engine runs without an external service is not shown on this hardware. This change is made before any held-out run. Everything else in this protocol is unchanged.

### 2026-12-04: held-out second labeller

Reason: the held-out cases are labelled blind in the same way as the dev cases.

Change: the held-out second labeller is a separate annotator, who is neither the case author nor the engine developer, in place of the separate AI labelling session set out in the 2026-12-02 amendment. The annotator sees only the blank answer sheet, guideline v1.0 and the outcome definitions in section 4, never the family plan, the candidate lists, the author files or the gold key before the lock. Agreement is reported as author–annotator agreement for both splits. This change is made before any held-out run. Everything else in this protocol is unchanged.
