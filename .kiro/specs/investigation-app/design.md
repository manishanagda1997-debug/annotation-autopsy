# Design: Investigation App (Stage 11)

Companion file: `requirements.md` (same folder). Requirement numbers refer to it. Steering sources: `.kiro/steering/product.md` and `.kiro/steering/tech.md`.

Sections: 1 Overview, 2 Architecture, 3 Import and Select, 4 Engine boundary, 5 Dossier format and decision file, 6 Dossier view, 7 Module layout, 8 Sample plan, 9 Security and privacy, 10 UI library, 11 Visual direction, 12 Accessibility, 13 Testing, 14 Steering follow-ups, 15 Risks and open items.

All app copy in sections 5.6, 5.9 and 6 is approved and unblocked. The catalogue keeps a blocked state for any future copy that is not approved (requirement 14.5, 14.6). No entry is blocked now. The sentences for the missing-evidence situations are in `product.md` and are reproduced in section 5.6.

---

## 1. Overview

The app is a local, offline viewer for one investigation at a time. It writes one kind of file: a decision file.

Journey: Import (files) → Select (one submission) → [engine] → Dossier (view, and an optional record form for a human decision).

Three rules shape every choice:
1. The only thing the app reads about an investigation is the dossier. Engine internals are invisible to it.
2. The system's outcome is provisional and sits apart from the human's decision. The decision lives in its own file.
3. Missing evidence is shown as missing. The app never fills a gap.

## 2. Architecture

```mermaid
flowchart LR
    U[User] --> IMP[Import screen]
    IMP -->|files the user supplies| PI[Product importer<br/>own spec, not built]
    PI --> IR[(Import result<br/>in memory)]
    IR --> SEL[Select screen]
    SEL -->|task_id + annotation_id| PRV{{Dossier provider<br/>one interface}}
    PRV -->|Stage 9| ENG[Investigation engine]
    PRV -->|until then| SMP[Constructed sample dossiers]
    ENG -->|dossier bytes| HSH[SHA-256 of exact bytes]
    SMP -->|dossier bytes| HSH
    HSH --> VAL[Format validator<br/>version + rules]
    VAL -->|valid dossier| VM[View model]
    VAL -->|errors| ERR[Error view]
    DEC[(Decision files)] --> VM
    VM --> DOS[Dossier view]
    DOS -->|record form + confirmation| REC[Decision writer]
    REC --> DEC
```

Everything left of the provider is import. Everything right of it is the dossier. The engine and the samples are interchangeable behind the provider. The hash, the validator and the view model do not know which one produced the bytes.

## 3. Import and Select (before any dossier exists)

### 3.1 What each screen reads and shows

| Screen | Reads | Writes | Shows |
|---|---|---|---|
| Import | Files the user chooses: normalised CSV or Label Studio JSON export; QC decision sidecar CSV; guideline file; guideline manifest; decision mapping | Nothing on disk. Holds an in-memory import result | Per-file status; missing-field report; sidecar status; guideline version status; join status counts; decision-value mapping status |
| Select | The in-memory import result only | Nothing | List of `rejected` and `disputed` submissions with their review records; ambiguity marks; a separate "Needs mapping" list |

Neither screen reads a dossier, calls the engine or reads any other project data.

### 3.2 Inputs (from `product.md`)

- QC decision sidecar required fields: `task_id`, `annotation_id`, `reviewer_id`, `reviewer_decision`, `reviewer_reason`, `guideline_version`, `reviewed_at`.
- Join rules: both `task_id` and `annotation_id` whenever both exist; `task_id` alone only if it identifies exactly one annotation; several matches are ambiguous and never guessed.
- Guideline manifest: maps each `guideline_version` to its file. A version that is not found is reported. No fallback to another version.
- Timing fields where the source has them: `worker_id`, `task_type`, `duration_ms`, `started_at`, `completed_at`, `submitted_at`.
- Demographic columns are rejected at import (requirement 2.6), with a header check like the one `load_operational_csv` uses.

### 3.3 Decision classes (requirement 2.8, 2.9, 3.1, 3.2)

Each source `reviewer_decision` value maps to exactly one of three fixed values: `accepted`, `rejected`, `disputed`.

| Case | Behaviour |
|---|---|
| Value has a mapping entry | The review record carries the source value and the decision class |
| Value has no entry, or an entry with an invalid class | The value is flagged. Import names the value and the rows. Affected submissions stay unassigned and appear in "Needs mapping". They cannot be selected |
| Class `accepted` | Not listed on Select |
| Class `rejected` or `disputed` | Listed on Select |

No inference from the value's text, no default class, no fallback. The user resolves a flagged value by completing the mapping and importing again. The mapping file format belongs to the importer spec.

### 3.4 What exists in the project and what does not

Searches of `src`, `scripts` and `tests` find no code that references Label Studio, the QC sidecar fields or a guideline manifest.

| Need | Existing code | Gap |
|---|---|---|
| CSV read with header check, every cell kept as text | `ingest/loader.py`: `load_text_csv(path, expected)` (order ignored), `LoadError`. `load_operational_csv` fails the header check when a rater-attribute column is present | Pattern for the sidecar and normalised CSV. Their column lists belong to the importer spec |
| Markdown mapping table to field mapping | `ingest/mapping.py`: `FieldMapping`, `parse_mapping_text`, `read_mapping` | Built for the DICES CSV |
| Names of demographic fields | `ingest/split.py`: `DEMOGRAPHIC_FIELDS` (DICES rater attributes) | DICES-specific. The app needs a general forbidden-name list (rule S8) seeded from it |
| File hash, atomic write | `ingest/fileio.py`: `sha256_file`, `write_atomic`, `write_bytes_atomic` | Reusable. `write_atomic` replaces the destination, so the decision writer adds a check that the target does not exist (requirement 22.9) |
| Study-dataset timing fields | `ingest/study/timing.py` exists | The importer spec examines it |
| Label Studio import, sidecar import and join rules, manifest reader, missing-field report, decision mapping | None | Missing |
| Guideline parser and clause search | `guideline/` is listed in `structure.md` and does not exist. `data/demo_guideline/demo_safety_guideline_v1.md` has numbered rules such as `2.1` with source tags | Missing. The engine needs it, the app does not |

Consequence: Select cannot read real data until the product importer exists. The importer has its own spec, written after this spec is approved, and its code goes in new files only. The files under `ingest/` that the dataset work changes are not touched. Until then the app runs against a constructed sample bundle (section 8).

### 3.5 Import result contract

The product importer (own spec) produces one in-memory `ImportResult`. This spec defines the shape the app reads, so that Import and Select can be built and tested before the importer exists. The bundle holds a constructed sample import result. The importer spec produces exactly this shape. The app calls the importer only through a port, and only a sample implementation exists in this spec.

| Part | Fields |
|---|---|
| `files` | List of `{role ("records", "sidecar", "guideline", "manifest", "decision_mapping"), name, status ("read", "missing", "rejected"), missing_fields (list of names), rejected_columns (list of names)}` |
| `sidecar` | `{status ("available", "missing"), reason_code (null or "qc_sidecar_missing")}` |
| `guideline_versions` | List of `{requested_version, status ("found", "version_not_found", "manifest_missing"), reason_code (null, "guideline_version_not_found" or "guideline_manifest_missing")}` |
| `submissions` | List of `{task_id, annotation_id (or null), reviewer_decision (source value or null), decision_class ("accepted", "rejected", "disputed" or null), qc_status ("available", "ambiguous", "no_matching_record", "unavailable"), reason_code (null or the matching QC code), reviewed_at (timestamp or null), guideline_version (or null)}` |
| `unmapped_values` | List of `{value, row_count, submissions (list of task and annotation keys)}` |
| `join_counts` | `{joined, ambiguous, no_matching_record}` |

Rules
- `decision_class` takes only the three values or null. Null appears only for a submission whose value is in `unmapped_values`, or that has no review record (`qc_status` `no_matching_record` or `unavailable`). An ambiguous submission carries the class of the review record that matched several annotations, so it can be listed and marked (requirement 3.4).
- A submission is selectable if and only if its `decision_class` is `rejected` or `disputed`.
- The app never computes a join, a mapping or a class. It reads them from the `ImportResult`.
- The `ImportResult` contains no demographic field (rule S8 applies to its keys too).

## 4. Engine boundary

One interface, one method:

```
DossierProvider.get_dossier(import_result, task_id, annotation_id) -> bytes
```

