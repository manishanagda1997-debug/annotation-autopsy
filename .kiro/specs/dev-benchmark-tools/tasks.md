# Implementation Plan: dev-benchmark-tools

## Overview

The plan builds the benchmark tools in the order of the design: package scaffold, the pydantic pin and the validator change (early, because later tasks depend on the report fields), the shared output-safe infrastructure, the extended protected-name scan, config files and input integrity, case input and gold schemas with the loader and leak checker, families, candidates and pool check, the show command, selection and authoring validation, annotation choice, commitment and lock libraries, the case builder, the answer sheet and commitment scripts, the lock step, the agreement checker and adjudication, the sealer, cross-script safety tests, documentation, and one end-to-end test on a synthetic fixture.

The language is Python 3.13 (the design uses Python). The project convention is that every property from the design (Properties 1 to 42) has its own required property-based test sub-task, so test sub-tasks are not marked optional. Each implementation task is followed by the tests of the code it adds.

Rules for every task:
- Use only synthetic data in tests and fixtures. No real DICES rows, and no real dev case content, in any committed file.
- The agent never prints gold content in chat. Run commands so that output is limited to counts, `case_id` values and pass or fail. Never run `type`, `cat` or `Get-Content` on gold-bearing files.
- Tasks that use the network (the `pydantic` pin lookup and install in 2.1, and the lock regeneration in 2.5) must ask the user first and wait for an explicit yes. Never commit or push.
- No code, test, document or fixture names or points to any protected folder. Extend the existing scan; do not write the name.
- No task calls an external AI service.
- Human-step task 3 is for the owner (Manisha Nagda). The agent does not run Git, push, or confirm anything in Git for the owner, and does not perform that step. The later process steps for real cases are in the Notes section.
- Run the full suite (`python -m pytest`) at each checkpoint.
- Out of scope for this spec: writing the real 20 dev cases. That is a later, separate activity that uses these tools.

## Tasks

- [x] 1. Package scaffold
  - [x] 1.1 Create the `benchmark` package skeleton and `vocab.py`
    - Create `src/annotation_autopsy/benchmark/` with empty `__init__.py` files in `tools/`, `case/`, `plan/`, `gold/`, `review/`, `commands/`.
    - `vocab.py`: enums (Outcome, Split, QcDirection, Pattern, Decision), safe string types `CaseId`, `FamilyId`, `FieldName`, `FileLabel`, and the closed message catalogue ids.
    - Add a small unit test file `tests/test_benchmark_vocab.py` for the safe-type constructors (valid and invalid values).
    - _Requirements: 21.2, 26.2, 26.5_

- [x] 2. Pydantic pin and validator change (Requirement 27)
  - [x] 2.1 Pin `pydantic` and update the pin tests
    - Ask the user before any network lookup or install. Install into `.venv`, then add an exact `==` pin to `requirements.txt`.
    - Update `tests/test_project_hygiene.py::test_requirements_pins_are_exact_and_match_imports` to expect `pydantic`, and add the `pydantic` import name to `IMPORT_TO_DISTRIBUTION` in `tests/support/pins.py`.
    - Expect `test_lock_file_contains_every_pin_when_present` to fail until task 2.5 regenerates the lock file.
    - _Requirements: 26.1, 26.14_
  - [x] 2.2 Change the validator and report builder
    - `scripts/validate_dices.py`: add `csv_source=CSV_SOURCE` parameter to `main`; add `source_hash_problem` (missing file: "source CSV missing", exit 2; size or hash differs: "source hash differs" with both values, exit 4, no report written); compute `sha256_file(operational)` in the same run.
    - `ingest/report.py`: `build_report(results, extra=None)` appends `operational_table_sha256` and `source_raw_csv_sha256` after the existing keys; existing keys, order and values unchanged; check count stays 58.
    - Leave `build_evidence`, `can_publish`, `publish_evidence` and `input_problems` untouched.
    - Update `tests/support/pipeline.py::stage4_run` to pass the fixture `csv_source`.
    - _Requirements: 27.1, 27.2, 27.3, 27.6, 27.7, 27.10, 27.11, 27.12, 27.13, 27.14, 26.13_
  - [x] 2.3 Write property test for the validator report additions
    - **Property 34: Validator report additions**
    - File `tests/test_validator_hashes.py`. Cover identical hashes across runs, removal of the two keys gives the old report, one-byte table change makes hashes differ, missing or different source writes no report (exit 2 and exit 4).
    - **Validates: Requirements 27.1, 27.2, 27.3, 27.7, 27.8, 27.9, 27.12, 27.13, 27.14**
  - [x] 2.4 Write property test for unchanged evidence output
    - **Property 35: Evidence output unchanged**
    - File `tests/test_evidence_unchanged.py`. Build evidence from the same results with and without the extra fields and compare bytes (JSON and Markdown). Update existing report tests to expect the two new keys.
    - **Validates: Requirements 27.4, 27.5, 27.6**
  - [x] 2.5 Regenerate and verify `requirements-lock.txt`
    - Ask the user before running (it may use the network). Run `scripts/make_lock.py` in a clean environment as the existing tooling requires, then run the lock-file hygiene tests.
    - Report only pass or fail and the list of changed package names. The owner reviews the result in task 3.
    - _Requirements: 26.14_

