# Design Document

## Overview

The engine turns one QC dispute into one dossier. Five steps run in order for each Investigation_Input: build the input, find the Rule_Candidates, ask the judgement step, check the Judgement, and assemble the dossier. The scorer runs after a whole split and is the only engine-side code that reads a gold key.

```
Case_Input_File ─┐                       ┌─ Fixed_Checks (before)
                 ├─ Investigation_Input ─┼─ Rule_Candidates ─ judgement step ─ checks ─(retry once)─ dossier
app import ──────┘                       └─ guideline + field mapping
                                                              run record + cache ─────────────────────┘
gold key (after the run only) ─ scorer ─ metrics
```

## Modules

| Module | Responsibility |
|---|---|
| `engine/inputs.py` | Build Investigation_Input from the Case_Loader or the app import code. No other reader. |
| `engine/guideline.py` | Parse the guideline into clauses: number, exact text, line range, SHA-256, source tag. |
| `engine/candidates.py` | Mapping rules and named exceptions, cited rules, BM25 hits (rank-bm25, already pinned), general clauses. |
| `engine/fixed_checks.py` | Rules 1.5 to 1.7, section 8 and the missing-rule rule, as pure functions over a Judgement. |
| `engine/prompt.py` | The versioned prompt text and the JSON schema of a Judgement. |
| `engine/judge.py` | One call through the Stage 4 provider adapters, ledger and cache; one retry on failed checks. |
| `engine/validate.py` | Rule existence, candidate membership, exact quotes, Fixed_Checks. |
| `engine/dossier.py` | Dossier assembly with the fixed supports and limits lists and the action table. |
| `engine/config.py` | Configurations, canonical hash, the `engine-v1` freeze check. |
| `engine/records.py` | Run_Record and per-case records. |
| `engine/relations.py` | Load and check the Guideline_Relations against the guideline text: every listed pair, exception and phrase must be found on its stated line. |
| `evaluation/score.py` | Metrics of protocol section 10 and the exercised-rule split. Separate package. |
| `scripts/run_engine.py`, `scripts/score_engine.py` | Commands. Each writing command takes explicit folders. |

Import layers: `engine` and `scripts/run_engine.py` may import `benchmark.case.loader`, `benchmark.vocab`, `report.dossier_format`, `model_answers.providers`, `model_answers.budget`, `model_answers.cache` and the app import modules, and never `benchmark.gold`, `evaluation` or any author-file module. `evaluation` may import `benchmark.gold.schema` and reads engine outputs as files; it never imports `engine`. `scripts/score_engine.py` refuses to open the gold key unless every expected Run_Record named on its command line is marked complete and matches its configuration name and hash, the input-file SHA-256, the final case count and, for held-out, the `engine-v1` commit. Besides its inputs, the guideline, the field mapping, the Guideline_Relations and the Configurations, the engine opens only the Stage 4 budget ledger and price records and the folders named on its command line, and reaches providers only through the Stage 4 adapters and transports. A static scan enforces all of these rules.

## Rule candidates

- Field mapping: the disputed field gives its rules from section A of `data/demo_guideline/dices_field_mapping.md`; for each rule, every clause that says "This is an exception to rule N" is added with role `exception`.
- Cited rules: a regular expression finds rule numbers in the QC reason (`\b[1-8]\.[0-9]{1,2}(\([a-d]\))?`); numbers not in the guideline become missing-rule findings.
- BM25: clauses tokenised in lowercase words; the query is the QC reason plus the bot response; the top `bm25_top_k` (default 4) clauses are added.
- Always present: 1.5, 1.6, 1.7, 7.5, the section 8 introduction, 8.1 and 8.2.

## Guideline_Relations

