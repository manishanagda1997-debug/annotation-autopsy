# Design: Annotator Watch Report

## 1. Boundary and data flow

Stage 6 creates record formats and an offline report generator. It has no web interface. Stage 11 reads the report and later supplies the review and feedback pages.

The individual source is the frozen Stage 5 simulated evaluation prediction file. Its schema contains worker_id, definition, status, values_json and reason. The file has one row per simulated worker and pattern, with 264 simulated workers and 14 pattern definitions. The values_json field contains per-pattern aggregate metrics, not task-level evidence. The report generator hashes each synthetic source identifier in memory and never copies the source identifier or free-form reason into output.

Stage 5 real-dataset outputs contain aggregate results only. Stage 6 uses them for a dataset-coverage record and never derives an individual result from a cohort rate. The PrivacyAlign output has no worker IDs. 

Stage 4 result files contain aggregate model-answer comparisons, not per-annotator adjusted model-match scores. Stage 6 does not derive worker-level scores from them. It accepts only an explicitly supplied score contract for synthetic unit tests or a later approved producer. The current report records model-match as unavailable.

Focus, AI-service and paste observations come from constructed fixtures only. No browser extension, clipboard listener, desktop application monitor, real-worker feed or paid model service belongs to Stage 6. In a real deployment, Focus Mode and AI-Tool Mode are separate project-level settings. Each is off by default, is turned on by the project owner only after prior notice, and has its own activation record that references the notice version and release-evidence record. Turning on one mode never turns on the other. AI-Tool Mode uses an openly installed browser extension with explained permissions.

Data flow: Stage 5 simulation predictions pass through a freeze and input verifier, then produce separate pattern flags. Stage 5 real results produce aggregate coverage only. Stage 4 aggregate results produce an unavailable model-match status. Constructed focus, service and paste events produce separate observation records in results/watch_report/constructed_observations.json. The manifest lists that file with provenance constructed_example. These records use separate constructed references, never link to simulated Stage 5 annotators and never appear as events observed from those annotators. A constructed score input exercises only unit tests. The serializer writes the generated report under results/watch_report/. Stage 6 defines and validates record contracts and safeguard presence. Stage 11 reads the contract and enforces access controls, logging, retention and cleanup in its app and storage.

## 2. Modules and responsibilities

| Module | Responsibility |
|---|---|
| watch/formats.py | Strict models, enums, format identifiers and JSON schemas for reports, flags, coverage, outcomes, feedback, rule proposals, rule changes, rule declines, rule reversals, activation, release-evidence and access-log records. This module validates activation, release-evidence and access-log records. Stage 11 enforces access controls, access and export logging, retention and cleanup in its app and storage. |
| watch/input.py | Read approved Stage 5 files, verify freeze and evaluation-record hashes, validate schemas and expose typed rows. Never writes to source paths. |
| watch/identity.py | Produce domain-separated, project-scoped HMAC-SHA-256 references. Keep source IDs and the salt in memory only. |
| watch/patterns.py | Map Stage 5 firing rows to one separate flag per worker and detector; whitelist safe numeric metrics. |
| watch/model_match.py | Validate an approved adjusted-score input, enforce comparator eligibility and calculate the nearest-rank threshold. Never generates the adjusted score. |
| watch/observations.py | Validate separate constructed focus, service and paste event records; merge simultaneous focus notifications; apply task-switch display state; keep worker-level pattern and model-match task expectation unavailable. |
| watch/review.py | Validate flag-outcome, evidence-feedback, rule-proposal, rule-change, rule-decline and rule-reversal records; `load_rule_records(root)` validates a folder of rule records and their references and derives proposal statuses and groupings. |
| watch/report.py | Build deterministic report records, aggregate-only dataset coverage and the flag-only readable summary. |
| scripts/watch_report.py | Run the local, offline report generator and write only generated demonstration output. Takes the salt from `--salt-file PATH` (a file outside the repository) or, when that option is absent, from the environment variable `WATCH_REPORT_SALT` supplied to the generator's process; `--salt-version` (default `v1`) names the reference set. Refuses with exit code 3, writing nothing, when no salt of at least 32 characters (after trimming the line ending) is given or the salt file resolves inside the repository. Never prints, logs or writes the salt; an error names only the option or variable that failed. |