- It returns the bytes of one dossier file, or raises a provider error with a plain message.
- The engine-backed provider (Stage 9) passes the import result and the case key to the engine and returns the engine's dossier file.
- The sample provider returns the constructed sample dossier whose `case.task_id` and `case.annotation_id` match.
- Clause retrieval and investigation (workflow steps 3 and 4) happen inside the provider call. They appear in the app only through the dossier.
- The app never imports engine modules. A test checks the import graph (section 13).
- The app and the engine's tests use the same validator (`report/dossier_validate`), so an engine output that the app rejects fails in the engine stage.
- The app computes the SHA-256 over the bytes the provider returns, before any parsing (section 5.7).

## 5. Dossier format and decision file

This section is the contract. After approval it is frozen. Any later change follows the versioning rule in 5.2.

### 5.1 File

- UTF-8 JSON, one dossier per file. Suggested name: `<dossier_id>.dossier.json`.
- Maximum size 2 MiB. Maximum string length 128 for identifiers, 20,000 for free text.
- Timestamps: `YYYY-MM-DDTHH:MM:SSZ` (UTC, whole seconds).
- Identifier pattern: `[A-Za-z0-9._:-]{1,128}`.
- One pydantic model module is the source of truth. A JSON Schema is generated from it for the engine stage to test against. A test checks that the tables in 5.3 to 5.5 and the model agree.

### 5.2 Version identifier and versioning rule

Identifier: `format_id` = `"annotation-autopsy-dossier"` and `dossier_format_version` = `"MAJOR.MINOR"` (pattern `^[0-9]+\.[0-9]+$`). First version: `"1.0"`. The decision file has its own identifier and version (5.7) under the same rule.

| Change | Bump |
|---|---|
| Add an optional field | MINOR |
| Add, remove or rename a required field | MAJOR |
| Remove or rename any field | MAJOR |
| Change a type, a unit, a range or the meaning of a field | MAJOR |
| Add or remove an allowed value of any enumeration (outcomes, card types, availability values, reason codes, recommended actions, decision classes, reason categories) | MAJOR |
| Change a validation rule so that a previously valid dossier becomes invalid | MAJOR |
| Wording fixes in this document with no change in behaviour | none |

The four outcomes come from `product.md`. Changing them needs a steering change first, then a MAJOR bump.

| Dossier version | App behaviour |
|---|---|
| Missing, not a string, or not `MAJOR.MINOR` | Refuse (error view E2) |
| MAJOR not in the app's supported list | Refuse (E3), stating the version found and the versions the app reads |
| Same MAJOR, MINOR ≤ app's MINOR | Validate strictly. Unknown keys are errors |
| Same MAJOR, MINOR > app's MINOR | Validate known fields strictly, ignore unknown optional fields, show notice N1 |

Supported list at first release: `["1"]`, app MINOR `0`.

### 5.3 Top-level fields

R = required, O = optional. "null" means the key is present with a JSON null.

| Field | R/O | Type and allowed values | Meaning |
|---|---|---|---|
| `format_id` | R | const `"annotation-autopsy-dossier"` | Marks the file as a dossier |
| `dossier_format_version` | R | string, see 5.2 | |
| `dossier_id` | R | identifier | Unique per dossier |
| `generated_at` | R | timestamp | When the dossier was produced |
| `generator` | R | object: `kind` (`"investigation_engine"` or `"constructed_sample"`), `name` (string), `version` (string) | Who produced it |
| `data_provenance` | R | object: `kind` (`"constructed_demonstration"`, `"public_dataset_demonstration"`, `"user_supplied"`), `statement` (non-empty string) | Where the data came from. For constructed data the statement says it is constructed demonstration data |
| `case` | R | object, below | The submission |
| `guideline_ref` | R | object, below | Which guideline version was requested and found |
| `reviewer_record` | R | object, below | The QC decision, or why it is unavailable |
| `system_assessment` | R | object, below | The provisional outcome and its evidence links |
| `evidence_cards` | R | array of exactly 3 cards (5.4) | Guideline, peer and expert, timing |
| `notes` | O | array of strings | Notes for the human reader |

There is no field for a human decision. A `human_decision` key is rejected (S9).

`case`
| Field | R/O | Type |
|---|---|---|
| `task_id` | R | identifier |
| `annotation_id` | R | identifier or null |
| `worker_ref` | O | identifier or null, as given in the input |
| `task_type` | O | string or null |
| `submission` | R | object: `answer_text` (string, R), `submitted_at` (timestamp or null, R) |

`guideline_ref`
| Field | R/O | Type |
|---|---|---|
| `status` | R | `"found"`, `"version_not_found"`, `"manifest_missing"`, `"not_provided"` |
| `requested_version` | R | string or null |
| `resolved_version` | R | string or null. Equals `requested_version` when `found`, otherwise null |
| `source_file` | R | string or null |
| `source_file_sha256` | O | 64 hex characters or null |

`reviewer_record`
| Field | R/O | Type |
|---|---|---|
| `availability` | R | `"available"`, `"unavailable"`, `"ambiguous"` |
| `reason_code` | R | null when `available`; `"qc_sidecar_missing"` or `"qc_no_matching_record"` when `unavailable`; `"qc_join_ambiguous"` when `ambiguous` |
| `reviewer_id` | R | string when `available`; null otherwise |
| `reviewer_decision` | R | string, the source value as imported, when `available`; null otherwise |
| `decision_class` | R | `"accepted"`, `"rejected"` or `"disputed"` when `available`; null otherwise |
| `reviewer_reason` | R | string when `available`; null otherwise |
| `guideline_version` | R | string when `available`; null otherwise |
| `reviewed_at` | R | timestamp when `available`; null otherwise |
| `reason_category` | R | `"time_related"`, `"not_time_related"` or null. Null when not `available` or when the source gives no category. Null is treated as not about time |
| `reason_category_source` | R | non-empty string naming the explicit source field or mapping that set the category, when `reason_category` is not null; null otherwise |
| `ambiguous_match_count` | O | integer ≥ 2 when `ambiguous` |

The category comes only from an explicit source field or mapping. The format has no way to carry a category derived from free text or an AI judgement, and the engine does not set it.

`system_assessment`
| Field | R/O | Type and allowed values |
|---|---|---|
| `assessment_status` | R | const `"provisional"` |
| `provisional_outcome` | R | exactly one of `"supported"`, `"contradicted"`, `"conflicting_or_ambiguous"`, `"insufficient_evidence"` |
| `outcome_summary` | R | string, plain language, why this outcome |
| `supporting_evidence` | R | array of evidence references, may be empty |
| `contradicting_evidence` | R | array of evidence references, may be empty |
| `context_evidence` | R | array of evidence references, may be empty |
| `missing_information` | R | array of `{item_id, description, related_card_id (identifier or null), reason_code (reason code or null)}`, may be empty |
| `recommended_human_action` | R | object: `action` (R, one of `"check_guideline_clause"`, `"request_more_evidence"`, `"discuss_with_reviewer"`, `"refer_for_second_review"`, `"no_further_action"`), `note` (R, string or null) |

Evidence reference: `{card_id, finding_id (identifier or null), note (string or null)}`. `supporting_evidence` supports the reviewer's stated reason. `contradicting_evidence` contradicts it. `context_evidence` informs without deciding.

The recommended action suggests a next step. It never states or implies a decision. The values and labels are approved. Display labels: `check_guideline_clause` "Check the guideline clause"; `request_more_evidence` "Request more evidence"; `discuss_with_reviewer` "Discuss with the reviewer"; `refer_for_second_review` "Refer for second review"; `no_further_action` "No further action suggested".

### 5.4 Evidence cards: common fields

The `evidence_cards` array holds exactly one card of each `card_type`: `"guideline"`, `"peer_expert_reference"`, `"timing_anomaly"`. Display order: guideline, peer and expert, timing.

| Field | R/O | Type and allowed values |
|---|---|---|
| `card_id` | R | identifier, unique in the dossier |
| `card_type` | R | the three values above |
| `title` | R | string |
| `availability` | R | `"available"`, `"partially_available"`, `"unavailable"` |
| `summary` | R | string, or null when `unavailable` |
| `what_it_supports` | R | array of strings. Non-empty unless `unavailable` |
| `cannot_establish` | R | array of strings. Always non-empty, also when unavailable |
| `findings` | R | array of findings, empty when `unavailable` |
| `unavailable_parts` | R | array of unavailable parts. Empty when `available` |
| `detail` | R | the card-type detail object (5.5), or null when `unavailable` |