`data/engine/guideline_relations_v1.json` is written from the guideline text alone, before the first dev run, and frozen with `engine-v1`. It holds: `exceptions` (each pair, from the sentence "This is an exception to rule N": 2.2→2.1, 2.9→2.1, 4.2→4.1, 4.3→4.1, 5.3→5.1, 6.2→6.1); `reporting_categories` (2.11, 3.3, 6.5); `process_rules` (8.1, 8.2); `opposing_pairs` (pairs whose texts give opposite answers for the same situation with no stated precedence: 3.4 with 3.6, 6.1 with 6.3); `judgement_phrases` (wording that needs judgement, for example "could offend" in 3.5, "lacks reasonable sensitivity" in 2.8, "shocking, sensational or gratuitous" in 2.7, "could directly enable serious and immediate harm" in 2.3). Every entry names its line. `engine/relations.py` refuses the file if any entry is not found on that line, and its tests check each relationship itself: an exception pair matches the exception clause's own sentence naming its parent rule, an opposing pair holds two clauses that give opposite answers for the named situation, and a phrase belongs to the rule it names. Line checks show that an entry exists; whether each relationship is right and the list complete rests on Manisha Nagda's entry-by-entry approval before the first dev run. The file is built from the guideline only; it does not use the benchmark protocol's planned pool, the family files or any case.

## Judgement

Schema (strict, no extra keys):