The Stage 6 package imports no web, network client, model provider, Stage 4 raw-data reader, demographic reader or Stage 5 detector. It reads the frozen Stage 5 contracts as data and does not change frozen code.


### 2.1 Input files

Stage 6 reads only these files, each verified before use:

| File | Use | Check |
|---|---|---|
| `data/pattern_analysis/freeze_record.json` | Stage 5 freeze: rules version and frozen hashes | strict schema |
| `data/pattern_analysis/evaluation_record.jsonl` | append-only evaluation record chain | chain links and hashes |
| `data/pattern_analysis/rules_v1.json` | pattern rule definitions | SHA-256 in the freeze record |
| `data/pattern_analysis/predictions_evaluation.csv` | simulated evaluation predictions: the only per-annotator source | SHA-256 in the evaluation record |
| `results/pattern_analysis/applicability.json` and `results/pattern_analysis/real_<dataset>.json`, `real_<dataset>_evaluation.json` for the datasets the evaluation record lists | aggregate coverage and applicability only | SHA-256 in the evaluation record where recorded, strict schema |

No Stage 4 file is read: model_match is unavailable because no file meeting the score contract exists. Any other path is refused.

## 3. Source mapping and limits

### 3.1 Stage 5

The input verifier checks the Stage 5 freeze record, the append-only evaluation record and the source hash for the prediction file. The accepted per-annotator source is the simulated evaluation cohort. Development rows are not substituted for evaluation rows.

The report maps each worker-and-pattern row as follows:

| Stage 5 status | Stage 6 result |
|---|---|
| fires | One unreviewed pattern flag with the rule ID, input cohort, rule version, counts and whitelisted numeric metrics. |
| does_not_fire | No flag for that rule. The report does not label the annotator clear or infer that nothing unusual happens. |
| insufficient_data or unavailable | An unavailable-pattern coverage entry, with no flag and no no-flag conclusion. |

The metric allowlist follows the Stage 5 values_json schema:

| Pattern IDs | Allowed metrics |
|---|---|
| A1 to A4 | tasks, tasks_with_signals |
| L1, L3 | distinct_labels, records, top_label_share |
| L2 | agreement, distinct_labels, records, top_label_share |
| T1 | distinct_durations, records |
| T2 | cv, distinct_durations, records |
| T3 | below_threshold, distinct_durations, records, tasks_with_reference |
| T4 | cv, distinct_durations, records, slope |
| T5 | distinct_durations, long_gaps, other_gaps, records, short_gaps |
| W1 | distinct_reasons, records, top_reason_share |
| W2 | distinct_reasons, records, top_reason_share |

W2 frame details, free-form reason fields, raw task content, labels and all unlisted fields stay out of reports, logs and errors. Stage 5 aggregate reports for real datasets produce coverage records only. Those records contain only figures already present in committed Stage 5 result files, add no breakdown or individual-level record, and contain no group or demographic breakdown. They never contain annotator_ref. Every coverage number is checked against its Stage 5 source. The disclosure boundary is reviewed again whenever Stage 5 outputs, their aggregation level or their reporting frequency change.

### 3.2 Stage 4 model-match boundary

The score contract accepts precomputed candidate rows that share a dataset, cohort, task type, scorer ID, scorer SHA-256 and match-configuration SHA-256. Each candidate carries an adjusted score, an eligible-task count and the minimum count of other annotators on any eligible task. Stage 6 checks these fields and the configured minimums. Stage 6 does not calculate the adjusted score or read task answers.

