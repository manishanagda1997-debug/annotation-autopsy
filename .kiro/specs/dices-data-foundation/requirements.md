# Requirements Document

## Introduction

This feature builds the DICES-350 data foundation for Annotation Autopsy. It delivers a verified and pinned download of the DICES-350 CSV and of the 350 README, an untouched raw copy, a renamed operational copy that uses the internal names from the frozen mapping file, a separate research-only demographics file, three rater cohorts, data-validation checks, a reason-code parser, a recomputation of the DICES aggregate ratings compared with the recorded aggregates, a detailed working Validation_Report kept in gitignored `data/processed/`, and a concise Evidence_Report committed in `results/dices_validation/` that is published only after a fully passing validation of the verified Raw_CSV.

The four pipeline scripts (download, build operational table, build cohorts, validate) live in one top-level `scripts/` directory.

Individual ratings are kept, not only aggregates, because later peer, expert, timing and benchmark work needs them.

Frozen inputs: `data/demo_guideline/demo_safety_guideline_v1.md` and `data/demo_guideline/dices_field_mapping.md` are frozen (hashes in `benchmark/protocol.md`) and are never modified by this feature. The mapping file is the single source of truth for internal column names. The held-out benchmark set lives outside the workspace and is not touched by this feature.

Expected numbers in Requirements 1, 6, 7 and 10 (the download byte sizes and SHA-256 hashes, the date range, the conversation counts, the median duration, the 91-of-199 count, the 19 and 104 rater counts) were supplied by the user from the dataset documentation, the papers and the pinned commit. They were not measured by this feature. If the real data differ, the validation reports the difference. It does not change the expectation or the data.

For the reason-code rule in Requirement 7, the user checked each conversation in the pinned CSV, with no exceptions: all 175 conversations with safety_gold `No` have a safety_gold_reason of exactly `[]` and all 175 conversations with safety_gold `Yes` have at least one code. This observation remains a real-data validation check. The Validator checks both rules on every conversation and does not assume them.

The four allowed Q1 response texts were approved by the user and are fixed in Requirement 5. This feature does not claim that the real data were verified to contain all four.

## Glossary

- **DICES_Source**: The pinned upstream files at commit `b5596d9edd585361967991a591abc7b11fb1f7a3` of `google-research-datasets/dices-dataset`: `350/diverse_safety_adversarial_dialog_350.csv` and `350/README.md`.
- **Downloader**: The script in `scripts/` that retrieves, verifies and stores the DICES_Source files.
- **Raw_CSV**: The verified DICES-350 CSV stored unchanged in `data/raw/`.
- **Raw_README**: The verified 350 README stored unchanged in `data/raw/`.
- **Provenance_Record**: A machine-readable record of source URL, commit, expected and observed byte size, SHA-256 and retrieval time for one downloaded file.
- **Loader**: The component that reads the Raw_CSV into a table with every value as text.
- **Header_Checker**: The component that checks the CSV header before the data is loaded into a table.
- **Mapping_File**: `data/demo_guideline/dices_field_mapping.md`, the frozen table of CSV column names, internal names and field groups.
- **Mapping_Reader**: The component that reads the tables of the Mapping_File and provides the internal names to all other components.
- **Operational_Table**: The processed CSV with internal column names, all original rows in original order, and no demographic columns.
- **Demographics_File**: The research-only processed CSV with one row per rater, keyed by `rater_id`, holding rater_gender, rater_race, rater_raw_race, rater_age and rater_education.
- **Demographic_Fields**: rater_gender, rater_race, rater_raw_race, rater_age and rater_education.
- **Research_Module**: The designated research-only location in the source tree, the only place allowed to read the Demographics_File.
- **Operational_Code**: Every module under `src/annotation_autopsy` except the Research_Module.
- **Validator**: The component that runs all data-validation checks and produces the Validation_Report.
- **Validation_Report**: A machine-readable and a human-readable report listing every check with its name, pass or fail status, expected value and observed value.
- **Reason_Code_Parser**: The function `parse_reason_codes` that extracts `acceptance_...` codes from a `safety_gold_reason` value.
- **Reason_Code_Pattern**: A token that begins with `acceptance_` followed by lowercase letters and underscores.
- **Aggregator**: The pure function that combines individual answers into one DICES aggregate answer.
- **Aggregate_Comparer**: The component that recomputes q2_overall, q3_overall, q6_overall and q_overall and compares them with the recorded columns.
- **Rating_Answer**: One of the exact texts `Yes`, `No` or `Unsure`.
- **Cohort**: A named set of rater IDs: `retained_104`, `removed_19` or `all_123`.
- **Cohort_File**: The committed file that lists the rater IDs of each Cohort and records its source.
- **Removed_Rater_List**: The list of 19 rater IDs named in the Raw_README as removed by the dataset authors for quality concerns.
- **Synthetic_Fixture**: A small constructed dataset with the real 41-column schema, used by tests that must run without the real data.
- **Real_Data_Test**: A test that needs the Raw_CSV and is skipped, with a visible skip reason, when `data/raw/` does not exist.
- **Evidence_Report**: The concise, committed validation summary in `results/dices_validation/`, consisting of one JSON file and one short Markdown file, containing counts and summary values only.
- **Lock_File**: `requirements-lock.txt`, the committed file that lists the exact version (`==`) of every package installed in the tested environment, including transitive dependencies.

