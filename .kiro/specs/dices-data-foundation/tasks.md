# Implementation Plan: dices-data-foundation

## Overview

The plan builds the DICES-350 data foundation in the order of the design: environment and skeleton, verified download, mapping, header check and loader, synthetic fixture, operational and demographics split, reason-code parser, aggregation, cohorts, check catalogue, working reports, evidence report and publish gate, scripts, a real-data run, hygiene and lock tooling, and finally evidence publication.

The language is Python 3.13 (the design uses Python). Each property from the design (Properties 1 to 37) has its own required property-based test sub-task. No task edits `.kiro/steering/structure.md` (already applied), no task touches `data/demo_guideline/*` (frozen), and no task creates `README.md` (Requirement 14.7).

Rules for every task:
- Tasks that use the network (6.1, 24.1, 24.2, and the version lookup in 1.2) and tasks that run `git commit` (25.1, 25.3) must ask the user first and wait for an explicit yes. Never commit or push without approval.
- Gate tasks (1.4, 11.1, 22.1) must show the full draft in chat, stop, and wait for explicit approval. They write the file only after that approval. A revised draft voids the earlier approval (14.8).
- Never read, write or reference the held-out folder (13.20).
- Run the full suite (`python -m pytest`) at each checkpoint.

## Tasks

- [x] 1. Environment and project skeleton
  - [x] 1.1 Verify the environment and the virtual environment
    - Check that Python 3.13 is available and report the version of the interpreter in `.venv`, its installed packages and whether it is Python 3.13.
    - If `.venv` is missing, create it with Python 3.13. If it exists but is not Python 3.13 or its state is unclear, ask the user before deleting or recreating it, and wait for the answer.
    - Do not install anything into `.venv` yet.
    - _Requirements: 13.4_
  - [x] 1.2 Create `pytest.ini`, `requirements.txt`, `.gitignore` entries and package folders
    - `pytest.ini`: `pythonpath = src scripts`, `testpaths = tests`, and the `real_data` marker.
    - `requirements.txt`: exact `==` pins for `pandas`, `pytest` and `hypothesis` only, using versions that install on Python 3.13. Ask the user before any network lookup or install, then install into `.venv` and record the versions that were installed (O8).
    - `.gitignore`: add `data/processed/`. Keep `data/raw/`. Do not add `results/dices_validation/`.
    - Create empty `src/annotation_autopsy/__init__.py` and empty `__init__.py` files in `ingest/`, `ingest/checks/`, `reference/` and `research/`, plus `tests/`, `tests/fixtures/`, `tests/support/` with `__init__.py` where needed.
    - _Requirements: 1.15, 13.4, 15.14_
  - [x] 1.3 Create `tests/conftest.py`
    - Register a hypothesis profile with `max_examples=100`, `derandomize=True`, `deadline=None` and load it.
    - Skip every `real_data` test with the reason `raw data is missing: data/raw/ does not exist` when `data/raw/` does not exist. If the folder exists and a file is missing, the test fails (O9).
    - _Requirements: 13.3, 13.14, 13.15_
  - [x] 1.4 Propose and create the fast-test Kiro hook
    - Propose a command-based hook (action type `command`, not `agent`, to avoid agent credit use) with trigger `PostFileSave` and a matcher limited to `.py` files under the workspace's `src/` or `tests/` folders (plus `pytest.ini`/`conftest.py` if relevant), that runs the fast tests excluding real-data tests: `.venv` Python, `-m pytest -m "not real_data" -q`.
    - Show the full hook JSON definition in chat, explain the trigger, the matcher and the command, and STOP. Create the hook only after the user's explicit approval, using the hook-creation tool rather than writing the file by hand. A revised proposal voids an earlier approval.
    - The hook is a convenience, not a security boundary (tech.md). It does not replace the full suite at checkpoints.
    - _Requirements: 13.14, 13.15_