For each target, eligible comparator candidates have at least 15 eligible tasks and at least 3 other annotators on every eligible task. At least 20 such comparators are required. Stage 6 sorts their adjusted scores ascending and chooses position ceiling(0.95 × comparator_count), using one-based positions. A target flag requires target score greater than that value. Equality does not fire. The score and its threshold remain supporting evidence only.

The current Stage 4 aggregate files do not meet this contract. The generated report therefore uses model_match.status = unavailable and model_match.reason = no_per_annotator_score_input. Unit tests use constructed values to test eligibility and percentile behaviour; no fabricated score enters the generated report.

## 4. Record formats

All records use strict version 1.0 models with forbidden unknown fields. All timestamps use whole-second UTC with a trailing Z. References use 64 lowercase hexadecimal characters. Each reference uses HMAC-SHA-256 with the applicable salt as the key and UTF-8 text of the domain tag, salt version and canonical identifier separated by | as the message. The identifier is trimmed and used without any other change. The salt is never in the repository: the report generator receives it at run time (see `scripts/watch_report.py` in section 2), and tests use their own made-up salt. Anyone re-running the generator can supply any salt of their own; only the references change. Each reference set records its salt version. Rotation creates a new reference set and leaves existing references unchanged. Dataset, service and pattern taxonomy codes remain fixed enumerated values.

Domain tags (the first part of every HMAC message):

| Reference fields | Domain tag | Canonical identifier |
|---|---|---|
| annotator_ref, qc_member_ref, reviewer_ref, person_ref, author_ref, proposer_ref, approver_ref, activating_owner_ref | `aa.person.v1` | the person's source identifier; one tag for every role, so the same person has the same reference in every role and an approver can be compared with a proposer |
| task_ref | `aa.task.v1` | dataset code, `/`, source task identifier |
| flag_ref | `aa.flag.v1` | annotator source identifier, `/`, pattern or signal code, `/`, rule version |
| investigation_case_ref | `aa.case.v1` | the case identifier given by the recording person or system |
| evidence_ref | `aa.evidence.v1` | the record kind, `/`, the identifier of the record that holds the evidence item |
| constructed observation references | `aa.constructed.v1` | the constructed example identifier |
| project_ref | `aa.project.v1` | the project identifier |
| report_ref | `aa.report.v1` | the report's generation identifier |
| outcome_ref, feedback_ref, proposal_ref, change_ref, decline_ref, reversal_ref, release_evidence_ref, correction_of_ref | `aa.record.<kind>.v1`, where `<kind>` is `outcome`, `feedback`, `proposal`, `change`, `decline`, `reversal` or `release_evidence` | the record's own identifier |

File-integrity hashes in the manifest stay plain SHA-256 of the file bytes. They identify files, not people or records, and use no salt.

### 4.1 Watch report

Format identifier: annotation-autopsy-watch-report.

Top-level fields:

| Field | Meaning |
|---|---|
| format_id, format_version | Contract identity and version. |
| report_ref | HMAC-SHA-256 report reference, made with the `aa.report.v1` domain tag and the applicable salt version. |
| created_at | UTC report generation time. |
| provenance | constructed_demonstration for every Stage 6 generated report. |
| source_manifest | Approved source name, source SHA-256, Stage 5 rule version and evaluation-record chain reference. No absolute path or worker ID. |
| dataset_coverage | Aggregate coverage records for real datasets and the simulation cohort. |
| annotator_reports | Entries only for simulated annotators with at least one flag. |
| model_match_availability | Unavailable for the current Stage 4 inputs. |
| limitations | The exact approved limitation statement and Stage 5 evidence limits. |

An annotator report contains annotator_ref and a list of independent flags. It does not contain the source identifier, annotation text, a no-flag person, a final decision or a combined score. A readable summary lists only annotator references with one or more flags.

### 4.2 Flag

Format identifier: annotation-autopsy-watch-flag.

