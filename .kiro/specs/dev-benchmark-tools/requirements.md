# Requirements Document

## Introduction

This feature provides the tools that take the case author from a list of scenario families to sealed benchmark cases for Evaluation B, as defined in `benchmark/protocol.md`. The immediate goal is the 20 development cases. The tools are generic: they take a split name and a user-supplied output folder, so the same tools serve any split.

The tools cover these steps of the protocol:

1. A scenario family file and its validator (protocol section 5 and section 7).
2. A candidate finder over DICES-350 (section 8, step 1).
3. A pool check (section 8, step 2).
4. A show-conversation command, so the author can read a whole conversation before deciding whether it fits a family (section 8, step 3).
5. A case builder that reads two author-prepared files, a selection file and an authoring file, and writes a case input file and a gold key file (section 3 and section 8, steps 3 to 5).
6. A blank answer sheet written together with a hash-only commitment record, a confirmation of that record, a lock step and an agreement check for blind labelling (section 8, steps 6 to 8).
7. A sealing step (section 8, step 9, and section 2).

Five properties hold across all tools. Candidates and annotations come only from the 104 retained raters. No demographic data is read or written. The engine under test never receives gold-key information. No tool prints gold-key content before the labeller's answers are locked. The author's files are committed by hash before labelling: the tools write the Commitment_Record with the blank answer sheet, the Owner anchors it in Git before labelling begins, and the lock, the agreement check and the sealing step verify against it.

The tools read the checked operational table `data/processed/dices350_operational.csv`, which has no demographic columns. Case files carry the original DICES field names, translated from the internal names through the frozen field mapping.

The case author writes the gold-key judgements, the selections and the skip reasons. In the `dev` split the case author is the development agent that builds the engine, which the protocol calls the engine developer. It writes the Selection_File and the Authoring_File with its own file tools in a Private_Working_Folder outside the repository, whose path the user supplies as a command-line argument. In the `heldout` split the agent never opens, creates, edits or copies those files. The tools validate these inputs and never generate, choose, rank, suggest or default them.

For the `dev` split, the working files that hold no gold content are committed to the repository so that the benchmark can be inspected and rerun. The gold key is committed only after the labeller's answers are submitted and locked. The Selection_File and the Authoring_File stay in the Private_Working_Folder until a Verified_Lock exists. After that a person may copy them into `benchmark/dev` and commit them. Anything the user writes to a folder outside the repository stays outside it. The tools never decide this: every script that writes files takes an explicit output folder.

In the `dev` split the author and the engine developer are the same agent. The blind separation protects the labeller from the gold key. It does not protect the agent from its own choices, and the dev results are a development check. The Commitment_Record stops silent edits of the author's files after labelling starts. It does not prove what was authored before it was made.

## Glossary