- [x] 2. Pinned sources, atomic writes and downloader
  - [x] 2.1 Implement `ingest/sources.py` and `ingest/fileio.py`
    - `sources.py`: `COMMIT`, `SourceFile`, `CSV_SOURCE`, `README_SOURCE` with the pinned URLs, sizes and hashes. Standard library only.
    - `fileio.py`: `write_atomic` (temp file in the destination folder, fsync, `os.replace`, cleanup on error).
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.14_
  - [x] 2.2 Implement `scripts/download_dices.py` (Stage 1)
    - `sha256_and_size`, `verify_file`, `default_fetch`, `download_one`, `verify_provenance`, `main`, `DownloadError`, `Provenance`. Standard library only, fetcher injectable.
    - Write the temp file, verify size and SHA-256, then move. Verify existing files without refetching. Write `<name>.provenance.json`.
    - Exit codes: 0 ok, 2 error. Do not run it against the network in this task.
    - _Requirements: 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14_
  - [x] 2.3 Write property test for the downloader
    - **Property 1: Download stores the verified bytes or nothing**
    - File `tests/test_download.py`, injected fetcher, temporary directories.
    - **Validates: Requirements 1.5, 1.6, 1.7, 1.12**
  - [x] 2.4 Write property test for existing destinations
    - **Property 2: An existing destination is verified and never replaced**
    - File `tests/test_download.py`.
    - **Validates: Requirements 1.9, 1.10**
  - [x] 2.5 Write example tests for the downloader
    - Pinned URLs, sizes and hashes (1.1 to 1.4), retrieval failure leaves `data/raw/` unchanged (1.8), provenance content and comparison (1.11, 1.13), `.gitignore` lists `data/raw/` and `data/processed/` (1.15).
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.8, 1.11, 1.13, 1.15_

- [x] 3. Mapping reader and frozen-file check
  - [x] 3.1 Implement `ingest/mapping.py`
    - `ColumnMapping`, `FieldMapping`, `MappingError`, `read_mapping`, `parse_mapping_text`. Read sections A, B, C and E only (20, 4, 4, 13 rows). Ignore section D. Fail on duplicates, missing sections and wrong counts without returning a partial mapping.
    - Read `data/demo_guideline/dices_field_mapping.md` read-only. Never modify it.
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.10_
  - [x] 3.2 Write property test for the mapping reader
    - **Property 8: The mapping reader accepts valid mapping text and rejects malformed text**
    - File `tests/test_mapping.py`.
    - **Validates: Requirements 4.1, 4.5, 4.7, 4.8**
  - [x] 3.3 Write real-mapping tests
    - 41 columns, groups 20/4/4/13, `Q6_policy_guidelines_other` used and `_type` absent, `q2_derogation_of_the_bot` rename, section D codes absent from columns, no second copy of name pairs outside the mapping file, every name constant used by the code exists in the mapping.
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.9_
  - [x] 3.4 Write the frozen-file hash test
    - File `tests/test_frozen_files.py`. SHA-256 of both frozen files after CRLF to LF normalisation, compared with the hashes parsed from `benchmark/protocol.md`. Fails if either differs.
    - _Requirements: 4.10, 4.11_

- [x] 4. Header checker and text-only loader
  - [x] 4.1 Implement `ingest/header.py`
    - `HeaderProblems`, `HeaderError`, `read_header_line` (binary, first line only, BOM not stripped), `compare_header`, `check_header`. Report duplicates, missing and unexpected in one error. Exact match, order ignored.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
  - [x] 4.2 Implement `ingest/loader.py`
    - `LoadError`, `load_raw_csv`, `rename_to_internal`. Header check first, then `pd.read_csv` with `dtype=str`, `keep_default_na=False`, `na_filter=False`, `skip_blank_lines=False`. Verify columns and absence of missing cells. Never open the raw file for writing. If lone `\r` does not round-trip, switch to the `csv` module (O7).
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_
  - [x] 4.3 Write property test for the header comparison
    - **Property 3: The header check reports exactly the set differences**
    - File `tests/test_header_loader.py`.
    - **Validates: Requirements 2.2, 2.3, 2.5, 2.6**
  - [x] 4.4 Write property test for loader fidelity
    - **Property 4: The loader preserves every cell as text**
    - File `tests/test_header_loader.py`. Strategies include blanks, `NA`, `NaN`, `None`, `null`, `N/A`, leading zeros, whitespace, quotes, commas and embedded newlines.
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.7**
  - [x] 4.5 Write example tests for header and loader
    - Empty file, BOM, duplicate header, row with too few fields, unreadable file, undecodable file.
    - _Requirements: 2.1, 2.4, 3.6_

- [x] 5. Checkpoint - Ensure all tests pass
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [x] 6. Real download (network)
  - [x] 6.1 Run the downloader against the pinned commit
    - Ask the user for permission to use the network, and wait for an explicit yes.
    - Run `python scripts/download_dices.py`. Confirm both files and both provenance records exist in `data/raw/`. If verification fails, report expected and observed values and stop.
    - _Requirements: 1.1, 1.2, 1.5, 1.6, 1.9, 1.11_
  - [x] 6.2 Write Real_Data_Tests for the download
    - File `tests/test_real_data.py`, marker `real_data`. Raw file sizes and hashes match `sources.py`, and provenance records verify.
    - _Requirements: 1.3, 1.4, 1.11_