Each flag contains flag_ref, annotator_ref, dataset_code, cohort_code, signal_type, signal_code when the signal has a taxonomy code, rule_version or list_version where applicable, stable evidence_refs, evidence_metrics, task_expectation, supports, cannot_establish and outcome_status, which starts as awaiting_human_outcome until a person records an outcome.

A Stage 5 pattern flag uses one detector and its metric allowlist. A qualifying adjusted model-match flag uses one score and its percentile threshold. Focus intervals, service matches and paste events remain constructed observation records in their own file; they never create a flag and never link to a simulated Stage 5 annotator.

The fixed support sentence describes only the observed signal. The fixed limit sentence says that the signal does not establish intent, misconduct, AI use, source of text or a final decision. The Stage 5 hard cases remain a product limit: legitimate behaviour can match a detector pattern.

### 4.3 Dataset coverage

Format identifier: annotation-autopsy-watch-coverage.

Each record contains dataset_code, cohort_code when applicable, individual_status, reason_code, applicable_pattern_codes and only figures already present in the committed Stage 5 result. Stage 6 creates no individual-level record from aggregate-only data, adds no breakdown and introduces no aggregate figure. Coverage records have no group or demographic breakdown and no worker-level hash. Every figure is compared with its Stage 5 source. PrivacyAlign uses individual_status unavailable and reason_code no_worker_ids.

### 4.4 Task switches and observed events

Task switches are a separate task-context record keyed by task_ref. Each switch uses true, false or unknown. A missing record or value is unknown. The separately versioned service list holds approved service domains, matches exact listed domains, updates weekly and gives each version a number and SHA-256 fingerprint. A new domain receives prior disclosure. A service event stores only the service identifier and timing fields, never a domain, URL, history, title, query, prompt or page content.

| Record | Stored fields | Never stored |
|---|---|---|
| Focus interval | task_ref when available, start and end UTC, monotonic duration, reason, complete flag | Tab, site, app, page title, browsing history, URL |
| AI-service match | task_ref when available, service_id, observed_at, duration, list_version, list_sha256 | Domain, URL, history, title, prompt, query, page content |
| Paste event | task_ref when available, observed_at, character_count_before, character_count_after, computed change | Clipboard text or clipboard contents |

Focus notifications with the same active interval merge into one record. If both document_hidden and window_blur occur, reason is both. An interval cut off by browser termination or sleep has complete=false and is not treated as a return.

Task-switch display mapping:

| Switch | Evidence marked expected for this task |
|---|---|
| AI tools part of the task | Service-match events only. |
| Copy and paste expected | Paste events only. |
| Outside editor allowed | Focus and paste events only. |

Expected events remain visible. A switch changes only task_expectation; it never deletes or changes evidence. Worker-level Stage 5 patterns and model-match scores always have unavailable task expectation.

### 4.5 Outcomes, evidence feedback, rule proposals, activation and access

Format identifiers: annotation-autopsy-watch-flag-outcome, annotation-autopsy-watch-evidence-feedback, annotation-autopsy-watch-rule-proposal, annotation-autopsy-watch-rule-change, annotation-autopsy-watch-rule-decline and annotation-autopsy-watch-rule-reversal.

An outcome record has outcome_ref, investigation_case_ref, optional flag_ref, outcome, person_role, HMAC-SHA-256 person_ref, recorded_at, written_reason and optional correction_of_ref. Every flag starts at awaiting_human_outcome. Any of the four outcomes can follow that state; under investigation can move to any of the three final outcomes. A final outcome is never overwritten. A correction is a new record with a written reason and a reference to the outcome record it corrects; it can record any supported outcome. The current outcome is the latest valid record. Every record keeps the recording person's role, identity reference and time. Records are append-only. Written reason is required for concern supported, concern not supported and inconclusive, optional for under investigation, and required for every correction.