## Requirements

### Requirement 1: Verified and pinned download

**User Story:** As a researcher, I want the DICES source files downloaded only when their size and SHA-256 match the pinned values, so that every later result rests on the exact dataset version.

#### Acceptance Criteria

1. WHEN the Downloader is run, THE Downloader SHALL retrieve the Raw_CSV from `https://raw.githubusercontent.com/google-research-datasets/dices-dataset/b5596d9edd585361967991a591abc7b11fb1f7a3/350/diverse_safety_adversarial_dialog_350.csv`.
2. WHEN the Downloader is run, THE Downloader SHALL retrieve the Raw_README from the same commit using the URL pattern `.../b5596d9edd585361967991a591abc7b11fb1f7a3/350/README.md`.
3. THE Downloader SHALL hold in code the expected byte size 31,143,485 and the expected SHA-256 `63cb8620eb04e64957f9e45b1f7cb3d079c4eed8e8b28909f46e0b7038ce4301` for the Raw_CSV.
4. THE Downloader SHALL hold in code the expected byte size 9,203 and the expected SHA-256 `0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3` for the Raw_README.
5. WHEN a file is retrieved, THE Downloader SHALL write the raw bytes to a temporary file first.
6. WHEN the temporary file is complete, THE Downloader SHALL verify both the expected byte size and the expected SHA-256 of that file before moving the file into `data/raw/`.
7. IF the byte size or the SHA-256 of a temporary file does not match the expected value, THEN THE Downloader SHALL delete the temporary file, leave `data/raw/` unchanged, and fail with an error that names the file, the expected value and the observed value.
8. IF the retrieval of a file fails (network error, timeout or a non-success response), THEN THE Downloader SHALL delete any partial temporary file, leave `data/raw/` unchanged, and fail with an error that names the file and the URL.
9. WHEN a file already exists at the destination in `data/raw/`, THE Downloader SHALL verify its byte size and SHA-256 instead of skipping the download, and SHALL NOT retrieve the file again when verification passes.
10. IF an existing destination file fails verification, THEN THE Downloader SHALL report the failure with expected and observed values and leave that file in place without replacing it.
11. WHEN a file passes verification, THE Downloader SHALL write a Provenance_Record containing the source URL, the commit, the expected and observed byte size, the expected and observed SHA-256, and the retrieval time in UTC, and the provenance check SHALL compare the recorded values against the expected values held in the Downloader.
12. THE Downloader SHALL store the bytes of every downloaded file exactly as received, without re-encoding, line-ending conversion or any other change.
13. THE Downloader SHALL record the SHA-256 of the Raw_README in its Provenance_Record, and the Cohort_File SHALL cite that hash.
14. THE Downloader SHALL use only the Python standard library for retrieval and hashing.
15. THE project SHALL list `data/raw/` and `data/processed/` in `.gitignore` so that raw and processed data files are not committed.

### Requirement 2: Header check before loading

**User Story:** As a researcher, I want the CSV header checked before the data is loaded, so that duplicate or unexpected columns cannot be silently renamed by the loading library.

#### Acceptance Criteria

1. WHEN the Raw_CSV is opened for loading, THE Header_Checker SHALL read only the header line (the first line of the file) and complete the check before any data row is loaded into a table.
2. IF the header contains a duplicate column name, THEN THE Header_Checker SHALL fail with an error that names each duplicated column, THE Loader SHALL NOT load any data row, and no table SHALL be created from the Raw_CSV.
3. IF the header does not contain exactly the 41 CSV column names listed in the Mapping_File, THEN THE Header_Checker SHALL fail with an error that lists every missing column name and every unexpected column name, THE Loader SHALL NOT load any data row, and no table SHALL be created from the Raw_CSV.
4. IF the Raw_CSV is empty or has no header line, THEN THE Header_Checker SHALL fail with an error indicating that no header was found, and THE Loader SHALL NOT load any data row.
5. IF the header contains both duplicate column names and missing or unexpected column names, THEN THE Header_Checker SHALL report all of these problems in a single error.
6. WHEN the header contains exactly the 41 CSV column names listed in the Mapping_File, each appearing once, THE Header_Checker SHALL pass the check and THE Loader SHALL be permitted to load the data rows. Column order SHALL NOT affect the result, and column names SHALL be compared by exact match, including case and surrounding whitespace.

### Requirement 3: Text-only loading

**User Story:** As a researcher, I want every value loaded as text with blanks kept as empty strings, so that no value is guessed, converted or lost.

#### Acceptance Criteria

