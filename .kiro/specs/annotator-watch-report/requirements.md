# Requirements Document

## Introduction

Stage 6 turns the frozen Stage 5 simulated evaluation predictions into pseudonymous flags for human investigation and defines records for Stage 11. Real dataset outputs remain aggregate-only. Focus, AI-service and paste events use constructed examples. Stage 6 does not infer intent, misconduct or AI use, and it does not change dossier or decision formats.

This specification contains 112 numbered criteria.

## Glossary

- **Flag**: a signal that asks a human to investigate evidence; it is not a finding or verdict.
- **Outcome**: one of under investigation, concern supported, concern not supported, or inconclusive, recorded by a human with role, identity and time.
- **Evidence-item feedback**: one of four explanations for a specific evidence item: accurate event with a legitimate explanation; inappropriate interpretation; incorrectly recorded or attributed event; or context missing so the event cannot be assessed.
- **Investigation case**: a stable reference that groups evidence items considered under one investigation outcome.
- **Evidence reference**: a stable reference for one evidence item, shared by each record that refers to it.
- **Release-evidence record**: the record of references and fields checked before real-worker use can be enabled.
- **Constructed observation**: a synthetic focus, service or paste event that is separate from simulated Stage 5 worker records.
- **Reason category**: permitted reference material, assistive input, reading instructions, task design, collector fault, or other.
- **Simulated cohort**: the constructed Stage 5 evaluation workers represented in the frozen per-worker prediction file.
- **Aggregate-only**: Stage 6 creates no individual-level record, adds no breakdown, and introduces no aggregate figure beyond those already committed in the Stage 5 results.
- **Adjusted model-match score**: an externally supplied, hash-pinned supporting score; Stage 6 does not calculate this score.
- **Focus interval**: a bounded observation of the task page losing browser focus, with a reason and duration.
- **Service match**: an event that matches an exact listed AI-service domain; it does not identify the source of submitted text.
- **Task switch**: one of the approved task settings for AI tools, copy and paste, or an outside editor.
- **HMAC-SHA-256 reference**: a 64-character lowercase hexadecimal pseudonymous identifier made with a salt as the key and the domain tag, salt version and canonical identifier as the message.

## Requirement 1: Scope and provenance

**User Story:** As a project owner, I want a watch report from verified Stage 5 evidence, so a person can investigate individual simulated flags without treating a signal as a verdict.

1. THE Stage 6 system SHALL create versioned watch records from the frozen simulated Stage 5 evaluation predictions.
2. THE Stage 6 system SHALL mark every generated report as constructed demonstration data.
3. THE Stage 6 system SHALL include only annotators with at least one flag in the per-annotator report and readable summary.
4. THE Stage 6 system SHALL write generated report files only under results/watch_report/.

## Requirement 2: Verified, read-only inputs

**User Story:** As a project owner, I want Stage 6 to verify and preserve its source files, so a report always identifies the frozen evidence that supports it.

1. WHEN Stage 5 freeze hashes and the evaluation-record chain validate, THE Stage 6 system SHALL use the matching rules version and simulation evaluation predictions.
2. WHEN a required hash, rules version or evaluation-record link fails validation, THE Stage 6 system SHALL stop generation and name the failed source file without printing its contents.
3. THE Stage 6 system SHALL treat each prediction row as a worker-and-pattern summary, not task-level evidence.
4. THE Stage 6 system SHALL whitelist numeric pattern metrics and SHALL NOT copy free-form reasons, frames, raw text or source worker IDs into reports, logs or errors.
5. THE Stage 6 system SHALL read only the input files listed by path in design section 2.1 and SHALL NOT read demographic inputs, held-out data, Stage 4 raw answer files or any other file.

## Requirement 3: Stage 5 pattern flags

**User Story:** As a human investigator, I want each detector result kept separate, so one pattern never becomes a combined judgement about a person.