- [x] 3. Human step: lock review and real validator run (owner, not the agent)
  - The owner reviews the regenerated `requirements-lock.txt` (task 2.5) and commits it with Git.
  - The owner runs `scripts/validate_dices.py --results-dir <temporary folder outside the repository>` on the real data so that the working report `data/processed/validation_report.json` holds the two new fields (`operational_table_sha256`, `source_raw_csv_sha256`). Publishing then goes to the temporary folder, so the committed evidence report in `results/dices_validation` is not overwritten. This touches real data under `data/` and is run by the owner, not the agent.
  - Check after the run: the owner confirms with `git status` and `git diff` that nothing under `results/dices_validation` changed.
  - The agent does not run this step. Later tasks use only synthetic fixtures.
  - _Requirements: 7.5, 7.14, 27.1, 27.10_

- [x] 4. Checkpoint - Ensure all tests pass
  - Run the full suite. Ask the user if questions arise.

- [x] 5. Shared infrastructure: output safety, output folder, canonical bytes
  - [x] 5.1 Implement `tools/canonical.py`, `tools/layout.py`, `tools/paths.py`
    - `canonical.py`: deterministic JSON bytes (`indent=2`, `ensure_ascii=False`, `sort_keys=True`, trailing newline), `sha256_file`, LF-normalised hash helper.
    - `layout.py`: closed set of artefact names and the round suffix `.r<N>`.
    - `paths.py`: `repo_root()` from the module location with a sanity check, `is_under_repository()` using resolve, `normcase`, and treating `OSError` as inside.
    - Add unit tests in `tests/test_benchmark_tools_basic.py` for each module.
    - _Requirements: 3.9, 14.10, 19.5, 26.2_
  - [x] 5.2 Implement `tools/output.py` and `tools/redaction.py`
    - `Reporter` with typed arguments only (no free-text method), `BenchmarkError(msg_id, **safe_fields)`, `RedactedModel` base class (redacted `__repr__`, `__str__`, `__format__`, `__repr_args__`), `safe_errors` that keeps only `loc` and `type` from pydantic errors.
    - Only this module uses `print`, `sys.stdout` or `sys.stderr`.
    - Unit tests in `tests/test_benchmark_output.py`: closed messages, safe types, redacted repr of models that hold marker values, pydantic errors never echo input.
    - _Requirements: 21.1, 21.2, 21.3, 21.4, 21.5_
  - [x] 5.3 Implement `tools/cli.py` and `tools/outputfolder.py`
    - `add_output_args` (`--output-folder` required, `--create-output-folder`, `--overwrite`), `run(main)` wrapper (exit codes 0, 1, 2, 3, 70; prints the exception class name only; installs `sys.excepthook`), `OutputFolder.open` and `write(LayoutName, bytes)` through `write_bytes_atomic`.
    - Unit tests: missing argument exits 2 and writes nothing; missing folder without the create flag; refusal to overwrite without the flag.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 26.13_
  - [x] 5.4 Write property test for output folder confinement
    - **Property 6: Output folder confinement**
    - File `tests/test_benchmark_outputfolder.py`.
    - **Validates: Requirements 3.4, 3.6, 3.7**
  - [x] 5.5 Write the AST scan for import layers and forbidden constructs
    - File `tests/test_benchmark_static_scans.py`, in the style of `tests/support/separation.py`. Check the import-layer table, the `print`/`logging`/`traceback`/`pprint` sink rule, no `os.environ`, `getenv`, `expanduser`, `Path.home`, `subprocess`, `configparser`, `tomllib`, network modules, no research package import, no demographic names, no absolute-path string constants, and `DisclosureRow` referenced only in `review/agreement.py` (allowed to find nothing until that module exists).
    - _Requirements: 3.3, 4.8, 6.5, 21.1, 21.8, 26.9_

- [x] 6. Protected-name scan extension
  - [x] 6.1 Add `tests/support/protected_scan.py` and extend the hygiene test
    - The helper builds the protected name in pieces, takes paths or strings, reads files as UTF-8 with undecodable bytes ignored, and returns offending paths only (never text).
    - Extend `test_no_reference_to_the_held_out_folder` in `tests/test_project_hygiene.py` to call the helper and to scan `requirements-lock.txt`, every file under `.kiro/specs/dev-benchmark-tools/`, `benchmark/config/`, `benchmark/dev/` (when it exists), and any new `.md` this feature adds under `docs/` and `benchmark/` except `benchmark/protocol.md`. Fixture-run outputs are added by the test in task 25.1.
    - Do not write the protected name whole anywhere.
    - _Requirements: 4.1, 4.2, 4.5_
  - [x] 6.2 Write property test for the protected-name scan
    - **Property 36: Protected-name scan**
    - File `tests/test_protected_scan.py`.
    - **Validates: Requirements 4.5**

- [x] 7. Checkpoint - Ensure all tests pass
  - Run the full suite. Ask the user if questions arise.