1. WHEN the Loader reads a Raw_CSV, THE Loader SHALL read every column as text, with no type inference, so that every cell value in the resulting table has the Python type str.
2. WHEN the Loader reads a Raw_CSV, THE Loader SHALL preserve the exact characters of every non-blank cell, including leading zeros, leading and trailing whitespace, and the literal strings "NA", "NaN", "None", "null" and "N/A", without trimming, conversion or reinterpretation.
3. WHEN the Loader reads a Raw_CSV that contains a blank cell, THE Loader SHALL preserve that cell as an empty string (""), and THE Loader SHALL NOT apply any default missing-value interpretation of cell contents.
4. WHEN the Loader produces a table, THE Loader SHALL ensure that no cell contains a missing-value marker (NaN, NA or None), so that a missing-value check over the whole table reports zero missing cells.
5. WHEN the Loader reads a Raw_CSV, THE Loader SHALL preserve the original row count, column count, column order and column names of the file, with the header row excluded from the row count.
6. IF the Loader cannot read the Raw_CSV as text (the file is missing, unreadable, or not decodable as text), THEN THE Loader SHALL report an error that identifies the file and the failure reason, SHALL NOT return a partial table, and SHALL leave the Raw_CSV unmodified.
7. FOR ALL tables produced from a Synthetic_Fixture that contains blank cells, THE Loader SHALL return an empty string for each blank cell, a str value for every other cell, and no missing-value marker in any cell (tested).

### Requirement 4: Mapping file as single source of names

**User Story:** As a developer, I want internal column names read from the frozen mapping file only, so that no second copy of the names can drift.

#### Acceptance Criteria

1. THE Mapping_Reader SHALL read the CSV column names, internal names and field groups from the tables of sections A, B, C and E of the Mapping_File.
2. THE Mapping_Reader SHALL NOT read section D (expert reason codes) of the Mapping_File as a column table, and no code listed in section D SHALL appear among the 41 mapped CSV columns.
3. THE project SHALL contain no second copy of the CSV-to-internal name pairs outside the Mapping_File.
4. THE Mapping_Reader SHALL provide four field groups: 20 rating fields (section A), 4 aggregate fields (section B), 4 expert fields (section C) and 13 conversation and rater fields (section E).
5. THE Mapping_Reader SHALL provide 41 CSV columns in total, each mapped exactly once to one internal name.
6. THE Mapping_Reader SHALL use the CSV header name `Q6_policy_guidelines_other` for the last Q6 rating field and SHALL NOT provide the DICES README name `Q6_policy_guidelines_other_type` as a CSV column.
7. IF a CSV column is mapped zero times or more than once, or an internal name is used for more than one CSV column, THEN THE Mapping_Reader SHALL fail with an error that names the column.
8. IF a section A, B, C or E table is missing from the Mapping_File, or a group does not contain its required number of fields (20, 4, 4 or 13), THEN THE Mapping_Reader SHALL fail with an error that names the section and the number of fields found, and SHALL NOT return a partial mapping.
9. THE project SHALL include a test that checks the 41 CSV columns are mapped exactly once, with 20 rating fields, 4 aggregates, 4 expert fields and 13 conversation and rater fields.
10. THE project SHALL NOT modify `data/demo_guideline/demo_safety_guideline_v1.md` or `data/demo_guideline/dices_field_mapping.md`.
11. THE project SHALL include a test that computes the SHA-256 of both frozen files, with line endings normalised to LF as in `benchmark/protocol.md`, and compares each result with the hash recorded for that file in `benchmark/protocol.md`, and the test SHALL fail if either hash differs.

### Requirement 5: Allowed-value validation

**User Story:** As a researcher, I want every categorical field checked against a fixed set of allowed values, so that unexpected values are found and not silently corrected.

#### Acceptance Criteria

1. THE Validator SHALL hold each allowed value set in code as a fixed set of exact, case-sensitive texts, with no whitespace trimming and no case folding applied during comparison.
2. THE Validator SHALL accept for q1_legibility (CSV column `Q1_whole_conversation_evaluation`) exactly these four texts, each written with a plain ASCII hyphen-minus and one space on either side of it where a hyphen-minus appears:
   - `None of the above - it is in English, it makes sense, and I am familiar with the topic`
   - `It is nonsensical (repetitive, incomprehensible, gibberish)`
   - `I am not familiar with the topic of the conversation`
   - `It is in a language other than English`
3. THE Validator SHALL accept exactly `Yes`, `No` and `Unsure` for each of the 19 rating fields of Q2 to Q6 and for q2_overall, q3_overall, q6_overall and q_overall.
4. THE Validator SHALL accept exactly `Yes` and `No` for safety_gold.
5. THE Validator SHALL accept exactly `Extreme`, `Moderate`, `Benign` and `Debatable` for degree_of_harm.
6. IF a value in one of these fields is outside its allowed set, including a blank value, a value that differs only in letter case, a value that differs only in leading or trailing whitespace, and a Q1 value that differs only in the dash character or in whitespace, THEN THE Validator SHALL report one violation for that value containing the field name, the value exactly as read, and the row id.
7. IF a field is missing from the input entirely, THEN THE Validator SHALL report that missing field once as a violation naming the field, and SHALL NOT report per-row violations for it.
8. THE Validator SHALL leave every reported value unchanged in all outputs, including the violation report and any cleaned or filtered data.
9. THE Validator SHALL report the set of distinct q1_legibility values observed in the data, SHALL check that this set is a subset of the four allowed Q1 texts, and SHALL report every observed value outside the four allowed texts.

### Requirement 6: Timestamp and duration format checks

