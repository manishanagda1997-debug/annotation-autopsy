# Requirements: Investigation App (Stage 11)

Sources: `.kiro/steering/product.md` and `.kiro/steering/tech.md`. Quotes of steering wording are word for word. Items the steering files do not define are listed under "Open questions". The catalogue entries for those items stay blocked until the wording is approved.

## Introduction

The investigation app lets a QA lead, project manager, reviewer or annotator follow one disputed or rejected submission from import to a dossier. The dossier is a traceable investigation report for a human to review. The app never accuses a person and never issues a verdict. The system's evidence-based outcome is always provisional. A human decision is recorded by a person in a separate decision file and is always shown apart from the system's outcome.

The app reads a fixed, versioned dossier format (`design.md`, section 5). The investigation engine (Stage 9) produces exactly that format. Until the engine exists, the app is built and tested against constructed sample dossiers that follow the same format.

The app runs locally. The design keeps a hosted demo possible with constructed data only (requirement 24).

## Glossary

- **Submission**: one annotation by one worker for one task, identified by `task_id` and `annotation_id`.
- **QC decision sidecar**: the CSV of review records. Required fields: `task_id`, `annotation_id`, `reviewer_id`, `reviewer_decision`, `reviewer_reason`, `guideline_version`, `reviewed_at`.
- **Decision class**: one of three fixed values, `accepted`, `rejected`, `disputed`, assigned to each source `reviewer_decision` value by an explicit mapping at import.
- **Dossier**: the single JSON file the app displays for one submission. It holds the provisional outcome, supporting evidence, contradicting evidence, missing information and a recommended human action.
- **Provisional outcome**: the system's evidence-based outcome. One of the four internal labels in requirement 7. It is never a final decision.
- **Recommended human action**: one value from a fixed list that suggests a next step, plus an optional note. It never states or implies a decision.
- **Human decision**: a person's decision on the reviewer's decision about the submission. It is stored in a decision file, never in the dossier.
- **Decision file**: a separate JSON file linked to one dossier by `dossier_id` and the SHA-256 of the dossier's exact bytes.
- **Current decision**: the matching decision file with the latest `recorded_at` stored inside it (requirement 22.12). Older matching files are history.
- **Evidence card**: one of three cards: guideline evidence, peer and expert reference, timing anomaly analysis.
- **Reason category**: an explicit field of the reviewer record that states whether the reviewer's stated reason is about time, such as speed or duration.
- **Constructed sample dossier**: a dossier made up for demonstration and testing, with fictional data only.
- **Dossier provider**: the single interface through which the app obtains a dossier for a selected submission (`design.md`, section 4).

## Requirements

### Requirement 1: Workflow and scope

**User story:** As a QA lead, I want one clear path from import to dossier, so that I can review a disputed submission without learning the internals.

Acceptance criteria
1. The app SHALL offer three steps in this order: Import, Select, Dossier. They follow steps 1, 2 and 5 of the main workflow in `product.md`. Steps 3 and 4 (clause retrieval and investigation) happen in the engine and appear in the app only as parts of the dossier.
2. The app SHALL handle one submission at a time.
3. The app SHALL work with no external AI provider, no network access and no API key.
4. The app SHALL NOT open, decode, display or send image, audio or video files.
5. The app SHALL NOT include AI-reference similarity results, worker-level AI-use judgements, account-sharing detection or reviewer-history analytics.
6. The app SHALL write only decision files (requirement 22). It SHALL NOT change a dossier, an import file, a QC record or any annotation.

### Requirement 2: Import screen

**User story:** As a QA lead, I want to load my data and see what was and was not found, so that I know what the investigation can rely on.

