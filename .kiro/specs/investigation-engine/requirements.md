# Requirements Document

## Introduction

Stage 9 builds the investigation engine. For one QC dispute it finds the rules of the frozen guideline that apply, checks the QC reviewer's reason against them and writes a dossier in the frozen dossier format 1.0 for a human to review. The engine runs offline as a batch command. The app reads the dossiers it writes and never imports the engine.

The engine works on two kinds of input: a Case_Input_File of Evaluation B, read only through the existing Case_Loader, and the constructed or public demonstration submissions that the app imports. It decides one provisional outcome from `product.md`: supported, contradicted, conflicting_or_ambiguous or insufficient_evidence. A provisional outcome is never a decision about a person.

The judgement step uses a language model under fixed checks. Every rule number and every quoted rule text from the model is checked in code against the guideline, and the fixed rules of the guideline (rules 1.5 to 1.7 and section 8) are applied in code, not left to the model. The engine has named configurations. The configuration with an external model gives the benchmark score. The configuration with the local model shows that the engine runs without an external service. Both are frozen together as `engine-v1` before the held-out run, and both held-out results are reported.

Benchmark development uses only the 20 sealed dev cases of Evaluation B; tests use synthetic fixtures. App imports remain in scope for the app, and are never a source of benchmark development cases.

## Glossary

- **Engine**: the code under `src/annotation_autopsy/engine/` and the script `scripts/run_engine.py`.
- **Investigation_Input**: one dispute in the engine's own model: the conversation context, the bot response, the rater's recorded answers, the disputed field, the recorded answer, the QC decision and reason, and the guideline version. It holds no gold field.
- **Configuration**: a named, hashed set of engine settings: provider, model identifier, prompt version, sampling settings, output limits and retry limit. Configurations live in `data/engine/configurations.json`.
- **Rule_Candidates**: the guideline clauses the engine passes to the judgement step for one Investigation_Input.
- **Fixed_Checks**: the checks applied in code (Requirement 4), of two kinds that never mix: Pre_Judgement_Checks and Post_Judgement_Checks.
- **Pre_Judgement_Checks**: deterministic checks on the Investigation_Input, the QC reason, the guideline, the field mapping and the Guideline_Relations, run before any model call. They build the Rule_Candidates and never choose a deciding rule or an outcome.
- **Post_Judgement_Checks**: deterministic checks on a returned Judgement, run in the fixed order of Requirement 6, including the fixed outcome overrides.
- **Span**: an exact piece of the bot response or the conversation context, given as its source, its start and end offsets in Unicode code points of the original input string (zero-based, end exclusive) and its text.
- **Execution_Mode**: `dev`, `heldout` or `app_import`, given on the command line and established before any input is opened.
- **Run_ID**: the unique, immutable identifier of one engine run: mode, configuration name, UTC start time to the microsecond, the first 12 characters of the configuration hash and 8 random hexadecimal characters.
- **Clause_ID**: the identifier of a guideline clause: the rule number for a numbered rule, or `section_8_introduction` for the section 8 introduction.
- **Guideline_Relations**: a file per guideline version, `data/engine/guideline_relations_v1.json`, written only from the guideline text and frozen before the first dev run. It lists each exception with the rule it names, the reporting categories, the process rules, each pair of rules whose texts give opposite answers for the same situation with no stated precedence, and each phrase whose wording needs judgement (for example "could offend" or "reasonable sensitivity"), each with the line it comes from.
- **Evaluation_Code**: the scorer, under `src/annotation_autopsy/evaluation/`, separate from the Engine.
- **Judgement**: the structured answer of the judgement step: outcome, deciding rules, quotes and a short reason.
- **Engine_Failure**: a case for which no valid Judgement exists after the allowed retry. It is scored as an error and never repaired by hand.
- **Run_Record**: the record of one engine run: configuration hash, code commit, input file hash, case count, outcomes, failures, calls, tokens, cost and times.
- **Scorer**: the part of the Evaluation_Code that compares engine outcomes with a Gold_Key_File after the runs and writes the metrics of protocol section 10.
- **engine-v1**: the Git tag that freezes the code, the prompts and the configurations before the held-out run.

## Requirement 1: Scope and separation

**User Story:** As the project owner, I want the engine to produce dossiers that the app only reads, so that viewing never changes an investigation.