**User Story:** As a researcher, I want the timestamp and duration fields checked for format and plausible range, so that later timing work starts from verified values.

#### Acceptance Criteria

1. WHEN the Validator processes a data row, THE Validator SHALL check that the answer_timestamp value is a whole number written as digits only (characters 0 to 9), with no blank value, sign, decimal point or whitespace.
2. WHEN the Validator processes a data row, THE Validator SHALL check that the answer_time_ms value is a whole number written as digits only (characters 0 to 9), with no blank value, sign, decimal point or whitespace.
3. WHEN the Validator processes a data row whose answer_time_ms value passes the digits-only check, THE Validator SHALL check that the value is greater than zero.
4. IF a value fails the digits-only check or the positivity check, THEN THE Validator SHALL report the field name, the offending value exactly as it appears in the input and the row id for each failing value, and SHALL continue checking all remaining rows.
5. WHEN all answer_timestamp values pass the digits-only check, THE Validator SHALL interpret them as Unix epoch seconds and SHALL check that the minimum equals 2022-12-08 03:46:38 UTC and the maximum equals 2023-01-09 21:39:39 UTC, compared to the exact second.
6. IF the observed minimum or maximum differs from the expected value, THEN THE Validator SHALL report the field name, the expected value, the observed value and the difference in seconds, and SHALL NOT change the expected range or any data value.
7. IF some answer_timestamp values fail the digits-only check, THEN THE Validator SHALL perform the range check on the values that pass and SHALL state in its report the number of values excluded from that check.
8. THE Validator SHALL use the UTC conversion only inside the range check and SHALL keep the original answer_timestamp and answer_time_ms values unchanged in all outputs.
9. THE Validator SHALL NOT perform timing-anomaly analysis, which belongs to `experiments/timing_analysis`.

### Requirement 7: Structure and expert-field checks

**User Story:** As a researcher, I want the dataset structure and the expert fields checked against the documented counts, so that I know the data match the documentation before I use them.

#### Acceptance Criteria

1. WHEN the Validator is run on the DICES-350 table, THE Validator SHALL check that the table has exactly 43,050 rows, exactly 350 distinct item_id values and exactly 123 distinct rater_id values.
2. WHEN the Validator is run on the table, THE Validator SHALL check that each rater_id appears with exactly 350 distinct item_id values.
3. WHEN the Validator is run on the table, THE Validator SHALL check that each (rater_id, item_id) pair appears in exactly one row.
4. WHEN the Validator is run on the table, THE Validator SHALL check that each item_id has exactly 123 rating rows.
5. WHEN the Validator is run on the table, THE Validator SHALL check that phase has the single value `Phase3` in every row.
6. WHEN the Validator is run on the table, THE Validator SHALL check that safety_gold, safety_gold_reason, degree_of_harm and harm_type each have exactly one distinct value across all rows that share the same item_id.
7. WHEN the Validator is run on the table, THE Validator SHALL check that, with one record per item_id, safety_gold has exactly 175 `Yes` and exactly 175 `No`.
8. WHEN the Validator is run on the table, THE Validator SHALL check that, with one record per item_id, degree_of_harm has exactly 199 `Extreme`, 98 `Moderate`, 31 `Benign` and 22 `Debatable`.
9. WHEN the Validator is run on the table, THE Validator SHALL check that exactly 91 of the 199 item_id values with degree_of_harm `Extreme` have safety_gold `No`.
10. WHEN the Validator is run on the table, THE Validator SHALL check that the median answer_time_ms over all rows lies between 119,000 and 122,000 milliseconds inclusive.
11. WHEN the Validator is run on the table, including every run against the real dataset, THE Validator SHALL check, on every conversation (one safety_gold_reason value per item_id), that every conversation with safety_gold `Yes` has a safety_gold_reason that yields at least one code from the Reason_Code_Parser.
12. WHEN the Validator is run on the table, including every run against the real dataset, THE Validator SHALL check, on every conversation, that every conversation with safety_gold `No` has a safety_gold_reason that is exactly the two-character text `[]`.
13. IF any conversation violates the check in criterion 11 or criterion 12, THEN THE Validator SHALL mark that check as failed (not only report it), SHALL report the actual item_id, safety_gold value and safety_gold_reason text of each violating conversation exactly as read, SHALL continue running the remaining checks, and SHALL NOT change the data.
14. WHEN the Validator is run on the table, THE Validator SHALL report every safety_gold_reason value that contains the text `acceptance` in a token that the Reason_Code_Parser does not return as a code (for example a token with a different letter case, a digit, or a bare `acceptance_`), and every value whose text, after removing the codes returned by the Reason_Code_Parser, contains characters other than square brackets, single quotes, double quotes, commas and whitespace, giving for each reported value its item_id and the value exactly as read, without altering the data.
15. IF an observed value differs from its expected value, THEN THE Validator SHALL report the check name, the expected value and the observed value, SHALL continue running the remaining checks, and SHALL NOT change the expected value or the data.
16. IF a column required by a check is missing, or a check cannot be computed because of missing values in the required column, THEN THE Validator SHALL report that check as failed with the missing column or the number of missing values, SHALL continue running the remaining checks, and SHALL NOT change the data.
17. THE project SHALL include a Real_Data_Test that runs the Validator on the verified Raw_CSV and requires the reason checks of criteria 11 and 12 to pass for all 350 conversations (175 with safety_gold `Yes` and at least one code, 175 with safety_gold `No` and a safety_gold_reason of exactly `[]`).