1. WHEN a Stage 5 row has status fires, THE Stage 6 system SHALL create one unreviewed flag for that annotator and pattern, without selecting an outcome.
2. WHEN a Stage 5 row has status does_not_fire, THE Stage 6 system SHALL record no flag for that pattern and SHALL NOT describe the annotator as clear or honest.
3. WHEN a Stage 5 row has insufficient data or an unavailable status, THE Stage 6 system SHALL mark that pattern unavailable and SHALL NOT treat it as a non-firing result.
4. THE Stage 6 system SHALL preserve the pattern code, rules version, allowed metrics, cohort and data count for each flag.
5. THE Stage 6 system SHALL NOT combine signals into a score, rank annotators or infer intent, misconduct, automation or AI use.

## Requirement 4: Real-dataset coverage

**User Story:** As a researcher, I want real dataset coverage shown only at its published level, so aggregate evidence never becomes an invented individual result.

1. THE Stage 6 system SHALL use real Stage 5 results only for aggregate coverage and applicability records.
2. THE Stage 6 system SHALL mark these records aggregate_only and SHALL NOT derive annotator references from rates, counts, intervals or fairness results.
3. THE Stage 6 system SHALL state that firing rates without ground truth are neither detection rates nor false-flag rates.
4. THE Stage 6 system SHALL mark PrivacyAlign individual coverage unavailable because its release has no worker IDs.
5. THE Stage 6 system SHALL keep fairness results descriptive and SHALL NOT copy demographics or group labels into watch records.
6. THE Stage 6 system SHALL create no individual-level record from aggregate-only results, add no breakdown and introduce no aggregate figure beyond those already committed in the Stage 5 results.
7. WHEN Stage 5 outputs, their aggregation level or their reporting frequency change, THE Stage 6 system SHALL require a new disclosure-boundary review before using those outputs.

## Requirement 5: Adjusted model-match

**User Story:** As a human investigator, I want a tightly qualified model-match signal, so similarity remains supporting evidence only.

1. WHEN an approved score input is present, THE Stage 6 system SHALL compare scores only within the same dataset, cohort, task type, scorer and configuration hash.
2. THE Stage 6 system SHALL create a model-match flag only with at least 15 eligible tasks for the annotator, at least 3 other annotators on every eligible task, at least 20 eligible comparators, and a score strictly above the nearest-rank 95th percentile.
3. THE Stage 6 system SHALL compute the nearest-rank position as ceiling(0.95 times the comparator count), using one-based indexing on ascending scores.
4. THE Stage 6 system SHALL attach the threshold, comparator count, task count, scorer identifier and SHA-256 configuration fingerprint to the flag.
5. WHEN any required score, count, method or hash is missing or invalid, THE Stage 6 system SHALL mark model-match unavailable and SHALL NOT create a flag.
6. THE Stage 6 system SHALL NOT derive a per-annotator score from Stage 4 aggregates or claim that similarity proves AI use.
7. THE Stage 6 system SHALL mark model-match unavailable for the current Stage 4 result files.

## Requirement 6: Focus observations

**User Story:** As an annotator, I want focus observations limited to disclosed intervals, so the record does not identify where focus moves.

1. THE Stage 6 system SHALL define Focus Mode as a separate project-level setting that is off by default, is turned on by the project owner only after prior notice, and has its own activation record that references the notice version and release-evidence record. Turning on Focus Mode SHALL NOT turn on AI-Tool Mode.
2. WHEN a constructed focus event is enabled, THE Stage 6 system SHALL accept only start, observed end, monotonic duration, separate UTC timestamps, completeness and reason document_hidden, window_blur or both.
3. THE Stage 6 system SHALL merge simultaneous document_hidden and window_blur notifications into one interval with reason both.
4. WHEN browser termination or device sleep cuts off an interval, THE Stage 6 system SHALL mark it incomplete and SHALL NOT treat termination as a return.
5. THE Stage 6 system SHALL store no tab, site, application, page title, browsing history or full URL.
6. THE Stage 6 system SHALL use “window lost focus while the task page remained visible” and SHALL NOT say “switched to another application.”
7. THE Stage 6 system SHALL keep focus intervals separate from service matches, paste events and pattern flags.