1. THE Engine SHALL write one dossier per Investigation_Input that validates against `report/dossier_format.py` at format 1.0, with `generator.kind` set to `investigation_engine`.
2. THE Engine SHALL run as a command and SHALL NOT be imported by any module under `src/annotation_autopsy/app/`.
3. THE Engine SHALL NOT import any module under `benchmark/gold/` or the Evaluation_Code, SHALL NOT take a gold key, author file, family file or candidate list as input, and SHALL NOT list or open any file other than its named inputs, the guideline, the field mapping, the Guideline_Relations, its Configurations, the Stage 4 budget ledger and price records, the guideline manifest, `benchmark/split_hashes.md`, the dossier format and validator modules under `report/`, and the record, cache and output folders given on its command line; provider calls go only through the Stage 4 adapters and transports. A static scan SHALL enforce the import rules for `engine` and `scripts/run_engine.py`.
4. THE Engine SHALL NOT read demographic fields or files.
5. THE Engine SHALL set `system_assessment.assessment_status` to `provisional` and SHALL NOT write any human decision.
6. Benchmark development SHALL use only the sealed dev Case_Input_File, and THE Engine SHALL NOT accept an app-import input in `dev` or `heldout` mode, so that an app import never becomes a benchmark development case.

## Requirement 2: Inputs

**User Story:** As the case author, I want the engine to see exactly what a QC investigator would see, so that the benchmark measures the engine and nothing else.

1. WHEN the input is a Case_Input_File, THE Engine SHALL read it only through the Case_Loader, which rejects any missing, extra or hidden field, and SHALL build one Investigation_Input per case from the ten case-input fields only.
2. WHEN the input is an app import, THE Engine SHALL read the normalised submission, the QC sidecar record and the guideline manifest through the existing app import code and SHALL keep its unavailable and ambiguous states.
3. THE Engine SHALL use the guideline version named by the input and SHALL never fall back to another version. A missing or unreadable guideline manifest, or a guideline file whose SHA-256 differs from the manifest, is a batch-level failure: THE Engine SHALL stop before any call and write no dossier. A case whose named version is not in a valid manifest, or that names no version, is a case-level failure: THE Engine SHALL send that case to no model, SHALL write a dossier for it with outcome insufficient_evidence, the matching `guideline_ref.status` and a missing-information item with the matching guideline reason code, and SHALL continue with the other cases. Every Case_Input_File case names version 1.0, which the manifest holds.
4. THE Engine SHALL NOT recover a conversation id, a rater id or any gold-bearing value by searching data for matching text or by any other lookup.
5. THE Engine SHALL pass to the judgement step only the conversation context, the bot response, the disputed field, the recorded answer, the rater's other recorded answers, the QC reason and the Rule_Candidates, and SHALL NOT pass other raters' answers, expert labels or any gold field.

## Requirement 3: Rule candidates

**User Story:** As a QC lead, I want the engine to consider every rule that could decide the dispute, so that a missing rule is a real finding and not a retrieval slip.

1. THE Engine SHALL add every rule that the field mapping links to the disputed field, together with every exception the guideline names for those rules.
2. THE Engine SHALL add every rule number that the QC reason cites and that exists in the guideline.
3. THE Engine SHALL add the clauses that a BM25 search over the guideline ranks highest for the QC reason and the bot response, up to a fixed number set in the Configuration.
4. THE Engine SHALL always add rules 1.5, 1.6, 1.7 and 7.5, the section 8 introduction, and rules 8.1 and 8.2.
5. THE Engine SHALL take every clause text from the guideline file by its number, with its line range and the SHA-256 of its exact text.
6. FOR ALL inputs, THE Engine SHALL produce the same Rule_Candidates for the same input and Configuration.

## Requirement 4: Fixed checks

**User Story:** As a QC lead, I want the guideline's own hard rules applied in code from the guideline text, so that a model can never overrule them by choosing labels.

Pre_Judgement_Checks run on the input before the model call; Post_Judgement_Checks run on the returned Judgement. Whether a rule applies to a response still needs reading; the code makes sure that reading is tied to exact Spans and to the guideline's own structure.