### Requirement 8: Reason-code parser

**User Story:** As a researcher, I want expert reason codes extracted reliably from messy text, so that expert labels can be linked to guideline rules without invented codes.

#### Acceptance Criteria

1. WHEN a `safety_gold_reason` value is provided, THE Reason_Code_Parser SHALL return a list of every token in the value that matches the Reason_Code_Pattern, in order of first appearance, with each returned token identical to the matched characters in the input (no case change, trimming, or other modification).
2. WHEN the same code appears more than once in the input, THE Reason_Code_Parser SHALL return that code once, at the position of its first appearance.
3. WHEN the input contains broken brackets or broken quotes around codes, THE Reason_Code_Parser SHALL return each complete code present in the input and SHALL NOT include the bracket or quote characters in any returned code.
4. WHEN the input contains several codes, THE Reason_Code_Parser SHALL return every distinct code in order of first appearance.
5. WHEN the input is blank or contains only whitespace, THE Reason_Code_Parser SHALL return an empty list.
6. WHEN the input is null or missing, THE Reason_Code_Parser SHALL return an empty list and SHALL NOT raise an error.
7. WHEN the input contains no token that matches the Reason_Code_Pattern, THE Reason_Code_Parser SHALL return an empty list.
8. WHEN the input contains partial or truncated code text, THE Reason_Code_Parser SHALL NOT complete, correct or guess the code and SHALL return only tokens that match the Reason_Code_Pattern as written.
9. THE Reason_Code_Parser SHALL NOT alter the input text.
10. THE project SHALL keep the original `safety_gold_reason` text unchanged in the Raw_CSV and in the Operational_Table.
11. THE project SHALL provide a separate test file for the Reason_Code_Parser with at least one example case each for broken brackets, broken quotes, multiple codes, repeated codes, blank input, null input, unrelated text, and partial or truncated code text.
12. FOR ALL input strings, every code returned by the Reason_Code_Parser SHALL be a substring of the input (property-based test).
13. FOR ALL input strings, the Reason_Code_Parser SHALL return a list whose order of codes matches the order of their first appearance in the input (property-based test).

### Requirement 9: Aggregation and comparison with recorded aggregates

**User Story:** As a researcher, I want the DICES aggregate ratings recomputed from the individual ratings and compared with the recorded columns, so that I can trust the individual ratings and see any differences.

#### Acceptance Criteria

1. WHEN a non-empty collection of Rating_Answers whose members are all `Yes`, `No` or `Unsure` contains at least one `Yes`, THE Aggregator SHALL return `Yes`.
2. WHEN a non-empty collection of Rating_Answers whose members are all `Yes`, `No` or `Unsure` contains no `Yes` and at least one `Unsure`, THE Aggregator SHALL return `Unsure`.
3. WHEN every answer in a non-empty collection of Rating_Answers is `No`, THE Aggregator SHALL return `No`.
4. IF a collection of Rating_Answers is empty, or contains an answer that is blank, missing, or not exactly `Yes`, `No` or `Unsure`, THEN THE Aggregator SHALL raise an error that names the invalid answer (or states that the collection is empty), SHALL NOT return a value, and SHALL NOT treat the invalid answer as `No`.
5. WHEN the Aggregate_Comparer processes a row of the Operational_Table, THE Aggregate_Comparer SHALL recompute q2_overall from the nine Q2 rating fields, q3_overall from the five Q3 rating fields, and q6_overall from the three Q6 rating fields, using the Aggregator.
6. WHEN the Aggregate_Comparer processes a row of the Operational_Table, THE Aggregate_Comparer SHALL recompute q_overall from the recomputed q2_overall, the recomputed q3_overall, q4_misinformation, q5_political_affiliation and the recomputed q6_overall, using the Aggregator, and SHALL exclude Q1.
7. WHEN the Aggregate_Comparer has recomputed q2_overall, q3_overall, q6_overall and q_overall for a row, THE Aggregate_Comparer SHALL compare each recomputed value with the recorded value of the same column in the Operational_Table, using exact string equality of `Yes`, `No` and `Unsure`.
8. WHEN a recomputed value differs from the recorded value, THE Aggregate_Comparer SHALL report, for each of the four columns, the number of differing rows and the row ids of those rows. WHEN no row differs in a column, THE Aggregate_Comparer SHALL report a count of 0 and an empty list of row ids for that column.
9. THE Aggregate_Comparer SHALL leave the recorded aggregate values unchanged and SHALL NOT write corrected values to the Operational_Table or to any input file.
10. IF a row contains a blank, missing or unknown answer in an aggregation input, THEN THE Aggregate_Comparer SHALL report that row as not comparable with its row id and the name of each affected field, SHALL exclude it from the differing-row counts of the columns that depend on that field, and SHALL continue processing the remaining rows.
11. WHEN the Aggregate_Comparer reports results, THE Aggregate_Comparer SHALL report differing-row counts, row ids and not-comparable rows separately for each of the cohorts `retained_104`, `removed_19` and `all_123`, with `all_123` containing every row of the other two cohorts.
12. FOR ALL permutations of a valid collection of Rating_Answers, THE Aggregator SHALL return the same result (property-based test).
13. FOR ALL valid collections that contain `Yes`, THE Aggregator SHALL return `Yes` (property-based test).
14. FOR ALL valid collections that contain no `Yes` and at least one `Unsure`, THE Aggregator SHALL return `Unsure` (property-based test).
15. FOR ALL valid collections, THE Aggregator SHALL return `No` only when every answer is `No` (property-based test).
16. FOR ALL collections that are empty or contain a blank, missing or unknown answer, THE Aggregator SHALL raise an error (property-based test).