Acceptance criteria
1. The Import screen SHALL accept: a normalised CSV or a Label Studio JSON export; a QC decision sidecar CSV; a guideline file with its version; and a guideline manifest that maps each `guideline_version` to its file.
2. The Import screen SHALL show a missing-field report listing every required field that is absent, by name and by input file.
3. WHEN the QC decision sidecar is missing, the Import screen SHALL show: "Annotation information imported. QC decision evidence unavailable." and SHALL NOT create any review record.
4. WHEN a requested `guideline_version` is not in the manifest, the Import screen SHALL report it and SHALL NOT fall back to another version.
5. The Import screen SHALL apply the join rules from `product.md`: join on `task_id` and `annotation_id` whenever both exist; if `annotation_id` is missing, join on `task_id` only when it identifies exactly one annotation; if several annotations match, mark the QC evidence ambiguous and never guess.
6. IF an input contains a demographic field, THEN the Import screen SHALL reject the file and name the offending column. Demographic fields are never accepted as product input.
7. The Import screen SHALL read only the files the user supplies. It SHALL NOT call the engine and SHALL NOT read any dossier.
8. The import mapping SHALL turn each source `reviewer_decision` value into exactly one decision class: `accepted`, `rejected` or `disputed`. Every source value SHALL have an explicit mapping entry.
9. IF a source `reviewer_decision` value has no mapping entry or an invalid one, THEN the Import screen SHALL flag it, name the value and the rows that carry it, and leave the affected submissions unassigned until the user resolves the mapping. The app SHALL NOT guess, infer or silently assign a class.
10. WHERE the source provides an explicit reason-category field or mapping, the importer SHALL carry it into the review record. The importer SHALL NOT derive a reason category from free text or by an AI judgement. A missing category SHALL be carried as missing (requirement 23).

### Requirement 3: Select screen

**User story:** As a QA lead, I want to pick one disputed or rejected submission from the imported data, so that I investigate the right one.

Acceptance criteria
1. The Select screen SHALL list only submissions whose review record has decision class `rejected` or `disputed`. Submissions of class `accepted` SHALL NOT be listed.
2. Submissions with an unmapped or invalid decision value SHALL appear in a separate "Needs mapping" list, SHALL NOT be selectable, and SHALL state which value needs a mapping.
3. The Select screen SHALL show, for each listed submission, `task_id`, `annotation_id`, `reviewer_decision` (the source value), the decision class and `reviewed_at`.
4. The Select screen SHALL mark any submission whose QC evidence is ambiguous and SHALL still allow the user to select it.
5. WHEN the user selects one submission, the app SHALL request its dossier through the dossier provider and SHALL show a waiting state until the provider returns.
6. IF the dossier provider fails or returns no dossier, THEN the app SHALL show a plain-language error and SHALL NOT show any partial or invented content.
7. The Select screen SHALL read only the import result. It SHALL NOT read any dossier.

### Requirement 4: Engine boundary

**User story:** As the project owner, I want the app and the engine to meet only at the dossier, so that either can change without breaking the other.

Acceptance criteria
1. The app SHALL obtain every dossier through one dossier provider interface. It takes the import result and the selected `task_id` and `annotation_id` and returns the bytes of one dossier file.
2. The app SHALL NOT import, call or depend on engine internals or intermediate outputs.
3. The app SHALL run with a provider that returns constructed sample dossiers and no other provider.
4. The engine, when built, SHALL produce exactly the dossier format in `design.md`, section 5.

### Requirement 5: Fixed, versioned dossier format

**User story:** As the project owner, I want a fixed format with a version, so that the engine and the app can be built separately and still fit.

Acceptance criteria
1. A dossier SHALL be a UTF-8 JSON file carrying `format_id`, `dossier_format_version` and every required field defined in `design.md`, section 5.
2. The format SHALL use the versioning rule in `design.md`, section 5.2 (MAJOR.MINOR; additive optional fields only within a MAJOR version).
3. The format SHALL hold exactly the four outcome labels from `product.md` and no others.
4. The dossier SHALL hold the system's provisional outcome only. The human decision SHALL NOT be a field of the dossier (requirement 22).
5. The format SHALL contain exactly one evidence card of each of the three types. Evidence that is unavailable SHALL be stored as an unavailable or partially available card, never by omitting the card.
6. The format SHALL have no field for demographic attributes. A dossier carrying a demographic key at any depth SHALL be rejected.
7. The recommended human action SHALL be one value from the fixed list in requirement 13, plus an optional note.

### Requirement 6: Dossier validation and error display

**User story:** As a QA lead, I want clear errors when a dossier is wrong, so that I never act on a damaged report.