## Requirement 7: AI-service observations

**User Story:** As an annotator, I want optional AI-service observation disclosed and narrow, so the record captures only a known service match and timing.

1. THE Stage 6 system SHALL define AI-Tool Mode as a separate project-level setting that is off by default, is turned on by the project owner only after prior notice, and has its own activation record that references the notice version and release-evidence record. Turning on AI-Tool Mode SHALL NOT turn on Focus Mode.
2. WHEN a constructed service-match event is present, THE Stage 6 system SHALL accept only the listed service identifier, time, duration, list version and SHA-256 fingerprint.
3. THE Stage 6 system SHALL require a separately versioned AI-services-only exact-domain list of approved domains that updates weekly, carries a version and fingerprint, and discloses each new domain before collection.
4. THE Stage 6 system SHALL store no domain, URL, history, title, query, prompt or page content in a service event. The separately versioned service list SHALL hold approved domains. A service event SHALL store only the service identifier and timing fields. THE Stage 6 system SHALL NOT observe desktop applications.
5. WHEN a service is unknown or misses the list, THE Stage 6 system SHALL mark the information unavailable and SHALL NOT treat the miss as suspicious or as proof of honest work.
6. THE Stage 6 system SHALL state that a service match does not establish that the service produced submitted work.

## Requirement 8: Paste and evidence separation

**User Story:** As an annotator, I want paste observations to avoid clipboard content, so the record does not collect what I write.

1. WHEN a constructed paste event is present, THE Stage 6 system SHALL store only its task reference, time, character_count_before and character_count_after, and SHALL compute the text-length change as character_count_after minus character_count_before.
2. THE Stage 6 system SHALL NOT read or store clipboard content.
3. THE Stage 6 system SHALL keep pattern findings, model-match scores, focus intervals, service matches and paste events in separate records.
4. THE Stage 6 system SHALL NOT join separate events into a conclusion about who or what produces submitted text.
5. THE Stage 6 system SHALL state what each flag supports and what it cannot establish.
6. THE Stage 6 system SHALL write constructed focus, service and paste observations to results/watch_report/constructed_observations.json and list the file in the manifest with provenance constructed_example.
7. THE Stage 6 system SHALL give constructed observations their own constructed references, SHALL NOT link them to simulated Stage 5 annotators, SHALL NOT present them as events observed from those annotators, and SHALL NOT create flags from those events.
8. THE Stage 6 system SHALL assign a stable evidence_ref to each evidence item and preserve it in every record that refers to that item.

## Requirement 9: Task switches

**User Story:** As an annotator, I want task permissions reflected beside the evidence, so permitted behaviour remains visible with its context.

1. THE Stage 6 system SHALL support AI tools part of the task, copy and paste expected, and outside editor allowed as true, false or unknown.
2. WHEN a switch covers evidence, THE Stage 6 system SHALL keep the evidence visible and mark it expected for this task.
3. THE Stage 6 system SHALL apply AI tools part of the task to service-match events only, copy and paste expected to paste events only, and outside editor allowed to focus and paste events only.
4. THE Stage 6 system SHALL NOT let a switch delete evidence, change detector output or alter unrelated signals.
5. WHEN task context is missing, or evidence is a worker-level Stage 5 pattern or model-match score, THE Stage 6 system SHALL keep task expectation unavailable and SHALL NOT call the evidence unexpected.
6. THE Stage 6 system SHALL keep a missing switch value unknown, not false.

## Requirement 10: Flag outcomes

**User Story:** As a person investigating evidence, I want outcomes recorded with accountable authorship and valid transitions, so an outcome is never chosen or overwritten automatically.