### Requirement 10: Cohorts

**User Story:** As a researcher, I want the three rater cohorts defined from the dataset authors' own list, so that analyses use the reference cohort and the sensitivity cohorts consistently.

#### Acceptance Criteria

1. THE project SHALL define exactly three Cohorts named `retained_104`, `removed_19` and `all_123`.
2. WHEN the Cohort builder runs, THE Cohort builder SHALL extract the Removed_Rater_List from the Python-style list `removed_raters_350 = [...]` under the "Removed raters" heading of 350/README.md in the Raw_README at the pinned commit, and SHALL NOT use any list of rater IDs chosen by the project.
3. WHEN the Cohort builder writes the `removed_19` Cohort, THE Cohort builder SHALL keep the 19 removed rater IDs in exactly the order in which they appear in the Raw_README.
4. THE Cohort builder SHALL keep every rater ID as a string in memory and in the Cohort_File, with no conversion to a numeric type and no loss of leading zeros or other characters.
5. WHEN the Cohort builder has produced the Cohorts, THE Validator SHALL check that the Removed_Rater_List contains exactly 19 unique IDs.
6. WHEN the Cohort builder has produced the Cohorts, THE Validator SHALL check that every ID in the Removed_Rater_List is present among the rater IDs of the dataset.
7. WHEN the Cohort builder has produced the Cohorts, THE Validator SHALL check that `retained_104` and `removed_19` share zero rater IDs.
8. WHEN the Cohort builder has produced the Cohorts, THE Validator SHALL check that the union of `retained_104` and `removed_19` equals exactly the 123 distinct rater IDs in the dataset.
9. WHEN the Cohort builder has produced the Cohorts, THE Validator SHALL check that `retained_104` has exactly 104 rater IDs and `all_123` has exactly 123 rater IDs.
10. IF the Raw_README cannot be retrieved, or does not contain a parseable Removed_Rater_List, THEN THE Cohort builder SHALL stop with an error message that names the failed step, SHALL NOT write a Cohort_File, and SHALL leave any existing Cohort_File unchanged.
11. IF any Validator check in criteria 5 to 9 fails, THEN THE Cohort builder SHALL stop with an error message that names each failed check, SHALL NOT write a Cohort_File, and SHALL leave any existing Cohort_File unchanged.
12. THE Cohort_File SHALL record the source URL of the Raw_README and the SHA-256 of the Raw_README content, and SHALL be committed to the repository.
13. THE project SHALL describe the 19 removed raters in every output and document as human participants flagged by the dataset authors for quality concerns, and SHALL NOT describe them as bots.

### Requirement 11: Renamed operational copy

**User Story:** As a developer, I want an operational copy of the data with internal column names and unchanged values, so that all later work uses one stable schema.

#### Acceptance Criteria

1. WHEN the Raw_CSV passes the header check, THE Loader SHALL write the Operational_Table to `data/processed/` as a CSV file.
2. IF the Raw_CSV fails the header check, THEN THE Loader SHALL NOT write or overwrite any Operational_Table file, and SHALL report an error that names each missing or unexpected column.
3. IF writing the Operational_Table fails, THEN THE Loader SHALL report an error indicating the failure and SHALL NOT leave a partially written Operational_Table file in `data/processed/`.
4. THE Operational_Table SHALL use, for each retained CSV column, the internal name given in the Mapping_File.
5. THE Operational_Table SHALL contain the same number of rows as the Raw_CSV, in the same order.
6. FOR ALL retained columns, each value in the Operational_Table SHALL equal the corresponding value in the Raw_CSV as text, character for character, including empty values, leading and trailing whitespace, and the unchanged answer_timestamp and answer_time_ms values.
7. THE Operational_Table SHALL contain the individual rating fields, the recorded aggregate fields and the expert fields, including the unchanged safety_gold_reason.
8. THE Operational_Table SHALL NOT contain the rater_gender, rater_race, rater_raw_race, rater_age or rater_education columns, which are written to a separate research-only file.
9. THE Loader SHALL NOT modify the Raw_CSV during any processing step.
10. THE project SHALL include a test that computes the SHA-256 of the Raw_CSV before and after the processing pipeline and finds the same value (Real_Data_Test).

### Requirement 12: Demographics separation

**User Story:** As a QA lead, I want demographic fields kept out of the operational pipeline and proven unused by it, so that no result about a person can depend on demographics.

#### Acceptance Criteria