Acceptance criteria
1. The app SHALL validate every dossier before showing any part of it.
2. IF the file is not valid JSON, is larger than the size limit, or lacks the correct `format_id`, THEN the app SHALL refuse to show it and SHALL say so.
3. IF `dossier_format_version` is missing or malformed, or its MAJOR part is not supported, THEN the app SHALL refuse to show the dossier and SHALL state the version found and the versions the app reads.
4. IF the MAJOR part is supported and the MINOR part is newer than the app knows, THEN the app SHALL show the dossier with a visible notice that some newer optional fields are not shown.
5. IF a required field is missing or has a wrong type or an unallowed value, THEN the app SHALL refuse to show the dossier and SHALL list each problem by field path in plain language. It SHALL NOT fill in a default or guess a value.
6. IF a cross-field rule from `design.md`, section 5.8 is broken, THEN the app SHALL refuse to show the dossier and SHALL name the rule.
7. IF an optional field is absent, THEN the app SHALL show "Not provided" for that field and SHALL NOT hide the place where it would appear.
8. The app SHALL treat all dossier text as data. It SHALL escape it when displaying it and SHALL NOT follow instructions found in it.

### Requirement 7: Four outcomes

**User story:** As a reviewer, I want each outcome shown with a friendly name, its internal label and its exact meaning, so that I read it the same way everywhere.

Acceptance criteria
1. The app SHALL use only these four internal labels, with these meanings from `product.md`:
   - `supported`: An applicable rule requires rejection, and the submission violates it.
   - `contradicted`: An applicable rule or explicit evidence directly contradicts the reviewer's stated reason.
   - `conflicting_or_ambiguous`: Applicable rules conflict, or the relevant instruction is genuinely ambiguous.
   - `insufficient_evidence`: Necessary evidence or rules are missing or incomplete.
2. The Dossier view SHALL show, for the provisional outcome, in this order: the friendly display name, the internal label in small text, and the unchanged `product.md` meaning sentence below it.
3. The friendly display names SHALL NOT sound like a verdict or an accusation. The approved names are in `design.md`, section 6.
4. The app SHALL present a missing rule as `insufficient_evidence`, never as `contradicted`.
5. The app SHALL present expert or peer disagreement as context. It SHALL NOT show it as deciding the outcome.
6. The app SHALL label the outcome as provisional wherever it appears.

### Requirement 8: System outcome apart from the human decision

**User story:** As a QA lead, I want to see what the system found separately from what a person decided, so that the final call is clearly a person's.

Acceptance criteria
1. The Dossier view SHALL show two separate panels: the system's provisional outcome, and the human decision. They SHALL have separate headings, separate containers and separate positions in the reading order.
2. The human decision panel SHALL show one of three states for the current decision: none recorded; a current decision (decision, recorded time, role, optional rationale); or ambiguous (requirement 22.12). It SHALL also list earlier matching decisions as history (requirement 22.13) and decision files that do not apply to this dossier (requirement 22.6), each apart from the current decision.
3. The app SHALL show a recorded decision as made by a person and SHALL NOT present any system output as a final decision.
4. The app SHALL NOT use the words "verdict", "final outcome", "confirmed", "proven" or "guilty" for system output and SHALL NOT use accusing wording about any person (requirement 15).
5. The human decision SHALL be about the reviewer's decision on the submission. The app SHALL NOT change any annotation or QC record.

### Requirement 9: Evidence cards, shared behaviour

**User story:** As a reviewer, I want each card to say what it shows and what it cannot show, so that I do not read more into it than it holds.

Acceptance criteria
1. The Dossier view SHALL show exactly three cards in a fixed order: guideline evidence, peer and expert reference, timing anomaly analysis.
2. Each card SHALL state what its evidence supports and what it cannot establish, in separate labelled parts.
3. WHERE a card or part of a card is unavailable, the card SHALL state what is unavailable and why, and SHALL show the missing inputs by name.
4. WHEN a card is unavailable, the card SHALL keep its place, its title and its "cannot establish" part, and SHALL show no finding.
5. WHEN a card is partially available, the card SHALL show the available findings and the unavailable parts together, each clearly separated.
6. The app SHALL NOT show any number, label or sentence that is not in the dossier or in the message catalogue. Evidence is never invented.