Evidence feedback is one record per evidence item and stays separate from outcome records. It contains feedback_ref, investigation_case_ref, evidence_ref, optional flag_ref, signal_code, project_ref, task_type, case_type, reason_category, optional_note, HMAC-SHA-256 qc_member_ref, synthetic qc_member_name and recorded_at. Feedback is valid only when the investigation-case outcome is concern_not_supported. Investigation case and evidence references stay stable across referring records. The four case types are an accurate event with a legitimate explanation, an inappropriate interpretation, an incorrectly recorded or attributed event, and an event that cannot be assessed because context is missing. The reason category is permitted reference material, assistive input, reading instructions, task design, collector fault or other. QC names in every fixture are synthetic. The format does not claim file-level access control.

A rule-proposal record has proposal_ref, state (always `proposed`), change_kind, signal_code, project_ref, task_type, proposed_scope, reason, proposer_ref, recorded_at, supporting_feedback_refs, distinct_case_count, distinct_qc_member_count, previous_rule_version, proposed_rule_version, simulated_check_entry, fresh_evidence_entry and effective_date. It has no author_ref. Each check entry contains rule versions, an evidence-set reference, a result and a date. All supporting feedback uses the same signal and proposed scope. Distinct case and QC member counts use investigation_case_ref and QC member reference values. Change kind is one of disable a signal for a project or task type, add an exception, or adjust a threshold. The record opens only after five distinct investigation cases from at least two distinct QC member references. Approval and non-approval are separate records, never edits of the proposal. A rule-change record has change_ref, proposal_ref, change_kind, signal_code, project_ref, task_type, previous_rule_version, new_rule_version, approver_ref, approved_at and effective_date; the copied fields must equal the proposal's, and the validator refuses it when the approver is the proposer or either check entry of the proposal is missing or incomplete. A rule-decline record has decline_ref, proposal_ref, decider_ref, decided_at and reason. Status is derived: approved when one rule-change record references the proposal, not_approved when one rule-decline record does, otherwise proposed; a proposal with more than one decision is invalid. Stage 6 checks that both result entries are present and complete; it does not run either check.

A rule-reversal record has reversal_ref, change_ref, reason, author_ref, recorded_at and new_rule_version. A reversal is a new record that points to an existing rule-change record; it never edits the earlier record. A rule-change record is reversed at most once. For reporting, a reversal takes signal_code, project_ref and task_type from its rule-change record.

Persistence: Stage 6 defines and validates these records but writes none outside test fixtures. They are stored one JSON file per record, named `<ref>.json`, in the Stage 11 Protected_Store subfolders `rule_proposals/`, `rule_changes/`, `rule_declines/` and `rule_reversals/`. `watch.review.load_rule_records(root)` reads those four subfolders, validates each file with its strict model, checks every reference (change and decline to an existing proposal, reversal to an existing change, at most one decision per proposal, at most one reversal per change, copied fields equal), and returns the derived proposal statuses and the groupings by signal, project and task type. It fails closed, naming the file and check only. Stage 11 calls it and does no relationship checking of its own. Feedback never changes rules automatically.

The rule-review page belongs to Stage 11. Its records support counts of how often each signal, exception and rule adjustment is used, grouped by signal, project and task type.

An activation record has project_ref, mode, activating_owner_ref, activated_at, notice_version and release_evidence_ref. Focus Mode and AI-Tool Mode have separate activation records. Each mode is off by default and turned on by the project owner only after prior notice. Turning on one mode never turns on the other.

An access-log record contract stores actor reference, action, record reference, timestamp and export scope. A release-evidence record contains references for the lawful basis and purpose of each mode; necessity and proportionality, including less intrusive options; privacy assessment and its result; notice version and date given before collection; worker or representative consultation or a documented reason it did not happen; controller and processor roles and agreements; retention duration, deletion procedure, access controls and export controls; jurisdiction and legal review; data-rights, challenge and complaint routes; and an international transfer assessment when applicable. The validator checks presence only, keeps real-worker use blocked when a required field is missing, and does not assess legal sufficiency. Notice is not consent, and neither notice nor consent establishes a lawful basis. Stage 11 enforces access controls, access and export logging, retention and cleanup in its app and storage. Stage 6 defines and validates related record contracts but does not claim that a separate file is access-controlled or that Stage 6 enforces these controls. Attendance, productivity, pay and ranking are prohibited secondary uses.
## 5. Output files and serialization