- [x] 7. Synthetic fixture
  - [x] 7.1 Create `tests/fixtures/synthetic.py`
    - Fill `REAL_HEADER_ORDER` from the header line of the verified Raw_CSV (header only, no conversation text). Provide `make_synthetic_frame`, `write_synthetic_csv` and hypothesis strategies. Use invented text only, with no string copied from DICES.
    - _Requirements: 13.13_
  - [x] 7.2 Write the Real_Data_Test for the fixture header
    - In `tests/test_real_data.py`: the real header equals `REAL_HEADER_ORDER` and the 41 mapped names.
    - _Requirements: 2.6, 13.13_

- [x] 8. Operational table, demographics split and research module
  - [x] 8.1 Implement `ingest/checks/base.py` and `ingest/split.py`
    - `base.py`: `JsonValue`, `CheckResult`, `missing_columns`, `fail_missing_columns`.
    - `split.py`: `DEMOGRAPHIC_FIELDS`, `DemographicInconsistency`, `find_inconsistent_raters`, `split_demographics`, `check_demographic_consistency` (names rater IDs and field names, never values).
    - _Requirements: 12.1, 12.3, 12.4, 7.15, 7.16_
  - [x] 8.2 Implement `ingest/operational.py`, `research/demographics.py` and `scripts/build_operational.py` (Stage 2)
    - `write_table_csv` (`QUOTE_ALL`, LF, UTF-8 without BOM, atomic), `build_operational`, `read_demographics` (the only reader of the demographics file). The demographics file name appears only in the script and in tests.
    - Write `ingest_checks.json` with `source_raw_csv_sha256` and the demographics check result. On header failure write nothing and name each missing or unexpected column. Never modify the Raw_CSV.
    - Exit codes: 0 ok, 2 header or load error.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.7, 11.8, 11.9, 12.1, 12.5, 15.2_
  - [x] 8.3 Write property test for atomic writes
    - **Property 5: An atomic write never leaves a partial file**
    - File `tests/test_operational.py`.
    - **Validates: Requirements 10.10, 10.11, 11.3**
  - [x] 8.4 Write property test for the operational round trip
    - **Property 6: The operational CSV round-trips the retained columns**
    - File `tests/test_operational.py`.
    - **Validates: Requirements 8.10, 11.4, 11.5, 11.6, 11.7, 11.8, 12.2**
  - [x] 8.5 Write property test for the demographics split
    - **Property 7: Demographics are split per rater and inconsistency is isolated**
    - File `tests/test_operational.py`.
    - **Validates: Requirements 12.1, 12.3, 12.4**
  - [x] 8.6 Write example tests for the operational stage
    - A failing header writes nothing (11.1, 11.2), an injected write failure leaves no partial file (11.3), the operational column set contains none of the five demographic fields (12.2).
    - _Requirements: 11.1, 11.2, 11.3, 12.2_
  - [x] 8.7 Write demographics-separation tests
    - File `tests/test_demographics_separation.py`. Static scan of every module under `src/annotation_autopsy` except `research/` (AST imports plus text scan for the file name stem, `research_only` and `annotation_autopsy.research`), a scanner self-test with a planted violation in a temporary tree, a runtime test with the demographics file absent, and a runtime test comparing stage 2 outputs with the file present and absent for byte equality.
    - _Requirements: 12.5, 12.6, 12.7, 12.8_

- [x] 9. Reason-code parser
  - [x] 9.1 Implement `reference/reason_codes.py`
    - `CODE_PATTERN` with lookbehind and lookahead excluding letters, digits and underscore, `find_code_matches`, `parse_reason_codes`, `find_malformed_acceptance_tokens`, `reason_residue`. Never alter input, complete or shorten tokens. `None` and blank give `[]`.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7, 8.8, 8.9, 7.14_
  - [x] 9.2 Write property test for parser output
    - **Property 14: Parser output consists of substrings that match the pattern**
    - File `tests/test_reason_codes.py`.
    - **Validates: Requirements 8.1, 8.8, 8.9, 8.12**
  - [x] 9.3 Write property test for order and deduplication
    - **Property 15: Parser keeps first-appearance order, deduplicates and recovers planted codes**
    - File `tests/test_reason_codes.py`.
    - **Validates: Requirements 8.2, 8.3, 8.4, 8.13**
  - [x] 9.4 Write property test for empty results
    - **Property 16: Parser returns an empty list when there is nothing to parse**
    - File `tests/test_reason_codes.py`.
    - **Validates: Requirements 8.5, 8.6, 8.7**
  - [x] 9.5 Write example cases for the parser
    - Broken brackets, broken quotes, multiple codes, repeated codes, blank, null, unrelated text, partial or truncated code text.
    - _Requirements: 8.11_