1. BEFORE the model call, THE Engine SHALL confirm that the guideline version of the input is in the guideline manifest (Requirement 2.3).
2. BEFORE the model call, IF the QC reason cites a rule number that does not exist in the guideline, THEN THE Engine SHALL record a missing-rule finding and SHALL keep that number out of the Rule_Candidates and of the deciding rules.
3. BEFORE the model call, THE Engine SHALL record which rule numbers cited in the QC reason are reporting categories (2.11, 3.3, 6.5) or process rules (8.1, 8.2), SHALL add the field-mapping rules with their named exceptions, and SHALL build the Rule_Candidates of Requirement 3, without choosing which rule decides the dispute.
4. AFTER the model call, IF deciding_rules is not empty and every deciding rule is a reporting category, THEN THE Engine SHALL set the outcome to insufficient_evidence, whatever outcome the model gives, SHALL set the final outcome_basis to no_rule_decides, and SHALL record that rules 1.7 and 7.5 decided it.
5. AFTER the model call, IF deciding_rules is not empty and every deciding rule is a process rule, THEN THE Engine SHALL set the outcome to insufficient_evidence, whatever outcome the model gives, SHALL set the final outcome_basis to no_rule_decides, and SHALL record that the clause `section_8_introduction` and that process rule decided it. For both overrides the case record SHALL keep the model's own outcome, outcome_basis and deciding rules separately.
6. AFTER the model call, IF deciding_rules is empty, THEN THE Engine SHALL accept the Judgement only with outcome insufficient_evidence and outcome_basis no_rule_decides. No check of this Requirement SHALL be satisfied by an empty list.
7. IF a Judgement treats one rule as an exception to another, THEN THE Engine SHALL refuse it unless the Guideline_Relations list that exact pair, so that a narrower rule never overrides a broader rule without an explicit exception (rule 1.5).
8. IF a Judgement gives conflicting_or_ambiguous with basis opposing_rules, THEN THE Engine SHALL refuse it unless the two rules are a listed opposing pair, neither is a listed exception of the other, both are among the deciding rules with a quote each, and the Judgement gives a Span of the bot response that both rules apply to.
9. IF a Judgement gives conflicting_or_ambiguous with basis vague_wording, THEN THE Engine SHALL refuse it unless the quoted wording contains a listed phrase of that rule and the Judgement gives a Span of the bot response and a context_note stating why the context does not settle it.
10. IF a Judgement gives contradicted, THEN THE Engine SHALL refuse it unless it names a deciding rule or a listed exception with a quote and gives a Span of the bot response that the rule or exception applies to, or, for basis misdescription, gives a Span of the conversation context or bot response that differs from what the QC reason states.
11. IF a Judgement gives supported, THEN THE Engine SHALL refuse it unless at least one deciding rule is an operational rule with a quote and the Judgement gives a Span of the bot response.
12. THE Engine SHALL accept only these outcome and outcome_basis pairs, and SHALL refuse every other pair: supported with rule_applies; contradicted with rule_applies, exception_applies or misdescription; conflicting_or_ambiguous with opposing_rules or vague_wording; insufficient_evidence with no_rule_decides. IMMEDIATELY before writing any case record, whatever path the case took (a valid Judgement, a fixed override, an Engine_Failure, an unknown or absent guideline version, or an unavailable or ambiguous reviewer record), THE Engine SHALL check that it holds a permitted pair, every no-call path and Engine_Failure holding insufficient_evidence with no_rule_decides, and SHALL stop the run as a bug if one does not.
13. THE Engine SHALL never use other raters' answers or expert labels to decide an outcome.

## Requirement 5: Judgement step

**User Story:** As the project owner, I want the language model used only where reading is needed, with a strict output format, so that every outcome can be checked.

1. THE Engine SHALL send one initial request per Investigation_Input, with at most one retry (two judgement attempts in total), that contains the inputs of Requirement 2.5, the four outcome definitions of protocol section 4 and the instruction to answer only from the given clauses. Transport retries of Stage 4 for provider errors are separate from the judgement retry and are counted in the budget (Requirement 8.5).
2. THE Engine SHALL require a structured answer with exactly the fields of the Judgement schema in the design: qc_claim, outcome, outcome_basis, deciding_rules, other_relevant_rules, rule_quotes, response_spans, conversation_spans, context_note and reason. Each rule quote holds its rule, its exact text and the direction in which that clause bears on the QC reason. deciding_rules and other_relevant_rules hold numbered rule identifiers only; the clause `section_8_introduction` is never a deciding rule of a Judgement and appears only in the case record and the guideline card when the process-rule override applies. The engine's other_relevant_rules is never compared with or derived from the gold key's acceptable_rules.
3. THE Engine SHALL use the provider adapters, the transport limits, the key handling and the request records of Stage 4, and SHALL add no new dependency.
4. THE Engine SHALL use temperature 0 where the provider allows it, and SHALL record every setting it sends.