### Requirement 10: Guideline evidence card

Acceptance criteria
1. The card SHALL show which rule applies, with the exact clause text and the guideline version, for each clause in the dossier.
2. The card SHALL show each clause's role (applicable rule, exception, conflicting rule, ambiguous wording), its identifier, and its source file and line range.
3. The app SHALL verify each clause's stored hash against its stored text. A mismatch SHALL make the dossier invalid (rule C18). WHERE the guideline file for that version is available to the app, the app SHALL also verify that the clause text matches the file. A mismatch there SHALL be shown as a visible warning on that clause (rule W2).
4. IF the requested guideline version was not found, THEN the card SHALL show it as unavailable and SHALL NOT show clauses from any other version.

### Requirement 11: Peer and expert reference card

Acceptance criteria
1. The card SHALL show agreement with other raters and with expert labels on the same task or on a clearly identified, relevant benchmark, and SHALL name the benchmark and why it is relevant.
2. The app SHALL NOT show DICES results as peer or expert evidence for an unrelated company task. A benchmark marked not relevant SHALL make the card unavailable.
3. The card SHALL show peer and expert findings as context only.

### Requirement 12: Timing anomaly analysis card

Acceptance criteria
1. The card SHALL cover four parts: unusually short task durations, low timing variation, short intervals between submissions, and unusual gaps, each compared with named task-specific reference data.
2. The card SHALL state that start and completion times measure elapsed time, not necessarily active working time. The app shows this statement from the message catalogue whenever the duration basis is `start_completion_events`.
3. The card SHALL NOT treat submission timestamps alone as active work duration.
4. WHEN the history window has a single submission, the card SHALL show the variation, interval and gap parts as unavailable, with this sentence: "Timing evidence unavailable: timing variation, intervals and gaps need several tasks from the same worker, and only one is available."
5. WHEN suitable timing data is unavailable, the card SHALL show: "Timing evidence unavailable: this dataset does not contain comparable duration information."
6. The card SHALL NOT draw any conclusion about a worker's AI use, honesty or intent.
7. The minimum history window for timing variation and intervals is an open item for the importer and engine work (Q16). It does not block this spec.
8. WHEN no task-specific reference data is available, the card SHALL show: "Timing evidence unavailable: no task-specific reference data is available for this task type."

### Requirement 13: Supporting evidence, missing information and recommended human action

Acceptance criteria
1. The Dossier view SHALL show supporting evidence, contradicting evidence, context, missing information and a recommended human action as separate labelled sections.
2. The Dossier view SHALL link each supporting, contradicting or context item to the card and finding it comes from.
3. The recommended human action SHALL be exactly one value from this fixed list, plus an optional free-text note: `check_guideline_clause`, `request_more_evidence`, `discuss_with_reviewer`, `refer_for_second_review`, `no_further_action`. The list is approved.
4. The recommended human action SHALL suggest a next step. It SHALL NOT state or imply a decision. The approved display labels are in `design.md`, section 5.3. The label of `no_further_action` is "No further action suggested".
5. The app SHALL NOT offer any control that sets or changes the recommended action. Viewing the action SHALL NOT record a decision.
6. The note SHALL be displayed as escaped plain text.

### Requirement 14: Required wording

Acceptance criteria
1. The app SHALL show the QC-missing sentence from requirement 2.3 word for word on the Import screen, and in the reviewer-record part of the Dossier view whenever a dossier states that reason.
2. The app SHALL show the timing sentence from requirement 12.5 word for word in the timing card.
3. The app SHALL keep every steering-defined sentence in one message catalogue, keyed by reason code, so that each wording exists in one place only.
4. The sentences for the missing-evidence situations are approved. They are listed in `design.md`, section 5.6, and appear in `product.md`. The catalogue SHALL hold each sentence word for word.
5. The fixed labels and messages in `design.md`, sections 5.9 and 6 (availability labels, "Not provided", step names, panel headings, E1 to E7, N1 to N4) are approved. The catalogue SHALL hold them word for word. Any future copy that is not approved SHALL stay blocked in the catalogue.
6. The app SHALL NOT display a blocked catalogue entry. A blocked entry SHALL fail the test that checks the release build, so that unapproved wording cannot ship.