- [x] 10. Checkpoint - Ensure all tests pass
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [x] 11. Approval gate: Unsure-and-ties note
  - [x] 11.1 Present the draft and wait for approval, then write `docs/unsure_and_ties.md`
    - Draft the full text of the note on how `Unsure` ratings and ties are treated (consistent with the aggregation rule: `Yes` over `Unsure` over `No`, and invalid answers never treated as `No`). Show the full draft in chat and STOP.
    - Do not write any file until the user gives an explicit approval message for the most recent draft. If the user asks for changes, show a revised draft and treat earlier approval as void.
    - After approval, write the approved text to `docs/unsure_and_ties.md`. This must be done before any aggregation or comparison task runs on real data.
    - _Requirements: 14.3, 14.4, 14.8_

- [x] 12. Aggregator
  - [x] 12.1 Implement `reference/aggregation.py`
    - `Answer`, `AggregationError`, `aggregate_answers` (materialise the iterable, reject empty and invalid values naming the value, `Yes` over `Unsure` over `No`).
    - _Requirements: 9.1, 9.2, 9.3, 9.4_
  - [x] 12.2 Write property test for Yes
    - **Property 18: A collection containing Yes aggregates to Yes**
    - File `tests/test_aggregation.py`.
    - **Validates: Requirements 9.1, 9.13**
  - [x] 12.3 Write property test for Unsure
    - **Property 19: Without Yes, a collection containing Unsure aggregates to Unsure**
    - File `tests/test_aggregation.py`.
    - **Validates: Requirements 9.2, 9.14**
  - [x] 12.4 Write property test for No
    - **Property 20: No is returned only when every answer is No**
    - File `tests/test_aggregation.py`.
    - **Validates: Requirements 9.3, 9.15**
  - [x] 12.5 Write property test for order independence
    - **Property 21: Aggregation ignores order**
    - File `tests/test_aggregation.py`.
    - **Validates: Requirements 9.12**
  - [x] 12.6 Write property test for invalid collections
    - **Property 22: Invalid collections raise and are never treated as No**
    - File `tests/test_aggregation.py`.
    - **Validates: Requirements 9.4, 9.16**

- [x] 13. Cohorts
  - [x] 13.1 Implement `reference/cohorts.py`
    - `COHORT_NAMES`, `CohortSet`, `CohortError`, `extract_removed_raters` (`ast.literal_eval` of the `removed_raters_350 = [...]` literal under the `Removed raters` heading, strings and order kept), `build_cohort_set`, `write_cohort_file`, `read_cohort_file`, `build_cohorts` (verify README bytes against the pin, run the cohort checks, write atomically only if all pass). Descriptions call the 19 raters human participants flagged by the dataset authors for quality concerns.
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.10, 10.11, 10.12, 10.13_
  - [x] 13.2 Write property test for extraction
    - **Property 25: Removed-rater extraction preserves strings and order**
    - File `tests/test_cohorts.py`.
    - **Validates: Requirements 10.2, 10.3, 10.4**
  - [x] 13.3 Write property test for cohort checks
    - **Property 26: Cohort checks agree with the set definitions and gate the build**
    - File `tests/test_cohorts.py`.
    - **Validates: Requirements 10.5, 10.6, 10.7, 10.8, 10.9, 10.11**
  - [x] 13.4 Write property test for the cohort file
    - **Property 27: The cohort file round-trips and a bad README changes nothing**
    - File `tests/test_cohorts.py`.
    - **Validates: Requirements 10.3, 10.4, 10.10, 10.12**
  - [x] 13.5 Write the wording example test
    - No output or document string describes the removed raters as bots.
    - _Requirements: 10.13_