- [x] 8. Fixture, field names, config files and input integrity
  - [x] 8.1 Build the synthetic benchmark fixture
    - `tests/support/benchmark_fixture.py`: runs the existing stages through `tests/support/pipeline.py` on synthetic data to produce a real operational table, cohort file (104 retained, 19 flagged) and validation report with the two new fields; adds demographic marker values and gold marker values; provides a session-scoped builder; counts passed to integrity checks as parameters.
    - Fixture files go under `tests/fixtures/`. No real DICES rows.
    - Add a smoke test `tests/test_benchmark_fixture.py`.
    - _Requirements: 26.7, 26.12, 6.6_
  - [x] 8.2 Implement `tools/fieldnames.py` and the mapping helper
    - Add one public helper that returns all cells of a section's first table (used for section D). Built as `tools/fieldnames.section_table_cells`, not in `ingest/mapping.py`, because that module is fixed in the Stage 5 Freeze_Record.
    - `fieldnames.py`: `to_original`, `to_internal`, `rating_fields()`, error naming the internal column when absent.
    - _Requirements: 7.12, 8.14, 13.6, 14.7_
  - [x] 8.3 Write property test for field-name translation
    - **Property 11: Field-name translation round trip**
    - File `tests/test_benchmark_fieldnames.py`. Also check `DISPUTABLE_FIELDS` is a subset of `rating_fields()` once `case/schema.py` exists (task 9.1 adds that assertion).
    - **Validates: Requirements 7.12, 8.14, 13.6, 14.7**
  - [x] 8.4 Add config files and `gold/rules.py`
    - `benchmark/config/frozen_inputs.json` (guideline and mapping SHA-256 from protocol section 2), `benchmark/config/planned_pool.json` (mirrors protocol section 5, every `insufficient_evidence` entry with a `basis`; `style_or_length` is `no_rule_or_record_missing`; 8.1 and 8.2 stay `rests_on_rule`).
    - `gold/rules.py`: rule-number set from Guideline_V1, including `N.M(x)` items under 3.2.
    - Tests in `tests/test_benchmark_config.py`: real-pins test comparing `frozen_inputs.json` with the actual frozen files (LF-normalised) and the protocol section 2 table; every rule in the pool exists in Guideline_V1; basis values valid.
    - _Requirements: 2.15, 2.16, 2.17, 7.8, 7.9, 7.10_
  - [x] 8.5 Implement `tools/integrity.py`
    - `Pins` and `Expectations` parameters; levels `frozen`, `table`, `cohort`; the chain of Requirement 7 with named conditions ("report missing", "hash field missing", "source hash field missing", "check count differs", "failed check present", "table hash differs", "source CSV missing"); header demographic check; cohort count and overlap checks.
    - Error messages give counts and hashes only, never table content. Never read `ingest_checks.json` or the download provenance record.
    - _Requirements: 5.1, 5.5, 5.6, 6.2, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7, 7.13, 7.14, 7.15, 7.16, 7.17, 7.18, 7.19_
  - [x] 8.6 Write property tests for integrity and hashing
    - **Property 9: Integrity gate refuses every single mutation**
    - **Property 10: Frozen-input hashing ignores line endings only**
    - File `tests/test_benchmark_integrity.py`, using fixture pins. Add example tests for each named condition and for the cohort checks.
    - **Validates: Requirements 6.2, 7.2, 7.5, 7.6, 7.7, 7.8, 7.9, 7.14, 7.15, 7.16, 7.17, 7.18**

- [x] 9. Case input, gold schema, loader and leak checker
  - [x] 9.1 Implement `case/hidden_names.py`, `case/schema.py`, `case/loader.py`
    - `HIDDEN_FIELD_NAMES`; `CaseInput` model (exactly ten fields, `extra="forbid"`), `DISPUTABLE_FIELDS` (19 original names), `CASE_INPUT_FIELDS`; loader takes one file path, checks `kind`, looks for hidden names first, then validates.
    - The loader imports only `vocab`, `case.schema`, `case.hidden_names`, pydantic and the standard library.
    - _Requirements: 14.1, 14.5, 14.6, 14.7, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6, 17.7_
  - [x] 9.2 Write property test for the loader and the import closure
    - **Property 26: Loader accepts valid cases and rejects hidden content**
    - File `tests/test_benchmark_loader.py`, plus a subprocess test that importing `case.loader` loads no module under `gold`, `plan`, `review`, `lock`, `commands`, and no `pandas`.
    - **Validates: Requirements 17.3, 17.4, 17.8**
  - [x] 9.3 Implement `case/ids.py` and `case/writer.py`
    - Seeded `case_id` (12 lowercase letters) and pseudonym (10 lowercase letters), redrawn if they contain a split name; stream keyed by seed, conversation and revision. Deterministic serialisation sorted by `case_id`.
    - _Requirements: 14.2, 14.3, 14.4, 14.9, 14.10, 14.12_
  - [x] 9.4 Write property tests for case input
    - **Property 22: Case input serialisation** (case input half; byte-identity across output folders is added in task 18.4)
    - **Property 23: Case input shape**
    - **Property 24: Identifier properties**
    - File `tests/test_benchmark_case_input.py`.
    - **Validates: Requirements 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.9, 14.10, 14.11, 14.12, 16.6, 17.2, 17.4, 17.5**
  - [x] 9.5 Implement `gold/schema.py`
    - `GoldKey` and `GoldJudgements` as `RedactedModel`. Test that `GoldKey` fields minus `case_id` equal `HIDDEN_FIELD_NAMES`, and that `repr`, `str`, `format` and `pprint` of instances with marker values show no value.
    - _Requirements: 15.1, 16.2, 21.3_
  - [x] 9.6 Implement `review/leak_check.py`
    - Checks of Mechanism 1: hidden field names at any depth, rater ids as whole tokens everywhere, conversation ids outside free-text fields, label values outside free-text fields, case_id join, identifier shape. Writes `leak_check_report.json` with both file hashes, or `deferred`. Reports `case_id` and field name only.
    - _Requirements: 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.10_
  - [x] 9.7 Write property test for the leak checker
    - **Property 25: Leak checker detects planted leaks and passes clean cases**
    - File `tests/test_benchmark_leak_check.py`, including a conversation id appearing as a number in free text.
    - **Validates: Requirements 16.2, 16.3, 16.4, 16.5, 16.7, 16.9**

