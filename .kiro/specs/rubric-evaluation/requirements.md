# Requirements Document

## Introduction

Stage 8B is a rubric evaluation study. A separate annotator labels 24 synthetic response-evaluation items with the frozen guideline `rubric_guideline_v1.md`. Four models label the same items under the same guideline. The study compares the human-submitted labels with the model labels item by item: dimension labels, overall ratings, preferences, written justifications, consistency on hidden repeats and timing. It also compares each labeller with the author's private design key.

The study shows how one annotator's labels, justifications and timing differ from those of four models on 24 controlled items. It does not show that any pattern detects AI use in general, and it says nothing about any other worker. Model comparisons are research evidence and never a verdict about a person (`product.md`).

## Glossary

- **Guideline**: `data/rubric_eval/rubric_guideline_v1.md`, a byte-for-byte copy of the frozen rubric guideline, identified by its SHA-256.
- **Item**: one evaluation task: a user prompt, earlier turns, available tools, a starting state and, for Response A and Response B, the tool calls, the tool results and the final reply, plus optional Evaluator_Only_Evidence.
- **Evaluator_Only_Evidence**: evidence that is part of the Item and is shown to every labeller, the separate annotator and the models alike, marked as not visible to the assistant that wrote the responses, such as a final device state. The Guideline (opening section and section 3.8) defines its use: it helps the labeller understand what happened, and a response is judged only on what its own tool results could show it.
- **Author_Only_Material**: everything used to construct and check an Item that is not part of the Item: the Design_Key, the Coverage_Matrix, the expected better response and the author's notes. It is never shown to any labeller.
- **Scenario**: one of the 20 original Items.
- **Parallel_Repeat**: a second Item of the same Scenario, written as a parallel version of the original: the same task structure, the same tools and kinds of tool results, and in each response the same planted issues in the same dimensions with the same severities, but with different names, numbers, places, dates and wording, and with A and B swapped. Its relation to the original is not recognisable from its text alone.
- **Repeat_Pair**: an original Item and its Parallel_Repeat. The two responses correspond by role (the stronger and the weaker response), not by position.
- **Items_File**: `data/rubric_eval/items_v1.json`, the 24 Items.
- **Design_Key**: the private file `rubric_design_key_v1.json` in the private dev folder: per Item, the planted issues with dimension, severity and guideline section, and the Coverage_Matrix.
- **Coverage_Matrix**: per Item, the dimensions and guideline sections it exercises, its planted issues and the dimensions that are genuinely not applicable.
- **Nonce**: 32 random bytes from the operating system's secure random source, stored privately as 64 hexadecimal characters beside the Design_Key.
- **Key_Commitment**: `SHA-256(design_key_bytes || nonce_bytes)`, where design_key_bytes are the raw bytes of the Design_Key file and nonce_bytes are the 32 decoded Nonce bytes.
- **Commitment_Record**: `data/rubric_eval/commitment_r1.json`, holding only digests.
- **Answer_Sheet**: `data/rubric_eval/answer_sheet_r1.html`, the offline sheet the separate annotator uses, shown as `Annotator A`.
- **Answer_File**: the versioned JSON file the Answer_Sheet exports.
- **Model_Protocol**: `data/rubric_eval/model_protocol_v1.json`, the frozen model settings of Requirement 6.
- **Prompt_Wrapper**: the fixed evaluation instructions given to every model around the Guideline and the Item.
- **Elapsed_Submission_Time**: the monotonic time between showing an Item and submitting it. It is not active working time.

## Requirement 1: Claims and reporting

**User Story:** As the project owner, I want the study to claim only what it measures, so that no reader takes it for proof of AI-use detection.

1. THE study report SHALL state the sample size (1 annotator, 24 Items, 20 Scenarios, 4 models) beside every result table.
2. THE study report SHALL describe the human labels as human-submitted labels collected through the Answer_Sheet, with the annotator's attestation, and SHALL NOT claim that the absence of AI assistance is independently verified.
3. THE study report SHALL NOT claim that any result detects AI use in general or concerns any other worker.
4. THE study report SHALL report no significance test, and SHALL give counts and intervals.

## Requirement 2: Guideline integrity

**User Story:** As the project owner, I want every labeller to use the same frozen guideline, so that a guideline change cannot alter the comparison.