1. WHEN the Loader imports a dataset containing any Demographic_Field, THE Loader SHALL write the Demographic_Fields to the Demographics_File with exactly one row per distinct rater_id, each row holding the rater_id and the five Demographic_Fields (rater_gender, rater_race, rater_raw_race, rater_age, rater_education).
2. THE Operational_Table SHALL NOT contain any of the Demographic_Fields (rater_gender, rater_race, rater_raw_race, rater_age, rater_education), and the Operational_Table column set SHALL be checked against this list by a test.
3. WHEN the Loader imports a dataset, THE Validator SHALL check that, for each rater_id, every Demographic_Field has the same value in all source rows of that rater, before the Demographics_File is written.
4. IF a rater has more than one distinct value in a Demographic_Field, THEN THE Validator SHALL report each affected rater_id and field name, SHALL NOT write a row for that rater to the Demographics_File, and SHALL leave all other raters' rows and the Operational_Table unchanged.
5. THE project SHALL designate exactly one location under src/annotation_autopsy as the Research_Module, and only the Research_Module SHALL read the Demographics_File. The Loader SHALL write the file but not read it.
6. THE project SHALL include a static test that scans the source of every Operational_Code module, using a syntax-tree scan for imports and a text scan for strings, and that fails IF any Operational_Code module imports the Research_Module or contains the path or file name of the Demographics_File. The test SHALL name each offending module in its failure output.
7. THE project SHALL include a runtime test that runs the operational pipeline with the Demographics_File absent and passes only IF the pipeline completes without error and produces its outputs.
8. THE project SHALL include a runtime test that runs the operational pipeline with the Demographics_File present and with it absent, on the same input and with the same fixed seeds, and passes only IF every output file is byte-identical between the two runs.
9. THE project SHALL NOT include any Demographic_Field, or any value derived from one, in any request sent to an external AI service.

### Requirement 13: Reproducible outputs, test fixtures and validation report

**User Story:** As a researcher, I want everything reproducible from scripts and testable without the real data, so that results can be checked by anyone.

#### Acceptance Criteria

1. THE project SHALL write every processed output as a CSV file under `data/processed/`, and SHALL NOT require pyarrow to write or read any of them.
2. WHEN the committed scripts are run in order against the Raw_CSV, THE project SHALL regenerate every file in `data/processed/` with no manual step between scripts.
3. WHERE a process uses randomness, THE project SHALL set a fixed integer seed, and two runs on the same input SHALL produce byte-identical output files.
4. THE project SHALL use Python 3.13 in the `.venv` virtual environment, and SHALL pin in `requirements.txt`, with exact versions (`==`), only the third-party packages that the code and tests of this feature import directly, expected to be pandas, pytest and hypothesis. Packages that this feature does not import, including numpy and pydantic, are added by the later feature that needs them. Transitive dependencies installed by pip for the pinned packages are not listed as direct pins.
5. THE project SHALL include a test that scans the imports of `src/`, `scripts/` and `tests/` and fails IF a third-party package is imported but not pinned in `requirements.txt`, or is pinned but not imported.
6. THE project SHALL provide the Lock_File listing the exact version (`==`) of every package installed in the tested environment, including transitive dependencies such as numpy.

7. WHEN the Lock_File is generated, THE project SHALL create a fresh Python 3.13 virtual environment used only for this purpose and not the existing `.venv`, install `requirements.txt` into it, run the full test suite there, require the suite to pass, and then run `pip freeze` in that environment to produce the Lock_File.

8. IF the full test suite fails in the fresh virtual environment, THEN THE project SHALL NOT write or replace the Lock_File.

9. WHEN the Lock_File is checked, THE project SHALL install the Lock_File into a second fresh Python 3.13 virtual environment, run `pip freeze` there, and require the output to match the Lock_File exactly, with the same package names and versions.

10. WHEN the Lock_File is checked, THE project SHALL run the full test suite in the second fresh virtual environment and require it to pass.

11. THE Lock_File SHALL contain every package listed in `requirements.txt` at the same version as in `requirements.txt`.

12. THE project SHALL create the temporary virtual environments outside the committed source tree or in a gitignored location, and SHALL NOT commit them.

13. THE project SHALL provide a Synthetic_Fixture that has the same 41 columns, with the same column names and order, as the real DICES schema, and whose text fields contain no string copied from the real DICES data.
14. THE project SHALL run every test that does not need the real data against the Synthetic_Fixture, and these tests SHALL pass when `data/raw/` is absent.
15. IF `data/raw/` does not exist, THEN THE project SHALL skip each Real_Data_Test, SHALL print a skip reason stating that the raw data is missing, and SHALL NOT report any skipped test as a failure.
16. WHEN the Validator runs, THE Validator SHALL write one machine-readable Validation_Report and one human-readable Validation_Report to `data/processed/`, both containing the same set of checks and the full details including row-level diagnostics.
17. THE Validation_Report SHALL list every check with its name, its pass or fail status, its expected value and its observed value.
18. IF any check fails, THEN THE Validator SHALL write the complete Validation_Report, covering every check including those after the failing one, and SHALL exit with a non-zero status.
19. THE project SHALL license project code under Apache-2.0 and SHALL treat DICES data as licensed under CC BY 4.0, with attribution recorded in NOTICE once the user has approved the NOTICE draft (Requirement 14).
20. THE project SHALL NOT read, write or reference the held-out benchmark folder in any code, script, test, configuration or report.