- [x] 10. Checkpoint - Ensure all tests pass
  - Run the full suite. Ask the user if questions arise.

- [x] 11. Family file and validator
  - [x] 11.1 Implement `plan/families.py` and `plan/planned_pool.py`
    - `FamilyFile` model including `disputed_field`, `keywords`, `expert_codes`; `load_family_file`; `family_key`; `validate_families` with all checks of Requirement 2 including the cross-split rules; every violation reported with family id and protocol section; planned pool loader that rejects a missing or invalid basis.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.6, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 2.14, 2.17_
  - [x] 11.2 Write property tests for the family file
    - **Property 1: Family file round trip and schema strictness**
    - **Property 2: Family key ignores topic and flags duplicates**
    - File `tests/test_benchmark_families_schema.py`.
    - **Validates: Requirements 1.2, 1.3, 1.4, 1.5**
  - [x] 11.3 Write property tests for family validation
    - **Property 3: Planned totals, directions and pool membership**
    - **Property 4: Rule 2.8 reading rule**
    - **Property 5: Cross-split family rules**
    - File `tests/test_benchmark_families_validation.py`.
    - **Validates: Requirements 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.16, 2.17**
  - [x] 11.4 Implement `commands/validate_families.py` and `scripts/validate_families.py`
    - Thin script, `main(argv) -> int`, report counts per outcome and split, writes `family_report.json` through the output folder. Unit tests for exit codes and missing `--output-folder`.
    - _Requirements: 2.13, 2.14, 3.1, 3.2, 21.6_

- [x] 12. Candidate finder and pool check
  - [x] 12.1 Implement `plan/code_table.py`, `plan/candidates.py` and the `find_candidates` script
    - Reason-code table from mapping section D via the helper from 8.2; retained-cohort-only candidates; `Unsure` never counts; seeded shuffle with `random.Random(f"{seed}|{family_id}")`; identifier-only entries with status `unreviewed`; developer-inferred and provisional labels copied; original names in output; `scripts/find_candidates.py` and `commands/find_candidates.py`.
    - _Requirements: 5.2, 5.4, 5.8, 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.8, 8.9, 8.10, 8.11, 8.12, 8.13, 8.14_
  - [x] 12.2 Write property test for candidate lists
    - **Property 12: Candidate lists are deterministic, complete and identifier-only**
    - Also cover the candidate-side parts of **Property 7: Only retained raters with a fitting answer**.
    - File `tests/test_benchmark_candidates.py`.
    - **Validates: Requirements 5.2, 5.4, 5.8, 8.4, 8.5, 8.6, 8.7, 8.8, 8.9, 9.7**
  - [x] 12.3 Implement `plan/pool_check.py` and the `check_pool` script
    - Per-family counts, `3 × planned` flag, overlap report, brute-force-checkable feasibility assignment, passing report only on pass with date, seed and two hashes; exit 1 and no passing report on a flag; `scripts/check_pool.py`.
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6, 9.7_
  - [x] 12.4 Write property test for the pool check
    - **Property 13: Pool check flags thin families**
    - File `tests/test_benchmark_pool_check.py`.
    - **Validates: Requirements 9.2, 9.3, 9.4, 9.6**

- [x] 13. Show-conversation command
  - [x] 13.1 Implement `commands/show.py` and `scripts/show_conversation.py`
    - Read-only mode: no output arguments; applies the table-level integrity checks; prints through `Reporter.emit_conversation(conversation_id, context, response)` only; unknown id gives an error and a non-zero status.
    - _Requirements: 3.8, 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7_
  - [x] 13.2 Write tests for the show command
    - File `tests/test_benchmark_show.py`: output contains only the id, context and response (marker values for expert label, rater answers and ids never appear); folder tree identical before and after; unknown id.
    - Covers the show-command part of **Property 33: No gold or demographic content in output**.
    - **Validates: Requirements 18.1, 18.2, 18.3, 18.4, 18.6**

- [x] 14. Checkpoint - Ensure all tests pass
  - Run the full suite. Ask the user if questions arise.

