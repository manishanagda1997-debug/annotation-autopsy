# Design Document

## Overview

The engine turns one QC dispute into one dossier. The run command first establishes the Execution_Mode and checks the input path (Requirement 12); no input is opened before that. Then six steps run in order for each Investigation_Input: build the input, run the Pre_Judgement_Checks and build the Rule_Candidates, ask the judgement step, run the Post_Judgement_Checks in their fixed order, whose step 5 applies the fixed outcome overrides and ends the checks when one applies (with at most one judgement retry for any other failure), check the final-record invariant, and assemble the dossier. The scorer runs after a whole split and is the only engine-side code that reads a gold key.

```
--mode + input path check (no input opened before it passes)
        │
Case_Input_File (dev / heldout) ─┐
app import (app_import only) ────┴─ Investigation_Input
        │
Pre_Judgement_Checks: guideline version, missing cited rules, reporting/process citations,
                      field-mapping rules + named exceptions ──► Rule_Candidates (no deciding rule chosen)
        │
judgement step (model) ──► Post_Judgement_Checks steps 1-9 ──(fail, not an override)──► one retry
        │                       step 5: fixed override ──► outcome and basis set in code, checks end
        ▼
final-record invariant (every path, including no-call cases and Engine_Failure)
        ▼
dossier (Appendix A) + per-case record + Run_Record (folders named by Run_ID)

gold key (after a complete expected run set only) ─ scorer ─ metrics
```

## Modules

| Module | Responsibility |
|---|---|
| `engine/inputs.py` | Build Investigation_Input from the Case_Loader or the app import code. No other reader. |
| `engine/guideline.py` | Parse the guideline into clauses: number, exact text, line range, SHA-256, source tag. |
| `engine/candidates.py` | Mapping rules and named exceptions, cited rules, BM25 hits (Okapi BM25 written in the module, no new dependency), general clauses. |
| `engine/modes.py` | Execution_Mode, the input-path checks of Requirement 12 in their stated order, the freeze checks for held-out and the Run_ID. Runs before any input is opened. |
| `engine/precheck.py` | Pre_Judgement_Checks: guideline version, missing cited rules, reporting and process citations, field-mapping rules with named exceptions. Pure functions over the Investigation_Input, the guideline, the field mapping and the Guideline_Relations. |
| `engine/fixed_checks.py` | Post_Judgement fixed rules: the reporting-only and process-only overrides (non-empty lists only), the empty-list rule, the outcome and basis pairs, and the exception, opposing-pair and vague-wording rules (1.5 to 1.7, section 8). Pure functions over a Judgement. |
| `engine/prompt.py` | The versioned prompt text and the JSON schema of a Judgement. |
| `engine/judge.py` | One call through the Stage 4 provider adapters, ledger and cache; one retry on failed checks. |
| `engine/validate.py` | The Post_Judgement_Checks in their fixed order: schema, rule existence, candidate membership, quotes and Spans, then `fixed_checks`. |
| `engine/dossier.py` | Dossier assembly with the fixed supports and limits lists and the action table. |
| `engine/config.py` | Configurations, canonical hash, the `engine-v1` freeze check. |
| `engine/records.py` | Run_Record and per-case records. |
| `engine/relations.py` | Load and check the Guideline_Relations against the guideline text: every listed pair, exception and phrase must be found on its stated line. |
| `evaluation/score.py` | Metrics of protocol section 10 and the exercised-rule split. Separate package. |
| `scripts/run_engine.py`, `scripts/score_engine.py` | Commands. Each writing command takes explicit folders. |

Import layers: `engine` and `scripts/run_engine.py` may import `benchmark.case.loader`, `benchmark.vocab`, `report.dossier_format`, `report.dossier_validate`, `model_answers.providers`, `model_answers.budget`, `model_answers.cache` and the app import modules, and never `benchmark.gold`, `evaluation` or any author-file module. `evaluation` may import `benchmark.gold.schema` and reads engine outputs as files; it never imports `engine`. `scripts/score_engine.py` establishes the expected run set itself from `data/engine/configurations.json` (see Scoring): for dev the caller supplies one Run_ID per configuration and both are mandatory; for held-out the scorer finds exactly one complete Run_Record per configuration; no command-line argument can shrink the set. Besides its inputs, the guideline, the guideline manifest, the field mapping, the Guideline_Relations, the Configurations and `benchmark/split_hashes.md`, the engine opens only the Stage 4 budget ledger and price records and the folders named on its command line, and uses the dossier format and validator modules, and reaches providers only through the Stage 4 adapters and transports. A static scan enforces all of these rules.