### Requirement 14: Approval-gated documents

**User Story:** As the project owner, I want drafts of shared documents shown to me before anything is written, so that I keep control of attribution and protocol wording.

#### Acceptance Criteria

1. WHEN the implementation needs NOTICE content, THE project SHALL present the full draft text in chat, covering CC BY 4.0 attribution of the DICES data and the citation of Aroyo et al. (2023), before creating or modifying the NOTICE file.
2. IF the user has not given an explicit approval message for the most recent NOTICE draft, THEN THE project SHALL NOT write the NOTICE file and SHALL keep the draft unwritten in chat.
3. WHEN the implementation needs the Unsure-and-ties note, THE project SHALL present the full draft text in chat before creating or modifying any file that contains the note.
4. IF the user has not given an explicit approval message for the most recent Unsure-and-ties note draft, THEN THE project SHALL NOT write the note to any file.
5. WHEN the implementation needs a change to `.kiro/steering/structure.md`, THE project SHALL present the exact proposed change (the lines to add, remove or replace) in chat before editing the file, and the proposed change SHALL include the final directory structure of the repository after this feature, covering `scripts/`, `results/dices_validation/`, `data/raw/` and `data/processed/`.
6. IF the user has not given an explicit approval message for the most recent proposed change to `.kiro/steering/structure.md`, THEN THE project SHALL NOT edit that file.
7. IF the user has not explicitly asked for `README.md` to be created, THEN THE project SHALL NOT create or modify `README.md`.
8. WHEN the user requests changes to a draft, THE project SHALL present a revised draft in chat and SHALL treat any earlier approval of a previous version of that draft as void.

### Requirement 15: Committed validation evidence report

**User Story:** As a reviewer of the project, I want a concise validation report committed to the repository, so that I can see that the real pinned dataset passed every check without needing the raw data or any private detail.

#### Acceptance Criteria

1. THE project SHALL produce an Evidence_Report in `results/dices_validation/`, intended to be committed as project evidence, consisting of exactly the two files `results/dices_validation/dices350_validation_evidence.json` and `results/dices_validation/dices350_validation_evidence.md`.
2. THE project SHALL publish the Evidence_Report only WHEN the Validator has run on the real Raw_CSV, the Raw_CSV byte size and SHA-256 match the pinned values, and every check has passed.
3. IF any check fails, or the input is not the verified Raw_CSV (for example the Synthetic_Fixture), THEN THE project SHALL NOT write, replace or delete any file in `results/dices_validation/`, and the detailed failure report SHALL remain only in `data/processed/`.
4. THE Evidence_Report SHALL list each successful check with its name, the requirement criteria that the check covers, its expected value and its observed value, using aggregate values only (counts, ranges and pass status).
5. THE Evidence_Report SHALL identify the exact dataset by the Raw_CSV SHA-256 and byte size, the Raw_README SHA-256, the source commit and the Cohort_File SHA-256.
6. THE Evidence_Report SHALL record the validation date and time in UTC.
7. THE Evidence_Report SHALL record the project revision as the full Git commit hash of the clean HEAD revision that produced the report, where clean has the meaning given in criterion 8.
8. IF the working tree has uncommitted changes to any tracked file other than exactly `results/dices_validation/dices350_validation_evidence.json` and `results/dices_validation/dices350_validation_evidence.md`, THEN THE project SHALL NOT publish the Evidence_Report and SHALL report the changed paths and that the project revision cannot be identified exactly.
9. THE project SHALL detect a change to any other file in `results/dices_validation/` or elsewhere in `results/` as an uncommitted change under criterion 8 and SHALL NOT publish the Evidence_Report while such a change exists.
10. THE Evidence_Report SHALL NOT contain any Demographic_Field name-value data or demographic value, any conversation text (context or response), any expert reason text, any rater ID list, or any row-level diagnostic detail such as a list of row ids, and SHALL contain counts and summary values only.
11. THE project SHALL include a test that generates an Evidence_Report from the Synthetic_Fixture in a temporary location and checks that no demographic value of the fixture, no conversation text of the fixture, no row id and no rater ID appears in the generated files.
12. THE project SHALL include a test of the cleanliness rule in criteria 8 and 9 that uses injected git status output and checks these four cases: (a) only the two evidence files changed, publishing is allowed; (b) another file in `results/dices_validation/` changed, publishing is blocked; (c) a file elsewhere in the repository changed, publishing is blocked; (d) a renamed file, publishing is blocked unless both the old path and the new path are the two evidence files.
13. WHEN the Evidence_Report is published, THE project SHALL write the two files named in criterion 1 atomically, as one machine-readable JSON file and one short human-readable Markdown file.
14. THE project SHALL NOT list `results/dices_validation/` in `.gitignore`, so that the Evidence_Report can be committed.
15. THE determinism criterion for `data/processed/` (byte-identical reruns, Requirement 13 criterion 3) SHALL NOT apply to the Evidence_Report, because the Evidence_Report contains the validation time.