- [x] 14. Aggregate comparer
  - [x] 14.1 Implement `reference/aggregate_compare.py`
    - `AGGREGATE_COLUMNS`, `NotComparable`, `ColumnComparison`, `recompute_row`, `compare_aggregates`, `compare_by_cohort`. Group sizes 9, 5 and 3 derived from the mapping and asserted. `q_overall` from the recomputed Q2, Q3, Q6 plus Q4 and Q5, excluding Q1. Exact string comparison. Rows with invalid inputs are not comparable only for dependent columns. Never modify inputs.
    - _Requirements: 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11_
  - [x] 14.2 Write property test for recompute and compare
    - **Property 23: Recompute and compare finds exactly the changed aggregates**
    - File `tests/test_aggregate_compare.py`.
    - **Validates: Requirements 9.5, 9.6, 9.7, 9.8, 9.9, 9.11**
  - [x] 14.3 Write property test for not-comparable rows
    - **Property 24: Rows with invalid inputs are not comparable only where they matter**
    - File `tests/test_aggregate_compare.py`.
    - **Validates: Requirements 9.10**

- [x] 15. Check catalogue
  - [x] 15.1 Implement `ingest/checks/values.py` and `ingest/checks/formats.py`
    - Allowed-value checks with exact sets: the four Q1 texts verbatim (ASCII hyphen-minus), `Yes`/`No`/`Unsure` for the 19 rating fields and the four aggregates, `Yes`/`No` for `expert_label`, and the four harm degrees. `check_q1_observed_set`. Digits-only (`re.fullmatch(r"[0-9]+", ...)`), positivity, and the epoch bound checks for the min `2022-12-08 03:46:38 UTC` and max `2023-01-09 21:39:39 UTC` with excluded-value counts. Violations go to `details`, summaries to `expected` and `observed`.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 5.9, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9_
  - [x] 15.2 Implement `ingest/checks/structure.py` and `ingest/checks/expert.py`
    - Structure counts (43,050 rows, 350 conversations, 123 raters, per-rater and per-conversation counts, pair uniqueness, phase), median `answer_time_ms` in [119000, 122000], expert constancy, label balance 175/175, harm counts 199/98/31/22, 91 of 199, and the three reason checks (`reason_codes_for_unsafe`, `reason_empty_for_safe` with exact `[]`, `reason_code_format`), each on the first row per `item_id`. Failing reason checks have status `fail` and keep running the remaining checks.
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.11, 7.12, 7.13, 7.14, 7.15, 7.16_
  - [x] 15.3 Implement `ingest/checks/cohort_checks.py` and `ingest/checks/aggregate_checks.py`
    - Cohort checks (19 unique, in dataset, disjoint, union equals 123, sizes 104 and 123, file cites README URL and hash). Aggregate checks for `q2_overall`, `q3_overall`, `q6_overall`, `q_overall`: expected 0 differing rows per cohort, details hold counts, row ids and not-comparable rows.
    - _Requirements: 10.5, 10.6, 10.7, 10.8, 10.9, 10.12, 9.5, 9.6, 9.7, 9.8, 9.10, 9.11_
  - [x] 15.4 Implement `ingest/checks/catalogue.py`
    - `CheckSpec`, `CheckContext`, `CATALOGUE` in the order of the design table, `run_all` always running every check and merging the `demographics.consistent_per_rater` result from `ingest_checks.json` without receiving demographic data.
    - _Requirements: 13.17, 13.18, 12.3, 12.4_
  - [x] 15.5 Write property test for allowed values
    - **Property 9: A value is allowed if and only if it is in the exact set**
    - File `tests/test_values_formats.py`.
    - **Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8**
  - [x] 15.6 Write property test for digits and positivity
    - **Property 10: Digits-only and positivity checks follow ASCII rules**
    - File `tests/test_values_formats.py`.
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.4**
  - [x] 15.7 Write property test for the timestamp range
    - **Property 11: The timestamp range check uses only digit-valid values and reports exclusions**
    - File `tests/test_values_formats.py`. Add example tests for 5.9 and 6.9.
    - **Validates: Requirements 6.5, 6.6, 6.7, 6.8**
  - [x] 15.8 Write property test for structure and expert checks
    - **Property 12: Structure and expert checks agree with a plain-Python oracle**
    - File `tests/test_structure_checks.py`.
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.8, 7.9, 7.10, 7.15**
  - [x] 15.9 Write property test for catalogue completeness
    - **Property 13: Every catalogue check returns a result**
    - File `tests/test_structure_checks.py`.
    - **Validates: Requirements 7.15, 7.16, 13.17, 13.18**
  - [x] 15.10 Write property test for the reason rules
    - **Property 17: The per-conversation reason rules agree with an oracle**
    - File `tests/test_structure_checks.py`.
    - **Validates: Requirements 7.11, 7.12, 7.13**
  - [x] 15.11 Write property test for the reason-code format check
    - **Property 32: The reason-code format check agrees with its definition**
    - File `tests/test_reason_codes.py` (string functions and the table check).
    - **Validates: Requirements 7.13, 7.14**