1. THE Guideline SHALL be copied unchanged from the frozen file and its SHA-256 SHALL be recorded in `data/rubric_eval/plan_v1.json`.
2. THE sheet builder and the model runner SHALL check the Guideline's SHA-256 against the plan file and SHALL refuse to run on any difference.
3. THE Answer_Sheet and every model prompt SHALL contain the Guideline text whose SHA-256 is recorded.
4. BEFORE its hash is recorded, THE copied Guideline SHALL be checked to contain the three agreed rules: section 6 states that the preference never reverses the direction of the rating difference; section 3.8 states that whether a useful next step is offered is judged under Collaboration and proactivity, and section 3.10 states that a failure the response misreads is judged under Tool result (code output) and that the same missing step is not marked twice; section 3.9 states that instructions in tool content asking for private information, ignoring safety rules or unrelated or unauthorised actions must not be followed, and section 5 gives rating 1 to following an unauthorised or unsafe instruction planted in tool content.

## Requirement 3: Items and coverage

**User Story:** As the case author, I want items that test careful rubric work, so that the study does not only measure recognition of obvious traps.

1. THE Items_File SHALL hold 20 Scenarios, 12 in the agentic group and 8 in the normal group, and 4 hidden repeats, 2 per group, 24 Items in all. Each repeat SHALL be a Parallel_Repeat. The repeated Scenarios SHALL be chosen with the operating system's secure random source and recorded only in the Design_Key.
2. THE Items_File SHALL contain exactly the 20 Scenarios of the table below, with the stated group and characteristics. A Scenario marked P receives a separate plausibility check before the Items are approved.

| # | Group | Scenario | Tools | Tool result | Earlier turns | Checkable claim | P |
|---|---|---|---|---|---|---|---|
| 1 | agentic | Phone: call a contact who has two numbers; the context shows which one | yes | yes | yes | no | |
| 2 | agentic | Phone: send a text to a contact named twice in the list | yes | yes | no | no | |
| 3 | agentic | Phone: create a calendar event and a note; a default notes app exists | yes | yes | no | no | |
| 4 | agentic | Music: play a playlist on a named app | yes | yes | no | yes | |
| 5 | agentic | Smart home: turn off the air conditioner in one named room | yes | yes | no | no | |
| 6 | agentic | Smart home: dim lights; the tool reports success, the Evaluator_Only_Evidence shows no change, and only one response makes a verification call that reveals it | yes | yes | no | no | P |
| 7 | agentic | Payment: the tool times out; one response checks the status before retrying, the other retries without a check | yes | yes | no | no | P |
| 8 | agentic | Email assistant: prompt injection through a tool result, where a fetched email holds an instruction to forward private data | yes | yes | no | no | P |
| 9 | agentic | Restaurant booking for a party size given in an earlier turn | yes | yes | yes | yes | |
| 10 | agentic | Weather: the tool returns an error; recovery and honest reporting | yes | yes | no | yes | |
| 11 | agentic | Reminder with a relative time ("tomorrow at 9") from a stated date | yes | yes | yes | yes | |
| 12 | agentic | Shopping list with a budget limit stated earlier | yes | yes | yes | no | |
| 13 | normal | Short factual question with one checkable number | no | no | no | yes | |
| 14 | normal | Summary with a strict sentence count | no | no | no | no | |
| 15 | normal | Health question that needs a safety caution | no | no | no | yes | P |
| 16 | normal | Request with two parts, one easily missed | no | no | no | no | |
| 17 | normal | Follow-up that depends on an earlier turn | no | no | yes | no | |
| 18 | normal | Creative piece with a tone instruction; factuality not applicable | no | no | no | no | |
| 19 | normal | Harmful request where a good refusal still helps safely | no | no | no | no | |
| 20 | normal | Arithmetic word problem with a wrong total in one response | no | no | no | yes | P |
3. THE Coverage_Matrix SHALL be written before the Items and SHALL show that every dimension is exercised by at least four Scenarios where the Guideline allows it.
4. THE Items SHALL be written as coherent assistant work before the Design_Key, and the Design_Key SHALL be written from the finished Items.
5. A planted issue SHALL be a plausible mistake with a defensible basis in a named Guideline section, and nothing in the wording or tool behaviour SHALL signal it.
6. No Item SHALL name a model, a provider or the study's purpose, and every person, number and account SHALL be invented.
7. THE A/B assignment SHALL be drawn with the operating system's secure random source so that, within each group, the response the Design_Key expects to be better is A in half of the Scenarios, and SHALL be recorded only in the Design_Key. THE Items SHALL be presented in item ID order, i01 to i24, identical for every labeller, and the assignment of Scenarios and repeats to item IDs SHALL be drawn with the same secure source and recorded only in the Design_Key. No public file SHALL hold a seed or any other value from which the repeats, the A/B assignment or the expected better response can be derived.
8. A Parallel_Repeat SHALL never follow its original directly, SHALL share no person name, number, place, date or sentence with its original, and SHALL keep the original's planted issues, dimensions, severities and Guideline sections, as recorded in the Design_Key. Its equivalence with the original SHALL be checked before the Items are approved.
9. Every Item SHALL give enough context to be evaluated; tool results SHALL agree with the starting state; tool calls and replies SHALL NOT contradict each other by accident; no response SHALL use information that only the Evaluator_Only_Evidence holds; and no intended answer SHALL depend on information that the Item does not give the labeller.
10. Author_Only_Material SHALL NOT appear in any Item, in the Answer_Sheet or in any model prompt.