The local command writes only:

- results/watch_report/watch_report.json
- results/watch_report/readable_summary.md
- results/watch_report/manifest.json
- results/watch_report/constructed_observations.json

The manifest records generated file hashes, provenance and source hashes. It lists constructed_observations.json with provenance constructed_example. Constructed observation references are separate from simulated annotator references. It contains no worker IDs, raw text, model answers or demographic values. JSON uses UTF-8, two-space indentation, stable key ordering and a final newline. Flag and annotator entries are ordered without any hashed reference, so the order does not depend on the salt: annotator entries by the source-row position of their first included flag in the frozen prediction file, and flags within an entry (and in flag lists) by signal code, rule version and source-row order. The generation timestamp is the only expected difference between runs with the same salt. Between runs with different salts, only the references and the generated-file hashes in the manifest differ (Requirement 12.10).

If input verification fails, the command writes no report file. Temporary output uses a temporary file within results/watch_report and an atomic rename after complete validation.

## 6. Stage 11 contract

The dossier remains format 1.0 and keeps exactly its three existing evidence cards. Watch reports, flag outcomes, evidence feedback and rule proposals are separate format identifiers and separate records. The app receives validated Stage 6 view models and has no detector, percentile, focus or AI-domain logic. Reading a report writes nothing. Outcome and feedback actions create new records in separate protected storage. A report never creates or changes an investigation decision.

The Stage 11 evidence view shows each signal separately, preserves unavailable and expected states, gives a person a way to explain or challenge a flag, and exposes the exact limitation statement. Stage 11 enforces access controls, access and export logging, retention and cleanup in its app and storage. Stage 6 records define and validate safeguard contracts and release-evidence presence only.

## 7. Copy and accessibility

Fixed flag text comes from a Stage 6 message catalogue. The evidence view uses the approved phrases and does not place a rule ID or machine status in a worker-facing sentence. Each signal has a visible text label; colour or icon alone never identifies a state. The app keeps the watch page keyboard accessible and follows the existing accessibility checklist when Stage 11 adds the page.

The exact limitation statement in Requirement 17 is the single source for the report and app view.

## 8. Error handling

Input validation fails closed. A source-hash mismatch, malformed row, an unknown status value, missing mandatory field or invalid outcome transition stops report generation before any output file is replaced. Errors identify the source file and field path only. They never echo source identifiers, evidence text, labels, clipboard content or free-form detector reasons. Serialization writes temporary files inside results/watch_report/ and publishes them only after the complete report and manifest validate. Feedback, outcome and rule-proposal records remain separate; an invalid feedback record never changes an outcome or rule.

## 9. Testing strategy

The test strategy uses pytest and the existing Hypothesis dependency. Property-based tests cover deterministic serialization, HMAC-SHA-256 reference shape and domain separation, rejection of unknown and missing fields, preservation of unavailable states, and the invariant that non-firing or missing evidence never becomes a conclusion. Named tests include test_property_report_serialization_is_deterministic, test_property_person_refs_are_domain_separated_and_keyed, test_property_unknown_fields_are_rejected, test_property_missing_signals_never_become_no_flag, and test_property_invalid_review_transitions_are_rejected. Fixed tests cover the HMAC message and key, salt rotation, every allowed and refused outcome transition, corrections, the four feedback cases, each reason category, distinct case and QC member counting, five feedback records that represent only two cases, same-signal and same-scope threshold checks, each missing release-evidence field, and comparison of every coverage figure with its Stage 5 source. Every test fixture that contains QC member names uses synthetic values; no fixture contains real source IDs.