1. THE Stage 6 system SHALL support exactly under investigation, concern supported, concern not supported and inconclusive, and SHALL set every new flag to awaiting_human_outcome.
2. THE Stage 6 system SHALL record every outcome with the person's role, HMAC-SHA-256 identity reference and time.
3. THE Stage 6 validator SHALL allow any of the four outcomes from awaiting_human_outcome and SHALL allow under investigation to move to concern supported, concern not supported or inconclusive.
4. THE Stage 6 validator SHALL reject a direct transition between final outcomes. A correction SHALL be a new outcome record with a written reason and a reference to the outcome record it corrects, and SHALL record one of the four supported outcomes; the current outcome SHALL be the latest valid record. Every correction record SHALL include the person's role, identity reference and time.
5. THE Stage 6 system SHALL NOT determine or change an outcome automatically, and SHALL keep outcome records append-only.
6. THE Stage 6 system SHALL define concern not supported as evidence that does not support the concern and SHALL NOT define it as evidence that AI was never used.
7. THE Stage 6 records SHALL contain no confirmed-AI-use finding. THE Stage 6 system SHALL state that any confirmed-AI-use finding is a separate documented human finding with supporting evidence, outside the flag outcome.
8. THE Stage 6 validator SHALL require a written reason for concern supported, concern not supported and inconclusive, and SHALL allow it to be empty for under investigation. A correction record SHALL always require a written reason.

## Requirement 11: Evidence feedback and rule proposals

**User Story:** As a person investigating evidence, I want feedback tied to a case and evidence item, so rule proposals use specific, comparable records.

1. THE Stage 6 system SHALL allow feedback only when the investigation case outcome is concern not supported and SHALL define feedback cases as an accurate event with a legitimate explanation, an inappropriate interpretation, an incorrectly recorded or attributed event, and an event that cannot be assessed because context is missing.
2. THE Stage 6 system SHALL require a reason category from permitted reference material, assistive input, reading instructions, task design, collector fault or other, and SHALL allow an optional note.
3. THE Stage 6 system SHALL store feedback as a separate record with a stable investigation_case_ref, evidence_ref, optional flag_ref, signal code, project reference, task type, case type, reason category, optional note, QC member reference, synthetic QC member name and time.
4. THE Stage 6 system SHALL count each distinct investigation_case_ref once and each distinct QC member reference once when applying the proposal threshold, regardless of the number of evidence items or feedback records.
5. THE Stage 6 system SHALL open a rule-change proposal only when feedback contains at least five distinct investigation_case_ref values and at least two distinct QC member references for the same signal and the same proposed scope.
6. THE Stage 6 system SHALL require all five or more supporting cases for a proposal to use the same signal and proposed scope.
7. THE Stage 6 system SHALL require a person other than the proposer to approve a proposed rule change before it becomes active.
8. THE Stage 6 system SHALL NOT change a rule automatically from feedback.
9. THE Stage 6 system SHALL define a rule-proposal record with change kind, signal code, project reference, task type, proposed scope, reason, proposer reference, supporting feedback references, previous and proposed rule versions, simulated-check result and date, fresh-evidence result and date, evidence-set references for both checks, and effective date.
10. THE Stage 6 validator SHALL refuse a rule-change record (the approval of a proposal) when its approver is the proposer or when the proposal's simulated-check or fresh-evidence entry is missing. THE Stage 6 validator SHALL check that both entries contain rule versions, an evidence-set reference, a result and a date, and SHALL NOT run either check.
11. THE Stage 6 system SHALL record a reversal as a new record that references the rule-change record it reverses and SHALL NOT edit the earlier record; a reversal SHALL reference an existing rule-change record, each rule-change record SHALL be reversed at most once, and the reversal SHALL take its signal, project and task type from that rule-change record for reporting.
12. THE Stage 6 system SHALL use synthetic QC names and identities in every fixture and SHALL NOT present synthetic identities as real people.
13. THE Stage 6 record formats SHALL allow Stage 11 to count use of each signal, exception and rule adjustment.
14. THE Stage 6 system SHALL state that the rule-review page belongs to Stage 11.
15. THE Stage 6 system SHALL limit a rule-proposal change kind to disabling a signal for a project or task type, adding an exception, or adjusting a threshold.
16. THE Stage 6 system SHALL define the proposal decision lifecycle with append-only records: a proposal record (state `proposed`), a rule-change record that approves it and carries the `change_ref`, and a rule-decline record that does not approve it. A proposal's status SHALL be derived: `approved` when one valid rule-change record references it, `not_approved` when one valid rule-decline record references it, otherwise `proposed`; a proposal referenced by both, or by more than one decision, SHALL be invalid.
17. A rule-change record SHALL copy the proposal's change kind, signal code, project reference, task type and rule versions, and THE validator SHALL refuse it when any copied value differs from the proposal.
18. THE Stage 6 system SHALL provide one loader that reads a folder of proposal, rule-change, rule-decline and rule-reversal records, validates every record and every reference between them, and returns the derived statuses and groupings, or fails closed naming the file and check without printing record content.