### Requirement 15: Language and tone

Acceptance criteria
1. The interface SHALL NOT use accusing wording, SHALL NOT say or imply that a person committed misconduct, and SHALL NOT call any person or group a bot.
2. The interface SHALL describe evidence about the submission and the records, not about the person.
3. The interface SHALL use plain language and one term per concept, matching `product.md` (for example "provisional outcome", "evidence card", "dossier").
4. An automated check SHALL scan all fixed interface text for a banned-word list and fail when a banned word appears.

### Requirement 16: Demographic data and privacy

Acceptance criteria
1. The app SHALL NOT accept, store, display, score, rank, flag or send any demographic attribute.
2. The app SHALL NOT read the research-only demographics file or any file under `src/annotation_autopsy/research/`.
3. The app SHALL NOT send data to any external service.
4. The app SHALL show worker and reviewer identifiers only as they appear in the input, and SHALL NOT combine them into any person-level score or history view.

### Requirement 17: Constructed sample dossiers

Acceptance criteria
1. The project SHALL plan constructed sample dossiers covering all four outcomes, available evidence, unavailable evidence, incomplete evidence, mixes of available and unavailable evidence, every missing-evidence message, every recommended action, both reason-category states, and decision files in each state (matrix in `design.md`, section 8).
2. The samples SHALL use fictional data only. They SHALL NOT contain real annotator or worker IDs, any record from the held-out test set, or any DICES or study-dataset record.
3. Each sample SHALL state in the file and in the interface that it is constructed demonstration data.
4. The samples SHALL allow the whole interface to be tested with no external AI provider and no engine.
5. The samples are created in a later task, not in this planning step.

### Requirement 18: Accessibility

Acceptance criteria
1. Every function SHALL work with the keyboard alone, in a logical order, with no keyboard trap.
2. Every focusable element SHALL show a visible focus indicator.
3. Text SHALL meet at least 4.5:1 contrast (3:1 for large text, interface component boundaries and focus indicators).
4. Meaning SHALL NOT depend on colour alone. Each outcome and each availability state SHALL also have a text label and a shape or icon.
5. Every non-text element SHALL have a text alternative.
6. Error messages SHALL say what is wrong, where, and what to do, in plain language, and SHALL be announced to assistive technology.
7. Each screen SHALL have one page title, a heading structure that follows the content, landmark regions, and a skip link.
8. The interface SHALL remain usable at 200% zoom and at a 320 px wide viewport without two-dimensional scrolling.

### Requirement 19: Visual design

Acceptance criteria
1. The interface SHALL follow the visual direction in `design.md`, section 11: a calm, neutral, document-like layout.
2. The four outcomes SHALL look different from each other without using red or green and without a "pass/fail" look.
3. Unavailable evidence SHALL look different from available evidence (dashed outline, icon, label) and SHALL NOT look like an error or a negative finding.

### Requirement 20: Testing

Acceptance criteria
1. The dossier format SHALL be covered by tests that validate every valid sample and reject every invalid fixture with the expected message.
2. Every screen SHALL be tested against the sample bundle with no engine and no external AI provider.
3. The message catalogue SHALL be tested against the steering sentences word for word.
4. The accessibility basics in requirement 18 SHALL be checked by automated and manual checks (`design.md`, section 13).
5. The tests SHALL follow `tech.md`: pytest and hypothesis, typed small functions, fixed seeds, fast tests on file save, full suite at the end of each task.

### Requirement 21: UI library

Acceptance criteria
1. The app SHALL use Flask with Jinja2 templates and a hand-written stylesheet. It SHALL NOT use a JavaScript framework.
2. The versions SHALL be pinned in `requirements.txt` when the first app task adds them.
3. The format, validation, message catalogue, view model and provider SHALL NOT import Flask or Jinja2.

### Requirement 22: Decision file and hash check

**User story:** As a QA lead, I want a person's decision stored apart from the dossier and tied to the exact dossier it was made on, so that a changed dossier never carries an old decision.