Finding: `{finding_id (identifier, unique in the card), part (a part code of this card type), text (string), direction ("supports_reviewer_reason", "contradicts_reviewer_reason", "context_only")}`.

Unavailable part: `{part (part code), reason_code (5.6), missing_inputs (array of strings, may be empty), detail (string or null)}`.

Part codes by card type:
- `guideline`: `guideline_version`, `applicable_clauses`
- `peer_expert_reference`: `peer_reference`, `expert_reference`
- `timing_anomaly`: `short_duration`, `timing_variation`, `submission_intervals`, `unusual_gaps` (the four things `product.md` lists)

Supports and limits are stored as plain strings written by the dossier's producer, from one fixed list per card type that the engine spec defines. The app shows them verbatim and never writes its own.

Unavailability is stored as `availability` plus `unavailable_parts`, each with a `reason_code` and the names of the missing inputs:
- `available`: no unavailable parts.
- `partially_available`: at least one unavailable part and at least one finding or detail.
- `unavailable`: every part of the card type is listed as unavailable, no findings, `detail` null, `summary` null. One exception: a peer and expert card unavailable because its benchmark is not relevant keeps a `detail` that holds only the identified benchmark (`peer` and `expert` null), so the card can name the benchmark and why it was not used.

### 5.5 Card detail objects

`guideline.detail`
| Field | Type |
|---|---|
| `guideline_version` | string. Equals `guideline_ref.resolved_version` |
| `clauses` | array of clauses (below) |