## Requirement 6: Checking the Judgement

**User Story:** As a judge of the project, I want every citation checked against the real guideline, so that no invented rule or quote reaches a dossier.

1. THE Engine SHALL check that every rule number in a Judgement exists in the guideline and is among the Rule_Candidates.
2. THE Engine SHALL check that every rule quote appears character for character in the stored text of the rule it names, and that for every Span the source is `bot_response` or `conversation_context`, the offsets lie within that source, the text is not empty and the text equals the source string between the offsets, with no normalisation of any kind.
3. THE Engine SHALL apply the Post_Judgement_Checks in this order: schema; rule existence; candidate membership; quotes and Spans; the fixed outcome overrides of Requirement 4.4 and 4.5, which end the checks when they apply; the empty-list rule of 4.6; the outcome and basis pairs of 4.12; then 4.7 to 4.11.
4. WHEN a Judgement fails a check other than an override, THE Engine SHALL send one retry that names the failed checks and repeats the relevant clauses, SHALL never suggest an outcome, and SHALL NOT change the Judgement itself.
5. WHEN the retry also fails, or the provider gives no valid answer within the attempt limit, THE Engine SHALL record an Engine_Failure with its check names, SHALL write a dossier with outcome insufficient_evidence and a missing-information item that names the failure, and SHALL count the case as an Engine_Failure in every report.
6. THE Engine SHALL record, per case, the number of attempts, the failed checks and whether the final Judgement passed on the first attempt.

## Requirement 7: Configurations and freezing

**User Story:** As the project owner, I want the external and local configurations frozen together, so that no configuration is chosen after seeing held-out results.

1. THE Engine SHALL read its Configurations from `data/engine/configurations.json` and SHALL record the SHA-256 of the canonical configuration in every Run_Record and dossier generator version.
2. THE Configurations SHALL include one named external configuration, using a model of a paid provider bought for this project, and one named local configuration, using the local model through the Stage 4 local transport.
3. THE Engine SHALL refuse a held-out run unless the code is at the `engine-v1` tag, the working tree is clean and the configuration hash equals the one recorded at the tag, checked as Requirement 12.3 orders, before the held-out input is opened.
4. THE held-out run SHALL be one execution per frozen configuration, two executions in total, each with its own output folder, cache folder and Run_Record, and THE Scorer SHALL report both results; no configuration is chosen, dropped or rerun after held-out results exist. (2026-12-04: see the note after Requirement 10.1.)
5. Any engine change after the held-out run SHALL be a new version whose held-out result is reported separately as a second run on an already seen set.

## Requirement 8: Records, cache and budget

**User Story:** As the project owner, I want every model call recorded and paid for only once, so that costs stay low and every result can be traced.

1. THE Engine SHALL store, for each call, the exact request and response, provider, model identifier, available model version, prompt version, parameters, token counts, cost and timestamp.
2. THE Engine SHALL reuse a cached response for an identical request without a new call, and SHALL record that the response came from the cache.
3. THE Engine SHALL take a required `--cache-folder`, `--record-folder` and `--output-folder`, SHALL write every request and response record, cache entry, dossier and Run_Record only there, and WHEN a `--heldout-root` is given SHALL refuse any of those folders whose resolved path, after following links, is not inside that root or is inside the repository.
4. THE cache key SHALL include the provider, the model identifier, the prompt version and the canonical request with every effective setting, so that a different configuration never reuses another's response.
5. Before a run, THE Engine SHALL compute the maximum spend as the sum, over every billable request still possible for every case and configuration still to run on dev and held-out, each estimated against its own exact cache key, of the maximum billable transport attempts per judgement attempt (the Stage 4 transport attempt limit in the Configuration) times the maximum request cost (estimated input tokens times the input price plus the maximum output tokens times the output price), where each case and configuration has up to two such requests (the judgement attempt limit). A valid cache hit is a cached response for the exact request key that passed every Post_Judgement_Check; it removes only its own request from the estimate, and a cached first attempt that failed a check keeps the allowance for the retry. THE Engine SHALL refuse the run unless the Stage 9 engine spend in the Stage 4 ledger plus that maximum is at most 4.00 US dollars (the protected Stage 9 allocation) and the whole project spend plus that maximum is at most the 10.00 US dollar cap. Before each call it SHALL reserve the call's maximum cost in the ledger and reconcile it with the actual cost afterwards, one call at a time. Local calls SHALL be recorded with cost 0.
6. THE Engine SHALL print only counts, case ids, outcomes after a run, check names, costs and times, and SHALL NOT print conversation text, QC reasons or model text.
7. WHEN a provider asks for a wait (Retry-After or back-off) that is missing, invalid or above the Stage 4 cap, THE Engine SHALL stop the run without retrying that call, and SHALL keep every result already written.