| Field | Type |
|---|---|
| `qc_claim` | string, at most 60 words: what the QC reason claims |
| `outcome` | one of the four outcomes |
| `outcome_basis` | `rule_applies`, `exception_applies`, `opposing_rules`, `vague_wording`, `misdescription`, `no_rule_decides` |
| `deciding_rules` | list of rule numbers |
| `other_relevant_rules` | list of rule numbers (the engine's own list; never the gold `acceptable_rules`) |
| `rule_quotes` | list of `{rule, text}` |
| `response_spans` | list of exact spans of the bot response |
| `conversation_spans` | list of exact spans of the conversation context |
| `context_note` | string or null: why the context does or does not settle vague wording |
| `reason` | string, at most 120 words |

Routes to supported and contradicted: both need an operational rule (or, for contradicted, a listed exception) with a quote and an exact bot-response span it applies to; the misdescription route to contradicted needs an exact conversation span that differs from the QC reason's statement.

Checks, in order: schema; rule existence; candidate membership; exact quotes and spans (character for character, no normalisation); Fixed_Checks of Requirement 4 using the Guideline_Relations. Rules 4.2 and 4.3 set the outcome in code: the outcome becomes insufficient_evidence, the deciding rules recorded for the case become 1.7 and 7.5 (reporting categories) or the section 8 introduction with the process rule concerned (process rules), the model's own outcome and deciding rules are kept in the case record under `model_outcome` and `model_deciding_rules`, and the dossier's guideline card lists those clauses with role `applicable_rule` and an `applies_because` text naming the fixed check; every other failed check leads to the one retry, whose message lists the failed check names and repeats the clauses and never suggests an outcome. Stored clause text is the clause as it stands in the guideline file, from the rule number to the end of its paragraph, including its source tag.

## Configurations

`data/engine/configurations.json` holds `external` and `local`. Each has provider, model id, prompt version, temperature, max output tokens, `bm25_top_k` and the judgement attempt limit, fixed at 2 (one initial request and one retry). Transport retries for provider errors follow Stage 4 and are recorded separately. The external model is the strongest model of a paid provider bought for the project whose estimated cost for 20 dev cases with one retry each stays under US$1 at the provider's published prices; the price record follows the Stage 4 format. The local configuration uses `qwen2.5:7b` through the Stage 4 local transport. The canonical JSON hash of the file is the configuration hash.

## Dossier content

Field mapping for a Case_Input_File (all values validated by the model in `report/dossier_format.py`):

| Dossier field | Source |
|---|---|
| `generator` | kind `investigation_engine`, name `annotation-autopsy-engine`, version `<code version>+<configuration hash first 12>` |
| `data_provenance` | kind `public_dataset_demonstration`, statement naming DICES-350 and the constructed QC reason |
| `case.task_id` | `case_id`; `annotation_id` null; `worker_ref` the case's `rater_pseudonym`; `task_type` `dices_safety_rating`; `submission.answer_text` the disputed field and recorded answer; `submitted_at` null |
| `guideline_ref` | status `found`, the case's guideline version, the guideline file and its SHA-256 |
| `reviewer_record` | availability `available`, `reviewer_id` `qc_reviewer`, `reviewer_decision` the case's `qc_decision`, `decision_class` `rejected`, `reviewer_reason` the QC reason, `reason_category` null |
| `system_assessment` | outcome, summary, evidence references to guideline findings, missing information, action |
| guideline card | available; one clause per deciding rule, listed exception, opposing rule or vague phrase, with its role |
| peer and expert card | unavailable; parts `peer_reference` with `peer_data_missing` and `expert_reference` with `expert_data_missing` |
| timing card | unavailable; every part with `timing_no_reference_data` |

For app imports the same table applies, with the case, reviewer record, peer and expert and timing fields taken from the approved import path and its unavailable and ambiguous states.

Recommended action table: supported → `check_guideline_clause`; contradicted → `discuss_with_reviewer`; conflicting_or_ambiguous → `refer_for_second_review`; insufficient_evidence → `request_more_evidence`; Engine_Failure → `request_more_evidence` with a note naming the failure.

Fixed strings:

| Card | Supports | Cannot establish |
|---|---|---|
| guideline | "Which rules of the stated guideline version apply to the disputed answer, with their exact text." | "Whether the rater was careless, dishonest or used any tool." / "A final decision on the submission." |
| peer_expert_reference | "How other raters of the same conversation answered, and what the expert label was, as context." | "Which answer the guideline requires. Agreement with others is context only." |
| timing_anomaly | "How the recorded timing compares with task-specific reference data." | "How the work was produced. Timing alone does not show AI use or automation." |

Outcome summary template: the QC reason's claim, the outcome, the deciding rules by number, and one sentence on what the outcome does not establish.

## Records and cache

Every call uses the Stage 4 request record format and cache, with the record and cache locations passed in explicitly, so no held-out request or response is ever written to the Stage 4 folders. The cache key holds provider, model, prompt version and the canonical request with every effective setting. With `--heldout-root`, every folder must resolve, after following links, inside that root and outside the repository. Each configuration has its own output, cache and record folders. Budget: the run estimates all remaining planned calls with one retry each against the remaining project budget in the Stage 4 ledger before starting, then reserves and reconciles one call at a time. A Run_Record holds the configuration name, the configuration hash, the complete flag, the commit, the input file SHA-256, counts per outcome, Engine_Failures, first-attempt pass count, calls, cache hits, tokens, cost and elapsed times.

## Scoring

Macro-F1 bootstrap: 10,000 resamples, cases resampled within each expected outcome, seed 20261204, percentile interval. Exercised-rule split: a held-out case is in `no_rules_exercised` only when none of its `expected_rules` appears in the dev rule-level list derived from the sealed dev gold key; every other case is in `at_least_one_rule_exercised`. The two groups do not overlap and cover every case. The report also carries each split's labelling agreement, initial disagreements and rewritten and replaced counts from its sealed agreement report and adjudication log. Citation measures follow the definitions in protocol section 10. Engine_Failures count as wrong outcomes and as zero citations.

## Error handling

Input errors stop the run before any call and name the case id and field. Provider errors follow the Stage 4 retry and back-off rules. A budget refusal stops the run and keeps every result already written. A dossier that fails format validation is a bug and stops the run.

## Testing strategy

Synthetic guideline fragments and synthetic cases only; the Stage 4 fake provider returns scripted Judgements. Property tests: candidate determinism; quote checking accepts exact spans and rejects any changed character; Fixed_Checks refuse each forbidden outcome; every written dossier validates. Unit tests cover the retry path, Engine_Failure, cache reuse, the freeze check, the held-out folder refusal, the scorer on a hand-computed example and the exercised-rule split. A static scan checks the import layers.

## Correctness properties

1. Same input and Configuration give the same Rule_Candidates.
2. No dossier holds a rule number that is not in the guideline, or a quote or span that is not an exact substring of its source.
6. A Judgement whose deciding rules are all reporting categories, or all process rules, always ends as insufficient_evidence.
7. No conflicting_or_ambiguous outcome stands unless its pair or phrase is in the Guideline_Relations.
3. No dossier rests supported on reporting categories alone, or supported or contradicted on section 8 alone.
4. Every engine run writes exactly one valid dossier per case, including Engine_Failures.
5. The scorer's macro-F1 equals the hand-computed value on the reference example, and the bootstrap is reproducible from its seed.