## Requirement 12: Pseudonymous references

**User Story:** As a project owner, I want person and record references to be pseudonymous and stable, so records can be linked without exposing source identifiers.

1. THE Stage 6 system SHALL derive annotator, QC member, task, flag, investigation case, evidence item, constructed observation, project, report and record (outcome, feedback, proposal, change, decline, reversal and release evidence) references using HMAC-SHA-256 with the applicable secret salt as the key.
2. THE Stage 6 system SHALL define the exact HMAC-SHA-256 message as UTF-8 text of the domain tag, salt version and canonical identifier separated by the fixed character |.
3. THE Stage 6 system SHALL trim the canonical identifier and SHALL use it without any other change.
4. THE Stage 6 report generator SHALL read the salt only at run time, either from a file named on the command line that resolves outside the repository, or from the environment variable `WATCH_REPORT_SALT` supplied to the generator's process, and SHALL refuse to run, writing nothing, when neither gives a salt of at least 32 characters. No salt SHALL be stored in the repository, in code or in a committed file; tests SHALL use their own made-up salt. Every reference set SHALL record its salt version, never the salt.
5. THE Stage 6 system SHALL define a rotation rule that creates a new reference set for a new salt version and SHALL NOT change references in an existing set.
6. THE Stage 6 system SHALL expose 64-character lowercase hexadecimal references for person, task, flag, investigation case, evidence item, constructed observation, project, report and record identities.
7. THE Stage 6 system SHALL keep source identifiers and salt values out of reports, summaries, logs, errors and fixtures.
8. THE Stage 6 system SHALL omit annotator identities without flags from the readable summary and per-annotator records.
9. THE Stage 6 system SHALL use enumerated dataset, service and pattern codes for non-person taxonomies.
10. Apart from the HMAC-SHA-256 references and the hashes of generated files in the manifest, the generated report files SHALL NOT depend on the salt: two runs on the same inputs with different salts and the same generation time SHALL produce identical content, numbers and order in every generated file once every HMAC-derived reference field, at any nesting depth, is replaced by its position in the file; only the manifest's hashes of the generated files may differ. Annotator entries SHALL be ordered by the source-row position of their first included flag, and flags within an entry by signal code, rule version and source-row order.

## Requirement 13: Privacy safeguards and release gate

**User Story:** As a project owner, I want a release-evidence record and a presence-only gate, so real-worker use stays blocked until required safeguards are documented.

1. THE Stage 6 system SHALL define a release-evidence record with references for the lawful basis and purpose of each mode; necessity and proportionality assessment, including less intrusive options; privacy assessment and result; notice version and date given before collection; worker or representative consultation, or a documented reason it did not happen; controller and processor roles and agreements; retention duration, deletion procedure, access controls and export controls; jurisdiction and legal review; data-rights, challenge and complaint routes; and an international transfer assessment when it applies.
2. THE Stage 6 system SHALL define a separate activation record for each mode with project, mode, activating owner, activation time, notice version and release-evidence reference.
3. THE Stage 6 validator SHALL keep real-worker use blocked unless every required release-evidence reference and field is present, including an international transfer assessment when applicable.
4. THE Stage 6 validator SHALL check presence only and SHALL NOT claim legal sufficiency. The Stage 6 system SHALL state that notice is not consent and SHALL NOT state that notice or consent establishes a lawful basis.
5. THE Stage 11 app and storage SHALL enforce access controls, access and export logging, retention and cleanup. Stage 6 SHALL define and validate the related record contracts but SHALL NOT claim that a separate file is access-controlled or that Stage 6 enforces these controls.
6. THE Stage 6 system SHALL prohibit secondary use for attendance, productivity, pay calculation or ranking.
7. THE Stage 6 system SHALL treat the release gate as a condition, not a guarantee of zero risk.
8. THE Stage 6 system SHALL mark every hackathon output and constructed observation as constructed demonstration data.