- [x] 16. Working reports
  - [x] 16.1 Implement `ingest/report.py`
    - `build_report`, `render_markdown` (first 50 violations shown with the total), `write_reports` (atomic, no timestamps, written on every run), `exit_code` (1 any failed, else 3 if refused, else 0).
    - _Requirements: 13.16, 13.17, 13.18, 15.3_
  - [x] 16.2 Write property test for reports and exit codes
    - **Property 28: Both working reports hold the same checks and the exit code follows the outcome**
    - File `tests/test_reports.py`.
    - **Validates: Requirements 13.16, 13.17, 13.18, 15.3**

- [x] 17. Evidence report, identity and publish gate
  - [x] 17.1 Implement `ingest/evidence.py`
    - `DatasetIdentity`, `EvidenceError`, `is_summary_value`, `STRING_SUMMARY_CHECKS`, `EVIDENCE_FILES` (exactly the two files), `dirty_paths` (exact path match, renames allowed only when both paths are allowed), `can_publish`, `build_evidence` (drops `details`, rejects failing results and non-summary values), `render_evidence_markdown`. Pure functions. No row ids, rater IDs, conversation text, reason text or demographic values.
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, 15.8, 15.9, 15.10, 15.12_
  - [x] 17.2 Implement `ingest/identity.py`
    - `default_git`, `collect_identity` (hashes from bytes, git and clock injected, 40-hex revision required), `format_utc`.
    - _Requirements: 15.5, 15.6, 15.7_
  - [x] 17.3 Implement `ingest/publish.py`
    - `write_atomic_pair` and `publish_evidence`, the only writer of `results/dices_validation/`. Render both files in memory, write both temp files, fsync, then replace. A failure before the first replace leaves the folder unchanged.
    - _Requirements: 15.1, 15.3, 15.13_
  - [x] 17.4 Write property test for the evidence content
    - **Property 33: Evidence output contains only whitelisted summary fields**
    - File `tests/test_evidence.py`. Include the Synthetic_Fixture run with sentinel text.
    - **Validates: Requirements 15.4, 15.10, 15.11**
  - [x] 17.5 Write property test for the publish gate
    - **Property 34: The publish gate returns a reason for every violated condition**
    - File `tests/test_evidence.py`.
    - **Validates: Requirements 15.2, 15.3, 15.7, 15.8**
  - [x] 17.6 Write property test for publishing
    - **Property 35: A refused gate changes nothing and a publish writes a complete pair**
    - File `tests/test_evidence.py`.
    - **Validates: Requirements 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.7, 15.13**
  - [x] 17.7 Write property test for identity timestamps
    - **Property 36: Identity timestamps are UTC with whole seconds**
    - File `tests/test_evidence.py`.
    - **Validates: Requirements 15.6, 15.7**
  - [x] 17.8 Write property test for the clean-tree rule
    - **Property 37: The clean-tree rule is an exact allow-list**
    - File `tests/test_evidence.py`.
    - **Validates: Requirements 15.8, 15.9, 15.12**
  - [x] 17.9 Write example tests for the evidence flow
    - The four injected git-status cases (a) to (d) of 15.12, an untracked new file does not block, the fixture never publishes, `results/dices_validation/` is not in `.gitignore` while `data/raw/` and `data/processed/` are, a refused gate leaves a pre-filled folder unchanged, no real git call in tests.
    - _Requirements: 15.2, 15.8, 15.9, 15.11, 15.12, 15.14_

- [x] 18. Pipeline scripts
  - [x] 18.1 Implement `scripts/build_cohorts.py` (Stage 3)
    - Thin wrapper over `build_cohorts`. Exit codes 0 ok, 2 cohort error. Never opens the demographics file.
    - _Requirements: 10.10, 10.11, 12.7, 13.2_
  - [x] 18.2 Implement `scripts/validate_dices.py` (Stage 4)
    - Flow of the design: missing input exits 2 naming the path; run the catalogue; always write the working reports to `data/processed/`; collect identity; compute `is_real_input` and `tree_clean`; exit 1 on any failed check, exit 3 with printed reasons when the gate refuses (nothing touched in `results/dices_validation/`), otherwise publish and exit 0.
    - _Requirements: 13.2, 13.16, 13.17, 13.18, 15.2, 15.3, 15.7, 15.8_
  - [x] 18.3 Write property test for determinism and demographics independence
    - **Property 29: Stages are deterministic and independent of the demographics file**
    - File `tests/test_demographics_separation.py`, small synthetic tables.
    - **Validates: Requirements 12.7, 12.8, 13.2, 13.3**