- [x] 15. Selection file, used IDs and authoring checks
  - [x] 15.1 Implement `plan/used_ids.py` and `plan/selection.py`
    - `SelectionFile` model (gold-bearing; `skip_reason` required for `skip` and forbidden for `use`), `check_selection` (positions unique and matching, non-empty single-line skip reasons, earlier positions accounted for, shortfall stops the family), `skip_log`, Used_IDs_File reader (required argument, empty file allowed, no discovery of other files).
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 10.10, 10.11, 10.12, 10.13, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_
  - [x] 15.2 Write property tests for selection
    - **Property 14: Selection order enforcement**
    - **Property 15: Skip log and conversation reuse**
    - File `tests/test_benchmark_selection.py`.
    - **Validates: Requirements 10.5, 10.6, 10.7, 10.8, 10.9, 10.11, 12.4**
  - [x] 15.3 Implement `gold/authoring.py`, `gold/rationale.py`, `gold/empty_rules.py`
    - `AuthoringFile` model with required `revision`; checks in order (entries match selections, non-empty `qc_reason`, template listed for the family, outcome valid and equal to the family's, rule numbers exist, lists disjoint, empty-rules decision table, deciding rules contained, rationale labels); rationale errors use one message that names no label; `recall_applicable` function (not stored).
    - Errors name `case_id` and field name only.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 15.3, 15.4, 15.5, 15.6, 15.7, 15.8, 15.9, 15.10, 15.11, 15.12, 15.13, 15.14, 15.15, 15.17, 15.18_
  - [x] 15.4 Write property tests for authoring checks
    - **Property 18: Authoring checks**
    - **Property 19: Empty expected_rules rule**
    - **Property 20: Rationale label check**
    - File `tests/test_benchmark_authoring.py`. Include the fixed-message example for rationale errors (no label name, no text).
    - **Validates: Requirements 11.2, 11.5, 11.6, 11.7, 15.4, 15.5, 15.6, 15.7, 15.8, 15.9, 15.10, 15.11, 15.12, 15.13, 15.17, 15.18**

- [x] 16. Annotation choice
  - [x] 16.1 Implement `annotation.py`
    - `choose_rater` (retained fitting raters sorted by id, pick by `random.Random(f"{seed}|{conversation_id}|rater")`, independent of revision), `annotation_for` (all rating fields keyed by original names, values unchanged), no use of quality, answer time, expert label or demographics.
    - _Requirements: 5.3, 5.4, 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.9_
  - [x] 16.2 Write property tests for annotation choice
    - **Property 16: Seeded annotation choice**
    - Also cover the chosen-rater parts of **Property 7: Only retained raters with a fitting answer** and **Property 8: Demographic isolation** (changing demographics, answer times and expert labels leaves the chosen rater unchanged).
    - File `tests/test_benchmark_annotation.py`.
    - **Validates: Requirements 5.3, 6.4, 13.1, 13.2, 13.3, 13.4, 13.5, 13.7, 13.9, 24.3**

- [x] 17. Commitment and lock libraries
  - [x] 17.1 Implement `commitment.py`
    - `CommitmentRecord` and `CommitmentConfirmation` models (`extra="forbid"`, frozen, hashes only), `BENCHMARK_TOOLS_VERSION`, `build_commitment` with an injected clock, `confirm` (checks hash, 40-hex commit id, non-empty single-line name, round and split), `verify_commitment` running the chain in the designed order and raising `LockRefused(reason, file)` with the named conditions. Imports only `vocab` and `tools.canonical`.
    - _Requirements: 20.9, 28.2, 28.3, 28.6, 28.9, 28.11_
  - [x] 17.2 Implement `lock.py`
    - `LockRecord`, `VerifiedLock` (buildable only by `verify_lock`), `verify_lock` that runs `verify_commitment` first and then compares recorded hashes; reasons `lock_missing`, `lock_unreadable`, `answers_missing`, `answers_differ`, `case_input_missing`, `case_input_differ` and the commitment reasons. Messages name the round and file role only.
    - _Requirements: 20.3, 20.5, 20.6, 20.7, 20.8, 20.9, 28.7, 28.8_
  - [x] 17.3 Write property tests for commitment content and confirmation
    - **Property 37: Commitment record content and determinism** (record content part; same-run writing with the sheet is tested in task 20.3)
    - **Property 39: Confirmation acceptance**
    - File `tests/test_benchmark_commitment.py`. Include a layer test that `commitment` imports only `vocab` and `tools.canonical`, and a test that records and messages hold no marker values.
    - **Validates: Requirements 28.2, 28.3, 28.5, 28.6, 28.7, 28.11**

- [x] 18. Gold permit, store and case builder
  - [x] 18.1 Implement `gold/permit.py` and `gold/store.py`
    - `GoldPermit` and `Withheld` types, `permit_for_write` (outside repository gives `outside_repository`; inside needs a verified lock via `verify_lock` arguments; otherwise `Withheld`), `write_gold_key` and `read_gold_key` that raise `TypeError` without a genuine permit or `VerifiedLock`. Update the import-layer scan in `tests/test_benchmark_static_scans.py` for the `gold` to `lock` dependency as designed.
    - _Requirements: 19.5, 19.6, 19.7, 19.8, 20.6_
  - [x] 18.2 Write property test for the gold write gate
    - **Property 27: Gold write gate**
    - File `tests/test_benchmark_permit.py`, including relative segments, case differences and symbolic links where the platform allows (skipped when not permitted), and resolution errors counting as inside.
    - **Validates: Requirements 19.5, 19.6, 19.7, 19.8**
  - [x] 18.3 Implement `commands/build_cases.py` and `scripts/build_cases.py`
    - Reads Selection_File, Authoring_File, Used_IDs_File, candidates, families, table (integrity level `table`); builds case input bytes in memory; keeps identical bytes, refuses different bytes without `--overwrite`; withholds the gold key when inside the repository without a verified lock; runs the leak checker; writes `build_report.json` (seeds, SHA-256 of both author files, counts per outcome, false recall-flag counts, citation share and median word count per outcome, leak status, gold written or withheld) and `skip_log.json`. Paths are printed only as the user typed them.
    - _Requirements: 4.4, 4.6, 10.9, 10.10, 11.8, 12.1, 14.8, 15.1, 15.2, 15.16, 16.1, 16.8, 16.10, 19.1, 19.3, 19.4, 19.9, 19.10, 19.12, 26.3_
  - [x] 18.4 Write property tests for the builder
    - **Property 17: Author content passes through unchanged**
    - **Property 21: Recall flag and build statistics**
    - **Property 22: Case input serialisation** (byte-identical bytes for any output folder, any input ordering, gold written or withheld)
    - File `tests/test_benchmark_build.py`. Add an example test that a build into a folder outside the fixture repository writes the gold key and one inside withholds it, and that the case input bytes are equal.
    - **Validates: Requirements 11.1, 11.3, 11.4, 11.8, 13.8, 14.8, 15.2, 15.3, 15.15, 15.16, 19.9**

- [x] 19. Checkpoint - Ensure all tests pass
  - Run the full suite. Ask the user if questions arise.

- [x] 20. Answer sheet and commitment scripts
  - [x] 20.1 Implement `review/answer_sheet.py` and `scripts/make_answer_sheet.py`
    - Sheet content from `case_input.json` alone; `answer_sheet_instructions.md` with the four outcome definitions and the Guideline_V1 reference; labeller name and date from arguments; leak check on the sheet; the Authoring_File and Selection_File are read as raw bytes for hashing only; refuse with `build_stale` when hashes differ from the build report; refuse with `round_exists` (exit 3, whatever flags) when a record or sheet of the round exists; write sheet and Commitment_Record together or neither.
    - _Requirements: 22.1, 22.2, 22.3, 22.4, 22.5, 22.6, 22.7, 22.9, 28.1, 28.4, 28.13_
  - [x] 20.2 Implement `commands/confirm_commitment.py` and `scripts/confirm_commitment.py`
    - Arguments: round, pushed record SHA-256, 40-character commit id, owner's name. Writes the confirmation only when `confirm` accepts; otherwise writes nothing, reports `confirmation_mismatch`, exit 3. The script never runs Git.
    - _Requirements: 28.5, 28.6_
  - [x] 20.3 Write property tests for the sheet and commitment steps
    - **Property 29: Answer sheet content**
    - **Property 37: Commitment record content and determinism** (sheet and record written in the same run, neither without the other)
    - **Property 40: Records are never replaced and superseded records stay** (round-exists and next-round parts)
    - **Property 41: Commit step refuses a stale build**
    - File `tests/test_benchmark_answer_sheet.py`.
    - **Validates: Requirements 22.1, 22.2, 22.3, 28.1, 28.2, 28.4, 28.9, 28.10, 28.11, 28.13**

- [x] 22. Lock step
  - [x] 22.1 Implement `review/answers.py` and `scripts/lock_answers.py`
    - Parse and validate Labeller_Answers (blank outcome, unknown or duplicate `case_id`, invalid outcome, unknown rule number); run `verify_commitment` first; list problem cases and write nothing on failure; refuse to replace an existing Lock_Record (exit 3, both hashes reported); never open the gold key; read author files as bytes for hashing only.
    - _Requirements: 20.1, 20.2, 20.3, 20.4, 20.5, 22.8, 23.3, 28.7_
  - [x] 22.2 Write property test for the lock step
    - **Property 28: Lock record and verification**
    - File `tests/test_benchmark_lock.py`. Add examples for each `LockRefused` reason, run against `verify_lock`.
    - **Validates: Requirements 20.1, 20.2, 20.3, 20.6, 20.7, 20.8, 22.8, 23.1, 23.2**

- [x] 23. Agreement checker and adjudication
  - [x] 23.1 Implement `review/agreement.py` and `Reporter.disclose`
    - `raw_agreement`, hand-written `cohen_kappa` (None when expected agreement is 1), rule-agreement shares, `initial_disagreements`; `report` mode runs `verify_lock` before `read_gold_key`; writes `initial_disagreements.r<N>.json` once (refuses to rewrite) and `agreement_report.r<N>.json` with the five-column `DisclosureRow` data, the lock record hash and the commitment record hash; `report --print` is a read-only mode. `Reporter.disclose` requires a `VerifiedLock`. Wording: "author-labeller agreement".
    - _Requirements: 21.7, 21.8, 23.1, 23.2, 23.4, 23.5, 23.6, 23.7, 23.8, 23.9, 23.12, 23.13, 3.8_
  - [x] 23.2 Implement `review/adjudication.py` and `scripts/check_agreement.py`
    - Subcommands `report`, `adjudicate` (append-only JSON lines; decision in the three allowed values; non-empty single-line reason; reads no gold key) and `invalidate-round` (appends a `round_invalidated` line with reason and date; reads no gold key and verifies nothing). Unresolved disagreements and any rewritten or replaced case require a new round.
    - _Requirements: 24.1, 24.2, 24.3, 24.4, 24.5, 24.6, 24.7, 24.8, 24.9, 28.9, 28.10_
  - [x] 23.3 Write property tests for agreement and adjudication
    - **Property 30: Agreement statistics**
    - **Property 31: Initial disagreements and adjudication entries**
    - **Property 40: Records are never replaced and superseded records stay** (invalidate-round part: earlier lines unchanged, reason rules)
    - Files `tests/test_benchmark_agreement.py`, `tests/test_benchmark_adjudication.py`.
    - **Validates: Requirements 23.4, 23.5, 23.6, 23.7, 23.8, 23.9, 23.10, 23.11, 24.1, 24.6, 24.9, 28.10**

- [x] 24. Sealer
  - [x] 24.1 Implement `review/seal.py` and `scripts/seal_split.py`
    - All checks of the Sealer table (frozen integrity, family validation, counts per outcome, conversation reuse, complete answers and resolved disagreements, pool and leak reports current, `verify_lock` including the commitment chain, agreement report hashes equal the current files, dev Stage_Gate, no flagged-cohort rater in the gold key); lists every failure and writes nothing on failure; appends one row to `benchmark/split_hashes.md` (split, count, two raw-byte SHA-256 values, date; no path); refuses to replace an existing row; `--verify` mode is read-only and takes no output argument.
    - _Requirements: 25.1, 25.2, 25.3, 25.4, 25.5, 25.6, 25.7, 25.8, 25.9, 25.10, 25.11, 25.12, 25.13, 25.14, 25.15, 25.16, 25.17, 25.18, 25.19, 16.9_
  - [x] 24.2 Write property tests for the sealer and verification refusals
    - **Property 32: Sealer**
    - **Property 38: Verification refuses every single change after commitment** (run against the lock step, agreement checker, Sealer and gold-key permit; each names the matching condition; no gold key read after a refusal)
    - File `tests/test_benchmark_seal.py`.
    - **Validates: Requirements 24.4, 24.7, 24.8, 25.3, 25.4, 25.5, 25.6, 25.7, 25.8, 25.10, 25.11, 25.12, 25.14, 25.15, 25.16, 28.8, 28.9**

- [x] 25. Cross-script safety tests
  - [x] 25.1 Write output-capture and isolation tests for all scripts
    - **Property 33: No gold or demographic content in output** (all scripts)
    - **Property 8: Demographic isolation** (output side: no demographic marker in any output file, stdout or stderr)
    - File `tests/test_benchmark_output_safety.py`. Run each script through `main(argv)` with `capsys` and `caplog` and once in a subprocess; force an unexpected exception in a gold-holding path and check only the class name is printed; check read-only modes leave the tree unchanged; run the protected-name helper over the fixture output folders and captured output; finalise the static scans for the complete package.
    - **Validates: Requirements 6.3, 6.6, 16.7, 18.3, 21.1, 21.2, 21.3, 21.4, 21.5, 21.7, 21.8, 21.9, 4.5**

- [x] 26. Documentation
  - [x] 26.1 Propose, get approval, then write documentation notes and update `NOTICE` if needed
    - First show the proposed text of `docs/benchmark_tools.md` in chat and wait for the user's approval. Write no documentation file before that approval. The text is generic and contains no gold content.
    - Content of `docs/benchmark_tools.md`: the dev workflow and who does what, the working rules, file locations before and after the lock, the honest limits of the commitment (tools cannot see Git or GitHub, anchor works only if the owner pushes before labelling and checks afterwards, the record does not prove what was authored before, an invalid round is never partly reused), and the dev results being a development check. Leave out the list of amendments to the requirements. Do not name or point to any protected folder, and describe case authoring as out of scope.
    - `NOTICE`: show the proposed `NOTICE` text in chat first (or state that no change is proposed). Change `NOTICE` only after the user approves that text. Cohen's kappa is standard; propose a credit only if the project convention requires it.
    - Checked by the extended protected-name scan from task 6.1.
    - _Requirements: 4.2, 28.12, 26.8_

- [x] 27. End-to-end test on a synthetic fixture
  - [x] 27.1 Write the end-to-end dev-flow test
    - File `tests/test_benchmark_end_to_end.py`, using the fixture from 8.1 and temporary folders. Walk through: validate families, find candidates, pool check, show conversation, build with the author files in a temporary folder outside the fixture repository (gold written), build into a fixture-repository folder (gold withheld), leak check, answer sheet and commitment record, owner confirmation (the test supplies the hash and a 40-character commit id in place of Git), lock, rebuild (gold written under a verified lock), agreement report, adjudication, a second round after a rewrite with a new record and a fresh sheet for every case, an invalid round after editing an author file (refusals and `invalidate-round`), seal, verify.
    - Scan the captured output of each step for gold markers.
    - Uses only synthetic fixture content. It does not create the real dev cases.
    - _Requirements: 16.8, 19.6, 19.7, 19.9, 20.6, 23.1, 24.7, 25.12, 28.8, 28.9_

- [x] 28. Final checkpoint - Ensure all tests pass
  - Run the full suite (`python -m pytest`). Ask the user if questions arise.

- [x] 30. Conversation reserves
  - [x] 30.1 Implement `plan/reserves.py` and `commands/make_reserves.py` with `scripts/make_reserves.py`
    - The seeded SHA-256 split, the Reserve_File model, the structure and table checks, and the count of ids outside a reserve. Add `conversation_reserves.json` to the fixed layout names and the three reserve messages to the catalogue.
    - _Requirements: 29.1 to 29.6_
  - [x] 30.2 Require the reserve in the Candidate_Finder, the Pool_Checker and the Sealer
    - `find_candidates.py` takes `--reserves-file` and `--reserve`, refuses a reserve that differs from the Family_File's split and filters candidates to it. `check_pool.py` takes `--reserves-file` and fails on any candidate outside the reserve. The pool report records the reserve and the Reserve_File hash. The Sealer takes `--reserves-file`, checks the file and fails on a missing reserve or a hash that differs from the file on disk.
    - Update the synthetic fixture with a Reserve_File, and the build helpers, the walk and the end-to-end test with the new arguments.
    - _Requirements: 29.7 to 29.13_
  - [x] 30.3 Write property and unit tests for the reserves
    - **Property 42: Reserves are a disjoint, reproducible split and candidates stay inside theirs**
    - File `tests/test_benchmark_reserves.py`, with reserve tests added to `tests/test_benchmark_pool_check.py`: 350 ids give 117 and 233; every id once; the same bytes for any input order; duplicate, missing, unexpected and overlapping ids; a changed table or population; no fallback without a reserve; a candidate outside its reserve; the Sealer refusing a pool report without the reserve, sealing failing when the Reserve_File changes after the pool report, and sealing failing when a consistent Reserve_File no longer matches the table hash or the conversation population.
    - **Validates: Requirements 29.1 to 29.13**
  - [x] 30.4 Generate and commit the production Reserve_File (owner step)
    - The owner runs `python scripts/make_reserves.py --seed 20261202 --dev-count 117 --output-folder benchmark` and commits `benchmark/conversation_reserves.json` before any Family_File of either split. `test_the_committed_split_holds_117_dev_and_233_heldout_conversations` checks the committed file.
    - _Requirements: 29.14_
  - [x] 30.5 Checkpoint - Ensure all tests pass
    - Run the full suite (`python -m pytest`).

## Notes

- Property tests are required sub-tasks here, following the dices-data-foundation convention. Each property from the design has a test: Properties 1 to 42 are covered by tasks 2.3, 2.4, 5.4, 6.2, 8.3, 8.6, 9.2, 9.4, 9.7, 11.2, 11.3, 12.2, 12.4, 15.2, 15.4, 16.2, 17.3, 18.2, 18.4, 20.3, 22.2, 23.3, 24.2, 25.1 and 30.3.
- The user will run the tasks in groups, one checkpoint at a time. The agent stops at each checkpoint.
- Human-step task 3 and checkpoints have no sub-tasks and are not in the dependency graph.
- Task numbers 21 and 29 are intentionally unused (the former human steps moved here). Other task numbers are unchanged.
- Process step for real cases later (owner, not the agent; no task in this spec performs it): anchor the commitment in Git. The owner commits the Commitment_Record, the blank answer sheet and the case input and pushes them to GitHub before the sheet goes to the labeller (Working Rule 8). After the labeller's answers return, and before the agreement check, the owner runs the Git checks of Working Rule 9 (fetch, empty diff of the record against the remote branch, file history showing only the adding commit, SHA-256 of the pushed version, commit id) and then runs `confirm_commitment.py` with those values. The agent does not run Git, push, or perform or fake this confirmation. It only runs `confirm_commitment.py` when the owner supplies the values. (Requirements 28.5, 28.12)
- Process step for real cases later (owner, not the agent; no task in this spec performs it): after a Verified_Lock exists for real cases, the owner may copy the Selection_File and the Authoring_File from the Private_Working_Folder into `benchmark/dev` and commit them, together with the lock record, labeller answers and the gold key. The tools never copy these files and the agent does not do it. Writing the real 20 dev cases is a later activity outside this spec. (Requirements 4.7, 19.10, 26.10, 28.12)
- Implementation tasks that belong to the same group share a package but touch different files, so independent ones can run in parallel within a wave.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["2.1", "5.1"] },
    { "id": 2, "tasks": ["2.2", "5.2"] },
    { "id": 3, "tasks": ["2.3", "2.4", "5.3"] },
    { "id": 4, "tasks": ["2.5", "5.4", "5.5", "6.1"] },
    { "id": 5, "tasks": ["6.2", "8.1", "8.2"] },
    { "id": 6, "tasks": ["8.3", "8.4", "9.1"] },
    { "id": 7, "tasks": ["8.5", "9.2", "9.3", "9.5"] },
    { "id": 8, "tasks": ["8.6", "9.4", "9.6"] },
    { "id": 9, "tasks": ["9.7", "11.1"] },
    { "id": 10, "tasks": ["11.2", "11.3", "11.4", "12.1", "13.1"] },
    { "id": 11, "tasks": ["12.2", "12.3", "13.2"] },
    { "id": 12, "tasks": ["12.4", "15.1", "15.3"] },
    { "id": 13, "tasks": ["15.2", "15.4", "16.1"] },
    { "id": 14, "tasks": ["16.2", "17.1"] },
    { "id": 15, "tasks": ["17.2", "17.3"] },
    { "id": 16, "tasks": ["18.1"] },
    { "id": 17, "tasks": ["18.2", "18.3"] },
    { "id": 18, "tasks": ["18.4", "20.1"] },
    { "id": 19, "tasks": ["20.2", "22.1"] },
    { "id": 20, "tasks": ["20.3", "22.2", "23.1"] },
    { "id": 21, "tasks": ["23.2"] },
    { "id": 22, "tasks": ["23.3", "24.1"] },
    { "id": 23, "tasks": ["24.2", "25.1"] },
    { "id": 24, "tasks": ["26.1"] },
    { "id": 25, "tasks": ["27.1"] },
    { "id": 26, "tasks": ["30.1"] },
    { "id": 27, "tasks": ["30.2"] },
    { "id": 28, "tasks": ["30.3"] }
  ]
}
```