Acceptance criteria
1. The app SHALL record a human decision only in a separate decision file. It SHALL NOT edit the dossier.
2. A decision file SHALL link to its dossier by `dossier_id` and by the SHA-256 of the exact bytes of the original dossier file. The hash SHALL NOT be computed over re-serialised JSON.
3. A decision SHALL take one of these values: `uphold_reviewer_decision`, `overturn_reviewer_decision`, `need_more_information`, `refer_for_second_review`. The list and its labels are approved (`design.md`, section 5.7).
4. The decision file SHALL hold the decision, the `recorded_at` time, the role of the person and an optional rationale. The role SHALL be one of four fixed values: QA lead, Project manager, Reviewer, Other. There SHALL be no free-text role and no person name.
5. Before showing or recording a decision, the app SHALL compute the SHA-256 of the current dossier bytes and compare it with the dossier's hash.
6. A decision file whose `dossier_id` matches but whose hash does not match the current dossier SHALL be shown as not applying to this dossier. It SHALL NOT be shown as the decision and SHALL NOT be treated as valid.
7. WHEN the user records a decision, the app SHALL show a confirmation step that states the decision is made by the user about the reviewer's decision on this submission. The app SHALL re-obtain the dossier bytes through the provider and compare their hash with the hash of the dossier shown. IF they differ, THEN the app SHALL refuse to record and SHALL ask the user to reload the dossier.
8. The recommended human action and the human decision SHALL stay separate. Choosing, viewing or acting on a recommended action SHALL NOT record a decision. A decision is recorded only through the explicit record form.
9. The app SHALL write a decision file as a new file and SHALL NOT overwrite an existing one. A changed decision SHALL always be a new file and never an edit. The app SHALL have no function that deletes, edits or overwrites a decision file.
10. The app SHALL validate a decision file before using it. An invalid decision file SHALL be listed with a plain-language reason, SHALL NOT be used and SHALL NOT be deleted.
11. Decision files SHALL be stored in `data/processed/decisions/`, which the existing `.gitignore` rule `data/processed/` covers. The folder is set by configuration and defaults to this path.
12. The current decision SHALL be the matching decision file with the latest `recorded_at` timestamp stored inside the file. The app SHALL NOT use the file system modification time, the creation time or the file name for this. IF several matching files share the latest `recorded_at` and hold different decisions, THEN the current decision SHALL be shown as ambiguous and the app SHALL NOT choose one. IF they share it and hold the same decision, THEN that decision is the current decision and every tied file is listed.
13. Older matching decision files SHALL be shown as history, newest first.
14. A decision file whose hash no longer matches SHALL be kept, SHALL be listed as not applying, SHALL NOT be part of the current decision or of the history, and SHALL NOT be deleted.

### Requirement 23: Timing findings and the reason category

**User story:** As a reviewer, I want timing to count for or against a reviewer's reason only when that reason is explicitly about time, so that timing is never read into a reason that does not mention it.

Acceptance criteria
1. The reviewer record SHALL carry a `reason_category` field: `time_related`, `not_time_related` or null, plus the name of the explicit source field or mapping that set it.
2. The category SHALL be set only from an explicit source field or mapping. It SHALL NOT be set by reading free text or by an AI judgement.
3. A missing category SHALL be treated as not about time.
4. A timing finding MAY have direction `supports_reviewer_reason` or `contradicts_reviewer_reason` only WHEN the reviewer record is available and its `reason_category` is `time_related`. Otherwise every timing finding SHALL have direction `context_only` and SHALL appear only in `context_evidence`. The format enforces this as rule C19.
5. The test set SHALL include an invalid sample in which a timing finding contradicts a reviewer reason that is not classified as about time.

### Requirement 24: Local run and hosted demo

Acceptance criteria
1. The app SHALL run locally and SHALL bind to the local machine only.
2. The design SHALL keep a hosted demo possible: no absolute paths in code, data and decision folders set by configuration, and no behaviour that needs a database.
3. A hosted demo, if built, SHALL serve constructed data only. The choice is made at the submission stage.

## Handoff to the importer spec (Q6, Q12)