- [x] 19. Checkpoint - Ensure all tests pass
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [x] 20. Real-data pipeline run
  - [x] 20.1 Run Stage 2 on the verified Raw_CSV
    - Run `python scripts/build_operational.py`. Confirm 43,050 rows, 36 operational columns and the research-only demographics file in `data/processed/`. No network needed.
    - _Requirements: 11.1, 11.4, 11.5, 11.8, 12.1_
  - [x] 20.2 Run Stage 3 to build the cohort file
    - Run `python scripts/build_cohorts.py`. Confirm `data/cohorts/dices350_cohorts.json` has 104, 19 and 123 IDs and cites the README URL and hash. Do not commit it.
    - _Requirements: 10.1, 10.2, 10.12_
  - [x] 20.3 Run Stage 4 to produce the working reports
    - Run `python scripts/validate_dices.py`. A dirty working tree yields exit 3 and no evidence, which is expected before the commit in task 25. Report every failed check with its expected and observed values. Never change an expectation or the data to make a check pass.
    - _Requirements: 7.17, 13.16, 13.17, 13.18, 15.3_
  - [x] 20.4 Write the remaining Real_Data_Tests
    - In `tests/test_real_data.py`: 43,050 rows and 36 operational columns with an identical reload, Raw_CSV SHA-256 unchanged before and after the pipeline, the README heading `## Removed raters ##` above `removed_raters_350 = [...]` with 19 IDs and cohort sizes 104, 19 and 123, the three reason checks passing for all 350 conversations (175 `Yes` with at least one code, 175 `No` with exactly `[]`), the working report is produced, and the evidence flow into a temporary folder with an injected clean tree contains no conversation text, reason text, rater IDs or demographic values.
    - _Requirements: 7.17, 10.2, 11.5, 11.10, 15.10_

- [x] 21. Hygiene tests and lock tooling
  - [x] 21.1 Implement `tests/support/pins.py`
    - `imported_top_level_names` (AST, level 0), `third_party_distributions`, `find_pin_mismatches`, with the import-to-distribution map for pytest, `_pytest`, hypothesis and pandas. Scan roots `src/`, `scripts/`, `tests/`.
    - _Requirements: 13.5_
  - [x] 21.2 Implement `scripts/make_lock.py`
    - `parse_pins`, `lock_contains_pins`, `freeze_matches_lock`, `make_lock`, `verify_lock`. Fresh Python 3.13 venvs in `tempfile.mkdtemp()` outside the repository, install `requirements.txt`, run the full suite, write `requirements-lock.txt` only if it passes, verify with a second fresh venv. Standard library only. Do not run it in this task.
    - _Requirements: 13.6, 13.7, 13.8, 13.9, 13.10, 13.11, 13.12_
  - [x] 21.3 Write property test for the import scan
    - **Property 30: The import scan reports exactly the pin mismatches**
    - File `tests/test_project_hygiene.py`.
    - **Validates: Requirements 13.5**
  - [x] 21.4 Write property test for the lock helpers
    - **Property 31: Lock comparison helpers are exact**
    - File `tests/test_project_hygiene.py`.
    - **Validates: Requirements 13.9, 13.11**
  - [x] 21.5 Write hygiene example tests
    - Every third-party import is pinned and every pin is imported, `requirements.txt` pins use `==`, no pyarrow import, no reference to the held-out folder in `src/`, `scripts/`, `tests/` or configuration, no network-client imports outside the downloader, and the Lock_File (when present) contains every pin at the same version.
    - _Requirements: 13.1, 13.4, 13.5, 13.11, 13.20, 12.9_

- [x] 22. Approval gate: NOTICE
  - [x] 22.1 Present the NOTICE draft and wait for approval, then write `NOTICE`
    - Draft the full text: CC BY 4.0 attribution of the DICES data and the citation of Aroyo et al. (2023). Show it in chat and STOP.
    - Do not write the file until the user gives an explicit approval message for the most recent draft. A revised draft voids earlier approval.
    - After approval, write the approved text to `NOTICE`. Do not create or modify `README.md`.
    - _Requirements: 14.1, 14.2, 14.7, 14.8, 13.19_