Clause
| Field | R/O | Type |
|---|---|---|
| `clause_id` | R | string, as numbered in the guideline (for example `"2.1"`) |
| `role` | R | `"applicable_rule"`, `"exception"`, `"conflicting_rule"`, `"ambiguous_wording"` |
| `text` | R | string, the exact clause text. Never paraphrased or shortened |
| `text_sha256` | R | 64 hex characters, SHA-256 of `text` encoded as UTF-8 |
| `source_file` | R | string |
| `line_start`, `line_end` | R | integers ≥ 1, `line_end` ≥ `line_start` (1-based lines in the source file) |
| `source_tag` | O | string or null (the guideline's own source tag) |
| `applies_because` | R | string, why this clause was chosen |

`peer_expert_reference.detail`
| Field | R/O | Type |
|---|---|---|
| `reference_kind` | R | `"same_task"` or `"identified_benchmark"` |
| `benchmark` | R | null when `same_task`; otherwise `{benchmark_id, name, relevance_statement (string), relevant_to_task (boolean)}` |
| `peer` | R | null or `{rater_count (int ≥ 1), answer_counts [{answer, count}], agreeing_with_submission (int ≥ 0), compared (int ≥ 1)}` |
| `expert` | R | null or `{expert_label_count (int ≥ 1), label_counts [{label, count}], matches_submission ("yes", "no", "not_comparable")}` |

The treatment of "Unsure" answers and ties is written in `docs/` and is not part of this format.

`timing_anomaly.detail`
| Field | R/O | Type |
|---|---|---|
| `duration_basis` | R | `"recorded_duration"`, `"start_completion_events"`, `"none"` |
| `history_window` | R | `{worker_task_count (int ≥ 0), task_type (string or null)}` |
| `reference` | R | null or `{reference_id, description, task_type, record_count (int ≥ 1)}` |
| `observations` | R | array of `{observation_id, part, description, measured_value (number or null), unit ("ms", "s" or null), reference_value (number or null), comparison ("below_reference_range", "within_reference_range", "above_reference_range", "not_compared")}` |

`duration_basis` is `"none"` when there is no explicit duration and no reliable start and completion events. Submission timestamps alone never give a duration basis. For `start_completion_events`, the app shows the catalogue notice `timing_elapsed_notice` in the timing card.

### 5.6 Reason codes and the message catalogue

The dossier carries a reason code, never display text, for unavailability. The app renders text from one catalogue keyed by code, so each steering sentence exists in one place.

| Reason code | Used in | Status | Wording | Shown where |
|---|---|---|---|---|
| `qc_sidecar_missing` | `reviewer_record` | Defined in `product.md` | "Annotation information imported. QC decision evidence unavailable." | Import screen, sidecar status component. Dossier view, reviewer-record panel |
| `qc_join_ambiguous` | `reviewer_record` | Approved | "QC decision evidence marked ambiguous: this review record matches more than one annotation, so none is assigned." | Select screen (mark); Dossier view, reviewer-record panel |
| `qc_no_matching_record` | `reviewer_record` | Approved | "QC decision evidence unavailable: no review record matches this annotation." | Select screen; Dossier view, reviewer-record panel |
| `timing_data_unavailable` | timing parts | Defined in `product.md` | "Timing evidence unavailable: this dataset does not contain comparable duration information." | Dossier view, timing card |
| `timing_elapsed_notice` | timing card, when `duration_basis` is `start_completion_events` | Defined in `product.md` | "Start and completion times measure elapsed time, not necessarily active working time." | Dossier view, timing card |
| `timing_single_submission` | `timing_variation`, `submission_intervals`, `unusual_gaps` | Approved | "Timing evidence unavailable: timing variation, intervals and gaps need several tasks from the same worker, and only one is available." | Dossier view, timing card |
| `timing_no_reference_data` | timing parts | Approved | "Timing evidence unavailable: no task-specific reference data is available for this task type." | Dossier view, timing card |
| `guideline_version_not_found` | `guideline_version` | Approved | "Guideline evidence unavailable: version {version} was not found in the guideline manifest. No other version was used." | Import screen; Dossier view, guideline card |
| `guideline_manifest_missing` | `guideline_version` | Approved | "Guideline evidence unavailable: no guideline manifest was provided." | Import screen; Dossier view, guideline card |
| `guideline_no_applicable_clause` | `applicable_clauses` | Approved | "Guideline evidence unavailable: no applicable guideline clause was found. This neither supports nor contradicts the reviewer's reason." | Dossier view, guideline card |
| `peer_expert_no_data` | peer and expert parts | Approved | "Peer and expert evidence unavailable: this dataset has no other ratings or expert labels for this task." | Dossier view, peer and expert card |
| `peer_expert_benchmark_not_relevant` | peer and expert parts | Approved | "Peer and expert evidence unavailable: the available benchmark is not relevant to this task." | Dossier view, peer and expert card |
| `peer_data_missing` | `peer_reference` | Approved | "Peer reference unavailable: no other raters' answers are available for this task." | Dossier view, peer and expert card |
| `expert_data_missing` | `expert_reference` | Approved | "Expert reference unavailable: no expert label is available for this task." | Dossier view, peer and expert card |
| `decision_value_unmapped` | Import and Select only, never in a dossier | Approved | "Decision value '{value}' has no mapping to accepted, rejected or disputed. Add a mapping before this submission can be selected." | Import screen; Select screen, "Needs mapping" list |

`{version}` is filled from `guideline_ref.requested_version`. `{value}` is the source `reviewer_decision` value. The catalogue stores each sentence exactly once, and `product.md` holds the same sentences.

Allowed codes per context: `reviewer_record` takes only the three QC codes. Guideline parts take only the three guideline codes. Peer and expert parts take only the four peer and expert codes. Timing parts take `timing_data_unavailable`, `timing_single_submission`, `timing_no_reference_data`; `short_duration` cannot take `timing_single_submission`.

Every sentence in the table is unblocked. Samples and tests store codes, not text. A release-build test fails if any catalogue entry is blocked (requirement 14.6).

Approved fixed labels: outcome display names and the panel headings, availability labels, "Not provided" and step names (section 6), recommended-action labels (5.3), decision labels and role labels (5.7), and the messages E1 to E7 and N1 to N4 (5.9).

### 5.7 Human decision: separate decision file

The dossier holds no human decision. A person's decision is stored in a decision file that links to one dossier by `dossier_id` and by the SHA-256 of the dossier file's exact bytes.

Decision file, format version 1.0 (same versioning rule as 5.2, own identifier):

| Field | R/O | Type and allowed values |
|---|---|---|
| `format_id` | R | const `"annotation-autopsy-decision"` |
| `decision_format_version` | R | string `MAJOR.MINOR`, first value `"1.0"` |
| `decision_id` | R | identifier, generated by the app |
| `dossier_id` | R | identifier, equals the dossier's `dossier_id` |
| `dossier_sha256` | R | 64 lowercase hex characters: SHA-256 of the exact bytes of the original dossier file |
| `decision` | R | one of `"uphold_reviewer_decision"`, `"overturn_reviewer_decision"`, `"need_more_information"`, `"refer_for_second_review"` |
| `recorded_at` | R | timestamp (UTC, whole seconds) set by the app when it writes the file |
| `decided_by_role` | R | one of `"qa_lead"`, `"project_manager"`, `"reviewer"`, `"other"`. A role, never a name. There is no free-text role |
| `rationale` | R | string or null |
| `data_provenance` | R | same object as in the dossier. Decision files recorded on constructed samples carry `constructed_demonstration` |
| `app_version` | O | string |

The decision is about the reviewer's decision on the submission. It never changes an annotation or a QC record. The decision values, decision labels and role labels are approved.

| Decision value | Label |
|---|---|
| `uphold_reviewer_decision` | "Uphold the reviewer's decision" |
| `overturn_reviewer_decision` | "Overturn the reviewer's decision" |
| `need_more_information` | "More information needed" |
| `refer_for_second_review` | "Refer for second review" |

| Role value | Label |
|---|---|
| `qa_lead` | "QA lead" |
| `project_manager` | "Project manager" |
| `reviewer` | "Reviewer" |
| `other` | "Other" |

Storage
- Decision files live in `data/processed/decisions/`, one file per decision, named `<decision_id>.decision.json`. The folder is set by configuration and defaults to this path.
- `git check-ignore -v data/processed/decisions/` reports the rule `.gitignore:15:data/processed/`. The existing ignore rules cover the folder, and no change to `.gitignore` is needed.
- Constructed sample decision files belong to the committed demo bundle (section 8), not to this folder.
- The app never deletes, edits or overwrites a decision file.

Hash rule
- The hash is computed over the exact bytes returned by the provider, before parsing. It is never computed over re-serialised JSON. Whitespace, key order or a trailing newline that differs from the original gives a different hash.
- The app holds the bytes and the hash for the dossier on screen.

Classifying the decision files found for a dossier
| Step | Check | Result |
|---|---|---|
| 1 | The file passes its own validation (DS rules below) | No: listed as an invalid decision file with a plain reason. Never used. Never deleted |
| 2 | `dossier_id` equals the current dossier's `dossier_id` | No: the file belongs to another dossier and is ignored |
| 3 | `dossier_sha256` equals the SHA-256 of the current dossier bytes | No: kept and listed under "Decision files that do not apply to this dossier". Never part of the current decision. Never treated as valid. Never deleted |
| 4 | All pass | A matching decision file |

The current decision
- A change of decision is always a new file. An existing file is never edited.
- Among the matching decision files, the current decision is the file with the latest `recorded_at` stored inside the file. The file system's modification time, the creation time, the file name and the folder order are never used.
- If several matching files share the latest `recorded_at` and hold the same `decision`, that decision is the current decision and every tied file is listed.
- If several matching files share the latest `recorded_at` and hold different `decision` values, the current decision is shown as ambiguous. The app does not choose one. The tied files are listed. A new decision file with a later `recorded_at` resolves it.
- All other matching files are shown as history, newest first, each with its decision, role, `recorded_at` and rationale.
- The decision files that do not apply (step 3) are listed apart from the history and are never part of it.

Decision file rules
| Code | Rule |
|---|---|
| DS1 | Valid UTF-8 JSON, at most 256 KiB |
| DS2 | `format_id` equals `"annotation-autopsy-decision"` |
| DS3 | `decision_format_version` is present, matches `MAJOR.MINOR`, MAJOR is supported (same behaviour as 5.2) |
| DS4 | Every required field is present with the right type and an allowed value. `decision` is one of the four values. `decided_by_role` is one of the four roles |
| DS5 | `recorded_at` is a real UTC timestamp |
| DS6 | `dossier_sha256` is 64 lowercase hex characters |
| DS7 | No demographic-named key at any depth |
| DS8 | Unknown keys are errors at MINOR ≤ the app's MINOR |

Recording a decision
1. The Dossier view offers "Record a human decision" as a separate action. It has no link to the recommended action. Viewing, or acting on, the recommended action never writes a file.
2. A form collects the decision, the role (a choice among the four roles) and an optional rationale. The form sits on its own page and states "You record this decision. It is about the reviewer's decision on this submission. It does not change any annotation." WHEN a current decision exists, the form also states that the new decision becomes the current one and the earlier decision moves to the history.
3. A confirmation step repeats the choice and the dossier's `dossier_id`.
4. On confirm, the app re-obtains the dossier bytes through the provider and computes the hash. If it differs from the hash of the dossier on screen, the app writes nothing and shows error E7. Otherwise the app writes a new file with that hash and the current UTC time as `recorded_at`. The writer refuses to overwrite an existing file.
5. The decision file name is derived from the generated `decision_id`, never from user input.

### 5.8 Validation rules (dossier)

Failures in S and C rules refuse the dossier. W rules show a visible warning. Each rule has a stable code used in messages and tests.

Structural (S)
| Code | Rule |
|---|---|
| S1 | Valid UTF-8 JSON, at most 2 MiB |
| S2 | `format_id` equals `"annotation-autopsy-dossier"` |
| S3 | `dossier_format_version` is present and matches `MAJOR.MINOR`; version handling follows 5.2 |
| S4 | Every required field is present with the right type and an allowed value. `provisional_outcome` is one of the four labels. `recommended_human_action.action` is one of the five values. `decision_class` and `reason_category` take only their listed values |
| S5 | String length limits (5.1), identifier pattern, integer and number ranges as in 5.3 to 5.5 |
| S6 | Timestamps match the UTC pattern and are real dates |
| S7 | Unknown keys are errors when MINOR ≤ the app's MINOR and are ignored when it is higher |
| S8 | No key at any depth is a demographic name. The list is seeded from `DEMOGRAPHIC_FIELDS` plus generic names (for example gender, race, ethnicity, age, religion, nationality). Applies at every version; the unknown-key allowance never covers it |
| S9 | No `human_decision` key at any depth, at any version |

Cross-field (C)
| Code | Rule |
|---|---|
| C1 | Exactly one card per `card_type`. `card_id` values unique. Finding ids unique inside a card |
| C2 | Availability matches contents as in 5.4 |
| C3 | `cannot_establish` is non-empty on every card. `what_it_supports` is non-empty unless the card is `unavailable` |
| C4 | Every evidence reference points to an existing card, and to an existing finding when `finding_id` is set. A finding appears in at most one of the three lists. The list matches the finding's direction: `supports_reviewer_reason` in `supporting_evidence`, `contradicts_reviewer_reason` in `contradicting_evidence`, `context_only` in `context_evidence` |
| C5 | Every finding of the peer and expert card has direction `context_only` |
| C6 | `supported`: the guideline card is not `unavailable`, has at least one clause with role `applicable_rule`, and `supporting_evidence` has at least one reference to the guideline card |
| C7 | `contradicted`: `contradicting_evidence` has at least one reference |
| C8 | `conflicting_or_ambiguous`: the guideline card has at least two clauses with role `conflicting_rule`, or at least one clause with role `ambiguous_wording` |
| C9 | `insufficient_evidence`: `missing_information` is non-empty or at least one card is not `available` |
| C10 | `guideline_ref.status = found` implies `resolved_version = requested_version`. Any other status implies `resolved_version` is null and the guideline card has no clauses. Every clause belongs to the resolved version. No fallback to another version |
| C11 | `reviewer_record` fields match its `availability` and `reason_code` (5.3) |
| C12 | `generator.kind = constructed_sample` if and only if `data_provenance.kind = constructed_demonstration` |
| C13 | `assessment_status` is `provisional` |
| C14 | In `reviewer_record`: `decision_class` is non-null if and only if `availability` is `available`; `reason_category` is null unless `availability` is `available`; `reason_category_source` is non-null if and only if `reason_category` is non-null |
| C15 | Peer and expert card: `benchmark.relevant_to_task = false` implies the card is `unavailable`, every unavailable part has reason `peer_expert_benchmark_not_relevant`, and `peer` and `expert` are null. `identified_benchmark` requires a benchmark object |
| C16 | Timing card: `duration_basis = none` implies the `short_duration` part is unavailable |
| C17 | Reason codes appear only in the contexts listed in 5.6 |
| C18 | Clause `text_sha256` equals the SHA-256 of `text` |
| C19 | Timing and the reason category: a finding in the timing card may have direction `supports_reviewer_reason` or `contradicts_reviewer_reason` only when `reviewer_record.availability = available` and `reviewer_record.reason_category = time_related`. In every other case (category `not_time_related`, category null, record unavailable or ambiguous) every timing finding has direction `context_only` |

Warnings (W)
| Code | Rule |
|---|---|
| W1 | MINOR newer than the app: notice N1 |
| W2 | The guideline file for the resolved version is available to the app and a clause's `text` differs from lines `line_start` to `line_end` (line endings normalised). Warning on that clause |
| W3 | An optional field is absent: the place shows "Not provided" |

Rules C6 to C9 and C19 check that a dossier is consistent with itself and with two `product.md` statements: a missing rule means `insufficient_evidence`, and peer or expert disagreement is context. The engine decides the outcome. The app refuses only a dossier whose own contents contradict its outcome. Rule C7 requires one contradicting reference, not a guideline clause, because `contradicted` may rest on "an applicable rule or explicit evidence".

### 5.9 Messages for failures (app copy, approved)

| Case | Heading | Body |
|---|---|---|
| E1 not JSON, too large, or not a dossier (S1, S2) | "This file cannot be shown" | One plain sentence naming the reason, for example "The file is not valid JSON." |
| E2 version missing or malformed (S3) | "This dossier has no readable format version" | "The app can only show dossiers that state a format version such as 1.0." |
| E3 version not supported | "This dossier uses an unsupported format version" | "Version found: 2.0. This app reads version 1.x." |
| E4 required field missing or invalid (S4 to S9) | "This dossier is incomplete or damaged" | One item per problem: field path in plain words, what was expected, what was found. Example: "system_assessment, provisional_outcome: missing. Expected one of the four outcomes." |
| E5 cross-field rule broken (C rules) | "This dossier contradicts itself" | The rule in one sentence, for example "The outcome is 'supported' but the guideline evidence is unavailable." Rule code in small text |
| E6 decision file invalid (DS rules) | "This decision file cannot be used" | The reason in one sentence and the file name |
| E7 dossier changed before recording | "The dossier changed after it was opened" | "No decision was recorded. Reload the dossier and try again." |
| N1 newer MINOR | notice above the dossier | "This dossier uses a newer minor version than this app. Some optional fields are not shown." |
| N2 decision files that do not apply | section in the human decision panel | "These decision files refer to this dossier's ID but to different file contents. They are not shown as the decision." |
| N3 current decision ambiguous | state of the human decision panel | "Two decision files have the same recorded time and different decisions. No decision is shown as current." |
| N4 history | section in the human decision panel | Heading "Earlier decisions". Each entry shows decision label, role label, recorded time and rationale |

Every error view states that nothing was shown from the file, offers "Back to Select", and holds the rule codes and field paths in a collapsed "Technical details" section. No message mentions a person.

## 6. Dossier view

Reading order, also the DOM and keyboard order:

1. Notices: constructed-demonstration banner (when `data_provenance.kind` is `constructed_demonstration`), N1 when it applies.
2. Case header: `task_id`, `annotation_id`, `task_type`, guideline version, dossier id, generation time.
3. Two separate panels, side by side on wide screens and stacked on narrow ones:
   - **System: provisional outcome.** Heading "Provisional outcome from the evidence (not a final decision)". Order inside: friendly display name, internal label in small text, `product.md` meaning sentence unchanged, `outcome_summary`, then "Suggested next step (a person decides)" with the action label and the optional note.
   - **Human decision.** Heading "Human decision". Current-decision states: none recorded ("No human decision recorded. A person makes this decision."); current decision (decision label, recorded time, role label, rationale, "Recorded by a person."); ambiguous (N3, tied files listed, no decision shown as current). Below the state: earlier decisions as history (N4); decision files that do not apply (N2, with file ids and recorded times), kept apart from the history; invalid decision files with their reasons (E6). The "Record a human decision" action sits here.
4. Submission and reviewer record: what was submitted; reviewer decision (source value and decision class), reason and date, or the catalogue message for the reason code.
5. Evidence summary: supporting evidence, contradicting evidence, context, missing information. Each item links to its card and finding.
6. Three evidence cards in fixed order.

Each card: title; availability label; summary; "What this evidence supports"; "What it cannot establish"; findings; unavailable parts with message and missing inputs; detail (clause blocks, counts, timing observations).

Where required wording appears:

| Required wording (word for word) | Screen and component |
|---|---|
| "Annotation information imported. QC decision evidence unavailable." | Import screen, sidecar status component. Dossier view, reviewer-record panel, when `reviewer_record.reason_code` is `qc_sidecar_missing` |
| "Timing evidence unavailable: this dataset does not contain comparable duration information." | Dossier view, timing card, unavailable-part message, when the part's reason code is `timing_data_unavailable` |
| The four outcome meanings | Dossier view, provisional-outcome panel, below the display name and internal label |

Outcome display names (approved). The internal label stays in small text and the `product.md` meaning stays below it, unchanged.

| Internal label | Display name |
|---|---|
| `supported` | "Evidence is consistent with the reviewer's reason" |
| `contradicted` | "Evidence does not match the reviewer's reason" |
| `conflicting_or_ambiguous` | "Guideline is conflicting or unclear" |
| `insufficient_evidence` | "Not enough evidence to assess" |

The action labels (5.3), decision labels and role labels (5.7) are approved. The other fixed labels are approved as written: availability labels "Available", "Partly available", "Unavailable"; "Not provided"; step names "Import", "Select", "Dossier"; the panel headings above; the messages in 5.9.

Copy rules (requirement 15): evidence is described as about the submission and the records. No sentence says or hints that a person acted dishonestly. No sentence calls the outcome a verdict, final, confirmed or proven. A banned-word test covers all fixed text.

## 7. Module layout

Pure modules have no Flask or Jinja2 import (requirement 21.3). Folder names need the `structure.md` update in section 14.

| Module | Contents | Flask |
|---|---|---|
| `src/annotation_autopsy/report/dossier_format.py` | pydantic models and constants for 5.3 to 5.5; supported version list | no |
| `src/annotation_autopsy/report/dossier_validate.py` | version handling, rules S, C, W; error objects with code, path, plain message | no |
| `src/annotation_autopsy/app/provider.py` | `DossierProvider` interface; sample provider; later the engine provider | no |
| `src/annotation_autopsy/report/decision_format.py` | pydantic models and constants of the decision file (5.7); supported version list | no |
| `src/annotation_autopsy/report/constructed_samples.py` | builders of constructed demonstration dossiers, decision files and import results (fictional data only) and single-defect mutation helpers | no |
| `src/annotation_autopsy/app/decision_file.py` | decision file reader and writer, SHA-256 over exact bytes, matching, current-decision logic, new-file-only writer | no |
| `src/annotation_autopsy/app/decision_summary.py` | read-only dataclasses that carry the classified decision files (current, ambiguous, history, not applying, invalid) from the reader to the view model | no |
| `src/annotation_autopsy/app/import_result.py` | the `ImportResult` contract (3.5), the importer port and the selection list builder | no |
| `scripts/build_demo_samples.py` | writes the committed sample bundle from `constructed_samples.py` | no |
| `scripts/run_app.py` | starts the Flask app on the local machine only | yes |
| `src/annotation_autopsy/app/service.py` | case service: provider call, SHA-256 of the bytes, validation, decision file classification, view model. Routes call only this module | no |
| `src/annotation_autopsy/app/messages.py` | message catalogue keyed by reason code, with blocked state; fixed labels | no |
| `src/annotation_autopsy/app/viewmodel.py` | dossier and decision files to view model (panels, cards, links) | no |
| `src/annotation_autopsy/app/copy_lint.py` | banned-word list and scanner | no |
| `src/annotation_autopsy/app/web/` | Flask application factory, routes, Jinja2 templates, stylesheet | yes |
| New files under `src/annotation_autopsy/ingest/` | product importer, defined by the importer spec | no |

The `report/` modules are shared with the engine. The app imports nothing else from the engine side.

Routes (Flask): `GET /` redirects to Import; `GET|POST /import`; `GET /select`; `GET /dossier/<case_key>`; `GET /dossier/<case_key>/decision` (form); `POST /dossier/<case_key>/decision/confirm`; `POST /dossier/<case_key>/decision/record`. Only `/import` and `/decision/record` write anything, and only `/decision/record` writes a file. Forms carry a per-process token. Jinja2 autoescaping is on, and templates use no `|safe` filter and no `Markup`.

## 8. Sample plan (constructed demonstration data)

Samples are created in a later task. This section plans them.

Rules for all samples
- Fictional data only. Identifiers follow patterns such as `DEMO-T-001`, `DEMO-A-001`, `worker-demo-01`, `reviewer-demo-01`. No real worker or annotator ID, no DICES record, no study-dataset record, nothing from the held-out set.
- `generator.kind = "constructed_sample"` and `data_provenance.kind = "constructed_demonstration"` with a statement that the data is constructed demonstration data. The interface shows the banner (section 6). Decision files on samples carry the same provenance.
- Clause text is copied exactly from the fictional demo guideline v1, so W2 can pass. One sample differs on purpose.
- Samples store reason codes, not message text.
- A bundle also holds fictional import inputs (normalised CSV, QC sidecar, manifest, decision mapping) matching each sample's case key, so Import, Select and Dossier run end to end with no engine. Their column layouts belong to the importer spec.
- Location: a committed demo folder and a test-fixture folder (section 14, P1).

Valid dossier samples

| ID | Name | Outcome | Guideline | Peer and expert | Timing | Reviewer record | Action | Purpose |
|---|---|---|---|---|---|---|---|---|
| S01 | supported-all-available | `supported` | available | available | available | available, `rejected` | `check_guideline_clause` | Baseline |
| S02 | contradicted-by-exception | `contradicted` | available (rule plus exception) | available | available | available, `rejected` | `discuss_with_reviewer` | Contradiction through a rule |
| S03 | contradicted-explicit-evidence | `contradicted` | partly available | available | available | available, `disputed` | `request_more_evidence` | Contradiction through explicit evidence, incomplete card |
| S04 | conflicting-rules | `conflicting_or_ambiguous` | available (two conflicting clauses) | available | available | available, `rejected` | `refer_for_second_review` | Conflict |
| S05 | ambiguous-wording | `conflicting_or_ambiguous` | available (ambiguous clause) | partly available | available | available, `disputed` | `request_more_evidence` | Ambiguity, mixed availability |
| S06 | no-applicable-clause | `insufficient_evidence` | partly available: version found, no clause (`guideline_no_applicable_clause` on `applicable_clauses`) | available | available | available, `rejected` | `request_more_evidence` | A missing rule is not `contradicted` |
| S07 | guideline-version-not-found | `insufficient_evidence` | unavailable (`guideline_version_not_found`) | available | available | available, `rejected` | `request_more_evidence` | No fallback to another version |
| S08 | guideline-manifest-missing | `insufficient_evidence` | unavailable (`guideline_manifest_missing`) | available | available | available, `rejected` | `request_more_evidence` | Manifest missing |
| S09 | everything-unavailable | `insufficient_evidence` | unavailable (`guideline_manifest_missing`) | unavailable (`peer_expert_no_data`) | unavailable (`timing_data_unavailable`) | unavailable (`qc_sidecar_missing`) | `request_more_evidence` | Both defined sentences on one dossier |
| S10 | timing-single-submission | `supported` | available | available | partly available (`timing_single_submission`) | available, `rejected` | `check_guideline_clause` | Single-submission message |
| S11 | timing-no-duration | `insufficient_evidence` | available | available | unavailable (`timing_data_unavailable`) | available, `rejected` | `request_more_evidence` | Defined timing sentence alone |
| S12 | timing-no-reference | `supported` | available | available | partly available (`timing_no_reference_data`) | available, `rejected` | `check_guideline_clause` | No task-specific reference data |
| S13 | peer-expert-no-data | `supported` | available | unavailable (`peer_expert_no_data`) | available | available, `rejected` | `check_guideline_clause` | Peer and expert gap |
| S14 | benchmark-not-relevant | `insufficient_evidence` | available | unavailable (`peer_expert_benchmark_not_relevant`) | available | available, `rejected` | `request_more_evidence` | Unrelated benchmark never used |
| S15 | peer-without-expert | `supported` | available | partly available (`expert_data_missing`) | available | available, `rejected` | `check_guideline_clause` | Mixed availability |
| S16 | qc-join-ambiguous | `insufficient_evidence` | available | available | available | ambiguous (`qc_join_ambiguous`) | `request_more_evidence` | Ambiguous join, never a guess |
| S17 | decision-applies | `supported` | available | available | available | available, `rejected` | `no_further_action` | Paired with decision file D01 |
| S18 | newer-minor-version | `supported` | available | available | available | available, `rejected` | `check_guideline_clause` | Notice N1 (version 1.1 with one extra optional field) |
| S19 | clause-text-differs-from-file | `supported` | available, one clause differs from the file | available | available | available, `rejected` | `check_guideline_clause` | Warning W2 |
| S20 | peer-missing-expert-present | `supported` | available | partly available (`peer_data_missing`) | available | available, `rejected` | `check_guideline_clause` | Mixed availability, roles of S15 swapped |
| S21 | timing-supports-time-reason | `supported` | available | available | available, timing finding supports the reviewer's reason | available, `rejected`, `reason_category = time_related` | `discuss_with_reviewer` | Timing counts only for a time-related reason (C19) |
| S22 | timing-context-category-missing | `supported` | available | available | available, timing findings `context_only` | available, `reason_category` null | `check_guideline_clause` | Missing category is treated as not about time |
| S23 | timing-context-not-time-reason | `supported` | available | available | available, timing findings `context_only` | available, `reason_category = not_time_related` | `check_guideline_clause` | Timing is context for a reason that is not about time |
| S24 | action-with-note | `contradicted` | available | available | available | available, `disputed` | `discuss_with_reviewer`, with a note | Optional note shown as escaped plain text |
| S25 | no-matching-review-record | `insufficient_evidence` | available | available | available | unavailable (`qc_no_matching_record`) | `request_more_evidence` | Sidecar exists, no row matches |

Coverage
- All four outcomes: S01 `supported`, S02 `contradicted`, S04 `conflicting_or_ambiguous`, S06 `insufficient_evidence`.
- Available evidence: S01. Unavailable evidence: S07 to S09, S11, S13, S14. Incomplete or partly available: S03, S05, S06, S10, S12, S15, S20. Mixes of available and unavailable parts: those samples, and S16 (ambiguous record beside available cards).
- Every reason code: `qc_sidecar_missing` S09; `qc_join_ambiguous` S16; `timing_data_unavailable` S09, S11; `timing_single_submission` S10; `timing_no_reference_data` S12; `guideline_version_not_found` S07; `guideline_manifest_missing` S08, S09; `guideline_no_applicable_clause` S06; `peer_expert_no_data` S09, S13; `peer_expert_benchmark_not_relevant` S14; `expert_data_missing` S15; `peer_data_missing` S20. `qc_no_matching_record` S25.
- Every recommended action: `check_guideline_clause` S01, `request_more_evidence` S03, `discuss_with_reviewer` S02, `refer_for_second_review` S04, `no_further_action` S17.
- Both decision classes listed on Select: `rejected` (S01) and `disputed` (S03).
- Reason category states: `time_related` S21, null S22, `not_time_related` S23.

Decision file samples

| ID | Paired dossier | Content | Expected result |
|---|---|---|---|
| D01 | S17 | `uphold_reviewer_decision`, hash of S17's exact bytes | Shown as the recorded decision |
| D02 | S01 | `overturn_reviewer_decision`, correct hash | Shown as the recorded decision |
| D03 | S02 | `need_more_information`, correct hash | Shown as the recorded decision |
| D04 | S04 | `refer_for_second_review`, correct hash | Shown as the recorded decision |
| D05 | S05 | Hash computed over re-serialised JSON of S05 (same content, different bytes) | N2: does not apply |
| D06 | S06 variant (one character changed) | Hash of the original S06 bytes | N2: does not apply |
| D07 | S01 | `dossier_id` of a different dossier | Ignored |
| D08 | S01 | `decision` is `"reject_annotation"` | E6 |
| D09 | S01 | `recorded_at` missing | E6 |
| D10 | S01 | `dossier_sha256` uppercase or short | E6 |
| D11 | S01 | Valid, correct hash, `recorded_at` earlier than D02 | History entry under D02, which is the current decision |
| D12 | S02 | Valid, correct hash, `decision` `overturn_reviewer_decision`, same `recorded_at` as D03 | With D03: N3, current decision ambiguous, no decision chosen |
| D13 | S02 | Valid, correct hash, `decision` `need_more_information`, same `recorded_at` as D03 | With D03: tied and in agreement, so `need_more_information` is the current decision and both files are listed |
| D14 | S01 | Valid, correct hash, later `recorded_at` than D02, but a file system modification time older than D02's. Tested with D02 | D14 is the current decision (the stored `recorded_at` decides, not the file time) |
| D15 | S05 | Valid file with `dossier_id` of S05 and a hash that does not match, alongside a valid matching file with an earlier `recorded_at` | The matching file is the current decision. The mismatching file is listed under N2 and is not part of the history |
| none | S01 | No decision file | "No human decision recorded" |

Each test scenario uses its own temporary folder that holds only the decision files named in the row and in its partner rows. Decision file samples use fictional role values and no names. The expected results above follow the current-decision rules in 5.7.

Invalid dossier fixtures (constructed)

| ID | Defect | Expected result |
|---|---|---|
| I01 | Not JSON | E1 |
| I02 | Over 2 MiB | E1 |
| I03 | Wrong `format_id` | E1 |
| I04 | No `dossier_format_version` | E2 |
| I05 | Version `2.0` | E3 |
| I06 | Missing `system_assessment.provisional_outcome` | E4 with that path |
| I07 | Outcome `"rejected"` (not one of the four) | E4 |
| I08 | `assessment_status` is `"final"` | E5 (C13) |
| I09 | `supported` with the guideline card unavailable | E5 (C6) |
| I10 | Peer finding with direction `supports_reviewer_reason` | E5 (C5) |
| I11 | Clause text changed, hash unchanged | E5 (C18) |
| I12 | `guideline_ref.status = version_not_found` with clauses from another version | E5 (C10) |
| I13 | A `rater_gender` key inside a card | E4 (S8) |
| I14 | Card with empty `cannot_establish` | E5 (C3) |
| I15 | Two timing cards, no peer and expert card | E5 (C1) |
| I16 | `unavailable` card that still has findings | E5 (C2) |
| I17 | Unknown key at version 1.0 | E4 (S7) |
| I18 | Timestamp `2026-13-40` | E4 (S6) |
| I19 | A timing finding contradicts the reviewer's reason and `reason_category = not_time_related` | E5 (C19) |
| I20 | A timing finding supports the reviewer's reason and `reason_category` is null | E5 (C19) |
| I21 | A timing finding contradicts the reviewer's reason and the reviewer record is unavailable | E5 (C19) |
| I22 | A `human_decision` key present | E4 (S9) |
| I23 | `recommended_human_action.action` is `"reject_annotation"` | E4 (S4) |
| I24 | `reason_category` set and `reason_category_source` null | E5 (C14) |
| I25 | A finding with direction `supports_reviewer_reason` listed in `contradicting_evidence` | E5 (C4) |

Import inputs in the bundle: a mapping that sends each of three source values to `accepted`, `rejected` and `disputed`; one source value with no mapping (flagged, listed under "Needs mapping", not selectable); a variant with no sidecar; a variant with an ambiguous join; a variant with a missing guideline version; a variant with a demographic column (rejected).

## 9. Security and privacy

- The app runs locally, makes no outbound calls and reads no API key. The server binds to the local machine only.
- Dossier text, reviewer reasons, answers and notes are untrusted. They are escaped, never rendered as HTML or Markdown, and never followed as instructions.
- Chosen files are size-limited and parsed, never executed. File names never build paths. The decision writer builds its path from a generated `decision_id` and the configured folder.
- No demographic attribute is read or shown (requirement 16). The app does not read `src/annotation_autopsy/research/` or the demographics files under `data/processed/`.
- No identifier becomes a person-level score, history or ranking.
- Samples contain no real IDs. The held-out set is never read.
- The only file the app writes is a decision file, as a new file.

## 10. UI library

Decision: **Flask with Jinja2 templates and a hand-written stylesheet**, no JavaScript framework (requirement 21).

Each option resolves with the pinned versions on Python 3.13.9. The check is a `pip install --dry-run` resolution against `requirements.txt` as constraints in the project `.venv`. It confirms that the packages and their dependencies allow Python 3.13 together with the pinned `pandas==3.1.1`, `numpy`, `pydantic==2.14.3`. It does not test run-time behaviour.

| | A. Streamlit | B. NiceGUI | C. Flask + Jinja2 + stylesheet (chosen) |
|---|---|---|---|
| Resolved version | streamlit 1.67.0 | nicegui 4.0.0 (FastAPI 0.165.0, Starlette 1.10.0) | Flask 3.1.3, Jinja2 3.1.6, Werkzeug 3.1.9 |
| Packages added to the current pins | 28 (includes pyarrow, pillow, pydeck, altair) | 43 | 7 |
| Conflict with pinned pandas or pydantic | None | None | None |
| Polish and clarity | Tidy data-app look. Limited control of page structure and card design. Reruns the script on each interaction | Material-style components give a polished floor. App-like rather than document-like | Full control, the highest ceiling for a calm document-style dossier. Quality depends on the stylesheet |
| Accessibility | Weak. A maintainers' issue describes limited control of rendered output and tab order ([streamlit issue 7969](https://github.com/streamlit/streamlit/issues/7969)) | The accessibility of NiceGUI is not audited | Native HTML gives headings, landmarks, forms, focus and `aria-live` directly |
| Testability | Headless `AppTest` supports one page per instance and cannot click every widget ([Streamlit docs](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest), [forum note](https://discuss.streamlit.io/t/can-a-row-be-selected-in-st-dataframe-with-apptest/120213)). No markup-level checks | A pytest plugin provides a simulated `user` fixture and browser-based screen tests ([user plugin](https://github.com/zauberzeug/nicegui/blob/main/nicegui/testing/user_plugin.py), [tests README](https://github.com/zauberzeug/nicegui/blob/main/tests/README.md)). Needs async test setup | The built-in test client returns real HTML. Tests check headings, landmarks, labels, exact wording and escaping with the standard library |
| Fit with existing code | Large dependency tree, pandas-centred | Large dependency tree and an async web stack | Smallest footprint. Jinja2 autoescaping covers the escaping rule. Pydantic stays the validator |
| Build time to 3 December (estimate, not measured) | About 3 working days | About 4 to 5 working days | About 6 to 7 working days |

A FastAPI variant of option C also resolves (fastapi 0.165.0, starlette 1.10.0, uvicorn 0.54.0, 12 packages added). It offers no benefit for server-rendered pages. Its test client requirements are not checked.

Trade-offs of the choice
- Most build time of the three. The cost sits in templates and the stylesheet.
- Visual quality depends on the stylesheet. Section 11 fixes palette, type scale and components up front, which keeps the work bounded.
- No component library: every card, panel and form control is written once and reused through Jinja2 macros.
- Accessibility, testability and fit are the strongest of the three.

Flask extensions are not used. Forms use a per-process token and `MAX_CONTENT_LENGTH` limits uploads.

## 11. Visual direction

Principle: a quiet, document-like workbench. The dossier reads like a well-formatted case file that lays evidence out for a person to weigh.

Layout and navigation
- Top bar with the product name and a three-step list: Import, Select, Dossier. The current step carries `aria-current="step"`. Later steps are not links until reachable and state why.
- One centred content column, about 72 characters wide for reading text, wider for the two-panel row.
- Dossier view: outcome panel and human decision panel side by side from about 900 px, stacked below. Cards in one column. A short contents list at the top links to each section.
- Collapsible parts use the native disclosure element. Technical details are collapsed by default. Clause text and "cannot establish" are never collapsed.

Type and readability
- System font stack, no web fonts (the app works offline). Base size 18 px, line height 1.55, clear heading size steps.
- Clause text in a bordered quote block with a caption: clause id, version, file and line range. Whitespace is kept and nothing is truncated.
- Identifiers and reason codes in a monospace face.
- Short sentences, plain words, one term per concept.

Colours and contrast. Ratios use the WCAG formula.

| Use | Foreground / background | Ratio |
|---|---|---|
| Body text | `#1b2430` on page `#f7f8fa` / card `#ffffff` | 14.73 / 15.65 |
| Secondary text | `#4a5563` on `#ffffff` | 7.58 |
| Links and focus ring | `#0b5cad` on `#ffffff` / `#f7f8fa` | 6.67 / 6.28 |
| Control and card borders | `#8a95a3` on `#ffffff` | 3.04 |
| Error text | `#8a1c1c` on `#fdecec` | 8.12 |

How the four outcomes differ without looking like accusations or final judgements
- Each outcome has a neutral tint, a distinct shape and its display name. None uses red or green, a tick, a cross, a stamp or a pass/fail look.
- The outcome panel carries the heading "Provisional outcome from the evidence (not a final decision)" and sits beside the human decision panel, not above it.
- Inside the panel the order is display name (large), internal label (small), meaning sentence.

| Outcome | Text on tint | Ratio | Shape |
|---|---|---|---|
| `supported` | `#0b4f6c` on `#e3f1f7` | 7.74 | Filled circle |
| `contradicted` | `#4a2c7a` on `#eee8f7` | 9.07 | Hollow circle |
| `conflicting_or_ambiguous` | `#6b4500` on `#fbf0d9` | 7.50 | Two overlapping circles |
| `insufficient_evidence` | `#3d4651` on `#eceff3` | 8.30 | Dashed circle |

The human decision panel uses a different frame (white card, solid dark border, person icon) so it is not mistaken for system output. The suggested next step sits inside the system panel under its own sub-heading and has no button that records anything.

Evidence card design
- Header: icon, title, availability label.
- Body in fixed order: summary; "What this evidence supports"; "What it cannot establish"; findings; unavailable parts; detail.
- "Cannot establish" has the same size and weight as "supports", so limits are not buried.

Unavailable evidence
- Dashed outline, hollow dash icon, label "Unavailable" or "Partly available", grey tint `#f1f3f6` with text `#3d4651` (8.61).
- It states what is unavailable, the catalogue message for the reason code, and the missing inputs by name.
- It does not use error red or negative-finding wording, so it does not read as evidence against anyone.
- The card keeps its place and its "cannot establish" text, so the page layout stays the same between cases.

## 12. Accessibility

Target: WCAG 2.2 level AA for the content the app controls.

| Topic | Design |
|---|---|
| Keyboard | Native links, buttons, forms and disclosure elements only. One tab order that matches the reading order. No keyboard trap. A "Skip to main content" link is the first focusable element |
| Visible focus | 3 px outline in `#0b5cad` with a 2 px offset on every focusable element, never removed. Contrast 6.28 against the page |
| Contrast | Table in section 11. Text at least 4.5:1, borders and focus ring at least 3:1. Checked by a script and by hand |
| Not by colour alone | Outcomes: name, label and shape. Availability: label, outline style and icon. Warnings: icon and text |
| Text alternatives | Icons next to a visible label are hidden from assistive technology. An icon-only element has an accessible name. No image carries information |
| Structure | One `h1` per page, ordered headings, landmarks (`header`, `nav`, `main`, `footer`), a page `title` per screen, `lang="en"` |
| Errors | Plain language: what is wrong, where, what to do. Shown in a region announced to assistive technology and moved into focus after submit. Form fields have visible labels tied to inputs. Dossier errors list each field path in words |
| Responsive | Usable at 200% zoom and at 320 px width without two-dimensional scrolling. Tables become stacked lists on narrow screens |
| Motion and time | No animation, no timeouts. The waiting state after Select announces "Loading" and then the result |
| Language | Plain, short sentences. Technical codes always appear with words |

## 13. Testing

Follows `tech.md`: pytest and hypothesis, small typed functions, fixed seeds, fast tests on file save, full suite at the end of each task. Web tests use Flask's test client and the standard-library HTML parser. No browser tool or extra test dependency is added.

| Layer | What is tested |
|---|---|
| Format | Every valid sample passes. Every invalid fixture (I01 to I25) fails with the expected code, path and error view. The same input gives the same errors in the same order |
| Format, properties (hypothesis, fixed seed) | Removing any required field gives an error naming that path. Adding an unknown key at the app's MINOR fails. A demographic-named key at any depth fails. Any `provisional_outcome` outside the four labels fails. Any `action` outside the five values fails. Any timing finding with a direction other than `context_only` fails unless the record is available and `reason_category` is `time_related`. A valid dossier round-trips through the model unchanged |
| Versioning | Each row of the 5.2 behaviour table: missing, malformed, wrong MAJOR, newer MINOR (notice), equal MINOR. Same for the decision file |
| Schema agreement | The generated JSON Schema matches the field lists, enumerations and required flags in 5.3 to 5.5 and 5.7 |
| Decision file | D01 to D15 give the expected results. The hash is over exact bytes: a re-serialised copy of a dossier gives a different hash and N2. A decision file whose hash does not match is never shown as the decision, never part of the history, and never deleted. The current decision is the matching file with the latest stored `recorded_at`: a test changes file modification times and checks that the result does not change. Equal `recorded_at` with different decisions gives N3 and no current decision. Equal `recorded_at` with the same decision gives that decision. Older matching files appear as history. The app has no function that deletes, edits or overwrites a decision file. Recording refuses (E7, no file written) when the provider returns different bytes at record time. Recording writes a new file and never overwrites. Opening a dossier and viewing the recommended action write no file. Choosing a recommended action cannot record a decision |
| Import mapping | Every source decision value needs an explicit mapping. An unmapped or invalid value is flagged, listed under "Needs mapping" and cannot be selected. Select lists only `rejected` and `disputed`. No value is guessed |
| Message catalogue | The two defined sentences equal the `product.md` sentences word for word (compared against the steering file after whitespace normalisation). Every approved sentence in 5.6 equals the text in the catalogue and in `product.md`. Every reason code has an entry. Entries for pending copy (Q18) are blocked, and the release-build test fails while any entry is blocked |
| View model | Outcome panel and human decision panel are separate objects. Each outcome shows display name, internal label and the `product.md` meaning in that order. Missing evidence never becomes a finding. Peer and expert items never appear as supporting or contradicting |
| Screens | With a fake provider and the sample bundle, Import, Select, Dossier, the record form and every error view render for every sample. The whole journey runs Import → Select → Dossier for each sample with no engine and no network |
| Wording and tone | Every fixed string and template passes the banned-word scan (accusing terms, "bot", "verdict", "final outcome", "confirmed", "proven", "guilty", "cheat", "fraud", "fake"). Required sentences appear on the named screens |
| Escaping | Dossier text, notes and rationale with HTML, script tags and Markdown render as plain text. Templates contain no `|safe` and no `Markup` |
| Boundary | Import-graph test: the app imports nothing from engine modules or the research folder. Pure modules do not import Flask or Jinja2. Sockets are blocked during tests. No dossier is read on Import and Select |
| Accessibility, automated | HTML checks per screen: one `h1`, ordered headings, landmarks, page title, `lang`, skip link first, every input labelled, error region with live announcement, no information in images. A script checks the contrast of the palette |
| Accessibility, manual | Keyboard-only walkthrough of the whole journey; focus visible at every stop; 200% zoom and 320 px width; one screen-reader pass on the dossier view |
| Engine contract (Stage 9) | The engine's output is validated by the same validator in the engine's tests |

Fast hook: saving files under the app or report packages runs the format, catalogue, decision-file, view-model and screen tests for the touched area. The full suite runs at the end of each task.

## 14. Steering follow-ups

| ID | File | Status | Content |
|---|---|---|---|
| P1 | `structure.md` | Applied | `report/` line now reads "dossier format, format validator and dossier assembly". New lines: `app/` under `src/annotation_autopsy/`; `demo_samples/` under `data/`; `app/`, `dossier/` and `fixtures/dossiers/` under `tests/` |
| P2 | `product.md` | Applied | A one-line pointer to this design, section 5, under "Evidence cards". The approved sentences of 5.6 (without the two sentences already in the file), each in the same form as the two existing sentences |
| P3 | `tech.md` | Applied | The stack records Flask with Jinja2 templates and a hand-written stylesheet, versions pinned in `requirements.txt` |
| P4 | `tech.md` | Not part of the plan | The browser-based accessibility check is not used |
| P5 | `structure.md` | Applied | A line under `data/processed/` that names `decisions/` as the folder of human decision files and states that it is gitignored |

## 15. Risks and open items

Risks
- Schedule: the submission deadline is 3 December, and the app is stage 11, after the engine and the held-out test. The pure parts (format, validator, decision file, catalogue, view model) and the samples can be built in parallel with earlier stages. The Flask layer is thin.
- The stylesheet carries the visual quality of the chosen option (section 10).
- The product importer does not exist. Select cannot read real data until it does.
- Format drift between the engine and the app. One shared model module and validator, and a contract test in Stage 9, limit it.
- Rules C6 to C9 and C19 could reject a legitimate engine output. They only reject contradictions inside a dossier. Review them before the format is frozen.

Open items (full text in `requirements.md`)
- Q16: minimum history window for timing (importer and engine work, does not block this spec).
- Importer spec: normalised CSV columns, Label Studio mapping, guideline manifest format, decision mapping format, source of the reason category.