## Requirement 14: Versioned records and validation

**User Story:** As an app maintainer, I want strict, versioned records, so the app can validate flags without re-running detectors.

1. THE Stage 6 system SHALL give each record, including constructed observations and release evidence, a format identifier and major.minor version.
2. THE Stage 6 validators SHALL reject unknown fields and missing required fields.
3. THE Stage 6 validators SHALL reject malformed timestamps, invalid hashes, unsupported major versions and impossible state transitions.
4. THE Stage 6 system SHALL distinguish absent, unavailable, not applicable and insufficient data.
5. THE Stage 6 serializer SHALL use deterministic JSON and produce a SHA-256 source manifest that lists constructed_observations.json and its constructed_example provenance.
6. THE Stage 6 system SHALL return plain validation issues without echoing raw IDs, text or field values.

## Requirement 15: App separation

**User Story:** As an app maintainer, I want watch records separate from dossiers and decisions, so viewing a flag cannot change an investigation record.

1. THE Stage 6 system SHALL define separate format identifiers and files for watch reports, flags, outcomes, evidence feedback and constructed observations.
2. THE Stage 6 system SHALL NOT add a dossier card, change dossier format 1.0 or write a human decision.
3. THE Stage 11 app SHALL read validated Stage 6 records, store outcomes and feedback separately from dossiers and decision files, and enforce the required access controls, access and export logs, retention and cleanup in its app and storage.
4. THE Stage 11 app SHALL NOT change a record when a person views it.

## Requirement 16: Offline and cost boundary

**User Story:** As a solo project owner, I want Stage 6 to run offline with existing dependencies, so it creates no new service cost.

1. THE Stage 6 command SHALL run offline and SHALL make no outbound network request.
2. THE Stage 6 package SHALL add no dependency and SHALL NOT read or modify credentials.
3. THE Stage 6 system SHALL write only within the approved Stage 6 folders, including results/watch_report/constructed_observations.json.
4. THE Stage 6 tests SHALL use constructed data and SHALL NOT print source IDs, raw dataset text or gold labels.
5. THE Stage 6 system SHALL leave Stage 4, Stage 5, app and steering inputs unchanged except for a separately approved structure-file change.

## Requirement 17: Required limitation statement

**User Story:** As an annotator, I want the exact limits of observation shown with the evidence, so no signal claims more than it records.

1. THE Stage 6 report and Stage 11 evidence view SHALL include this statement exactly:

> Focus observation records when the annotation task loses focus and how long the task remains out of focus. It does not identify the tab, website or application that receives focus. AI-tool observation is a separate, optional signal. It checks only the approved list of known AI services while the annotation task is active. A service match records the service identifier, the time and the duration. It does not collect page content, prompts, search queries, screenshots or full URLs. A service match does not prove that AI-generated text is used in the submitted work. Paste events and other work patterns remain separate evidence and do not establish the source of pasted text. Desktop applications and second devices are outside browser observation. The system does not claim to identify activity on these devices or confirm whether a person is physically present. Focus changes, service matches and paste events are supporting evidence only. A human reviewer examines the available evidence and the task rules before reaching a decision. Real-worker observation requires a documented legal basis, prior worker information, an appropriate privacy assessment, access controls and the required safeguards under the laws that apply to the project.

2. THE Stage 6 report SHALL identify this text as a limitation and SHALL NOT present it as a conclusion about an annotator.