The product importer has its own spec, written after this spec is approved. Its code goes in new files only. The importer spec defines:
- the normalised CSV columns, the Label Studio mapping and the guideline manifest format (Q6);
- the QC decision mapping format, with the explicit mapping of each source value to `accepted`, `rejected` or `disputed` and the flagging of unmapped values (requirements 2.8, 2.9);
- the source of the reason category (requirement 2.10);
- the minimum history window for timing (Q16);
- the join implementation and the missing-field report.

The Import screen shows the results of the importer through the `ImportResult` contract (`design.md`, section 3.5). The importer implements the behaviour in requirements 2.2, 2.4 to 2.6 and 2.8 to 2.10. This spec builds the screens and the contract, and tests them against a constructed sample import result.

## Out of scope

Account-sharing detection; image, audio and video annotation; automatic verdicts; worker-level AI-use judgements; reviewer-history analytics as a separate feature (all from `product.md`). Also out of scope here: the engine, the guideline parser and clause search, the research experiments, the held-out test, the importer code, and hosting or deployment.

## Decisions recorded

| Item | Decision |
|---|---|
| Q5 decision values | Import maps each source value to `accepted`, `rejected` or `disputed`. Select lists only `rejected` and `disputed`. Unmapped values are flagged and never guessed |
| Q6 import formats | Moved to the importer spec |
| Q1 to Q4 and Q15 wording | Approved. The sentences are in `design.md`, section 5.6 and in `product.md`. The catalogue entries are unblocked |
| Q7 recommended action | One value from a fixed list plus an optional note. List and labels approved |
| Q8 outcome names | Friendly display name, internal label in small text, unchanged meaning below. Names approved |
| Q9 human decision | Separate decision file linked by `dossier_id` and the SHA-256 of the exact dossier bytes. Values and labels approved |
| Q13 storage and current decision | `data/processed/decisions/`. New file for every change. Current decision is the matching file with the latest stored `recorded_at`. Equal `recorded_at` with different decisions is ambiguous. Older matching files are history. Files whose hash no longer matches are kept and listed as not applying |
| Q14 role | Fixed list: QA lead, Project manager, Reviewer, Other |
| Q17 label | "No further action suggested" |
| Q18 app copy | Availability labels, "Not provided", step names, panel headings, E1 to E7 and N1 to N4 approved as written. Catalogue entries unblocked |
| Q19 decision folder in steering | structure.md names data/processed/decisions/ under data/processed/ |
| Q10 timing findings | Support or contradict only when the reviewer reason has the explicit category `time_related`. Otherwise context only |
| Q11 run mode | Local. Hosted demo with constructed data stays possible, decided at the submission stage |
| Q12 importer | Own spec after this one, new files only |
| UI library | Flask, Jinja2, hand-written stylesheet |
| Q20 remaining interface strings | The 119 proposed strings in `app/messages.py` approved as proposed, except the duration basis `none`, which reads "No usable duration data". No catalogue entry is blocked |
| S09 and S25 on Select | Requirement 3.1 unchanged: Select lists only rejected and disputed submissions. The journey tests open S09 and S25 directly. The missing-sidecar case keeps the existing "QC decision evidence unavailable" message |
| Flask install | Flask 3.1.3, Jinja2 3.1.6 and Werkzeug 3.1.9 pinned; `requirements-lock.txt` regenerated with `make_lock.py` |
| Peer count | The peer and expert card shows agreement as "{agreeing} of {compared}", for example "4 of 5", from the catalogue entry `peer.agreeing_count` |
| Locked steps | While Select is locked the step list shows "Available after files are imported."; while Dossier is locked it shows "Available after a submission is selected.". Dossier becomes a link to the selected submission once one is selected |

## Open questions

- **Q16. Minimum history window for timing.** For the importer and engine work. Does not block this spec.
- **Q21. Evidence that is not a guideline rule.** The dossier format keeps exactly three evidence cards. Evidence that is not a guideline rule, for example a reviewer reason that names content the submission does not contain, has no card of its own; sample S03 places it in the guideline card. The investigation engine spec (stage 9) must decide where such evidence is shown, with its source and its limits. Does not block this spec.