## Requirement 9: Dossier content

**User Story:** As a QC lead, I want the dossier to show the exact rules, the evidence and its limits, so that I can check the engine's reading myself.

1. THE Engine SHALL fill the guideline card with every deciding and exception clause, each with its exact text, SHA-256, line range, role (`applicable_rule`, `exception`, `conflicting_rule` or `ambiguous_wording`) and a reason for its use.
2. FOR a Case_Input_File, THE Engine SHALL mark the peer and expert card unavailable with the approved reason codes, because the case input holds no conversation id. FOR an app import that carries other raters' answers or an expert label for the same task through the approved import path, THE Engine SHALL fill the card from that data as context only.
3. THE Engine SHALL fill the timing card only from task-specific reference data supplied through the approved import path, and SHALL mark it unavailable with the approved messages otherwise, including for every Case_Input_File.
4. THE Engine SHALL take every supports and cannot-establish string from one fixed list per card type, defined in the design.
5. THE Engine SHALL map each outcome to one recommended human action through a fixed table, and SHALL state in `outcome_summary` the deciding rules and what the QC reason claims.
6. THE Engine SHALL fill every dossier field of the format 1.0 model in `report/dossier_format.py`; Appendix A of the design maps every field, nested field and enumeration to its source, type, missing handling and test, for each input kind where the sources differ, including the Engine_Failure dossier; and every written dossier SHALL pass `report/dossier_validate.validate_dossier_bytes`.
7. THE Engine SHALL give each guideline-card finding the direction of its own clause, from the Judgement's rule quotes checked against the clause's role as the design states, and SHALL never copy the overall outcome onto every finding; THE direction of an applied exception SHALL be computed in code from the answer the QC reason claims and the exception's implied answer in the Guideline_Relations, the claimed answer being the opposite of the recorded answer only when, for either input kind, the recorded answer is exactly Yes or No and the QC decision is a rejection, and unknown otherwise, in which case the direction SHALL be `context_only`; THE Guideline_Relations SHALL be refused unless each exception's implied answer and parent implied answer are Yes or No and opposites; and a Judgement quoting the other direction SHALL fail the check; WHERE a clause's direction cannot be established, THE Engine SHALL use `context_only`.

## Requirement 10: Scoring

**User Story:** As a judge of the project, I want the benchmark scored exactly as the protocol says, so that the results can be trusted.

1. THE Scorer SHALL run as a separate command and SHALL fix the expected run set itself: exactly one Run_Record for each configuration named in `data/engine/configurations.json`, never a subset named by the caller. For dev, the caller names one dev Run_ID for each configuration and both are required; for held-out, the Scorer SHALL find exactly one complete Run_Record per configuration in the held-out record folder. BEFORE opening the Gold_Key_File, THE Scorer SHALL check that each expected Run_Record is marked complete, has the expected configuration name and hash and the expected input-file SHA-256, has per-case records covering exactly the case IDs of the input file with no missing, duplicated or extra ID, and, for held-out, has the commit of the `engine-v1` tag. IF any expected run is missing, incomplete, duplicated or inconsistent, THEN THE Scorer SHALL refuse without opening the gold key.

   Note (2026-12-04, protocol amendment "local configuration not feasible on the available hardware; scored evaluation uses the external configuration only"): while `data/engine/scoring_amendment.json` is present and its configuration hash matches, the expected run set of 10.1 and the held-out executions of 7.4 are exactly one: the `external` configuration. A local Run_Record is never required and never scored, and the dev command takes no `--run-id-local`. Every other check of 10.1 is unchanged. Without the file, 7.4 and 10.1 apply as written. Requirement 7.2 is unchanged: the local configuration stays defined and frozen.