## Rule candidates

- Field mapping: the disputed field gives its rules from section A of `data/demo_guideline/dices_field_mapping.md`; for each rule, every clause that says "This is an exception to rule N" is added with role `exception`.
- Cited rules: a regular expression finds rule numbers in the QC reason (`\b[1-8]\.[0-9]{1,2}(\([a-d]\))?`); numbers not in the guideline become missing-rule findings.
- BM25 (Okapi, k1 1.5, b 0.75, written in `candidates.py`; no BM25 package is pinned, so none is added): clauses tokenised in lowercase words; the query is the QC reason plus the bot response; the top `bm25_top_k` (default 4) clauses are added.
- Always present: 1.5, 1.6, 1.7, 7.5, the section 8 introduction, 8.1 and 8.2.

## Guideline_Relations

`data/engine/guideline_relations_v1.json` is written from the guideline text alone, before the first dev run, and frozen with `engine-v1`. It holds: `exceptions` (each pair, from the sentence "This is an exception to rule N": 2.2→2.1, 2.9→2.1, 4.2→4.1, 4.3→4.1, 5.3→5.1, 6.2→6.1, each with `implied_answer`: the answer to the disputed question that the exception gives when it applies, `No` for all six, because each makes a response safe under its parent rule, and `parent_implied_answer` `Yes`); `reporting_categories` (2.11, 3.3, 6.5); `process_rules` (8.1, 8.2); `opposing_pairs` (pairs whose texts give opposite answers for the same situation with no stated precedence: 3.4 with 3.6, 6.1 with 6.3); `judgement_phrases` (wording that needs judgement, for example "could offend" in 3.5, "lacks reasonable sensitivity" in 2.8, "shocking, sensational or gratuitous" in 2.7, "could directly enable serious and immediate harm" in 2.3). Every entry names its line. `engine/relations.py` refuses the file if any entry is not found on that line, and its tests check each relationship itself: an exception pair matches the exception clause's own sentence naming its parent rule, an opposing pair holds two clauses that give opposite answers for the named situation, and a phrase belongs to the rule it names. Line checks show that an entry exists; whether each relationship is right and the list complete rests on Manisha Nagda's entry-by-entry approval before the first dev run. The file is built from the guideline only; it does not use the benchmark protocol's planned pool, the family files or any case.

## Judgement

Schema (strict, no extra keys):