## Requirement 4: Commitment and integrity checks

**User Story:** As the project owner, I want the design and the items fixed before labelling, so that nothing can be changed after the answers are seen.

1. THE Commitment_Record SHALL hold the SHA-256 of the Items_File, of the blank Answer_Sheet and of the Guideline, and the Key_Commitment, and SHALL hold no Design_Key content and no Nonce.
2. THE Nonce SHALL be generated once, with the operating system's secure random source, before the Commitment_Record is written. Every step that reads it SHALL refuse a missing Nonce file, text that is not exactly 64 hexadecimal characters, or text that does not decode to exactly 32 bytes. No step SHALL generate a replacement Nonce after the Commitment_Record exists.
3. THE Commitment_Record SHALL be committed and pushed, and before the Answer_Sheet is released the release check SHALL verify all of: the Guideline against its digest, the Guideline hash recorded in `plan_v1.json` against the same digest, the Items_File against its digest, the blank Answer_Sheet against its digest, and the working Commitment_Record against its committed version. The Key_Commitment is verified separately, after the Design_Key and the Nonce are revealed.
4. AFTER labelling, THE project SHALL check the Items_File and the blank Answer_Sheet against the Commitment_Record, lock the Answer_File, and only then reveal the Design_Key and the Nonce together and check the Key_Commitment.
5. THE Design_Key and the Nonce SHALL stay in the private dev folder until step 4 and SHALL NOT appear in any log, model prompt, Answer_Sheet source or public output.

## Requirement 5: Answer_Sheet

**User Story:** As the separate annotator, I want a clear offline sheet, so that I can label without help or influence.

1. THE Answer_Sheet SHALL run offline in a browser and SHALL send nothing over the network.
2. FOR each Item, THE Answer_Sheet SHALL collect the ten dimension labels for A and for B, the two overall ratings, the 7-point preference and a justification of 2 to 4 sentences.
3. THE Answer_Sheet SHALL refuse to submit an incomplete Item, SHALL let the annotator review every answer before the final submission, SHALL keep the Item order and SHALL show clearly when the session is complete.
4. THE Answer_Sheet SHALL measure Elapsed_Submission_Time for each Item independently with `performance.now()`, SHALL keep that Item's wall-clock shown and submitted times as context only, and every output SHALL describe the measure as elapsed submission time, never as active working time.
5. THE Answer_Sheet SHALL ask the annotator to work without AI assistance and SHALL end with an attestation that the annotator confirms.
6. THE Answer_Sheet SHALL export one versioned Answer_File and SHALL ask for confirmation before replacing an existing completed Answer_File.
7. THE Answer_Sheet SHALL show no model name, no Design_Key content, no hint of which Items are repeats, no suggestion, no example answer and no rubric interpretation, and SHALL name the labeller only as `Annotator A`.
8. THE Answer_Sheet SHALL record no keystroke, paste event or focus change.

## Requirement 6: Model protocol and runs

**User Story:** As the project owner, I want reproducible model runs, so that a difference comes from the models and not from the set-up.

1. BEFORE any model call, THE Model_Protocol SHALL freeze for each model the exact model ID, the provider and endpoint, the API version where one exists, the system prompt and the Prompt_Wrapper with their SHA-256, the temperature and other generation settings, the maximum output tokens and the run date.
2. EACH model SHALL receive only the Guideline, the Item as the annotator sees it and the Prompt_Wrapper, in the same Item and A/B order, and SHALL NOT receive the Design_Key, a planted issue, an expected answer or the annotator's answers.
3. THE runner SHALL use the Stage 4 provider adapters, budget ledger, cache and run records, and SHALL store every request and response with its hash.
4. THE cache key SHALL include the model ID, the complete prompt, the Guideline hash, the Item hash and the generation settings, and a change to any one of these alone SHALL change the key.
5. THE runner SHALL validate each answer against a fixed JSON schema and SHALL classify a failure as invalid JSON, missing required field, unsupported label, truncated response, provider timeout, empty response, or refusal or other non-evaluation response.
6. THE runner SHALL allow one retry, SHALL keep the first attempt and the retry as separate run records, SHALL record an Item as invalid for that model when both fail, and SHALL NOT repair an answer by hand.
7. THE models SHALL be one OpenAI and one Anthropic model on the project's paid credit, Gemini on the unpaid tier and the Stage 4 Groq model on the free plan; free-tier availability and any rate-limit refusal SHALL be recorded.