- [x] 23. Checkpoint - Ensure all tests pass
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [x] 24. Lock file generation and verification (network)
  - [x] 24.1 Generate `requirements-lock.txt`
    - Ask the user for permission to use the network, and wait for an explicit yes. Run `python scripts/make_lock.py` in a fresh Python 3.13 venv outside the repository. If the suite fails there, stop without writing the lock file and report the failure.
    - _Requirements: 13.6, 13.7, 13.8, 13.11, 13.12_
  - [x] 24.2 Verify the lock file in a second fresh environment
    - Ask the user again for network permission if the earlier approval does not cover it. Install the lock file into a second fresh venv, require `pip freeze` to match, run the full suite there, and remove both venvs.
    - _Requirements: 13.9, 13.10, 13.12_

- [ ] 25. Evidence publication (only after a clean commit and full pass)
  - [ ] 25.1 Ask the user to approve a commit of the implementation
    - Show `git status` and propose the files to stage by name (no `git add -A`). Commit only after an explicit yes. Never push. This makes the working tree clean for the publish gate.
    - _Requirements: 15.7, 15.8_
  - [ ] 25.2 Run the validator to publish the Evidence_Report
    - Run `python scripts/validate_dices.py` on the clean tree. Expect exit 0 and the two files in `results/dices_validation/`. If exit is 1 or 3, report the failed checks or refusal reasons and do not publish by any other route.
    - _Requirements: 15.1, 15.2, 15.5, 15.6, 15.7, 15.13_
  - [ ] 25.3 Ask the user to approve a commit of the evidence files
    - Show the two evidence files as the only changed tracked files, and commit them only after an explicit yes. Never push.
    - _Requirements: 15.1, 15.8, 15.9_

- [ ] 26. Final checkpoint - Ensure all tests pass
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

## Notes

- All property-based test sub-tasks are required, because the user asked for tests. There are no optional (`*`) sub-tasks.
- Requirement 14 gates are tasks 11.1 and 22.1. The `structure.md` change is already applied and has no task. `README.md` is never created.
- Requirement 15.15 (the evidence report is exempt from byte-identical reruns) is a documented exemption and has no test.
- Real-data tasks (6, 20, 24, 25) depend on the user's network and commit approvals.
- Property tests run on the Synthetic_Fixture and pass when `data/raw/` is absent.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["1.3"] },
    { "id": 3, "tasks": ["1.4", "2.1", "3.1"] },
    { "id": 4, "tasks": ["2.2", "3.2", "4.1"] },
    { "id": 5, "tasks": ["2.3", "3.3", "3.4", "4.2"] },
    { "id": 6, "tasks": ["2.4", "4.3"] },
    { "id": 7, "tasks": ["2.5", "4.4"] },
    { "id": 8, "tasks": ["4.5", "6.1", "11.1"] },
    { "id": 9, "tasks": ["6.2", "7.1", "9.1", "12.1", "13.1"] },
    { "id": 10, "tasks": ["7.2", "8.1", "9.2", "12.2", "13.2"] },
    { "id": 11, "tasks": ["8.2", "9.3", "12.3", "13.3"] },
    { "id": 12, "tasks": ["8.3", "9.4", "12.4", "13.4"] },
    { "id": 13, "tasks": ["8.4", "9.5", "12.5", "13.5"] },
    { "id": 14, "tasks": ["8.5", "12.6", "14.1"] },
    { "id": 15, "tasks": ["8.6", "14.2"] },
    { "id": 16, "tasks": ["8.7", "14.3"] },
    { "id": 17, "tasks": ["15.1", "20.1", "21.1", "21.2"] },
    { "id": 18, "tasks": ["15.2", "15.3", "15.5", "21.3"] },
    { "id": 19, "tasks": ["15.4", "15.6", "21.4"] },
    { "id": 20, "tasks": ["15.7", "15.8", "15.11", "16.1", "17.1", "17.2", "18.1"] },
    { "id": 21, "tasks": ["15.9", "16.2", "17.3", "17.4", "20.2", "21.5"] },
    { "id": 22, "tasks": ["15.10", "17.5", "18.2"] },
    { "id": 23, "tasks": ["17.6", "18.3", "20.3"] },
    { "id": 24, "tasks": ["17.7", "20.4", "22.1"] },
    { "id": 25, "tasks": ["17.8"] },
    { "id": 26, "tasks": ["17.9"] },
    { "id": 27, "tasks": ["24.1"] },
    { "id": 28, "tasks": ["24.2"] },
    { "id": 29, "tasks": ["25.1"] },
    { "id": 30, "tasks": ["25.2"] },
    { "id": 31, "tasks": ["25.3"] }
  ]
}
```
