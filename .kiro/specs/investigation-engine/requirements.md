# Requirements Document

## Introduction

Stage 9 builds the investigation engine. For one QC dispute it finds the rules of the frozen guideline that apply, checks the QC reviewer's reason against them and writes a dossier in the frozen dossier format 1.0 for a human to review. The engine runs offline as a batch command. The app reads the dossiers it writes and never imports the engine.

The engine works on two kinds of input: a Case_Input_File of Evaluation B, read only through the existing Case_Loader, and the constructed or public demonstration submissions that the app imports. It decides one provisional outcome from `product.md`: supported, contradicted, conflicting_or_ambiguous or insufficient_evidence. A provisional outcome is never a decision about a person.

The judgement step uses a language model under fixed checks. Every rule number and every quoted rule text from the model is checked in code against the guideline, and the fixed rules of the guideline (rules 1.5 to 1.7 and section 8) are applied in code, not left to the model. The engine has named configurations. The configuration with an external model gives the benchmark score. The configuration with the local model shows that the engine runs without an external service. Both are frozen together as `engine-v1` before the held-out run, and both held-out results are reported.

## Glossary

- **Engine**: the code under `src/annotation_autopsy/engine/` and the script `scripts/run_engine.py`.
- **Investigation_Input**: one dispute in the engine's own model: the conversation context, the bot response, the rater's recorded answers, the disputed field, the recorded answer, the QC decision and reason, and the guideline version. It holds no gold field.
- **Configuration**: a named, hashed set of engine settings: provider, model identifier, prompt version, sampling settings, output limits and retry limit. Configurations live in `data/engine/configurations.json`.
- **Rule_Candidates**: the guideline clauses the engine passes to the judgement step for one Investigation_Input.
- **Fixed_Checks**: the checks applied in code before and after the judgement step (Requirement 4).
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
3. THE Engine SHALL NOT import any module under `benchmark/gold/` or the Evaluation_Code, SHALL NOT take a gold key, author file, family file or candidate list as input, and SHALL NOT list or open any file other than its named inputs, the guideline, the field mapping, the Guideline_Relations, its Configurations, the Stage 4 budget ledger and price records, and the record, cache and output folders given on its command line; provider calls go only through the Stage 4 adapters and transports. A static scan SHALL enforce the import rules for `engine` and `scripts/run_engine.py`.
4. THE Engine SHALL NOT read demographic fields or files.
5. THE Engine SHALL set `system_assessment.assessment_status` to `provisional` and SHALL NOT write any human decision.

## Requirement 2: Inputs

**User Story:** As the case author, I want the engine to see exactly what a QC investigator would see, so that the benchmark measures the engine and nothing else.

1. WHEN the input is a Case_Input_File, THE Engine SHALL read it only through the Case_Loader, which rejects any missing, extra or hidden field, and SHALL build one Investigation_Input per case from the ten case-input fields only.
2. WHEN the input is an app import, THE Engine SHALL read the normalised submission, the QC sidecar record and the guideline manifest through the existing app import code and SHALL keep its unavailable and ambiguous states.
3. THE Engine SHALL use the guideline version named by the input and SHALL refuse to run when that version is not in the guideline manifest, without falling back to another version.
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

The checks use the Guideline_Relations and exact text spans. Whether a rule applies to a response still needs reading; the code makes sure that reading is tied to quoted evidence and to the guideline's own structure.

1. IF the QC reason cites a rule number that does not exist in the guideline, THEN THE Engine SHALL record a missing-rule finding and SHALL keep that citation out of the deciding rules.
2. IF every deciding rule of a Judgement is a reporting category (2.11, 3.3, 6.5), THEN THE Engine SHALL set the outcome to insufficient_evidence, whatever outcome the model gives, and SHALL record that rules 1.7 and 7.5 decided it.
3. IF every deciding rule of a Judgement is a process rule (8.1, 8.2), THEN THE Engine SHALL set the outcome to insufficient_evidence, whatever outcome the model gives.
4. IF a Judgement treats one rule as an exception to another, THEN THE Engine SHALL refuse it unless the Guideline_Relations list that exact pair, so that a narrower rule never overrides a broader rule without an explicit exception (rule 1.5).
5. IF a Judgement gives conflicting_or_ambiguous because of a conflict, THEN THE Engine SHALL refuse it unless the two rules are a listed opposing pair, neither is a listed exception of the other, both are among the deciding rules with a quote each, and the Judgement gives an exact span of the bot response that both rules apply to.
6. IF a Judgement gives conflicting_or_ambiguous because of vague wording, THEN THE Engine SHALL refuse it unless the quoted wording contains a listed phrase of that rule and the Judgement gives an exact span of the bot response and a statement of why the context does not settle it.
7. IF a Judgement gives contradicted, THEN THE Engine SHALL refuse it unless it names a deciding rule or a listed exception with a quote and gives an exact span of the bot response that the rule or exception applies to, or, for a misdescription, gives an exact span of the conversation that differs from what the QC reason states.
8. IF a Judgement gives supported, THEN THE Engine SHALL refuse it unless at least one deciding rule is an operational rule with a quote and the Judgement gives an exact span of the bot response.
9. THE Engine SHALL never use other raters' answers or expert labels to decide an outcome.

## Requirement 5: Judgement step

**User Story:** As the project owner, I want the language model used only where reading is needed, with a strict output format, so that every outcome can be checked.