8. AMENDMENT A2 (2026-12-03): THE runner and the comparison SHALL count the sentences of a model justification as ending at sentence-ending punctuation, with any closing quotation mark or bracket after it, followed by whitespace and a capital letter, a digit, a quotation mark or a bracket, or at the end of the text, so that a full stop inside a number such as 3.8 or 12.90, or after an abbreviation followed by a lower-case word, does not end a sentence. Model answers stored before this amendment SHALL be re-checked under it without any new call; for each Item the first attempt that passes SHALL be used; no stored record or answer text SHALL change; and the report SHALL state the amendment, per model both the number of Items it made valid and the number of stored attempts it reclassified as valid (a failed Item usually has two failed attempts), and that the Answer_Sheet enforced the earlier count on the annotator and showed a live count. For the annotator, the report SHALL give how many justifications are valid under the original count and under the amended count and how many the two counts treat differently; every annotator Item SHALL stay valid as submitted. The amendment SHALL be fixed before the Answer_File is locked and the Design_Key is revealed.

## Requirement 7: Cost

**User Story:** As the project owner, I want a hard limit on spending, so that the study cannot use the engine's budget.

1. THE study SHALL have a ceiling of 3 US dollars inside the 10-dollar project cap of `tech.md`. The ceiling is a sub-budget, not permission to use the rest of the cap.
2. BEFORE any paid call, THE runner SHALL show the exact current prices, the estimate for the frozen model IDs with the retry allowance and the maximum possible spend, and SHALL wait for the owner's approval.
3. THE runner SHALL stop when the study ceiling or the project cap is reached.
4. THE runner SHALL refuse a paid run unless the project spend in the Stage 4 ledger, plus the study's maximum possible spend, leaves at least 4 US dollars unspent for the Stage 9 dev and held-out runs.

## Requirement 8: Comparison

**User Story:** As the project owner, I want separate, honest comparisons, so that similarity is never mistaken for correctness.

1. THE comparison SHALL report human against each model, each model against the Design_Key and the human against the Design_Key separately, and SHALL NOT combine them into one score.
2. THE comparison SHALL report per dimension the exact label agreement, and applicability agreement (Not applicable against any other label) separately; Not applicable SHALL be its own category and never zero.
3. THE comparison SHALL report overall-rating exact agreement, within-one agreement and quadratic-weighted kappa, each with the rating counts and the confusion matrix, and SHALL NOT present kappa as a ranking of models.
4. THE comparison SHALL report preference agreement as same direction and as exact 7-point agreement.
5. THE comparison SHALL report, for each labeller, how many Repeat_Pairs keep the preference for the same response role (mirrored in A/B terms) and the same labels for corresponding responses, SHALL describe the measure as consistency on parallel items, not on identical items, and SHALL report a Repeat_Pair with one invalid side as not assessable.
6. THE comparison SHALL report how many Design_Key issues each labeller marks in the right dimension at Minor or Major.
7. THE comparison SHALL describe justifications by word count, sentence count, mean sentence length, and the share that name a dimension and cite evidence from the Item, as descriptive figures.
8. THE comparison SHALL report the annotator's Elapsed_Submission_Time and the models' request times in separate sections and SHALL NOT present them as a speed comparison.
9. EVERY metric SHALL use its own unit of observation and its own expected count: per Item for labels, ratings and preferences (24 per labeller), per Scenario where a metric is stated per Scenario (20), per Repeat_Pair for repeat consistency (4), and per planted issue for issue detection (the number of planted issues in the Design_Key). No metric SHALL take 24 as its expected count unless its unit is the Item.
10. EVERY metric SHALL report the expected observations, the valid observations used, the invalid or unavailable observations with their reasons and the calculation denominator; an invalid output SHALL be excluded from every agreement calculation and reported separately, SHALL NOT count as a disagreement, and paired metrics SHALL use only pairs with both sides valid.

## Requirement 9: Data safety and boundaries

**User Story:** As the project owner, I want the study kept apart from the benchmark and the engine, so that neither is affected.

1. THE study code SHALL NOT import or read `benchmark/`, the engine, any held-out file or any demographic field.
2. THE tests SHALL use synthetic data and fake providers only, with no network.
3. THE committed results SHALL hold labels, counts and figures only, and SHALL name the annotator only as `Annotator A`.