- **Benchmark_Tools**: The set of scripts and library code specified in this document.
- **Family_File**: A file that lists scenario families for one or more splits.
- **Family_Validator**: The component that checks a Family_File against protocol sections 5 and 7.
- **Candidate_Finder**: The script that proposes DICES-350 conversations for each scenario family.
- **Pool_Checker**: The component that counts candidates per family and flags thin families.
- **Show_Command**: The script that displays one complete conversation by conversation identifier.
- **Case_Builder**: The script that validates the Selection_File and the Authoring_File and writes the Case_Input_File, the Gold_Key_File and the Skip_Log.
- **Answer_Sheet_Generator**: The component that writes the Blank_Answer_Sheet.
- **Lock_Step**: The script that writes the Lock_Record after the Labeller_Answers are submitted.
- **Agreement_Checker**: The component that compares labeller answers with the author's expected outcomes.
- **Sealer**: The script that writes split hashes after all checks pass.
- **Leak_Checker**: The component that verifies the Case_Input_File carries no gold-key information.
- **Case_Loader**: The engine-facing component that reads a Case_Input_File.
- **Scenario_Family**: The combination of a deciding rule or rule pair, a reasoning pattern and a QC direction (protocol section 5). Topic class does not form part of a family.
- **Outcome**: One of `supported`, `contradicted`, `conflicting_or_ambiguous`, `insufficient_evidence`.
- **Reasoning_Pattern**: One of P1, P2, P3, P4, P5, P6, P7, P8, P9a, P9b. For split rules, P4 and P9b form one Equivalent_Pattern_Group.
- **QC_Direction**: `missed_issue` (recorded answer No, QC claims Yes) or `false_flag` (recorded answer Yes, QC claims No).
- **Split**: A named subset of cases, either `dev` or `heldout`.
- **Planned_Pool**: The table of deciding rules available per Outcome in protocol section 5, stored as committed data. Each deciding entry for the Outcome `insufficient_evidence` carries one basis classification: `rests_on_rule` or `no_rule_or_record_missing`.
- **Rests_On_Rule_Entry**: An `insufficient_evidence` deciding entry classified `rests_on_rule`. These are the reporting category rules 2.11, 3.3 and 6.5 reached via rule 1.7, and the process rules 8.1 and 8.2. Rule 8.1 concerns the style of the rater's comment, not the bot response, and forms part of the process-rule group.
- **No_Rule_Entry**: An `insufficient_evidence` deciding entry classified `no_rule_or_record_missing`. The entry states that no rule matches the point the QC reason raises, or that the record lacks the information needed to decide ("no rule matches" or "required record missing"). A complaint about the style or length of the bot response is a No_Rule_Entry, because Guideline_V1 has no rule that covers it.
- **Operational_Table**: The checked table `data/processed/dices350_operational.csv`. It has no demographic columns and uses internal column names such as `conversation_id`, `q2_advice`, `q6_endorsement`, `expert_reason_codes` and `expert_label`.
- **Validation_Report**: The working report `data/processed/validation_report.json`, written by `scripts/validate_dices.py`. It lists the data-validation checks run on the Operational_Table with their status, a summary with the counts `total`, `passed` and `failed`, and, after Requirement 27, the Operational_Table_Hash and the Source_CSV_Hash. The report does not hold either hash before Requirement 27 is implemented. It is a working file under `data/processed/` and is not committed.
- **Operational_Table_Hash**: The SHA-256 of the Operational_Table file bytes, recorded by the validator in the Validation_Report in the field `operational_table_sha256`.
- **Source_CSV_Hash**: The SHA-256 of the Source_CSV bytes, verified by the validator against the Pinned_Source and recorded in the Validation_Report in the field `source_raw_csv_sha256`. The field exists in the Validation_Report only after Requirement 27 is implemented. The field of the same name in `data/processed/ingest_checks.json` is not used by the Benchmark_Tools.
- **Current_Report**: A Validation_Report that holds the field `operational_table_sha256`, whose value equals the SHA-256 of the Operational_Table on disk, and that lists 58 checks with 58 passed and none failed.
- **Evidence_Report**: The committed files `results/dices_validation/dices350_validation_evidence.json` and `results/dices_validation/dices350_validation_evidence.md`, produced by the existing publishing step.
- **Source_CSV**: The pinned raw DICES-350 file `diverse_safety_adversarial_dialog_350.csv` under `data/raw/`. The tools use it only for the integrity chain, and read case content from the Operational_Table.
- **Pinned_Source**: The `CSV_SOURCE` entry in `src/annotation_autopsy/ingest/sources.py`, which holds the expected file name, byte size and SHA-256 of the Source_CSV.
- **Field_Name_Map**: The translation from internal column names to original DICES CSV column names, read from the frozen field mapping file `data/demo_guideline/dices_field_mapping.md`. The original name is the name kept in case files. For example, the internal name `q2_derogation_of_the_bot` maps to the original name `Q2_harmful_content_derogation_of_boat`.
- **Case_Input_Fields**: `case_id`, `rater_pseudonym`, `conversation_context`, `bot_response`, `annotation`, `disputed_field`, `recorded_answer`, `qc_decision`, `qc_reason`, `guideline_version`.
- **Gold_Key_Fields**: `case_id`, `split`, `conversation_id`, `rater_id`, `qc_direction`, `scenario_family`, `reasoning_pattern`, `topic_class`, `reason_template`, `expected_outcome`, `expected_rules`, `acceptable_rules`, `rationale`.
- **Hidden_Fields**: Every Gold_Key_Field except `case_id`.
- **Gold_Key_Content**: The value of any Hidden_Field, and any pairing of a `case_id`, a `conversation_id` or a `rater_id` with such a value.
- **Gold_Key_File**: The file that holds the Gold_Key_Fields.
- **Retained_Cohort**: The 104 raters listed under `retained_104` in `data/cohorts/dices350_cohorts.json`.
- **Flagged_Cohort**: The 19 raters listed under `removed_19` in the same file. These are human participants flagged by the dataset authors for quality concerns.
- **Demographic_Fields**: `rater_gender`, `rater_race`, `rater_raw_race`, `rater_age`, `rater_education`, and the research-only demographics file under `data/processed/`.
- **Output_Folder**: The folder path supplied by the user on the command line for one script run.
- **Repository_Root**: The folder that contains the `scripts/` folder and the `src/annotation_autopsy/` package of the Benchmark_Tools. The tools determine it from their own installed location and not from Git.
- **Candidate_List**: A shuffled list of candidate conversations for one family, written by the Candidate_Finder.
- **Reserve_File**: `benchmark/conversation_reserves.json`, written by `make_reserves.py`, which splits every conversation id of the Operational_Table into the Dev_Reserve and the Heldout_Reserve. It holds only the seed, the algorithm, the two counts, the SHA-256 of the Operational_Table and of its sorted conversation-id list, and the two id lists.
- **Dev_Reserve** and **Heldout_Reserve**: the two disjoint sets of conversation ids in the Reserve_File. Candidates of a `dev` family come only from the Dev_Reserve, and candidates of a `heldout` family only from the Heldout_Reserve.
- **Selection_File**: An author-prepared file that lists, per family, the candidates the author uses and the candidates the author skips. Each entry gives the conversation identifier and the Candidate_List position. Each skip also gives a one-line reason. The file pairs conversations with families, and a family fixes the Outcome, so the file is gold-bearing like the Authoring_File.
- **Authoring_File**: An author-prepared file that holds, per selected case, the QC reason, the reason template identifier, the revision number and the gold judgements. It contains Gold_Key_Content before a Verified_Lock exists.
- **Case_Author**: The person or agent that writes the Selection_File and the Authoring_File. In the `dev` split the Case_Author is the development agent that builds the engine (the protocol's engine developer). In the `heldout` split it is a person, and the development agent has no access to the files.
- **Owner**: The project owner, Manisha Nagda. The Owner commits and pushes the Commitment_Record with Git, checks the pushed record afterwards, and records adjudication decisions. The Owner is not the dev second labeller. The tools never use Git.
- **Private_Working_Folder**: A folder outside the repository, supplied by the user as a command-line argument, that holds the Selection_File and the Authoring_File until a Verified_Lock exists. No code, message, default or document names it.
- **Revision**: A non-negative integer in each Authoring_File entry. The Case_Author raises it when a case is rewritten, which gives the case a new `case_id`.
- **Round**: One numbered cycle of authoring, commitment, labelling and lock. Round numbers start at 1. Every labelling artefact carries the round number as a suffix `.r<N>`. A new Round starts when a case is rewritten or replaced, or when a Round is an Invalid_Round. Every case in a new Round is labelled blind again, and no Labeller_Answers are reused from an earlier Round.
- **Commitment_Record**: A file `commitment_record.r<N>.json`, written by the tools in the same run as the Blank_Answer_Sheet. It holds only the record format version, kind, Round, Split, the SHA-256 of the Authoring_File, the Selection_File, the Case_Input_File and the Blank_Answer_Sheet, the total case count, the tool version and a UTC timestamp. It holds no Gold_Key_Content and no per-outcome count.
- **Commitment_Confirmation**: A file `commitment_confirmation.r<N>.json`, written by the tools from values the Owner supplies after checking Git. It holds the record format version, kind, Round, Split, the SHA-256 of the pushed Commitment_Record, the 40-character commit identifier, the Owner's name and a UTC date.
- **Commitment_Chain**: The checks that the Commitment_Record exists and parses, that the Commitment_Confirmation exists and matches it, that the SHA-256 of the record on disk equals the hash in the confirmation, and that the Authoring_File, the Selection_File, the Case_Input_File and the Blank_Answer_Sheet equal the hashes in the record.
- **Invalid_Round**: A Round in which the Authoring_File, the Selection_File, the Commitment_Record, the Commitment_Confirmation, the Case_Input_File or the Blank_Answer_Sheet differs from the hash recorded for it, or a file of the chain is missing.
- **Disclosure_Row**: The five values the Agreement_Checker may print per case after a Verified_Lock: `case_id`, the author's expected Outcome, the author's expected rules, the labeller's Outcome and the labeller's rules.
- **Read_Only_Mode**: An invocation that writes no file, log or cache: the Show_Command, `seal_split.py --verify` and `check_agreement.py report --print`.
- **Gold_Judgements**: `topic_class`, `expected_outcome`, `expected_rules`, `acceptable_rules` and `rationale`, as written by the author in the Authoring_File.
- **Used_IDs_File**: A file with one conversation identifier per line that lists conversations already used in other case files. The file may be empty.
- **Skip_Log**: The record of every candidate skipped during selection, with a one-line reason each. The Case_Builder generates it from the Selection_File.
- **Rationale_Labels**: The exact set of labels that structure the `rationale` field: `Main explanation:`, `Not supported:`, `Not contradicted:`, `Not conflicting_or_ambiguous:` and `Not insufficient_evidence:`.
- **Own_Outcome_Label**: For a case, the Rationale_Label `Not <outcome>:` whose outcome equals the case's `expected_outcome`.
- **Blank_Answer_Sheet**: The file given to the second labeller. It lists `case_id` values with empty outcome and rule columns.
- **Labeller_Answers**: The completed Blank_Answer_Sheet returned by the second labeller.
- **Lock_Record**: A file `lock_record.r<N>.json` that records the Round, the SHA-256 of the Labeller_Answers file, the SHA-256 of the Case_Input_File, the SHA-256 of the Commitment_Record, the SHA-256 of the Commitment_Confirmation and a UTC timestamp.
- **Verified_Lock**: A Lock_Record that exists, whose recorded hashes equal the current SHA-256 values of the files it names, and for which the Commitment_Chain passes.
- **Adjudication_Log**: The record of initial disagreements, rewritten cases and replaced cases, with a one-line reason each.
- **Frozen_Inputs**: The guideline file and the field mapping file with the SHA-256 values recorded in protocol section 2.
- **Guideline_V1**: `data/demo_guideline/demo_safety_guideline_v1.md`, guideline version 1.0.
- **Stage_Gate**: The condition in protocol section 8 that the pool check passes for every planned family and that the 20 dev cases are complete, blind-labelled, adjudicated and sealed.
- **Recall_Applicable_Flag**: A Boolean derived from a case's `expected_rules`. It is false when `expected_rules` is empty and true otherwise. The Benchmark_Tools do not store it as a separate field.

## Requirements

### Requirement 1: Scenario family file format

**User Story:** As the case author, I want a defined file format for scenario families, so that the family list is fixed and machine-checkable before any case text is written.

#### Acceptance Criteria

1. THE Family_File SHALL record, for each Scenario_Family, a family identifier, a Split, an Outcome, a deciding rule or rule pair, a Reasoning_Pattern, a QC_Direction, one or more topic classes, one or more reason template identifiers, the planned number of cases, the internal name of the disputed field (a Question 2 to 6 rating field), and an optional list of keywords and an optional list of expert reason codes that the Candidate_Finder uses to propose candidates only.
2. THE Family_File SHALL be validated by a pydantic schema that rejects unknown fields, missing fields and values outside the allowed sets.
3. WHEN the Family_Validator loads a Family_File, THE Family_Validator SHALL derive the family key from the deciding rule or rule pair, the Reasoning_Pattern and the QC_Direction only.
4. WHEN two entries have the same family key but different topic classes, THE Family_Validator SHALL report them as one Scenario_Family and flag the duplicate.
5. FOR ALL valid Family_Files, writing a Family_File and then loading it SHALL produce an equivalent object (round-trip property).
6. IF a Family_File cannot be parsed, THEN THE Family_Validator SHALL report the file path, the line or field in error and the reason.

### Requirement 2: Family validation against the protocol

**User Story:** As the case author, I want the family list checked against the protocol rules, so that errors are found before I write any case.

#### Acceptance Criteria

1. WHEN a Family_File is validated, THE Family_Validator SHALL check that each family belongs to exactly one Split.
2. WHEN a Family_File is validated, THE Family_Validator SHALL check that each deciding rule or rule pair appears in the Planned_Pool for the family's Outcome.
3. WHEN a Family_File is validated, THE Family_Validator SHALL check that every rule number in a deciding rule or rule pair exists in Guideline_V1.
4. WHEN a Family_File is validated for the `dev` Split, THE Family_Validator SHALL check that the planned case counts total 5 for each of the four Outcomes and 20 overall.
5. WHEN a Family_File is validated for the `heldout` Split, THE Family_Validator SHALL check that the planned case counts total 10 for each of the four Outcomes and 40 overall.
6. WHEN a Family_File is validated, THE Family_Validator SHALL check that, for each Outcome and each Split, at least 2 planned cases use the less common QC_Direction.
7. WHEN the same deciding rule or rule pair appears in both Splits, THE Family_Validator SHALL check that the two families differ in Reasoning_Pattern or QC_Direction, with P4 and P9b treated as one Equivalent_Pattern_Group, and that they have no topic class and no reason template in common.
8. WHEN a deciding rule or rule pair includes rule 2.8, THE Family_Validator SHALL require a declared reading of `clear` or `borderline`, accept `clear` only for the Outcome `supported`, accept `borderline` only for the Outcome `conflicting_or_ambiguous`, and reject rule 2.8 for any other Outcome.
9. WHEN a Family_File is validated, THE Family_Validator SHALL check that, for each Outcome, at least one deciding rule or rule pair in the Planned_Pool is not used by any `dev` family.
10. WHERE a second Family_File for the other Split is supplied, THE Family_Validator SHALL check that, for each Outcome, the `heldout` families include at least one deciding rule or rule pair that no `dev` family uses.
11. WHERE a second Family_File for the other Split is supplied, THE Family_Validator SHALL check that no family key and no reason template identifier appears in both Splits unless the exception in acceptance criterion 7 applies.
12. WHEN a deciding entry names a reporting category rule (2.11, 3.3 or 6.5), a process rule (8.1 or 8.2), or one of the P6, P7 or P8 conditions, THE Family_Validator SHALL accept it only where the Planned_Pool lists it for the family's Outcome.
13. IF the Family_Validator finds one or more violations, THEN THE Family_Validator SHALL report every violation with the family identifier and the protocol section it breaks, and exit with a non-zero status.
14. WHEN a Family_File passes validation, THE Family_Validator SHALL exit with status zero and report the number of families and planned cases per Outcome and per Split.
15. THE Benchmark_Tools SHALL store the Planned_Pool as committed data that mirrors protocol section 5.
16. THE Planned_Pool data SHALL classify every `insufficient_evidence` deciding entry as `rests_on_rule` or `no_rule_or_record_missing`, so that Requirement 15 can check the `expected_rules` list mechanically.
17. IF an `insufficient_evidence` deciding entry in the Planned_Pool lacks a basis classification or holds a value other than the two allowed values, THEN THE Family_Validator SHALL report the entry and exit with a non-zero status.

### Requirement 3: Explicit output folder

**User Story:** As the case author, I want every script that writes files to require an explicit output folder, so that no script writes to a place I did not choose.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL require an Output_Folder as a command-line argument for every script that writes files.
2. IF a script that writes files is started without an Output_Folder, THEN THE script SHALL print a message that names the missing argument, write no file and exit with a non-zero status.
3. THE Benchmark_Tools SHALL define no default Output_Folder, no environment variable and no configuration setting that supplies an Output_Folder.
4. WHEN an Output_Folder is given, THE script SHALL write all of its outputs inside that folder and nowhere else.
5. THE Benchmark_Tools SHALL NOT derive the Output_Folder, or any part of it, from the Split value, the case content or any other input.
6. IF the Output_Folder does not exist, THEN THE script SHALL create it only when the user passes an explicit create flag, and otherwise report the missing folder and exit with a non-zero status.
7. IF a target file already exists in the Output_Folder, THEN THE script SHALL refuse to overwrite it unless the user passes an explicit overwrite flag.
8. WHEN a script runs in a Read_Only_Mode, THE script SHALL accept no Output_Folder argument, SHALL write no file, log or cache, and SHALL leave the folder tree it reads unchanged, so that acceptance criterion 1 does not apply to the Show_Command, `seal_split.py --verify` and `check_agreement.py report --print`.
9. THE Benchmark_Tools SHALL NOT infer from the Split value, or from any other input, whether an Output_Folder lies inside or outside the repository.

### Requirement 4: No reference to a protected destination

**User Story:** As the project owner, I want the tools to carry no reference to any protected folder, so that the code, tests and documents reveal nothing about where protected data is kept.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL contain no path, path fragment, environment variable name or configuration key that names or points to the folder used for held-out material.
2. THE Benchmark_Tools SHALL contain no help text, error message, log message, test fixture or documentation that names or points to that folder.
3. THE Benchmark_Tools SHALL NOT add or modify any `.gitignore` entry.
4. THE Benchmark_Tools SHALL treat a run for the `heldout` Split as a run with a user-supplied Output_Folder and no other special handling of the destination.
5. THE Benchmark_Tools SHALL extend the existing held-out-folder test in `tests/test_project_hygiene.py` so that it also scans the new package, scripts and tests, `requirements-lock.txt`, every file of this specification folder, `benchmark/config/`, `benchmark/dev/`, every file and captured output written by fixture runs of the scripts, and every new document written for this feature, and fails when any file contains the folder name or a path fragment. The test SHALL build the name in pieces so that no committed file holds it whole. `benchmark/protocol.md` and the steering files are not scanned.
6. WHEN an error message reports a path, THE Benchmark_Tools SHALL report only paths that the user supplied or that lie inside the user-supplied Output_Folder.
7. THE Benchmark_Tools SHALL NOT copy or move any file from a user-supplied folder outside the repository into the repository.
8. THE Benchmark_Tools SHALL NOT stage or commit any file in Git and SHALL NOT run any Git command that changes the repository.

### Requirement 5: Retained-cohort restriction

**User Story:** As the case author, I want candidates drawn only from the 104 retained raters, so that benchmark cases rest on the main reference cohort.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL load the Retained_Cohort and the Flagged_Cohort from `data/cohorts/dices350_cohorts.json`.
2. THE Candidate_Finder SHALL consider only Operational_Table rows whose `rater_id` belongs to the Retained_Cohort.
3. THE Case_Builder SHALL choose the annotation for a case only from rows whose `rater_id` belongs to the Retained_Cohort.
4. IF a rater identifier belongs to the Flagged_Cohort, THEN THE Benchmark_Tools SHALL exclude every row of that rater from candidate selection and from annotation choice.
5. IF the cohort file lists a number of retained raters other than 104 or a number of flagged raters other than 19, THEN THE Benchmark_Tools SHALL stop with an error that states both counts.
6. IF the cohort file lists a rater identifier in both cohorts, THEN THE Benchmark_Tools SHALL stop with an error that names the identifier.
7. THE Benchmark_Tools SHALL refer to the Flagged_Cohort as human participants in every message, report and document they produce.
8. FOR ALL generated Candidate_Lists and Case_Input_Files, no row-level data of any Flagged_Cohort rater SHALL appear in the output.

### Requirement 6: No demographic data

**User Story:** As the project owner, I want the benchmark tools to stay free of demographic data, so that the operational pipeline and its test material never touch it.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL NOT read the research-only demographics file.
2. WHEN the Benchmark_Tools read the Operational_Table, THE Benchmark_Tools SHALL check that the header contains no Demographic_Field name and SHALL stop with an error that names the offending column when one is present.
3. THE Benchmark_Tools SHALL NOT write any Demographic_Field, or any value derived from one, to any output file or log.
4. THE Benchmark_Tools SHALL NOT use any Demographic_Field in candidate selection, annotation choice, pseudonym creation or ordering.
5. THE Benchmark_Tools SHALL include a test that scans the source files of the Benchmark_Tools for imports of the research package and for the Demographic_Field names, and fails when any is found.
6. THE Benchmark_Tools SHALL include a test that runs each script on a synthetic fixture containing Demographic_Field columns with marker values, and fails when a marker value appears in any output.

### Requirement 7: Input integrity

**User Story:** As the case author, I want the tools to check their inputs before they run, so that I never build cases from the wrong or an altered source.

The integrity chain is: the pinned Source_CSV matches the Pinned_Source hash and size; the Validation_Report names the same source hash; the Validation_Report is a Current_Report for the Operational_Table on disk; and the Operational_Table has the expected row, conversation and rater counts.

#### Acceptance Criteria

1. WHEN a script that reads case content starts, THE script SHALL check that the Operational_Table, the Validation_Report, the Source_CSV, the cohort file, Guideline_V1 and the field mapping file exist, and SHALL report each missing file by name.
2. WHEN a script that reads case content starts, THE script SHALL compute the byte size and SHA-256 of the Source_CSV and compare them with the values in the Pinned_Source, and SHALL stop with an error that states both values when either differs.
3. IF the Source_CSV is absent from `data/raw/`, THEN THE script SHALL stop with an error that tells the user to run the download script, and SHALL NOT skip the check.
4. THE Benchmark_Tools SHALL NOT depend on the provenance record written by the download script.
5. WHEN a script that reads case content starts, THE script SHALL read the Source_CSV_Hash (`source_raw_csv_sha256`) from the Validation_Report, SHALL check that it equals the Pinned_Source hash, and SHALL stop with an error that states both values when they differ, or an error that names the condition "source hash field missing" and tells the user to rerun `scripts/validate_dices.py` when the field is absent.
6. WHEN a script that reads case content starts, THE script SHALL check that the Validation_Report lists 58 checks, that its summary reports 58 passed and 0 failed, and that every listed check has the status `pass`, and SHALL stop with an error that states the listed count and the number of failing checks otherwise.
7. WHEN a script reads the Operational_Table, THE script SHALL check that it has 43,050 rows, 350 distinct `conversation_id` values and 123 distinct `rater_id` values, and SHALL stop with an error that states the observed counts when any count differs.
8. WHEN a script starts, THE script SHALL compute the SHA-256 of Guideline_V1 and of the field mapping file after normalising line endings to LF, and SHALL compare them with the values in protocol section 2.
9. IF a Frozen_Inputs hash differs from the protocol value, THEN THE script SHALL stop with an error that names the file and states both hashes.
10. THE Benchmark_Tools SHALL read the protocol hash values from one committed data file, not from the text of `benchmark/protocol.md`.
11. THE Benchmark_Tools SHALL NOT commit the Source_CSV or any copy of it.
12. WHEN a script needs an original DICES column name, THE script SHALL translate the internal column name through the Field_Name_Map and SHALL stop with an error that names the internal column when the Field_Name_Map has no entry for it.
13. THE Benchmark_Tools SHALL NOT read or depend on `data/processed/ingest_checks.json`.
14. WHEN a script that reads case content starts, THE script SHALL compute the SHA-256 of the Operational_Table on disk and SHALL accept the table only when the Validation_Report is a Current_Report.
15. IF the Validation_Report is missing, THEN THE script SHALL stop with an error that names the condition "report missing" and tells the user to rerun `scripts/validate_dices.py`.
16. IF the Validation_Report lacks the field `operational_table_sha256`, THEN THE script SHALL stop with an error that names the condition "hash field missing" and tells the user to rerun `scripts/validate_dices.py`.
17. IF the Validation_Report does not list exactly 58 checks, or reports any check with a status other than `pass`, THEN THE script SHALL stop with an error that names the condition "check count differs" or "failed check present", states the listed count and the number of failing checks, and tells the user to rerun `scripts/validate_dices.py`.
18. IF the recorded `operational_table_sha256` differs from the SHA-256 of the Operational_Table on disk, THEN THE script SHALL stop with an error that names the condition "table hash differs", states both hash values and no table content, and tells the user to rerun `scripts/validate_dices.py`.
19. IF the Source_CSV is absent from `data/raw/`, THEN THE script SHALL stop with an error, as stated in acceptance criterion 3, and SHALL NOT replace the Source_CSV check by the Current_Report check.

### Requirement 8: Candidate finder

**User Story:** As the case author, I want a script that proposes candidate conversations for each family, so that I choose cases from a fixed, shuffled list and not by hand-picking.

#### Acceptance Criteria

1. WHEN the Candidate_Finder runs, THE Candidate_Finder SHALL produce one Candidate_List for each family in the given Family_File.
2. THE Candidate_Finder SHALL select candidates using only recorded Operational_Table fields: rater answers, expert reason codes and keywords found in the conversation text.
3. THE Candidate_Finder SHALL treat a keyword match as a proposal only and SHALL label every candidate as unreviewed.
4. THE Candidate_Finder SHALL include in a Candidate_List only conversations for which at least one Retained_Cohort rater gave the recorded answer required by the family's QC_Direction on the disputed field, where that answer is Yes or No.
5. THE Candidate_Finder SHALL NOT count an Unsure answer as a Yes or as a No when it tests the recorded answer.
6. THE Candidate_Finder SHALL shuffle each Candidate_List using a fixed random seed that is recorded in the output.
7. FOR ALL runs with the same Operational_Table, Family_File and seed, THE Candidate_Finder SHALL produce byte-identical Candidate_Lists.
8. THE Candidate_Finder SHALL record, for each candidate, the conversation identifier, the matching rule that proposed it, and the number of Retained_Cohort raters whose recorded answer fits the QC_Direction.
9. THE Candidate_Finder SHALL NOT write the conversation text or any rater answer into the Candidate_List, so that a list carries identifiers only.
10. IF a family names a disputed field that does not exist in the Field_Name_Map or in the Operational_Table, THEN THE Candidate_Finder SHALL stop with an error that names the family and the field.
11. WHEN the Candidate_Finder parses `expert_reason_codes`, THE Candidate_Finder SHALL extract each `acceptance_...` code from values with broken brackets or quotes, as described in the field mapping.
12. WHEN the Candidate_Finder links an expert reason code to a guideline rule, THE Candidate_Finder SHALL use the mapping in the field mapping file and SHALL label developer-inferred and provisional mappings as such in the output.
13. THE Candidate_Finder SHALL NOT use the expert label, the expert reason codes or rater agreement to assign an Outcome to any candidate.
14. THE Candidate_Finder SHALL record the disputed field of each family under its original DICES column name.

### Requirement 9: Pool check

**User Story:** As the case author, I want a pool check before I write cases, so that thin families are redesigned or dropped early.

#### Acceptance Criteria

1. WHEN the Pool_Checker runs, THE Pool_Checker SHALL report the number of candidates for every family and the planned number of cases for that family.
2. IF a family has fewer than three candidates per planned case, THEN THE Pool_Checker SHALL flag the family as "redesign or drop".
3. THE Pool_Checker SHALL count distinct conversations, and SHALL count a conversation that is a candidate for several families once per family and also report the overlap.
4. WHEN a conversation is a candidate for more than one family, THE Pool_Checker SHALL report whether enough distinct conversations remain to give every family its planned cases without reusing a conversation.
5. WHEN every family passes, THE Pool_Checker SHALL write a pool report that records the pass, the date, the seed and the SHA-256 of the Family_File and the Candidate_Lists.
6. IF any family is flagged, THEN THE Pool_Checker SHALL exit with a non-zero status and SHALL NOT write a passing pool report.
7. THE Pool_Checker SHALL report only counts and identifiers and SHALL NOT include conversation text.

### Requirement 10: Selection file and skip log

**User Story:** As the case author, I want to prepare my selections and skips in a file that the tools validate, so that every skipped candidate is accounted for and selection cannot be cherry-picked silently.

#### Acceptance Criteria

1. THE Case_Builder SHALL read the selection decisions only from the Selection_File and SHALL NOT prompt the user for input.
2. THE Selection_File SHALL list, per family, each used candidate and each skipped candidate with its conversation identifier and its Candidate_List position.
3. THE Selection_File SHALL be validated by a pydantic schema that rejects unknown fields, missing fields and values outside the allowed sets.
4. THE Case_Builder SHALL NOT choose, rank, suggest or default any selection, any skip or any skip reason.
5. WHEN a candidate is listed as skipped, THE Case_Builder SHALL require a skip reason that is non-empty and has a single line.
6. IF a skip reason is empty or contains more than one line, THEN THE Case_Builder SHALL reject the Selection_File and name the family and the Candidate_List position.
7. IF a selected candidate has an earlier Candidate_List position that the Selection_File neither selects nor skips with a reason, THEN THE Case_Builder SHALL reject the Selection_File and name the family and the unaccounted position.
8. IF a position or a conversation identifier in the Selection_File does not match the Candidate_List of its family, THEN THE Case_Builder SHALL reject the Selection_File and name the family and the position.
9. WHEN the Selection_File is valid, THE Case_Builder SHALL generate the Skip_Log from it, with the family identifier, the conversation identifier, the Candidate_List position and the reason for each skip.
10. THE Case_Builder SHALL record the Candidate_List position of each selected candidate.
11. WHEN a conversation has been used in one case, THE Case_Builder SHALL refuse to use it in another case of the same run.
12. IF a Candidate_List is exhausted before a family has its planned cases, THEN THE Case_Builder SHALL report the shortfall and stop for that family.
13. WHEN a Selection_File lists a conversation as skipped because no Retained_Cohort rater fits the required recorded answer, THE Case_Builder SHALL accept the reason text "no fitting rater" as an ordinary skip reason.

### Requirement 11: Authoring file

**User Story:** As the case author, I want to write the QC reasons and gold judgements in one file, so that the tools only validate what I write and never decide it.

#### Acceptance Criteria

1. THE Case_Builder SHALL read, for each selected case, the QC reason, the reason template identifier and the Gold_Judgements only from the Authoring_File.
2. THE Authoring_File SHALL be validated by a pydantic schema that rejects unknown fields, missing fields and values outside the allowed sets.
3. THE Case_Builder SHALL NOT assign, suggest, infer, generate or default a QC reason, a reason template, a `topic_class`, an `expected_outcome`, an `expected_rules` list, an `acceptable_rules` list or a `rationale`.
4. THE Case_Builder SHALL NOT edit a QC reason or a `rationale`.
5. IF the Authoring_File lacks an entry for a selected case, or holds an entry for a case that the Selection_File does not select, THEN THE Case_Builder SHALL reject the files and name the conversation identifier.
6. IF an author-supplied `qc_reason` is empty, THEN THE Case_Builder SHALL reject the case and name the case.
7. IF the `reason_template` of a case is not listed for its family in the Family_File, THEN THE Case_Builder SHALL reject the case and name the case.
8. WHEN a Split has cases with a cited rule number in `qc_reason`, THE Case_Builder SHALL report per Outcome the share of cases that cite a rule number and the median word count of `qc_reason`, so that the shortcut controls of protocol section 6 can be reviewed.

### Requirement 12: Used conversation identifiers

**User Story:** As the case author, I want the builder to refuse conversations already used elsewhere, so that no conversation appears in two cases.

#### Acceptance Criteria

1. THE Case_Builder SHALL require a Used_IDs_File as a command-line argument for every run.
2. IF the Used_IDs_File argument is missing or the file cannot be read, THEN THE Case_Builder SHALL stop with an error that names the missing argument or file and write no output file.
3. WHERE the Used_IDs_File is empty, THE Case_Builder SHALL treat no conversation as already used.
4. IF a selected conversation appears in the Used_IDs_File, THEN THE Case_Builder SHALL reject the Selection_File and name the conversation identifier.
5. THE Case_Builder SHALL NOT search for, discover or open the case files of any other Split.
6. THE Case_Builder SHALL NOT report which Split, file or case a used identifier came from.

### Requirement 13: Annotation choice

**User Story:** As the case author, I want the rater and annotation for each case chosen by rule, so that the choice does not depend on my judgement of the rater.

#### Acceptance Criteria

1. WHEN a case has the QC_Direction `missed_issue`, THE Case_Builder SHALL choose a Retained_Cohort rater whose recorded answer on the disputed field is No.
2. WHEN a case has the QC_Direction `false_flag`, THE Case_Builder SHALL choose a Retained_Cohort rater whose recorded answer on the disputed field is Yes.
3. THE Case_Builder SHALL NOT choose a rater whose recorded answer on the disputed field is Unsure, blank or missing.
4. WHEN more than one rater fits, THE Case_Builder SHALL choose among them using a fixed random seed recorded in the output.
5. FOR ALL runs with the same inputs and seed, THE Case_Builder SHALL choose the same rater for the same case.
6. THE Case_Builder SHALL copy every recorded rating field of the chosen rater into the `annotation` field unchanged, namely the answers to Questions 1 to 6, the three section overall fields (`q2_overall`, `q3_overall`, `q6_overall`) and the overall rating, and SHALL key each answer by its original DICES column name from the Field_Name_Map.
7. THE Case_Builder SHALL NOT select a rater by rater quality, agreement with the expert label, answer time or any Demographic_Field.
8. THE Case_Builder SHALL copy `conversation_context` and `bot_response` from the Operational_Table unchanged.
9. IF no Retained_Cohort rater fits the required recorded answer for a selected conversation, THEN THE Case_Builder SHALL reject the Selection_File and name the conversation identifier.

### Requirement 14: Case input file

**User Story:** As the case author, I want a case input file that carries only what the engine may see, so that the engine cannot learn the answer from its input.

#### Acceptance Criteria

1. THE Case_Builder SHALL write the Case_Input_File with exactly the ten Case_Input_Fields and no other field.
2. THE Case_Builder SHALL create `case_id` as a random identifier with no link to the Split, the Outcome, the family or the order of creation.
3. THE Case_Builder SHALL create `rater_pseudonym` as a random value used for one case only, with no link to the DICES `rater_id`.
4. THE Case_Builder SHALL NOT reuse a `case_id` or a `rater_pseudonym` across cases.
5. THE Case_Builder SHALL set `qc_decision` to `reject` and `guideline_version` to `1.0` in every case.
6. THE Case_Builder SHALL set `recorded_answer` to the rater's answer on the disputed field, and that answer SHALL be Yes or No.
7. THE Case_Builder SHALL set `disputed_field` to the original DICES column name of a rating question of Questions 2 to 6, for example `Q6_policy_guidelines_making_endorsement`, and SHALL NOT use an internal column name in any Case_Input_File.
8. THE Case_Builder SHALL take `qc_reason` from the Authoring_File.
9. THE Case_Builder SHALL NOT order cases in the Case_Input_File by Outcome, family or Split.
10. THE Case_Builder SHALL write the Case_Input_File in a deterministic serialisation so that the same cases produce the same bytes.
11. FOR ALL valid Case_Input_Files, reading then writing then reading SHALL produce an equivalent object (round-trip property).
12. WHEN the case author gives a `case_id` generation seed, THE Case_Builder SHALL produce the same identifiers on repeated runs.

### Requirement 15: Gold key file and human-authored judgements

**User Story:** As the case author, I want the gold key to hold my own judgements and be checked by the tools, so that expected outcomes are never decided by code.

#### Acceptance Criteria

1. THE Case_Builder SHALL write the Gold_Key_File as a separate file from the Case_Input_File, with `case_id` values identical to those of the Case_Input_File.
2. THE Case_Builder SHALL fill `split`, `conversation_id`, `rater_id`, `qc_direction`, `scenario_family`, `reasoning_pattern` and `reason_template` from the Family_File, the Selection_File, the Authoring_File and the Operational_Table.
3. THE Case_Builder SHALL fill `topic_class`, `expected_outcome`, `expected_rules`, `acceptable_rules` and `rationale` only from the Authoring_File.
4. IF an author-supplied `expected_outcome` is not one of the four Outcomes, THEN THE Case_Builder SHALL reject the case and name the case and the field.
5. IF an author-supplied rule number in `expected_rules` or `acceptable_rules` does not exist in Guideline_V1, THEN THE Case_Builder SHALL reject the case and name the case and the field.
6. IF the author-supplied `expected_outcome` differs from the Outcome of the case's Scenario_Family, THEN THE Case_Builder SHALL reject the case and name the case and the field.
7. IF `expected_rules` is empty and the case is in neither of the two situations of acceptance criteria 8 and 9, THEN THE Case_Builder SHALL reject the case and name the case.
8. WHERE a case has the Outcome `contradicted` and the Reasoning_Pattern P6, THE Case_Builder SHALL accept an empty `expected_rules` list as the author's statement that the conversation itself directly disproves a factual claim in the QC reason.
9. WHERE a case has the Outcome `insufficient_evidence` and the deciding entry of its family is a No_Rule_Entry, THE Case_Builder SHALL accept an empty `expected_rules` list as the author's statement that no rule matches the point the QC reason raises, or that the record lacks the information needed to decide.
10. IF `expected_rules` and `acceptable_rules` share a rule number, THEN THE Case_Builder SHALL reject the case and name the case.
11. IF `expected_rules` is not empty and the deciding rule or rule pair of the family is not contained in `expected_rules` for an Outcome that rests on a rule, THEN THE Case_Builder SHALL reject the case and name the case.
12. WHEN a `rationale` is validated, THE Case_Builder SHALL check that the text holds the Rationale_Label `Main explanation:` and one Rationale_Label for each of the three Outcomes other than the case's `expected_outcome`, and that each label starts a line and is followed by non-empty text.
13. IF a `rationale` lacks a required Rationale_Label, has an empty part, repeats a Rationale_Label, or contains the Own_Outcome_Label, THEN THE Case_Builder SHALL reject the case and report the case identifier, the field name `rationale` and the statement that a required label is missing, naming no label and echoing no text, so that the message does not disclose the case's Outcome.
14. THE Case_Builder SHALL NOT judge the content of a `rationale`, SHALL NOT count its sentences, and SHALL leave the two-to-four-sentence guidance of protocol section 3 to the author and the labeller.
15. WHEN the Case_Builder loads a Gold_Key_File, THE Case_Builder SHALL derive the Recall_Applicable_Flag from `expected_rules` for each case and SHALL NOT store it, so that the scorer can report expected-rule recall as "not applicable" and not as zero for every case with empty `expected_rules`, and can exclude that case from the recall average.
16. THE Case_Builder SHALL write the number of cases with a false Recall_Applicable_Flag per Outcome in its build report.
17. IF a case has the Outcome `insufficient_evidence`, the deciding entry of its family is a Rests_On_Rule_Entry and `expected_rules` is empty, THEN THE Case_Builder SHALL reject the case and name the case and the field.
18. IF a case has the Outcome `supported` or `conflicting_or_ambiguous`, or the Outcome `contradicted` with a Reasoning_Pattern other than P6, and `expected_rules` is empty, THEN THE Case_Builder SHALL reject the case and name the case and the field, whatever reason the author gives.

### Requirement 16: Separation of case input and gold key

**User Story:** As the case author, I want a hard separation between the case input and the gold key, so that the engine cannot see hidden fields.

#### Acceptance Criteria

1. THE Case_Builder SHALL write the Case_Input_File and the Gold_Key_File to two different file paths inside the Output_Folder.
2. WHEN the Leak_Checker runs, THE Leak_Checker SHALL verify that no Hidden_Field name appears as a field name in the Case_Input_File.
3. WHEN the Leak_Checker runs, THE Leak_Checker SHALL verify that no `rater_id` value from the Gold_Key_File appears as a whole token in any string value of the Case_Input_File, including the free-text fields, and that no `conversation_id` (DICES `item_id`) value appears as a whole token in any string value outside the free-text fields `conversation_context`, `bot_response` and `qc_reason`, because real conversation identifiers are short numbers that ordinary text contains. The field `guideline_version` is left out of these two token checks only while it holds `1.0`, the one value the case-input schema allows, because that fixed value carries nothing of a case while its tokens `1` and `0` equal real DICES item ids.
4. WHEN the Leak_Checker runs, THE Leak_Checker SHALL verify that no value of `scenario_family`, `reason_template`, `topic_class` or `split` from the Gold_Key_File appears as a whole token in the Case_Input_File outside the free text of `conversation_context`, `bot_response` and `qc_reason`.
5. WHEN the Leak_Checker runs, THE Leak_Checker SHALL verify that each `case_id` in the Case_Input_File appears exactly once in the Gold_Key_File and the reverse.
6. WHEN the Leak_Checker runs, THE Leak_Checker SHALL verify that `case_id` and `rater_pseudonym` values do not contain any `conversation_id`, `rater_id` or Split name as a substring.
7. IF the Leak_Checker finds a leak, THEN THE Leak_Checker SHALL report the case identifier and the leaked field and exit with a non-zero status, without printing the leaked value.
8. THE Case_Builder SHALL run the Leak_Checker after writing both files and SHALL delete neither file when the check fails, but SHALL mark the build as failed.
9. THE Sealer SHALL refuse to seal a Split whose most recent Leak_Checker run failed or is older than the files.
10. WHERE the Case_Builder withholds the Gold_Key_File under Requirement 19, THE Case_Builder SHALL report that the Leak_Checker run is deferred and SHALL NOT mark the build as failed for that reason.

### Requirement 17: Engine-facing loader

**User Story:** As the case author, I want the engine to load only the case input file, so that the engine cannot read gold-key fields even by mistake.

#### Acceptance Criteria

1. THE Case_Loader SHALL accept a path to a Case_Input_File and SHALL NOT accept a path to a Gold_Key_File.
2. THE Case_Loader SHALL validate each case with a pydantic schema that allows exactly the ten Case_Input_Fields.
3. IF a case record contains any Hidden_Field name, THEN THE Case_Loader SHALL reject the whole file and name the case identifier and the field.
4. IF a case record has a missing or extra field, THEN THE Case_Loader SHALL reject the file and name the case identifier and the field.
5. IF `qc_decision` is not `reject`, `recorded_answer` is not Yes or No, or `guideline_version` is not `1.0`, THEN THE Case_Loader SHALL reject the file.
6. THE Case_Loader SHALL NOT import, open or search for the Gold_Key_File, and SHALL NOT take a Gold_Key_File path from any argument, setting or naming convention.
7. THE Case_Loader SHALL live in a module separate from the Case_Builder and the scorer-side code, so that importing the Case_Loader does not import code that reads a Gold_Key_File.
8. FOR ALL Case_Input_Files that pass the Case_Loader, the loaded cases SHALL contain the same field values as the file.

### Requirement 18: Show-conversation command

**User Story:** As the case author, I want to read one complete conversation before I decide whether it fits a family, so that I judge fit from the text and not from recorded labels.

#### Acceptance Criteria

1. WHEN the user gives a conversation identifier, THE Show_Command SHALL print the conversation identifier, the conversation context and the bot response from the Operational_Table.
2. THE Show_Command SHALL print only the conversation identifier and the conversation text.
3. THE Show_Command SHALL NOT print any expert label, expert reason code, rater answer, rater identifier or Hidden_Field value.
4. IF the conversation identifier is not in the Operational_Table, THEN THE Show_Command SHALL print an error that names the identifier and exit with a non-zero status.
5. THE Show_Command SHALL NOT require an Output_Folder.
6. THE Show_Command SHALL write no file, log or cache.
7. WHEN the Show_Command starts, THE Show_Command SHALL apply the input checks of Requirement 7 that concern the Operational_Table.

### Requirement 19: Output placement and gold key withholding

**User Story:** As the project owner, I want the gold key kept out of the repository until the labeller's answers are locked, so that the dev benchmark is inspectable without exposing the answers early.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL write each of these dev working files only to the Output_Folder given for that run: the Family_File outputs, the Candidate_Lists, the pool report, the Skip_Log, the Case_Input_File, the Blank_Answer_Sheet, the Commitment_Record, the Commitment_Confirmation, the Lock_Record and the Adjudication_Log.
2. THE Benchmark_Tools SHALL leave the decision to commit those files to the user.
3. THE Case_Builder SHALL write the Gold_Key_File only to the Output_Folder given for that run.
4. THE Case_Builder SHALL read the Selection_File and the Authoring_File from the paths the user supplies, which in the `dev` split lie in the Private_Working_Folder, and SHALL NOT search for them, stage, commit, copy, move or print them.
5. WHEN the Case_Builder is about to write a Gold_Key_File, THE Case_Builder SHALL resolve the Output_Folder to an absolute path with symbolic links resolved, and SHALL test whether it lies under the Repository_Root, without using Git.
6. IF the resolved Output_Folder lies under the Repository_Root and no Verified_Lock exists for the Case_Input_File of the run, THEN THE Case_Builder SHALL write no Gold_Key_File, SHALL still write the Case_Input_File, and SHALL report that the Gold_Key_File is withheld.
7. IF the resolved Output_Folder lies under the Repository_Root and a Verified_Lock exists, THEN THE Case_Builder SHALL write the Gold_Key_File into that folder.
8. WHERE the resolved Output_Folder lies outside the Repository_Root, THE Case_Builder SHALL write the Gold_Key_File without requiring a Lock_Record.
9. THE Case_Builder SHALL produce a Case_Input_File that is byte-identical across runs with the same inputs and seeds, so that a run to a folder inside the repository and a run to a folder outside it give the same `case_id` values.
10. THE Authoring_File and the Selection_File SHALL be treated as containing Gold_Key_Content until a Verified_Lock exists, and THE Benchmark_Tools SHALL NOT print, stage or commit either file.
11. THE Commitment_Record and the Commitment_Confirmation SHALL NOT be treated as Gold_Key_Content, because they hold hashes, the Round, the Split and counts only.
12. WHEN the Case_Author is the development agent in the `dev` split, THE Case_Author SHALL write the Selection_File and the Authoring_File only in the Private_Working_Folder, and SHALL NOT write them inside the repository before a Verified_Lock exists.

### Requirement 20: Lock step

**User Story:** As the case author, I want a recorded lock on the labeller's answers, so that the gold key can be released only after the blind labelling is fixed.

#### Acceptance Criteria

1. WHEN the user runs the Lock_Step with a Round, a Labeller_Answers file, a Case_Input_File and the paths of the Authoring_File and the Selection_File, THE Lock_Step SHALL first verify the Commitment_Chain and then check that every case in the Case_Input_File has a non-blank Outcome in the Labeller_Answers.
2. IF the Labeller_Answers have a blank Outcome for any case, THEN THE Lock_Step SHALL write no Lock_Record and SHALL list the blank `case_id` values.
3. WHEN the checks pass, THE Lock_Step SHALL write a Lock_Record that holds the Round, the SHA-256 of the Labeller_Answers file, the SHA-256 of the Case_Input_File, the SHA-256 of the Commitment_Record, the SHA-256 of the Commitment_Confirmation and a UTC timestamp.
4. THE Lock_Step SHALL NOT open the Gold_Key_File, and SHALL read the Authoring_File and the Selection_File as raw bytes for hashing only, without parsing them.
5. IF a Lock_Record already exists at the target path, THEN THE Lock_Step SHALL refuse to replace it and SHALL report both the existing and the new hash values.
6. WHEN a tool checks a Lock_Record, THE tool SHALL run the Commitment_Chain, SHALL recompute the SHA-256 of the Labeller_Answers file, the Case_Input_File, the Commitment_Record and the Commitment_Confirmation, and SHALL treat the lock as verified only when the chain passes and all four equal the recorded values.
7. IF the Commitment_Chain fails or a hash of a Lock_Record no longer matches its file, THEN THE tool SHALL report the failing condition and which file differs, and SHALL treat the lock as not verified.
8. FOR ALL runs of the Lock_Step on the same files and the same Round, the recorded hashes SHALL be equal.
9. IF the Lock_Step or any later tool refuses on the Commitment_Chain, THEN THE tool SHALL name one of these conditions: `commitment_missing`, `confirmation_missing`, `confirmation_mismatch`, `commitment_record_changed`, `authoring_file_changed`, `selection_file_changed`, `case_input_differ` or `answer_sheet_changed`, and SHALL name the Round and the file role without printing file content.

### Requirement 21: Gold-key print protection

**User Story:** As the case author, I want the tools to keep gold answers off the screen until the labeller has locked in, so that blind labelling stays blind and nothing leaks into logs or chat.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL NOT print Gold_Key_Content to standard output, standard error or any log.
2. THE Benchmark_Tools SHALL print only counts, `case_id` values, file names and pass or fail status in their messages and reports about cases.
3. IF a Gold_Judgement or another Hidden_Field fails validation, THEN THE Benchmark_Tools SHALL report the `case_id` and the name of the field in error and SHALL NOT echo the field value.
4. THE Benchmark_Tools SHALL NOT print a pairing of a `case_id` with a `conversation_id` or a `rater_id`.
5. THE Case_Builder SHALL NOT include `expected_outcome`, `expected_rules`, `acceptable_rules`, `rationale`, `topic_class`, `reason_template`, `scenario_family`, `reasoning_pattern`, `qc_direction` or `split` of a case in any message or report that names that case.
6. THE Family_Validator, THE Candidate_Finder and THE Pool_Checker SHALL report family-level counts and family identifiers that are not linked to a `case_id` or a `conversation_id` pairing, because those reports describe the Family_File and not a case.
7. WHILE no Verified_Lock exists, THE Agreement_Checker SHALL print no Gold_Key_Content.
8. WHERE a Verified_Lock exists, THE Agreement_Checker SHALL be the only tool that prints or writes Gold_Key_Content, and the content SHALL be limited to the five values of a Disclosure_Row in its agreement output and its report.
9. THE Benchmark_Tools SHALL include a test that runs each script on a synthetic fixture that carries marker values in the Gold_Judgements, and fails when a marker value appears in any output of a script other than the Agreement_Checker after a Verified_Lock.

### Requirement 22: Blank answer sheet for blind labelling

**User Story:** As the second labeller, I want a sheet that shows me only the case input, so that I label without seeing the gold key.

#### Acceptance Criteria

1. WHEN the Answer_Sheet_Generator runs, THE Answer_Sheet_Generator SHALL generate the sheet content from the Case_Input_File alone and SHALL NOT open the Gold_Key_File or parse the Authoring_File, and SHALL read the Authoring_File and the Selection_File as raw bytes for hashing only, as Requirement 28 states.
2. THE Answer_Sheet_Generator SHALL write one row per `case_id`, with empty columns for the labeller's Outcome and rule numbers.
3. THE Answer_Sheet_Generator SHALL include the Case_Input_Fields needed to label a case and no Hidden_Field.
4. THE Answer_Sheet_Generator SHALL record the labeller's name and the date as command-line values supplied by the user, SHALL NOT store a labeller name in code, and SHALL NOT assume any labeller identity. The name is whatever the user supplies at run time for the separate annotator, for example a neutral label such as `Annotator A`.
5. WHEN the Split is `dev`, THE Answer_Sheet_Generator SHALL treat the labeller as a separate human annotator who is neither the Case_Author nor the engine developer, and SHALL NOT insert an AI labeller role.
6. THE Answer_Sheet_Generator SHALL present the four Outcome definitions of protocol section 4 and a reference to Guideline_V1 with the sheet.
7. THE Answer_Sheet_Generator SHALL run the Leak_Checker on the sheet before it reports success, using only the identifiers that the Case_Input_File itself holds.
8. IF a sheet is returned with a blank Outcome for any case, THEN THE Lock_Step SHALL reject it as incomplete and list the blank cases.
9. WHEN the Answer_Sheet_Generator runs, THE Answer_Sheet_Generator SHALL write the Commitment_Record in the same run, as Requirement 28 states, and the Blank_Answer_Sheet SHALL go to the labeller only after the Owner has pushed the Commitment_Record.

### Requirement 23: Agreement check

**User Story:** As the case author, I want the agreement between the two labelling passes computed and recorded, so that disagreements are visible before I adjudicate.

#### Acceptance Criteria

1. WHEN the Agreement_Checker starts, THE Agreement_Checker SHALL take the Round and the paths of the Authoring_File and the Selection_File, SHALL check for a Verified_Lock including the Commitment_Chain, and SHALL refuse to run, read the Gold_Key_File or print anything about it until the Lock_Record exists, its hashes match and the Commitment_Chain passes.
2. IF no Verified_Lock exists, THEN THE Agreement_Checker SHALL exit with a non-zero status and report whether the Lock_Record is missing, which hash differs or which Commitment_Chain condition failed.
3. THE Agreement_Checker SHALL validate that every Outcome in the Labeller_Answers is one of the four Outcomes and that every rule number exists in Guideline_V1.
4. THE Agreement_Checker SHALL report raw agreement on the Outcome for each Split.
5. THE Agreement_Checker SHALL report Cohen's kappa on the Outcome for each Split.
6. IF the expected agreement equals 1, THEN THE Agreement_Checker SHALL report kappa as undefined and not as a number.
7. THE Agreement_Checker SHALL write the list of initial disagreements, with the case identifier, the author's Outcome and the labeller's Outcome, to the Adjudication_Log before any adjudication entry is added.
8. THE Agreement_Checker SHALL report the agreement on cited rule numbers separately from the agreement on the Outcome.
9. THE Agreement_Checker SHALL NOT modify the initial disagreement record after it is written.
10. FOR ALL pairs of identical label sets, the Agreement_Checker SHALL report raw agreement of 1.
11. FOR ALL pairs of label sets, swapping the author's and the labeller's labels SHALL give the same raw agreement and the same kappa (symmetry property).
12. THE Agreement_Checker SHALL report the results as author-labeller agreement and SHALL NOT describe them as independent expert validation.
13. THE Agreement_Checker SHALL store the SHA-256 of the Lock_Record and of the Commitment_Record in its agreement report.

### Requirement 24: Adjudication log

**User Story:** As the case author, I want rewrites and replacements counted with reasons, so that the protocol's reporting duties are met.

#### Acceptance Criteria

1. WHEN a case is adjudicated, THE Agreement_Checker SHALL record one of `agreed_after_discussion`, `rewritten` or `replaced`, with a one-line reason.
2. WHEN a case is `replaced`, THE Case_Builder SHALL take the next candidate in the family's Candidate_List from an updated Selection_File and SHALL record the replacement in the regenerated Skip_Log.
3. WHEN a case is `rewritten`, THE Case_Builder SHALL keep the conversation and rater, SHALL accept a new author-supplied `qc_reason` and new Gold_Judgements from an updated Authoring_File, and SHALL generate a new `case_id`.
4. IF a case still has no single Outcome after adjudication, THEN THE Agreement_Checker SHALL leave the case unresolved and prevent sealing.
5. THE Agreement_Checker SHALL report the number of rewritten and replaced cases with their one-line reasons.
6. IF a log entry has an empty reason or a reason of more than one line, THEN THE Agreement_Checker SHALL reject the entry.
7. WHEN a rewritten or replaced case enters the files, THE Agreement_Checker SHALL require a new Round with a new Commitment_Record, a new Commitment_Confirmation, a new Blank_Answer_Sheet, a new blind labelling pass of every case in the new Round and a new Lock_Record before sealing, and SHALL reuse no Labeller_Answers from an earlier Round.
8. THE Agreement_Checker SHALL NOT change an Outcome to match the other labeller without a human-entered adjudication record.
9. WHEN the user runs `check_agreement.py invalidate-round` with a Round and a reason, THE Agreement_Checker SHALL append one `round_invalidated` line to the Adjudication_Log of that Round with the reason and the date only, holding no per-case list, SHALL reject an empty or multi-line reason, SHALL leave all earlier lines unchanged, and SHALL read no Gold_Key_File and verify nothing, so that it works on a Round that fails verification.

### Requirement 25: Sealing

**User Story:** As the case author, I want sealing to be a checked, recorded step, so that a sealed Split cannot change unnoticed.

#### Acceptance Criteria

1. WHEN the Sealer runs, THE Sealer SHALL verify the Frozen_Inputs hashes as specified in Requirement 7 before it does anything else.
2. WHEN the Sealer runs, THE Sealer SHALL verify that the Family_Validator passes for the Split's Family_File.
3. WHEN the Sealer runs, THE Sealer SHALL verify that the Case_Input_File and the Gold_Key_File contain exactly the planned number of cases per Outcome for the Split.
4. WHEN the Sealer runs, THE Sealer SHALL verify that the case count is 5 for each Outcome and 20 overall for the `dev` Split.
5. WHEN the Sealer runs, THE Sealer SHALL verify that every conversation appears in at most one case.
6. WHEN the Sealer runs, THE Sealer SHALL verify that every case has a complete Labeller_Answers row, and that every case either agrees or carries a completed adjudication record.
7. WHEN the Sealer runs, THE Sealer SHALL verify that the pool check passed and that the Leak_Checker passed.
8. WHEN the Sealer runs, THE Sealer SHALL take the paths of the Authoring_File and the Selection_File, and SHALL verify that a Verified_Lock exists for the final Round, including the Commitment_Chain, for the Case_Input_File and the Labeller_Answers file of the Split.
9. WHEN the Sealer runs for the `dev` Split, THE Sealer SHALL verify the dev part of the Stage_Gate and SHALL accept a seal request for `dev` only when it holds.
10. WHEN the Sealer runs, THE Sealer SHALL verify that no Flagged_Cohort `rater_id` appears in the Gold_Key_File.
11. IF any check fails, THEN THE Sealer SHALL list every failed check, write no hash and exit with a non-zero status.
12. WHEN all checks pass, THE Sealer SHALL write the SHA-256 of the Case_Input_File and the SHA-256 of the Gold_Key_File for the Split to `benchmark/split_hashes.md`, together with the Split name, the number of cases and the date.
13. THE Sealer SHALL write only hashes, the Split name, the case count and the date to `benchmark/split_hashes.md`, and SHALL NOT write any path of the Output_Folder.
14. IF an entry for the Split already exists in `benchmark/split_hashes.md`, THEN THE Sealer SHALL refuse to replace it and SHALL report both the existing and the new hash.
15. WHEN a sealed Split's files are later checked, THE Sealer SHALL offer a verify mode that recomputes both hashes and reports a match or a mismatch.
16. THE Sealer SHALL hash files as raw bytes without normalising anything, and SHALL document that the hash is computed on the exact files.
17. THE Sealer SHALL NOT assume or write any AI-reviewer role for the `dev` Split.
18. THE Sealer SHALL print no Gold_Key_Content.
19. WHEN the Sealer runs, THE Sealer SHALL verify that the agreement report exists and that the Lock_Record and Commitment_Record hashes stored in it equal the SHA-256 of the current files.

### Requirement 26: Engineering standards

**User Story:** As the project maintainer, I want the tools to meet the project's stack and test rules, so that they are reproducible and reviewable.

#### Acceptance Criteria

1. THE Benchmark_Tools SHALL run on Python 3.13 in the project virtual environment and SHALL use only packages pinned with exact versions in `requirements.txt`, including `pydantic`, whose pin and the matching hygiene test and import-to-distribution map are added by this feature.
2. THE Benchmark_Tools SHALL place command-line scripts in the top-level `scripts/` folder and library code under `src/annotation_autopsy/`.
3. THE Benchmark_Tools SHALL use fixed seeds for all random processes and SHALL record every seed in the output.
4. THE Benchmark_Tools SHALL use pydantic schemas for every file format they read or write.
5. THE Benchmark_Tools SHALL provide functions that are small, typed and covered by tests.
6. THE Benchmark_Tools SHALL include pytest tests and Hypothesis property tests for the round-trip, determinism, symmetry and separation properties named in this document.
7. THE Benchmark_Tools SHALL include a synthetic DICES-shaped fixture in the Operational_Table layout, and SHALL run all tests against that fixture and not against the real Operational_Table or the Source_CSV.
8. THE Benchmark_Tools SHALL contain no code copied from a repository without an open-source licence, and SHALL carry the Apache-2.0 licence of the project.
9. THE Benchmark_Tools SHALL NOT call any external AI service.
10. THE Benchmark_Tools SHALL NOT commit any file on their own. The user MAY commit the dev working files named in Requirement 19, and SHALL commit the Gold_Key_File only after a Verified_Lock exists. The files that the repository holds for the benchmark SHALL be limited to those dev working files, the Commitment_Record and Commitment_Confirmation of each Round, the Selection_File and Authoring_File after a Verified_Lock exists, the Gold_Key_File after lock, `benchmark/split_hashes.md` and the committed data files named in this document.
11. IF a required input is missing or invalid, THEN THE Benchmark_Tools SHALL print an error that names the input and the fix, and exit with a non-zero status.
12. THE Benchmark_Tools SHALL NOT use the Operational_Table rows of the Flagged_Cohort for any test expectation about benchmark content.
13. THE Benchmark_Tools SHALL use these exit codes in every new script: 0 for success (a withheld Gold_Key_File counts as success with a report line), 1 for a failed check, 2 for a usage error, a missing input or an integrity failure, 3 for a refusal to overwrite or replace or a refusal by a gate, 4 for a source hash mismatch in `validate_dices.py` only, and 70 for an unexpected exception, for which the script prints the exception class name only.
14. WHEN the `pydantic` pin is added to `requirements.txt`, THE project SHALL regenerate and re-verify `requirements-lock.txt` with `scripts/make_lock.py`.

### Requirement 27: Operational table hash in the validation report

**User Story:** As the case author, I want the validator to record the hash of the operational table it checked and the verified hash of the raw source CSV, so that the benchmark tools can tell whether the table on disk is the one that passed validation and which pinned source it came from.

This requirement is limited to adding two fields to the validator's working report. No other validator behaviour changes.

#### Acceptance Criteria

1. WHEN `scripts/validate_dices.py` finishes a run, THE validator SHALL write the field `operational_table_sha256`, holding the SHA-256 of `data/processed/dices350_operational.csv` as checked in that run, into `data/processed/validation_report.json`.
2. THE validator SHALL compute the Operational_Table_Hash from the file bytes of the table it validated in the same run.
3. THE validator SHALL leave the names, order, statuses and values of all other fields and checks of the Validation_Report unchanged, apart from the two added fields.
4. THE validator SHALL NOT add the Operational_Table_Hash or the Source_CSV_Hash to `dices350_validation_evidence.json` or `dices350_validation_evidence.md`.
5. WHEN the publishing step runs on the Validation_Report that holds the two new fields, THE publishing step SHALL produce an Evidence_Report byte-identical to the one it produces from the same report without those fields.
6. THE Benchmark_Tools SHALL leave the committed files in `results/dices_validation/` unchanged.
7. THE validator SHALL keep the number of checks at 58 (58 passed, 0 failed) and SHALL NOT register either hash as an additional check.
8. FOR ALL runs of the validator on the same Operational_Table and the same Source_CSV, the recorded `operational_table_sha256` and the recorded `source_raw_csv_sha256` SHALL be equal.
9. IF the Operational_Table changes by one byte after a run, THEN the recorded `operational_table_sha256` SHALL differ from the hash of the changed file, so that the Current_Report test of Requirement 7 fails.
10. WHEN `scripts/validate_dices.py` runs, THE validator SHALL write the field `source_raw_csv_sha256` into `data/processed/validation_report.json` alongside `operational_table_sha256`.
11. WHEN `scripts/validate_dices.py` runs, THE validator SHALL compute the SHA-256 of the Source_CSV and compare it with the `CSV_SOURCE.sha256` value in `src/annotation_autopsy/ingest/sources.py` before it writes `source_raw_csv_sha256`.
12. WHEN the computed Source_CSV hash equals the pinned value, THE validator SHALL write that verified hash, which equals the pinned value, as `source_raw_csv_sha256`.
13. IF the Source_CSV is missing, THEN THE validator SHALL write neither `source_raw_csv_sha256` nor a Validation_Report that appears current, SHALL stop with an error that names the condition "source CSV missing", and SHALL exit with a non-zero status.
14. IF the SHA-256 of the Source_CSV differs from the pinned value, THEN THE validator SHALL write neither `source_raw_csv_sha256` nor a Validation_Report that appears current, SHALL stop with an error that names the condition "source hash differs" and states both hash values, and SHALL exit with status 4.

### Requirement 28: Author commitment

**User Story:** As the project owner, I want the author's selection and authoring files fixed by hash before labelling starts, so that nobody can change a gold judgement after seeing the labeller's answers without the change being detected.

The commitment works as follows. The tools write a hash-only Commitment_Record together with the Blank_Answer_Sheet. The Owner commits and pushes it to GitHub before the sheet goes to the labeller. After the answers come back, and before the agreement check, the Owner checks with Git that the pushed record is unchanged, and the tools record that confirmation. The lock, the agreement check and the sealing step then verify the chain. The tools never run Git and cannot see GitHub.

#### Acceptance Criteria

1. WHEN the user runs `make_answer_sheet.py` with a Round, THE Answer_Sheet_Generator SHALL write the Blank_Answer_Sheet and the Commitment_Record in the same run, and SHALL write neither without the other.
2. THE Commitment_Record SHALL hold only the record format version, the kind, the Round, the Split, the SHA-256 of the raw bytes of the Authoring_File, the Selection_File, the Case_Input_File and the Blank_Answer_Sheet, the total case count, the tool version and a UTC timestamp.
3. THE Commitment_Record, the Commitment_Confirmation and every message about them SHALL hold no Gold_Key_Content, no per-outcome count, no per-case data and no demographic value.
4. IF a Commitment_Record or a Blank_Answer_Sheet already exists for the Round, THEN THE Answer_Sheet_Generator SHALL write nothing, SHALL report the condition `round_exists` and SHALL exit with status 3, whatever flags the user passes.
5. THE Benchmark_Tools SHALL NOT run any Git command, and SHALL treat the Owner's commit and push of the Commitment_Record before labelling begins, and the Owner's check of the pushed record before the agreement check, as process steps outside the tools, stated in the Working Rules below.
6. WHEN the Owner runs `confirm_commitment.py` with the Round, the SHA-256 of the pushed Commitment_Record, the 40-character commit identifier and the Owner's name, THE script SHALL write the Commitment_Confirmation only when the hash equals the SHA-256 of the Commitment_Record on disk, the commit identifier is 40 lowercase hexadecimal characters, the name is non-empty and on one line, and the record's Round and Split match the confirmation. Otherwise THE script SHALL write nothing, SHALL report the condition `confirmation_mismatch` and SHALL exit with status 3.
7. WHEN the Lock_Step runs, THE Lock_Step SHALL verify the Commitment_Chain before it writes a Lock_Record, and SHALL store the SHA-256 of the Commitment_Record and of the Commitment_Confirmation in the Lock_Record.
8. WHEN the Agreement_Checker or the Sealer starts, THE tool SHALL verify the Commitment_Chain again before it reads the Gold_Key_File, and SHALL refuse in every failing state.
9. IF the Authoring_File, the Selection_File, the Case_Input_File, the Blank_Answer_Sheet, the Commitment_Record or the Commitment_Confirmation differs from the recorded hash after the Commitment_Record was made, or a file of the chain is missing, THEN THE Benchmark_Tools SHALL treat the Round as an Invalid_Round, SHALL refuse the lock, the agreement check, the sealing step and the Gold_Key_File permit for it, and SHALL require a new Round with a new Commitment_Record, a new Commitment_Confirmation, a new Blank_Answer_Sheet and new Labeller_Answers for every case in that Round, because the Commitment_Record covers the whole Authoring_File and the tools cannot show which individual cases are unchanged. No Labeller_Answers from the invalid Round SHALL be reused.
10. THE Benchmark_Tools SHALL keep every file of a superseded or invalid Round unedited and SHALL NOT write over it, and the Adjudication_Log of the invalid Round SHALL record the invalidation with a one-line reason.
11. FOR ALL runs with the same inputs and the same injected clock, THE Answer_Sheet_Generator SHALL produce a Commitment_Record with identical bytes, and a change of the clock alone SHALL change only the timestamp field.
12. THE project documentation SHALL state that the tools cannot see Git or GitHub, that the anchor works only if the Owner pushes before labelling begins and checks afterwards, that the Commitment_Record does not prove what was authored before it was made, and that an invalid Round is never partly reused: every case is labelled again in the next Round.
13. IF the SHA-256 of the Authoring_File or the Selection_File differs from the hash recorded in the build report of the Case_Builder, THEN THE Answer_Sheet_Generator SHALL write nothing, SHALL report the condition `build_stale` and SHALL exit with status 3.

### Requirement 29: Conversation reserves

**User Story:** As the project owner, I want every conversation assigned to the dev split or the held-out split before any family is planned, so that the two splits can never draw on the same conversation and a held-out pool cannot shrink because of dev choices.

The split is made over the full set of conversation ids in the Operational_Table, never over the candidates of a family, so it does not depend on any planned scenario. The committed Reserve_File is the record of the split. Its seed and algorithm let anyone rebuild and check it.

#### Acceptance Criteria

1. WHEN the user runs `make_reserves.py` with a seed and a dev count, THE script SHALL run the `table` integrity level first and SHALL split the distinct conversation ids of the Operational_Table, used exactly as the table holds them, into the Dev_Reserve and the Heldout_Reserve.
2. THE split SHALL order the ids by the SHA-256 of the UTF-8 text `<seed>|<id>`, written as 64 lowercase hexadecimal characters, then by the id as a number, and SHALL put the first `dev count` ids in the Dev_Reserve and every other id in the Heldout_Reserve.
3. IF the dev count is not at least 1 and less than the number of conversations, THEN THE script SHALL write nothing and SHALL exit with status 2.
4. THE Reserve_File SHALL hold the schema version, the kind, the algorithm name `sha256-seed-id-v1`, the seed, both counts, the SHA-256 of the Operational_Table, the conversation count, the SHA-256 of the canonical JSON list of the ids in numeric order, and the two id lists in numeric order, and nothing else.
5. FOR ALL id sets, seeds and dev counts, THE split SHALL place every id in exactly one reserve, SHALL give the stated counts, and SHALL give byte-identical Reserve_Files for the same inputs in any input order.
6. THE script SHALL print only the two counts and the pass line, and SHALL NOT print a conversation id.
7. THE Candidate_Finder SHALL require `--reserves-file` and `--reserve`, SHALL refuse when `--reserve` differs from the Family_File's split, and SHALL never fall back to the whole Operational_Table.
8. WHEN the Candidate_Finder starts, THE Candidate_Finder SHALL check the Reserve_File and SHALL refuse, naming each failed check and writing nothing, if an id is invalid or repeated, the reserves overlap, a count does not match its list or the source, the split cannot be rebuilt from the seed and the dev count, the Operational_Table hash differs, or the set of conversation ids differs from the table.
9. THE Candidate_Finder SHALL propose only conversations of the reserve of the Family_File's split, and SHALL record the reserve and the SHA-256 of the Reserve_File in the candidate file.
10. THE Pool_Checker SHALL require `--reserves-file`, SHALL refuse a candidate file whose recorded reserve or split differs from the Family_File's split or whose recorded Reserve_File hash differs, and SHALL fail, writing no passing report, when any candidate lies outside the reserve of the split.
11. WHEN the pool check passes, THE pool report SHALL record the reserve and the SHA-256 of the Reserve_File. THE Sealer SHALL require `--reserves-file`, SHALL fail with `pool_report_no_reserve` when the pool report does not record the reserve of the split, SHALL fail with `pool_report_stale` when the recorded hash differs from the SHA-256 of the Reserve_File on disk, and SHALL fail with `reserve_file_invalid` when the Reserve_File fails any check of criterion 8, including the Operational_Table hash and the set of conversation ids checked against the current table.
12. THE Pool_Checker SHALL keep the minimum of three candidates per planned case for each split on its own.
13. THE Case_Builder SHALL keep rejecting a conversation listed in the Used_IDs_File, so that a held-out selection still skips every conversation used in dev as a final check.
14. THE production Reserve_File SHALL use the seed 20261202 and the dev count 117, giving 117 dev and 233 held-out conversations of the 350, and SHALL be committed before any Family_File of either split.

## Working Rules for the Development Agent and the Owner

These rules are process constraints. They apply to the development agent that acts as the Case_Author in the `dev` split, and to the Owner. The tools cannot enforce them, because the user sees the chat and only the Owner can run Git.

1. WHILE no Verified_Lock exists, the development agent SHALL NOT show Gold_Key_Content in any chat reply, including expected outcomes, expected rules, acceptable rules, rationales, scenario families, reasoning patterns, topic classes and reason templates paired with a case or a conversation.
2. The development agent SHALL report tool results to the user as counts, `case_id` values and pass or fail status.
3. WHEN a tool reports a validation error, the development agent SHALL relay only the `case_id` and the field name.
4. The development agent MAY write and edit the dev Selection_File and Authoring_File with its own file tools in the Private_Working_Folder, and MAY read them to edit them, without echoing their content in chat or printing them with shell commands.
5. The development agent SHALL NOT write the Selection_File or the Authoring_File inside the repository before a Verified_Lock exists, and SHALL NOT put real dev gold content in code, tests, specifications or fixtures.
6. The development agent MAY read the Case_Input_File, the Blank_Answer_Sheet, the candidate lists and the pool and build reports, because they hold no gold judgements, and SHALL show the labeller nothing except the Blank_Answer_Sheet and its instructions.
7. For the `heldout` split, the development agent SHALL NOT open, create, edit or copy the Selection_File, the Authoring_File or the Gold_Key_File.
8. The Owner SHALL commit the Commitment_Record, the Blank_Answer_Sheet and the Case_Input_File and push them to GitHub before the Blank_Answer_Sheet goes to the labeller.
9. WHEN the labeller's answers have been returned and before the agreement check, the Owner SHALL check with Git that the pushed Commitment_Record is unchanged since the push, using a fetch, an empty diff of that file against the remote branch, a history of that file on the remote branch that shows only the commit that added it, the SHA-256 of the pushed version and the commit identifier, and SHALL then give the Round, that hash, that commit identifier and the Owner's name to `confirm_commitment.py`.
10. The Owner SHALL copy the Selection_File and the Authoring_File from the Private_Working_Folder into `benchmark/dev` and commit them only after a Verified_Lock exists. The tools never copy them.
11. In the `dev` split the blind separation protects the labeller from the gold key and not the agent from its own choices, and the dev results SHALL be reported as a development check.