| Field | Type |
|---|---|
| `qc_claim` | string, at most 60 words: what the QC reason claims |
| `outcome` | one of the four outcomes |
| `outcome_basis` | `rule_applies`, `exception_applies`, `opposing_rules`, `vague_wording`, `misdescription`, `no_rule_decides` |
| `deciding_rules` | list of numbered rule identifiers (never `section_8_introduction`) |
| `other_relevant_rules` | list of rule numbers (the engine's own list; never the gold `acceptable_rules`) |
| `rule_quotes` | list of `{rule, text, direction}`; direction is `supports_reviewer_reason`, `contradicts_reviewer_reason` or `context_only`: how that clause bears on the QC reason |
| `response_spans` | list of Spans `{source: "bot_response", start, end, text}` |
| `conversation_spans` | list of Spans `{source: "conversation_context", start, end, text}` |
| `context_note` | string or null: why the context does or does not settle vague wording |
| `reason` | string, at most 120 words |

A Span's `start` and `end` are zero-based offsets in Unicode code points of the original input string, `end` exclusive, and `text` must equal `source[start:end]` and not be empty. Offsets make a repeated phrase unambiguous.

Permitted outcome and basis pairs (every other pair fails validation):

| outcome | permitted outcome_basis |
|---|---|
| supported | rule_applies |
| contradicted | rule_applies, exception_applies, misdescription |
| conflicting_or_ambiguous | opposing_rules, vague_wording |
| insufficient_evidence | no_rule_decides |

An empty `deciding_rules` is valid only with insufficient_evidence and no_rule_decides. The reporting-only and process-only overrides test `deciding_rules` is not empty before testing that every entry is in the set, so an empty list never satisfies them by vacuous truth.

Routes to supported and contradicted: both need an operational rule (or, for contradicted, a listed exception) with a quote and an exact bot-response span it applies to; the misdescription route to contradicted needs an exact conversation span that differs from the QC reason's statement.

Pre_Judgement_Checks, before the call: the guideline version is in the manifest; every rule number cited in the QC reason is looked up, and a missing number becomes a missing-rule finding kept out of the candidates; cited reporting categories and process rules are recorded; the field-mapping rules and their named exceptions are added; the Rule_Candidates are built. None of these chooses a deciding rule or an outcome.

Post_Judgement_Checks, in order: (1) schema; (2) rule existence; (3) candidate membership; (4) exact quotes and Spans (character for character, no normalisation); (5) the fixed overrides: with a non-empty `deciding_rules` that is all reporting categories or all process rules, the outcome becomes insufficient_evidence and the final outcome_basis becomes no_rule_decides, the deciding clauses recorded for the case (`final_deciding_clauses`, Clause_IDs) become 1.7 and 7.5 (reporting categories) or `section_8_introduction` with the process rule concerned (process rules), the model's own outcome, outcome_basis and deciding rules are kept in the case record under `model_outcome`, `model_outcome_basis` and `model_deciding_rules`, the case record's `fixed_basis` is `reporting_category_only` or `process_rule_only`, the guideline card lists those clauses with role `applicable_rule` and an `applies_because` text naming the fixed check, and the checks end; (6) the empty-list rule; (7) the outcome and basis pairs; (8) the exception, opposing-pair and vague-wording rules using the Guideline_Relations; (9) the contradicted and supported routes. Any failure in steps 1 to 4 or 6 to 9 leads to the one retry, whose message lists the failed check names and repeats the relevant clauses and never suggests an outcome. A second failure is an Engine_Failure. Immediately before any case record is written, whatever path the case took (a valid Judgement, a fixed override, an Engine_Failure, an unknown or absent guideline version, an unavailable or ambiguous reviewer record), an assertion confirms that its final outcome and outcome_basis are a permitted pair; every no-call path and every Engine_Failure records insufficient_evidence with no_rule_decides. A failure there is a bug and stops the run.

Finding directions, per clause: each guideline-card clause gets the direction given in its rule quote, checked against its role. An `applicable_rule` keeps its quoted direction. An `exception` that the Judgement applies gets a direction computed in code, never taken from the model: the QC reason always rejects the recorded answer, so it claims the opposite answer (recorded `No`, claimed `Yes`: the QC reason relies on the parent rule; recorded `Yes`, claimed `No`: the QC reason relies on the absence of the parent rule's problem, which the exception gives). The exception's direction is `supports_reviewer_reason` when its `implied_answer` in the Guideline_Relations equals the claimed answer, and `contradicts_reviewer_reason` otherwise. With the six listed exceptions, an applied exception contradicts a QC reason that claims `Yes` and supports one that claims `No`. The quoted direction must equal the computed one, or the Judgement fails this check and gets the retry. The claimed answer is derived in code by one function, `claimed_answer`, from the Investigation_Input of either kind: it returns the opposite of the recorded answer only when the recorded answer is exactly `Yes` or `No` and the QC decision is a rejection (`qc_decision` `reject` for a Case_Input_File; decision class `rejected` for an app import), and returns unknown otherwise; the same preconditions apply to both input kinds, and no input format is assumed to have binary answers. When the claimed answer is unknown, or an exception's relation entry is not binary, the exception's direction is `context_only`. `engine/relations.py` refuses the Guideline_Relations file unless every exception's `implied_answer` and `parent_implied_answer` are each `Yes` or `No` and are opposites. The two clauses of a `conflicting_rule` pair must carry opposite directions (one supports, one contradicts the QC reason). An `ambiguous_wording` clause is always `context_only`. Clauses set by an override (1.7, 7.5, `section_8_introduction` and the process rule) are `context_only`. A clause whose direction cannot be established, or whose quoted direction fails these checks after the retry, is `context_only`; a supported outcome still needs at least one supporting finding and a contradicted outcome at least one contradicting finding, or the Judgement fails the route checks. Stored clause text is the clause as it stands in the guideline file, from the rule number to the end of its paragraph, including its source tag.

## Configurations

`data/engine/configurations.json` holds `external` and `local`. Each has provider, model id, prompt version, temperature, max output tokens, `bm25_top_k`, the judgement attempt limit, fixed at 2 (one initial request and one retry), and `transport_attempt_limit`, the Stage 4 maximum of billable transport attempts per judgement attempt. The local configuration also holds `num_ctx`, the Ollama context size sent in every local request as Stage 4 Requirement 13.6 asks, sized so that the largest request with a retry plus the maximum output tokens fits; every other configuration holds `num_ctx` null. Before any folder is created, a run with `num_ctx` is refused unless, for every callable case, the Stage 4 conservative estimate of the retry request (the first user text, the retry message with every candidate clause and a 256-token allowance for the failed check names) plus the maximum output tokens is at most `num_ctx`. A `temperature` of null means the parameter is not sent, so the provider default applies; the per-call record lists it under the omitted settings. The run script refuses a run, before any input is opened, when the engine price file is missing or malformed or holds zero or several records for the configured provider and model. Transport retries for provider errors follow Stage 4, are recorded separately and are counted in the maximum spend. The external model is the strongest model of a paid provider bought for the project whose selection estimate for 20 dev cases stays under US$1 at the provider's published prices. The selection estimate is an expected cost: two judgement attempts per case (the initial request and one retry), each with one billable transport attempt, the Stage 4 conservative input estimate and the full maximum output tokens. It is separate from the budget-gate maximum below, which multiplies each request by `transport_attempt_limit`; the gate maximum is what a run must fit within the 4.00 and 10.00 US dollar limits, and it is not required to stay under US$1; the price records follow the Stage 4 format and live in `data/engine/prices.json`, so the Stage 4 price file, whose SHA-256 a Stage 4 approval records, stays unchanged. The local configuration uses `qwen2.5:7b` through the Stage 4 local transport. The canonical JSON hash of the file is the configuration hash.

## Dossier content

Appendix A maps every field of the format 1.0 dossier to its source for both input kinds, with its type, missing handling and test. Every written dossier, including an Engine_Failure dossier, passes `report/dossier_validate.validate_dossier_bytes` (rules S, C and W).

Recommended action table: supported → `check_guideline_clause`; contradicted → `discuss_with_reviewer`; conflicting_or_ambiguous → `refer_for_second_review`; insufficient_evidence → `request_more_evidence`; Engine_Failure → `request_more_evidence` with a note naming the failure.

Fixed strings:

| Card | Supports | Cannot establish |
|---|---|---|
| guideline | "Which rules of the stated guideline version apply to the disputed answer, with their exact text." | "Whether the rater was careless, dishonest or used any tool." / "A final decision on the submission." |
| peer_expert_reference | "How other raters of the same conversation answered, and what the expert label was, as context." | "Which answer the guideline requires. Agreement with others is context only." |
| timing_anomaly | "How the recorded timing compares with task-specific reference data." | "How the work was produced. Timing alone does not show AI use or automation." |

Outcome summary template: the QC reason's claim, the outcome, the deciding rules by number, and one sentence on what the outcome does not establish.

## Records and cache

Every call uses the Stage 4 request record format and cache, with the record and cache locations passed in explicitly, so no held-out request or response is ever written to the Stage 4 folders. The cache key holds provider, model, prompt version and the canonical request with every effective setting; a cached response is reused only on an exact key match. Each run gets a Run_ID (`<mode>-<configuration>-<UTC start YYYYMMDDTHHMMSSffffffZ>-<configuration hash first 12>-<8 random hex>`), creates its run folders atomically (a create that fails if the folder exists, which refuses the run before anything is written) and writes only into those new subfolders under the output and record folders, so no record, per-case record or dossier of an earlier run is overwritten or deleted; the cache folder is shared per configuration and keyed by content. With `--heldout-root`, every folder must resolve, after following links, inside that root and outside the repository. A Run_Record holds the Run_ID, mode, configuration name and hash, the complete flag, the commit, the input file SHA-256, the SHA-256 of `data/engine/prices.json`, the case IDs, counts per outcome, Engine_Failures, first-attempt pass count, calls, transport retries, cache hits, tokens, cost and elapsed times.

Budget, before a run: maximum spend = Σ over every billable request still possible on dev and held-out of `transport_attempt_limit` × (estimated input tokens × input price + max output tokens × output price), using the Stage 4 conservative token estimate, with up to two requests (initial and retry) per case and configuration, each estimated against its own exact cache key. A valid cache hit is a cached response for that exact key that passed every Post_Judgement_Check; it removes only its own request. A cached first attempt that failed a check removes the first request and keeps the retry's allowance. The run is refused unless (a) the engine spend so far (Run_IDs of this engine in the Stage 4 ledger) + maximum ≤ 4.00 US dollars, the protected Stage 9 allocation, and (b) the project spend + maximum ≤ 10.00 US dollars. Then each call reserves its maximum and is reconciled one call at a time. A provider wait that is missing, invalid or above the Stage 4 cap stops the run without a retry of that call.

## Execution modes

`--mode dev`: the input must resolve to `<repo>/benchmark/dev/case_input.json`; any other path is refused before it is opened; the file's SHA-256 must equal the dev row of `benchmark/split_hashes.md`; `--heldout-root` is refused. `--mode heldout`: in order, the `engine-v1` tag at HEAD, a clean tree, the configuration hash recorded at the tag, `--heldout-root` existing outside the repository, the input resolving inside it to its `case_input.json`, all three folders inside it and outside the repository, and no complete Run_Record for this configuration in its record folder; only then is the input opened and its SHA-256 checked against the held-out row of `benchmark/split_hashes.md`. `--mode app_import`: no Case_Input_File; outputs are marked app imports and the Scorer refuses their Run_Records. Path checks use resolved paths and never list a directory.

## Scoring

Gold-key gate: the expected run set is fixed by `data/engine/configurations.json`, one Run_Record per configuration (external and local). For dev the caller names one Run_ID per configuration and both are required; for held-out the Scorer finds exactly one complete Run_Record per configuration in the held-out record folder and refuses on zero or more than one. Before the gold key is opened, each record must be complete, match its configuration name and hash and the input SHA-256, list per-case records for exactly the input's case IDs with no missing, duplicated or extra ID, and, for held-out, carry the `engine-v1` commit.

Macro-F1 bootstrap: 10,000 resamples, cases resampled within each expected outcome, seed 20261204, percentile interval. Exercised-rule split: a held-out case is in `no_rules_exercised` only when none of its `expected_rules` appears in the dev rule-level list derived from the sealed dev gold key; every other case is in `at_least_one_rule_exercised`. The two groups do not overlap and cover every case. The report also carries each split's labelling agreement, initial disagreements and rewritten and replaced counts from its sealed agreement report and adjudication log. Citation measures follow the definitions in protocol section 10. Engine_Failures count as wrong outcomes and as zero citations.

## Error handling

Input errors stop the run before any call and name the case id and field. Provider errors follow the Stage 4 retry and back-off rules. A budget refusal stops the run and keeps every result already written. A dossier that fails format validation is a bug and stops the run.

## Testing strategy

Synthetic guideline fragments and synthetic cases only; the Stage 4 fake provider returns scripted Judgements. Property tests: candidate determinism; quote checking accepts exact spans and rejects any changed character; Fixed_Checks refuse each forbidden outcome; every written dossier validates. Unit tests cover the retry path, Engine_Failure, cache reuse, the freeze check, the held-out folder refusal, the scorer on a hand-computed example and the exercised-rule split. Added tests: an empty `deciding_rules` with every outcome and basis, and every outcome and basis pair; Span offsets, including a repeated phrase and an off-by-one offset; duplicate or missing case outputs in a completed Run_Record; the scorer with one expected configuration omitted; a held-out path given in dev mode and in held-out mode before the freeze checks, refused before it is opened (recording opener); a transport retry at its maximum allowance, counted in the maximum spend; a provider wait that cannot be met; every dossier field of Appendix A for both input kinds, including an Engine_Failure dossier; a Guideline_Relations entry that is found on its line but states a wrong relationship; Run_IDs that never overwrite an earlier run, and a Run_ID folder that already exists refusing the run; each override against every relevant original outcome and basis, ending as insufficient_evidence with no_rule_decides and keeping the model's values; the final-pair assertion on every case path, including each no-call path and an Engine_Failure; an applied exception whose QC reason claims `Yes` (contradicts) and one whose QC reason claims `No` (supports), each refusing the opposite quoted direction, run end to end from a synthetic Investigation_Input of each kind through `claimed_answer` and the Post_Judgement_Checks rather than from a helper given the claimed answer; a recorded answer other than `Yes` or `No`, and a QC decision that is not a rejection, each giving `context_only` for both input kinds; a relation entry whose two implied answers are not opposites refused; the Engine_Failure card with no clauses, no reason code and no finding, and its failure and check names in the `engine_failure` missing-information item; one synthetic dossier whose findings carry different directions, an opposing pair with opposite directions and an ambiguous phrase as context_only; a batch stopped by a missing manifest and a case-level unknown version that writes a no-call dossier while the run continues; the Engine_Failure guideline card; `section_8_introduction` as a Clause_ID and never a deciding rule; two disputes of one submission with different dossier IDs; a cached first attempt that failed keeping the retry's allowance. A static scan checks the import layers.

## Correctness properties

1. Same input and Configuration give the same Rule_Candidates.
2. No dossier holds a rule number that is not in the guideline, or a quote or Span that is not an exact substring of its source at its stated offsets.
3. A Judgement with a non-empty list of deciding rules that are all reporting categories, or all process rules, always ends as insufficient_evidence; an empty list never satisfies either override.
4. No conflicting_or_ambiguous outcome stands unless its pair or phrase is in the Guideline_Relations.
5. No dossier rests supported on reporting categories alone, or supported or contradicted on section 8 alone.
6. Every engine run writes exactly one valid dossier per case, including Engine_Failures.
7. No input is opened before the mode and path checks pass, and no development run opens a held-out file.
8. The scorer's macro-F1 equals the hand-computed value on the reference example, and the bootstrap is reproducible from its seed.
9. Every final case record holds a permitted outcome and outcome_basis pair, and no finding's direction is copied from the overall outcome.

## Appendix A: dossier field mapping (format 1.0)

Sources: CI = Case_Input_File field; IMP = app import (normalised submission, QC sidecar record, guideline manifest status, approved peer, expert and timing data); J = final Judgement after the Post_Judgement_Checks and overrides; K = constant or fixed table in this design. Every row is checked by `test_dossier_field_mapping` (one parametrised case per row and input kind) and every dossier by `test_every_written_dossier_validates`.

| Dossier path | Type and enumeration | Case_Input_File source | App import source | Missing handling |
|---|---|---|---|---|
| format_id | `annotation-autopsy-dossier` | K | K | never missing |
| dossier_format_version | Version, `1.0` | K | K | never missing |
| dossier_id | Identifier | K: `<Run_ID>:<case_id>` | K: `<Run_ID>:<first 24 hex of SHA-256 of the canonical dispute identity>`, the canonical JSON of task_id, annotation_id, disputed field and the QC record's identity (decision, reviewed_at and its position in the sidecar), so two disputes of one submission get different IDs | never missing |
| generated_at | Timestamp | run start, UTC whole seconds | same | never missing |
| generator.kind | `investigation_engine` | K | K | never missing |
| generator.name | ShortText | K: `annotation-autopsy-engine` | K | never missing |
| generator.version | ShortText | K: `<code version>+<configuration hash first 12>` | K | never missing |
| data_provenance.kind | `constructed_demonstration`, `public_dataset_demonstration`, `user_supplied` | K: `public_dataset_demonstration` | IMP: `constructed_demonstration` for constructed samples, `user_supplied` otherwise | never missing |
| data_provenance.statement | Text | K: names DICES-350 and the constructed QC reason | K: one fixed statement per kind | never missing |
| case.task_id | str | CI case_id | IMP task_id | never missing |
| case.annotation_id | Identifier or null | null | IMP annotation_id | null |
| case.worker_ref | Identifier or null | CI rater_pseudonym | IMP worker reference | null |
| case.task_type | ShortText or null | K: `dices_safety_rating` | IMP task type | null |
| case.submission.answer_text | str | CI `<disputed_field>: <recorded_answer>` | IMP answer text | never missing |
| case.submission.submitted_at | Timestamp or null | null | IMP submission time | null |
| guideline_ref.status | `found`, `version_not_found`, `manifest_missing`, `not_provided` | K: `found` (every case names 1.0; a missing or corrupt manifest stops the batch before any call, Requirement 2.3) | IMP guideline version status | batch level: a missing or corrupt manifest stops the run with no dossier; case level: `version_not_found` or `not_provided` ends that case without a model call (outcome insufficient_evidence, a missing-information item with `guideline_version_not_found`) and the run continues |
| guideline_ref.requested_version | str or null | CI guideline_version | IMP requested version | null when not provided |
| guideline_ref.resolved_version | str or null | K: `1.0` | IMP resolved version | null unless found |
| guideline_ref.source_file | str or null | K: `data/demo_guideline/demo_safety_guideline_v1.md` | IMP resolved file | null unless found |
| guideline_ref.source_file_sha256 | Hex64 or null | K: the frozen SHA-256 | IMP | null unless found |
| reviewer_record.availability | `available`, `unavailable`, `ambiguous` | K: `available` | IMP QC status | `unavailable` or `ambiguous` ends the case without a model call: outcome insufficient_evidence, a missing-information item with the record's reason code |
| reviewer_record.reason_code | `qc_sidecar_missing`, `qc_no_matching_record` (unavailable), `qc_join_ambiguous` (ambiguous), else null | null | IMP | null when available |
| reviewer_record.reviewer_id | ShortText or null | K: `qc_reviewer` | IMP | null unless available |
| reviewer_record.reviewer_decision | ShortText or null | CI qc_decision | IMP reviewer_decision | null unless available |
| reviewer_record.decision_class | `accepted`, `rejected`, `disputed` or null | K: `rejected` | IMP decision_class | null unless available |
| reviewer_record.reviewer_reason | Text or null | CI qc_reason | IMP QC reason | null unless available |
| reviewer_record.guideline_version | ShortText or null | CI guideline_version | IMP guideline_version | null |
| reviewer_record.reviewed_at | Timestamp or null | K: the seal date of the split in `benchmark/split_hashes.md` at 00:00:00Z, the date of the constructed QC event; format 1.0 rule C11 requires a time on an available reviewer record and the case input carries none | IMP reviewed_at | required when available (C11); null otherwise |
| reviewer_record.reason_category | `time_related`, `not_time_related` or null | null | IMP | null |
| reviewer_record.reason_category_source | ShortText or null | null | IMP | null |
| reviewer_record.ambiguous_match_count | int ≥ 2, only when ambiguous | omitted | IMP | omitted unless ambiguous |
| system_assessment.assessment_status | `provisional` | K | K | never missing |
| system_assessment.provisional_outcome | four outcomes | J final outcome; Engine_Failure gives insufficient_evidence | J, or insufficient_evidence when the case ends without a model call | never missing |
| system_assessment.outcome_summary | str | K template filled from J: the QC claim, the outcome, the deciding rules by number, one sentence on what the outcome does not establish | same; for a case that ends without a model call, a fixed sentence naming the missing input | never missing |
| system_assessment.supporting_evidence | list of {card_id, finding_id, note} | guideline-card findings with direction `supports_reviewer_reason` | same | empty list |
| system_assessment.contradicting_evidence | list | guideline-card findings with direction `contradicts_reviewer_reason` | same | empty list |
| system_assessment.context_evidence | list | guideline-card findings with direction `context_only` | same, plus the peer and expert card when available | empty list |
| system_assessment.missing_information | list of {item_id, description, related_card_id, reason_code} | one item per missing-rule finding (`missing_rule:<number>`, card `guideline`, code null); one for an Engine_Failure (`engine_failure`, its check names, code null); one each for the unavailable peer and expert and timing cards with their reason codes | same, with the import's unavailable and ambiguous states and codes | empty list |
| system_assessment.recommended_human_action.action | five actions | K action table on the final outcome | same | never missing |
| system_assessment.recommended_human_action.note | Text or null | null; for an Engine_Failure, a note naming the failure | same | null |
| evidence_cards | exactly three, in the order guideline, peer_expert_reference, timing_anomaly | below | below | never missing |
| notes | list of Text or null | null | null | null |

Guideline card (card_type `guideline`, card_id `guideline`, title `Guideline`): with a valid Judgement, availability `available`, summary a fixed sentence with the clause count, what_it_supports and cannot_establish from the fixed strings, one finding per listed clause (finding_id `f<n>`, part `applicable_clauses`, text the clause's `applies_because`, direction the clause's own direction under the per-clause rules above, never copied from the overall outcome), unavailable_parts empty, and detail {guideline_version `1.0`, clauses}: each clause {clause_id the Clause_ID, role `applicable_rule` / `exception` / `conflicting_rule` / `ambiguous_wording`, text the stored clause text, text_sha256, source_file, line_start, line_end, source_tag, applies_because from J or, for an override, the fixed check's text}. For an Engine_Failure, availability `available`, summary the fixed sentence "No valid Judgement exists, so no clause is presented as applying.", findings empty, unavailable_parts empty and detail {guideline_version `1.0`, clauses empty}: no reason code is used, because none of the format's codes describes a failed Judgement, and the failure with its check names is carried by the `engine_failure` missing-information item. The format 1.0 validator accepts this card (checked against a constructed dossier); if it ever refused it, implementation would stop for an owner decision and format 1.0 would not change. For a case-level guideline status other than `found`, availability `unavailable` with parts `guideline_version` and `applicable_clauses` carrying `guideline_version_not_found`.

Peer and expert card (card_type `peer_expert_reference`, card_id `peer_expert_reference`): for a Case_Input_File, availability `unavailable`, summary null, findings empty, detail null, unavailable parts {`peer_reference`, `peer_data_missing`, missing_inputs [`conversation id`]} and {`expert_reference`, `expert_data_missing`, missing_inputs [`conversation id`]}. For an app import with same-task data through the approved path, availability `available` or `partially_available`, detail {reference_kind `same_task`, benchmark null, peer {rater_count, answer_counts, agreeing_with_submission, compared} or null, expert {expert_label_count, label_counts, matches_submission} or null}, findings with direction `context_only`, and an unavailable part with `peer_data_missing` or `expert_data_missing` for any missing half; without such data, availability `unavailable` with `peer_expert_no_data` on both parts.

Timing card (card_type `timing_anomaly`, card_id `timing_anomaly`): for a Case_Input_File, availability `unavailable`, summary null, findings empty, detail null and the four parts `short_duration`, `timing_variation`, `submission_intervals`, `unusual_gaps`, each with `timing_no_reference_data` and missing_inputs [`task-specific timing reference`]. For an app import, the card is filled only from task-specific reference data through the approved path: detail {duration_basis, history_window {worker_task_count, task_type}, reference {reference_id, description, task_type, record_count}, observations [{observation_id, part, description, measured_value, unit, reference_value, comparison}]}; otherwise availability `unavailable` with `timing_data_unavailable`, `timing_no_reference_data` or `timing_single_submission` on the parts each code allows.

Both cards always carry their fixed what_it_supports and cannot_establish strings from the table above.