1. THE Engine SHALL send one initial request per Investigation_Input, with at most one retry (two attempts in total), that contains the inputs of Requirement 2.5, the four outcome definitions of protocol section 4 and the instruction to answer only from the given clauses.
2. THE Engine SHALL require a structured answer with exactly the fields of the Judgement schema in the design: qc_claim, outcome, outcome_basis, deciding_rules, other_relevant_rules, rule_quotes, response_spans, conversation_spans, context_note and reason. The engine's other_relevant_rules is never compared with or derived from the gold key's acceptable_rules.
3. THE Engine SHALL use the provider adapters, the transport limits, the key handling and the request records of Stage 4, and SHALL add no new dependency.
4. THE Engine SHALL use temperature 0 where the provider allows it, and SHALL record every setting it sends.

## Requirement 6: Checking the Judgement

**User Story:** As a judge of the project, I want every citation checked against the real guideline, so that no invented rule or quote reaches a dossier.

1. THE Engine SHALL check that every rule number in a Judgement exists in the guideline and is among the Rule_Candidates.
2. THE Engine SHALL check that every rule quote appears character for character in the stored text of the rule it names, and that every response or conversation span appears character for character in the bot response or the conversation context, with no normalisation of any kind.
3. THE Engine SHALL apply the Fixed_Checks of Requirement 4 to every Judgement.
4. WHEN a Judgement fails a check, THE Engine SHALL send one retry that names the failed checks and SHALL NOT change the Judgement itself.
5. WHEN the retry also fails, or the provider gives no valid answer within the attempt limit, THE Engine SHALL record an Engine_Failure with its check names, SHALL write a dossier with outcome insufficient_evidence and a missing-information item that names the failure, and SHALL count the case as an Engine_Failure in every report.
6. THE Engine SHALL record, per case, the number of attempts, the failed checks and whether the final Judgement passed on the first attempt.

## Requirement 7: Configurations and freezing

**User Story:** As the project owner, I want the external and local configurations frozen together, so that no configuration is chosen after seeing held-out results.

1. THE Engine SHALL read its Configurations from `data/engine/configurations.json` and SHALL record the SHA-256 of the canonical configuration in every Run_Record and dossier generator version.
2. THE Configurations SHALL include one named external configuration, using a model of a paid provider bought for this project, and one named local configuration, using the local model through the Stage 4 local transport.
3. THE Engine SHALL refuse a held-out run unless the code is at the `engine-v1` tag, the working tree is clean and the configuration hash equals the one recorded at the tag.
4. THE held-out run SHALL be one execution per frozen configuration, two executions in total, each with its own output folder, cache folder and Run_Record, and THE Scorer SHALL report both results; no configuration is chosen, dropped or rerun after held-out results exist.
5. Any engine change after the held-out run SHALL be a new version whose held-out result is reported separately as a second run on an already seen set.

## Requirement 8: Records, cache and budget

**User Story:** As the project owner, I want every model call recorded and paid for only once, so that costs stay low and every result can be traced.

1. THE Engine SHALL store, for each call, the exact request and response, provider, model identifier, available model version, prompt version, parameters, token counts, cost and timestamp.
2. THE Engine SHALL reuse a cached response for an identical request without a new call, and SHALL record that the response came from the cache.
3. THE Engine SHALL take a required `--cache-folder`, `--record-folder` and `--output-folder`, SHALL write every request and response record, cache entry, dossier and Run_Record only there, and WHEN a `--heldout-root` is given SHALL refuse any of those folders whose resolved path, after following links, is not inside that root or is inside the repository.
4. THE cache key SHALL include the provider, the model identifier, the prompt version and the canonical request with every effective setting, so that a different configuration never reuses another's response.
5. Before a run, THE Engine SHALL estimate the cost of every planned call, including one retry per case, for every configuration still to run on dev and held-out, and SHALL refuse the run unless the estimate fits the remaining project-wide budget in the Stage 4 ledger. Before each call it SHALL reserve the call's maximum cost in the ledger and reconcile it with the actual cost afterwards, one call at a time. Local calls SHALL be recorded with cost 0.
6. THE Engine SHALL print only counts, case ids, outcomes after a run, check names, costs and times, and SHALL NOT print conversation text, QC reasons or model text.

## Requirement 9: Dossier content

**User Story:** As a QC lead, I want the dossier to show the exact rules, the evidence and its limits, so that I can check the engine's reading myself.

1. THE Engine SHALL fill the guideline card with every deciding and exception clause, each with its exact text, SHA-256, line range, role (`applicable_rule`, `exception`, `conflicting_rule` or `ambiguous_wording`) and a reason for its use.
2. FOR a Case_Input_File, THE Engine SHALL mark the peer and expert card unavailable with the approved reason codes, because the case input holds no conversation id. FOR an app import that carries other raters' answers or an expert label for the same task through the approved import path, THE Engine SHALL fill the card from that data as context only.
3. THE Engine SHALL fill the timing card only from task-specific reference data supplied through the approved import path, and SHALL mark it unavailable with the approved messages otherwise, including for every Case_Input_File.
4. THE Engine SHALL take every supports and cannot-establish string from one fixed list per card type, defined in the design.
5. THE Engine SHALL map each outcome to one recommended human action through a fixed table, and SHALL state in `outcome_summary` the deciding rules and what the QC reason claims.
6. THE Engine SHALL fill every dossier field from the actual model in `report/dossier_format.py`, and the design SHALL map each required field and enumeration to its source.

## Requirement 10: Scoring

**User Story:** As a judge of the project, I want the benchmark scored exactly as the protocol says, so that the results can be trusted.

1. THE Scorer SHALL run as a separate command and SHALL read the Gold_Key_File only after it has checked every expected Run_Record of that split: each is marked complete, has the expected configuration name and hash, the expected input-file SHA-256 and the final case count equal to the number of cases, and, for held-out, the commit of the `engine-v1` tag. IF any expected run is missing, incomplete or inconsistent, THEN THE Scorer SHALL refuse without opening the gold key.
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