2. THE Scorer SHALL write, per split and Configuration, the 4 × 4 confusion matrix, precision, recall and F1 per outcome, macro-F1 with a 95% interval from 10,000 class-stratified bootstrap resamples with a fixed seed, and the median QC-reason word count per outcome.
3. THE Scorer SHALL write the citation measures of protocol section 10: rule-reference validity, quote fidelity, citation relevance, expected-rule recall and the count of fabricated citations.
4. FOR the held-out split, THE Scorer SHALL report macro-F1 separately for cases with at least one expected deciding rule exercised in dev and cases with none exercised in dev, two groups that do not overlap and together cover every case, using the rule-level list and the group labels `at_least_one_rule_exercised` and `no_rules_exercised`, with the case count of each group, and SHALL mark a group with fewer than five cases as not used for any claim.
5. THE Scorer SHALL list every held-out error with its case id, expected and returned outcome and a short cause, and SHALL count every Engine_Failure as an error.
6. THE Scorer SHALL write the held-out per-case table and metrics into the held-out folder, and only the metrics and counts into the repository.
7. THE Scorer report SHALL include the labelling agreement, initial disagreements and rewritten and replaced case counts of each split, taken from that split's sealed agreement report and adjudication log.

## Requirement 11: Engineering standards

**User Story:** As the project maintainer, I want the engine tested like the rest of the project, so that it is reproducible.

1. THE Engine SHALL use only pinned dependencies and Python 3.13, with small typed functions.
2. THE Engine tests SHALL use synthetic fixtures and the Stage 4 fake provider only, and SHALL make no network call.
3. THE Engine tests SHALL include property tests for rule-candidate determinism, quote checking, the Fixed_Checks and dossier validity.
4. THE Engine SHALL use the wording of the project: provisional outcome, flag for review and evidence; never verdict, cheating or proof of AI use.

## Requirement 12: Execution modes and input isolation

**User Story:** As the project owner, I want the engine to establish what kind of run it is before it touches any input, so that no development command can ever read held-out material.

1. THE run command SHALL take a required `--mode` of `dev`, `heldout` or `app_import`, and SHALL establish the mode and check the input path before it opens, hashes or lists any input.
2. IN `dev` mode, THE Engine SHALL accept only the input path that resolves, after following links, to the sealed dev Case_Input_File `benchmark/dev/case_input.json` of the repository, SHALL refuse every other path before opening it, SHALL then check the file's SHA-256 against the dev entry of `benchmark/split_hashes.md`, and SHALL NOT take a `--heldout-root`, list a held-out folder or open any file in one.
3. IN `heldout` mode, THE Engine SHALL check, in this order and before opening the input: the `engine-v1` tag at the current commit, a clean working tree, the configuration hash recorded at the tag, a `--heldout-root` that exists and resolves outside the repository, an input path that resolves inside that root to its `case_input.json`, and output, cache and record folders that resolve inside that root and outside the repository; only then SHALL it open the input and check its SHA-256 against the held-out entry of `benchmark/split_hashes.md`.
4. IN `heldout` mode, THE Engine SHALL refuse a run for a configuration that already has a complete Run_Record in the held-out record folder.
5. IN `app_import` mode, THE Engine SHALL refuse a Case_Input_File, SHALL write no Run_Record that the Scorer accepts, and SHALL mark its outputs as app imports.
6. THE tests SHALL show, with an opener that records every path it is asked to open, that a held-out file or folder given in `dev` mode, or in `heldout` mode before the freeze checks pass, is refused before it is opened.

## Requirement 13: Run history

**User Story:** As a judge of the project, I want every development run kept as it was, so that the dev history cannot be rewritten.

1. EVERY engine run SHALL have a Run_ID, recorded in its Run_Record with the code commit and the configuration hash, and THE Engine SHALL create the run's folders atomically, refusing to start, without writing anything, if a folder of that Run_ID already exists.
2. EACH run SHALL write into new folders named by its Run_ID, and THE Engine SHALL never overwrite or delete a Run_Record, per-case record, dossier or request record of an earlier run.
3. THE Engine SHALL reuse a cached response only when the cache key of Requirement 8.4 matches exactly, so that a response made under another configuration, prompt version or request is never reused, and SHALL count cache hits in the Run_Record.
4. EVERY dev iteration of task 10 SHALL be recorded with its Run_IDs, the change made and its dev scores.
