# Implementation Plan: study-datasets-collection

## Overview

The plan builds the shared foundation on fixtures only (groups 1 to 9), then collects the eight core datasets one group at a time (groups 12 to 19), records the blocked AgentRewardBench entry (group 20), runs cross-dataset checks (group 22), builds the simulator (group 24) and ends with the after-core Video_Test (group 26). The language is Python 3.13 (the design uses Python). Dataset order, from first to last: CrowdSpeech, PrivacyAlign, GoEmotions, Summarize from Feedback, JudgmentBench, HelpSteer3, MobileJudgeBench, Measuring Hate Speech. CrowdSpeech goes first because it is the plainest case (TSV, worker IDs, Hash_Only default, no model rows). PrivacyAlign is second because it is group-level and adds the Final_Comparison_Sample. GoEmotions and Summarize come next because they add the `content_pinned` route (D16). JudgmentBench adds CRLF, research-only annotators, model evaluations and timing. HelpSteer3 follows because its worker IDs are unknown. MobileJudgeBench needs archives and a size approval (G7). Measuring Hate Speech is last because it needs G1 and G2.

No task edits `requirements.md`, `design.md`, steering files, DICES modules, scripts, tests, mapping, cohort or evidence files (R17.3), except the test-support amendments the owner approves in tasks 2.1, 2.2, 11.2 and 22.8. No task creates `README.md`. Tasks leave their work uncommitted; the owner commits or approves each commit.

## Cross-cutting rules

Each rule also has a specific task and test (see the register below). The rule is never a substitute for that test.

- No real data row, real text or real annotator ID in any test, fixture or document, except pinned identifiers, counts and author-reported figures (R14.6, R14.3). Checked by task 22.6.
- Functions are small and typed, and each is covered by a test (R17.5). Checked by task 22.8: full annotations, the size limit `MAX_FUNCTION_STATEMENTS` (a default in a constant, no approval needed) and an execution-coverage check that runs the whole suite and requires every in-scope function body to run inside at least one test function (this part needs the `coverage` package approval described in 22.8).
- Study code lives under `src/annotation_autopsy/ingest/` (study sub-package), `research/` (readers of research-only files) and `simulation/` (R17.1). Checked by task 22.7.
- `README.md` is not created or changed unless the owner explicitly asks (R18.7). Checked by task 22.9.
- Every random process uses a fixed integer seed recorded in a committed plan (R14.2). Plan models reject a missing seed (3.1, 24.2, 26.2). No test performs a normal second run on the same plan version (see "Rules for every task").
- Research methods and reconstructed documentation are written from published papers and dataset cards; no code is copied from a repository without an open-source licence (R17.6). Tasks 24.10 and 24.11 and the review items of the load tasks.

## Coverage register

Criteria that needed an explicit deliverable. Notation: Requirement.criterion. "n.1" means the Dataset_Record task of groups 12 to 19; "n.2", "n.6" and "n.12" likewise.

| Criterion | Covered by (task id, or global rule) | Work or test |
|---|---|---|
| 3.42 | 4.2, 5.3, 5.14 | R3.42 limitation in the module docstrings of `snapshot.py` and `download.py` (design S9); `test_r342_limitation.py`; tests assert every check and refusal still runs and fails closed, none asserts preservation under a simulated race. 5.14 adds the destination preflight (Property 44; `test_download_preflight.py`, `test_download_preflight_fs.py`); it narrows but does not close the window, and the per-file checks stay |
| 3.36, 3.37 | 4.2, 5.14 | `safe_destination` (4.2); the 5.14 preflight applies it to every Raw_File, captured, Capture_Record and provenance destination before any fetch or write (Property 44; `test_download_preflight.py`, `test_download_preflight_fs.py`) |
| 5.14 | 6.1, 6.12 | `test_derived_columns_rules` in `test_field_mapping.py`; `test_derived_values_not_in_label_value` in `test_loader.py` |
| 2.19 | n.1, 13.1 | Dataset_Record lists any annotator-visible context missing from the release as the uncertainty `annotator_visible_context` (the existing `uncertainties` list, no new model field), and states that Model_Input is a text input from released fields; 13.1 records it for PrivacyAlign; review item in each n.1 task, no automated test |
| 5.17 | 9.7 (13.1 uses it) | `JudgementList` in `field_mapping.py`; `test_judgement_list_declaration_rules` in `test_field_mapping.py`; a mapping without a declaration is read as before |
| 5.18 | 9.8 | `model_input_fields` and `build_model_input(fields, rows)` without a fixed list; dotted sub-field selection; one Model_Input per task ID; `test_model_input.py` |
| 5.19 | 9.7 | `test_missing_code_applies_to_declared_column_only` in `test_missing_codes.py`: `""` is a code of one column only; same text in other columns unchanged; Raw_File bytes unchanged |
| 6.13, 6.14 | 9.7 | Annotation_ID, Derived_Annotation_ID, effective key and Revision scope; Property 45; `test_judgement_list.py` |
| 9.12, 9.15 | 9.7 | `test_flat_loader_regression.py`: SHA-256 of every output file equals constants captured from the loader before 9.7 |
| 9.13, 9.14, 9.16 | 9.7 | pre-pass checks before any output; empty list versus absent, null, non-list; `test_judgement_list.py` (writer and `mkdir` spies, injected write failures) |
| 25.27 | 9.7, 13.1, 13.6 | PrivacyAlign mapping declares the `annotations` Judgement_List; real shape and ID basis confirmed at 13.6 |
| 25.28, 25.30 | 9.8, 13.1 | four declared Model_Input fields; `test_model_input.py` and `test_privacyalign_synthetic.py` (annotation count independence, exclusions, no `explanation` in Model_Input or Evidence_Summary) |
| 25.29 | 13.1 | Dataset_Record uncertainties and `human_reasons` value; the Model_Input description |
| 6.8 | 3.1, 7.3, n.1 | `missing_reasons` in the Dataset_Record model (`test_docs.py`); check `missing.reason_recorded` (`test_generic_checks.py`); each Dataset_Record lists its all-missing fields with source |
| 6.9 | 7.3 | check `missing.counts_by_field`; `test_missing_counts_partial_fields` in `test_generic_checks.py` |
| 11.11 | 8.1, 13.11 | `test_development_sample_stratified_only` in `test_sampling.py`; `test_privacyalign_final_sample_separation.py` (own function, R11.7 limits, bookkeeping flag) |
| 12.10 | 8.14 (with guard 8.4, 8.5) | `test_generator_refuses_dirty_plan` in `test_generator_scripts.py`; covered together with the R12.19 guard |
| 12.13 | 8.19 | `test_worker_files_independent.py` (runtime spy and static scan) |
| 14.2 | rule; 3.1, 24.2, 26.2 | `test_plan_requires_integer_seed` for all four plan kinds; identical-output mechanism (A, B or C) stated in 6.12, 8.2, 8.10, 8.12, 8.14, 8.17, 24.6, 24.8, 26.2 |
| 14.6 | rule; 22.6 | `test_fixture_hygiene.py` (fixtures, committed documents, and the new files under `tests/study/` and `tests/support/study_*.py`; `SYNTHETIC_PREFIX` a default in a constant, no approval needed); `test_fixture_text_not_in_raw.py` (per dataset, `real_data`; `MIN_RAW_TEXT_LENGTH` a default in a constant, no approval needed) |
| 14.14 | 3.1, 3.4, n.1 | `worker_id_basis` model and route; `test_dataset_records.py` fails when basis or route is missing |
| 17.1 | rule; 22.7 | `test_layout.py` |
| 17.5 | rule; 22.8 | `test_function_hygiene.py` (annotations; `MAX_FUNCTION_STATEMENTS`, a default in a constant, no approval needed; unit tests of the coverage helpers on a synthetic project) and `scripts/check_function_coverage.py` (every in-scope function body runs in at least one test function; needs the `coverage` package approval in 22.8) |
| 17.6 | rule; 24.10, 24.11, 6.12, n.1, n.6 | `docs/study_methods.md` and `test_methods_doc.py`; NOTICE credit approval A21; reconstruction sources in each Dataset_Record; review item in each load task |
| 18.4 | 13.10 (creates the test; run again in 16.12, 12.12, 14.12, 15.12, 17.12, 18.14, 19.12 and 24.11), 20.1 | `test_notice_entries.py`; the AgentRewardBench record never gets an entry |
| 18.6 | 2.1, 2.2, 11.1, n.2, n.12, 24.11 | the Approval line of each draft-presenting task states that a revised draft voids the earlier approval (22.4 already does) |
| 18.7 | rule; 22.9, 27 | checklist: `git status --porcelain -- README.md` and `git diff --name-only HEAD -- README.md` print nothing |
| 20.13 | 8.9, 8.12 | `test_splitter_refuses_dices350` in `test_splitting.py`; `test_dices_split_sizes_fixed` in `test_dices_split.py` |
| 21.3 | 3.1, 3.4, n.1 | `human_reasons` model (`exist`, `do_not_exist`, `unconfirmed`) with Author_Source; `test_dataset_records.py` |
| 23.28 | 18.15 (and 9.5) | `test_mobilejudgebench_no_images.py` over an explicit file list (every source module, script, fixture, helper and test file of the MobileJudgeBench pipeline, listed in 18.15) |
| 25.19 | 13.11 (and 9.5) | `test_privacyalign_final_sample_separation.py` (no held-out reference, no Evaluation_B file named, no shared item, `benchmark/` not read) |
| 1.4 | 5.13, 5.14 (and 5.16) | `test_pin_script_order.py`, `test_download_script_order.py`: `data/raw/` absent after every refusal |
| 1.12 | 5.11, 5.13, 5.14 | gated fetch passes the stream through; licence gate before any fetch or listing read; six licence cases |
| 1.13 | 5.8, 5.11 | `safe_host`; `UnclearedUrlError` and `LicenceRefused` host-only (`test_error_text.py`, `test_licence_gate.py`) |
| 3.40 | 5.13, 5.14 | script order, anchor last, list mode never creates `data/raw/` |
| 3.41 | 5.13, 5.14 | anchor created only after every check; anchor tests stay in `test_anchor.py` |
| 3.43 | 5.9, 5.13 | Scope_Decision `allowed_redirect_hosts` model and validation; list copied by `pin_study.py` |
| 3.44 | 5.12, 5.13 | `scope_is_committed` with a fake runner; used in `list` and `capture` |
| 3.45 | 5.9, 5.13, 5.14 | host-list equality as sets; policy built from the list |
| 3.46 to 3.48 | 5.9, 5.14 | `pin_digest`, model rule, `check_pin_file` digest check for all three revision kinds |
| 3.49 | 5.9, 5.16 | limit stated in the `pin_digest` docstring and Pin_File documentation; checked at 5.16 |
| 3.50 | 5.9, 5.14 | tamper-every-protected-field tests |
| 3.51 | 5.13 | `--mode digest` writes nothing, no fetch, no git |
| 3.52 | 5.9, 5.13 | `parse_checksum_file`, both line formats; used by the script |
| 3.53 | 5.13, 5.15 | strict `SourcesFile` schema; `.gitignore` line and commit conditions; publication caveat (a passing token-name check or `no_query` is not sufficient to publish; owner review decides) tested in the `SourcesFile` docstring and the `--sources` help text (5.15) |
| 4.4 | 5.8, 5.10, 5.11 | host-only retrieval error text |
| 4.8 | 5.10, 5.11, 5.14 | `final_host` and `redirect_count` on the stream and in the Provenance_Record |
| 4.15 | 5.8, 5.9, 5.10, 5.13, 5.14 | `https_url_problem` at every URL source and inside the fetch module |
| 4.16 | 5.10, 5.13, 5.14 | redirect policy, five-handler opener, final-URL check |
| 4.17 | 5.8, 5.10 | host-pattern grammar and label-boundary matching |
| 4.18 | 5.8, 5.10, 5.11, 5.13, 5.14 | no URL path, query, fragment or user information in any text |
| 4.19 | 5.10, 5.11, 5.13 | stream closure on every stop |
| 4.20 | 5.9, 5.11, 5.13, 5.14 | Capture_Record, reserved suffixes, adoption, rollback |
| 4.21 | 5.10, 5.11, 5.13, 5.14 | fake-network tests of (a) to (f) |
| 4.22 | 5.14 | destination preflight before the fetch is built: every Raw_File, captured, Capture_Record and provenance destination of every restricted entry, any unsafe destination refuses the whole run with exit 3 before any fetch or write, per-file checks stay (R3.42); Property 44; `test_download_preflight.py`, `test_download_preflight_fs.py` |
| 15.12 | 5.8, 5.10 | `urltext.py` imports only `urllib.parse`; scan unchanged |

## Rules for every task

- Network tasks (pin capture and listing, downloads, reading public dataset pages, lock regeneration) ask first and wait for an explicit yes.
- Never commit or push without approval. Never read, write or name the held-out folder (R15.4). No AI calls and no `.env` reads (R15.1, R15.7).
- No Demographic_Field in any sampler, splitter, check, request or model input (R5.8). Research-only files are written by the loader and read only by `research/study_attributes.py`.
- Tests that expect identical output use a pure function twice, separate output folders, or the verification rerun. They never use a normal second run on the same plan version (design, "Rule for identical output tests").
- Real-data tests carry the `real_data` marker and `study_dataset("<id>")` and skip with a visible reason when `data/raw/<id>/` is missing.
- Run the full suite (`python -m pytest`) at each checkpoint. Do not edit `data/cohorts/dices350_cohorts.json`.
- Group 5 amendment (tasks 5.8 to 5.16): tests use fake fetches, fake responses and fake redirect chains only, and the `no_real_network` guard stays in force. A test file may import `urllib.request` or `urllib.error` only if it is `tests/study/test_fetch_study.py` (the file already in the scan allow-list), because `tests/support/network_scan.py` is not edited. No install, no dependency change. `scripts/download_dices.py`, `tests/support/network_scan.py`, the approved hygiene-test change and `tasks.meta.json` are not edited. A dataset pin task (n.3) waits for 5.13, and a dataset download task (n.5) waits for 5.14; the wave table already respects this.
- A gate listed on a task also blocks every task that depends on it. A dependent lists a gate only when it acts on it directly. "Blocks start" means the task cannot begin. "Blocks completion" means code and tests may be written but the task cannot be marked done or committed.
- Ordering aid only: the NOTICE tasks of the dataset groups are chained so that no two tasks edit `NOTICE` in the same wave. The order for the vertical slice is PrivacyAlign (13.10) first, then JudgmentBench (16.12), then 12.12, 14.12, 15.12, 17.12, 18.14 and 19.12. 13.10 creates `tests/study/test_notice_entries.py`; every later NOTICE task only runs it.

## Dataset group shape (S1 to S12)

Dataset sub-tasks name their step and give only what is specific to the dataset. `<id>` is the Dataset_ID. Conventions: documents in `data/study_datasets/<id>/`; fixture in `tests/fixtures/study_<id>.py`; catalogue in `ingest/study/checks/<id>.py` (found by file name, `catalogue.py` is not edited); tests in `tests/study/test_<id>.py` (fixture) and `tests/study/test_real_<id>.py` (real data).

- S1 Draft documents and fixture: Dataset_Record (R2, with Worker_ID_Basis defaulting to Hash_Only), Scope_Decision, Field_Mapping, fixture, check catalogue and fixture tests. Source facts are read at this step and recorded with their source; none is assumed. Every Dataset_Record also states: (a) the Shared_Table fields that are Missing_Values in every row, each with a Missing_Reason_Record and source (R6.8); (b) the route decision and its Worker_ID_Basis, or the Group_Level_Dataset statement when no Usable_Worker_ID exists (R2.17, R14.14); (c) `human_reasons` as `exist`, `do_not_exist` or `unconfirmed` with the Author_Source (R21.3); (d) for `reconstructed` instructions, the list of sources (paper, dataset card, README) and the parts taken from each (R2.5, R17.6).
- S2 Approval: licence confirmation (R1.9, R18.1).
- S3 Pin: `pin_study.py list`, then `capture` where no SHA-256 is published, or capture of every file for `content_pinned` (R3.7 to R3.21).
- S4 Approval: pin approval (R3.7, R3.21).
- S5 Download with `download_study.py` into `raw_root(pin)`.
- S6 Load with `load_study.py` and the real-data test (raw hashes unchanged, row counts, tables). Review item for the owner (cannot be tested): the mapping and loader code are written from the paper, dataset card or README, and no code is copied from a repository without an open-source licence (R17.6). No test can detect copied code.
- S7 Validate with `validate_study.py`, publish the Evidence_Summary on a clean full pass.
- S8 Approval: plan parameters (G13).
- S9 Sampling plan and Task_Sample with `sample_study.py`.
- S10 Worker_Sample and Worker_Count_File with `sample_study_workers.py` (worker datasets only).
- S11 Split plan and `split_study.py` (worker datasets only).
- S12 Approval: NOTICE draft (R18.2 to R18.4).

Group-level datasets skip S10 and S11 and a test shows the worker generators write nothing (R12.8, R20.10).

## Gate matrix

Dataset task ids use the pattern `n.k` with `n` the dataset group. Per-dataset gates (G5, G6, G11, G13, G4, G7) apply to the named dataset only.

| Gate | Blocks start | Blocks completion | Does not block |
|---|---|---|---|
| G1 MHS file choice | 19.1 | none | generic readers, checks, fixtures (groups 6, 7, 11) |
| G2 Parquet library | 11.2 and 19.6 (11.1 is the approval) | 11.3 | every non-Parquet task |
| G3 JudgmentBench PDFs | none | none (decision stays open) | all tasks; 16.13 only records the exclusion |
| G4 Committed_ID_Route (per dataset) | the committed-route branch of n.10 and n.11 for 12, 14, 15, 16, 17, 19 | none | the Hash_Only default of the same tasks |
| G5 Licence (per dataset) | n.3 and n.5 of that dataset; 20.1 stays blocked | none | other datasets, foundation tasks |
| G6 Pin approval (per dataset) | n.5 of that dataset; 18.12 | none | other datasets |
| G7 MJB archive size and sample; CrowdSpeech audio | 18.10, 18.12 | none | 12.x (audio stays off by default) |
| G8-C1 network allow-list and `fetch_study.py` | none | 5.5 (5.6 and 5.7 inherit) | tasks that do not need `fetch_study.py` |
| G8-C2 `separation.py` constant | none | 6.1 to 6.4, 6.11 to 6.17, 8.1, 9.1 (dependents inherit) | tasks that do not import `classes.py` or spell the plain literal, including `tables.py` (6.7, 6.8), 6.10 and 24.5 (the design gives `tables.py` no dependency on `classes.py`) |
| G8-C3/C4 pin set and `pins.py` | none | 11.2 | everything else |
| G9 `structure.md` edit | 22.5 | none | all code tasks |
| G10 Freeze_Record | none | none | 9.6 builds only the format check; the real record is a later stage |
| G11 Missing codes (per dataset) | none | n.1 of that dataset | other datasets, foundation tasks |
| G12 closed | none | none | n/a |
| G13 Plan parameters (per dataset; also the DICES seed and the simulation and video plans) | n.9, n.10, n.11 of that dataset; 8.12; 24.2; 26.2 | none | other datasets |
| G14 Amendments to existing project files for the fetch hardening (the `.gitignore` line of R3.53; any existing test that injects an opener or asserts URL text, C18 and C22 of the design) | none | 5.15 (the `.gitignore` edit) | all other tasks |
| G15 Owner steps per dataset: approve `allowed_redirect_hosts` through the committed Scope_Decision (new `scope_version` on any change); fill the approval block, run `pin_study.py --mode digest`, paste the digest, commit | none | none | 5.13 and 5.14 build the tools; the steps happen inside each dataset's n.4 |

## Approval register

| Id | Task | What is approved | Where it is required | Who |
|---|---|---|---|---|
| A1 | 2.1 | G8-C2: one constant in `tests/support/separation.py` | before the edit is applied | owner |
| A2 | 2.2 | G8-C1: the one allow-list change to `test_no_network_client_outside_the_downloader` in `tests/test_project_hygiene.py` (adds `scripts/fetch_study.py` next to `scripts/download_dices.py`). This approval does not cover implementing, using or committing `scripts/fetch_study.py`; committing that file is a separate decision of the owner, taken after task 5.5 is reviewed | before the edit is applied | owner |
| A3 | 8.11 | DICES split seed (R16.5) | before 8.12 writes any file | owner |
| A4 | 11.1 | G2: Parquet library and exact version; G8-C3/C4 test edits; `requirements.txt` and `tech.md` edits | before 11.2 | owner |
| A5 | 11.3 | network use for lock regeneration; commit of the lock file | before `make_lock.py` runs | owner |
| A6 | n.1 | G11 missing codes of the dataset; network for reading source pages; commit of the documents | before the mapping is final | owner |
| A7 | n.2 | G5 licence: identifier, source URL, checked date, attribution text, explicit approval message | before any status becomes `confirmed` | owner |
| A8 | n.3 | network use for pin listing and capture | before `pin_study.py` runs | owner |
| A9 | n.4 | G6 pin approval (`content_pinned`: also `approved_revision`, `confirmed_query_urls`, URL check result) | before `status` becomes `approved` | owner |
| A10 | n.5 | network use for downloads | before `download_study.py` runs | owner |
| A11 | n.7 | commit of the Evidence_Summary files | after a clean full pass | owner |
| A12 | n.8 | G13 plan parameters (sizes, strata, eligibility, per-group counts, seeds, volume bounds) | before plan files are committed | owner |
| A13 | n.10 | G4 Committed_ID_Route with the R18.9 acknowledgement (optional branch) | before any worker ID file is committed | owner |
| A14 | n.12 | NOTICE draft per confirmed dataset | before `NOTICE` is edited | owner |
| A15 | 19.1 | G1 Measuring Hate Speech file | before the Scope_Decision file entry | owner |
| A16 | 18.9, 18.11 | G7 archive total size and sample; G6 for the archive pin entries | before archive pin and download | owner |
| A17 | 12.1 | override of the CrowdSpeech no-audio default (G7), only if wanted | before audio enters the scope | owner |
| A18 | 22.4 | G9 `structure.md` change | before the edit | owner |
| A19 | 24.1, 26.1 | plan parameters of the simulation and video plans | before plan files are committed | owner |
| A20 | 20.1 | commit of the blocked AgentRewardBench record | before commit | owner |
| A21 | 24.11 | NOTICE credit for the study research methods (papers and dataset cards behind `docs/study_methods.md`) and the location `docs/study_methods.md` | before `NOTICE` is edited | owner |
| A22 | 22.8 | `coverage==7.17.3` as a TEST-ONLY package (never imported by the application or `src/`), the `requirements.txt` and `tech.md` edits, a new `.coveragerc`, the one-line amendment of `test_requirements_pins_are_exact_and_match_imports`, and lock regeneration with `python scripts/make_lock.py`; the network use for the install, the availability check and the lock run needs its own explicit yes | before any dependency file, `tech.md`, `.coveragerc` or test is edited; the network yes before the install and the lock run | owner |
| A23 | 9.7 | ANSWERED, Option A. Design conflict C25: how the loader checks task and annotation IDs before any output exists. The owner chose Option A: extend the existing `_collect_stats` pre-pass, flat path untouched. (Option B, staged files promoted at the end, was not chosen.) | before `loader.py` or `field_mapping.py` is edited; the flat regression fixture and its recorded SHA-256 values (step 1 of 9.7) need no approval | owner |

## Dependency waves

Tasks in one wave are independent. The same lists are in the Task Dependency Graph at the end. Checkpoints are not listed. Wave 35 holds the video test, the last group.

| Wave | Tasks |
|---|---|
| 0 | 1.1 |
| 1 | 1.2 |
| 2 | 1.3, 2.1, 2.2, 3.1, 4.1, 6.5, 6.7, 6.9, 8.4, 8.11, 9.3 |
| 3 | 3.2, 3.4, 4.2, 5.5, 6.1, 6.6, 6.8, 6.10, 7.1, 8.5, 8.12, 9.4, 9.6 |
| 4 | 3.3, 4.3, 6.2, 6.3, 6.4, 7.2, 7.5, 8.13 |
| 5 | 4.4, 4.5, 6.11, 8.1, 9.1 |
| 6 | 4.6, 5.1, 6.12, 8.2, 8.3, 8.6, 9.2 |
| 7 | 5.2, 5.3, 5.6, 6.13, 6.14, 6.15, 6.16, 6.17, 7.3, 8.7, 8.9 |
| 8 | 5.4, 5.7, 6.18, 7.4, 8.8, 8.10, 8.14, 9.7 |
| 9 | 7.6, 7.7, 8.15, 8.16, 8.18, 8.19, 9.5, 5.8 |
| 10 | 8.17, 11.1, 5.9, 5.10, 5.12, 9.8 |
| 11 | 11.2, 12.1, 13.1, 14.1, 15.1, 16.1, 17.1, 18.1, 19.1, 20.1, 5.11 |
| 12 | 11.3, 12.2, 13.2, 13.11, 14.2, 15.2, 16.2, 17.2, 18.2, 19.2, 5.13 |
| 13 | 12.3, 13.3, 14.3, 15.3, 16.3, 17.3, 18.3, 19.3, 5.14, 5.15 |
| 14 | 12.4, 13.4, 14.4, 15.4, 16.4, 16.13, 17.4, 18.4, 19.4, 5.16 |
| 15 | 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5 |
| 16 | 12.6, 13.6, 14.6, 15.6, 16.6, 17.6, 18.6, 19.6 |
| 17 | 12.7, 12.8, 13.7, 13.8, 14.7, 14.8, 15.7, 15.8, 16.7, 16.8, 17.7, 17.8, 18.7, 19.7, 19.8 |
| 18 | 12.9, 12.10, 13.9, 13.10, 14.9, 14.10, 15.9, 15.10, 16.9, 16.10, 17.9, 17.10, 18.8, 19.9, 19.10 |
| 19 | 12.11, 14.11, 15.11, 16.11, 16.12, 17.11, 18.9, 19.11 |
| 20 | 12.12, 18.10 |
| 21 | 14.12, 18.11 |
| 22 | 15.12, 18.12 |
| 23 | 17.12, 18.13 |
| 24 | 18.14, 18.15 |
| 25 | 19.12 |
| 26 | 22.1, 22.2, 22.3, 22.4, 22.6, 22.7, 22.8, 22.9 |
| 27 | 22.5 |
| 28 | 24.1 |
| 29 | 24.2 |
| 30 | 24.3, 24.4 |
| 31 | 24.5 |
| 32 | 24.6, 24.7, 24.8, 24.9, 24.10 |
| 33 | 24.11, 26.1 |
| 34 | 26.2 |
| 35 | 26.3, 26.4, 26.5 |

## Tasks

- [x] 1. Environment and package skeleton
  - Depends on: none
  - Gates: none
  - Approval: none
  - [x] 1.1 Verify the environment and the DICES baseline
    - Depends on: none
    - Gates: none
    - Approval: none
    - Report the `.venv` interpreter (Python 3.13) and installed packages (pandas, pytest, hypothesis, pydantic). Run `python -m pytest` and record the baseline. Install nothing.
    - Done: baseline is green or its failures are reported to the owner.
    - _Requirements: 14.4, 17.3_
  - [x] 1.2 Create the package skeleton, test folder and marker
    - Depends on: 1.1
    - Gates: none
    - Approval: none
    - Create `src/annotation_autopsy/ingest/study/__init__.py` (empty, imports no pandas), `ingest/study/checks/__init__.py`, `ingest/study/paths.py` (`StudyPaths`, the three record file names, version-folder helpers), `tests/study/__init__.py`, `tests/study/conftest.py` (skip `study_dataset("<id>")` tests with a visible reason when `data/raw/<id>/` is missing). Add the `study_dataset(id)` marker line to `pytest.ini`.
    - Tested by: `tests/study/test_paths.py` (pure: version-folder paths, Generation_Record_Path names) and the conftest skip (example test with a temporary root).
    - Done: new tests pass, existing suite unchanged.
    - _Requirements: 12.21, 14.4, 14.5, 14.9_
  - [x] 1.3 Record baseline hashes of frozen DICES files
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `tests/study/test_notice_and_docs_unchanged.py`: SHA-256 of `data/demo_guideline/demo_safety_guideline_v1.md` and `dices_field_mapping.md`, of `data/cohorts/dices350_cohorts.json` and the DICES evidence files, and the original `NOTICE` as an immutable byte prefix (a fixed byte length and a fixed SHA-256, never computed from the current file). The test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them. Fixture-free, runs always.
    - Done: the test passes now and fails if any of these changes.
    - _Requirements: 17.3, 17.4, 18.8_

- [x] 2. Approval gates for test-support amendments
  - Depends on: 1.2
  - Gates: G8-C1, G8-C2 (this task clears them)
  - Approval: APPROVAL REQUIRED: both amendments; where: 2.1 and 2.2 (a requested change means a REVISED draft is shown and any earlier approval is void, R18.6)
  - [x] 2.1 Approval gate G8-C2: narrow the DICES separation scan
    - Depends on: 1.2
    - Gates: G8-C2 (this task clears it)
    - Approval: APPROVAL REQUIRED: the exact one-constant change in `tests/support/separation.py` (remove `research_only`, add `research_only.csv` in `FORBIDDEN_TEXT`) and the study research-only file name `<id>_attributes_research_only.csv`; where: show the BEFORE and AFTER text in chat and stop; edit only after an explicit yes; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - After approval, apply the change and create `tests/support/study_scans.py` (code-reference scan of operational source, D8, C14) with `tests/study/test_study_separation.py`: a planted module holding only the Field_Class tuple is not flagged; planted `x_attributes_research_only.csv`, `read_study_attributes`, `study_attributes` import, `read_demographics` and every import form of the research package are flagged. State in the test docstring that this is a code-reference scan, not runtime access control.
    - Done: the existing DICES scan tests and the new tests pass.
    - _Requirements: 5.9, 5.10, 17.3_
  - [x] 2.2 Approval gate G8-C1: network allow-list
    - Depends on: 1.2
    - Gates: G8-C1 (this task clears it)
    - Approval: APPROVAL REQUIRED: amend `test_no_network_client_outside_the_downloader` in `tests/test_project_hygiene.py` to allow `scripts/download_dices.py` and `scripts/fetch_study.py`; where: show the exact change in chat, edit only after an explicit yes; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - After approval, apply the change. No other test edit.
    - Done: hygiene test passes with the new allow-list (checked again when 5.5 exists).
    - _Requirements: 15.2, 17.3_

- [x] 3. Committed documents and licence gate
  - Depends on: 1.2
  - Gates: none
  - Approval: none
  - [x] 3.1 Document models and plans
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/docs.py`: frozen pydantic models (`extra="forbid"`) for Dataset_Record, Scope_Decision, Pin_File, SamplingPlan, SplitPlan and the three generation records, plus JSON writer (sorted keys, 2-space indent, LF, trailing newline) and reader. Create the shared synthetic builders in `tests/fixtures/study_synthetic.py` (documents only, no real strings).
    - The Dataset_Record model also holds: `missing_reasons` (one Missing_Reason_Record per all-missing Shared_Table field: field, reason, Author_Source; a record without a source is invalid, R6.8); `worker_id_basis` with the route (`hash_only` or `committed`), or a Group_Level_Dataset statement (R2.17, R14.14); `human_reasons` as exactly `exist`, `do_not_exist` or `unconfirmed` with an Author_Source (R21.3). SamplingPlan and SplitPlan require an integer seed in every seed field (not a bool, not missing) and a non-empty `method` string (R14.2).
    - Tested by: `tests/study/test_docs.py` (pure: valid and invalid documents, required sections, round trip; `test_missing_reason_needs_source`, `test_human_reasons_values`, `test_route_and_basis_required`; `test_plan_requires_integer_seed` for SamplingPlan and SplitPlan, the Simulation_Plan and Video_Test_Plan cases are added in 24.2 and 26.2).
    - _Requirements: 1.1, 1.2, 2.1 to 2.9, 3.1, 3.4, 6.8, 11.1, 12.1, 12.21, 14.2, 14.14, 20.1, 20.25, 21.3_
  - [x] 3.2 Licence gate
    - Depends on: 3.1
    - Gates: none
    - Approval: none
    - Create `ingest/study/licence.py`: `is_complete_confirmed`, `gate_files`, `require_cleared`, `make_gated_fetch` (C1). Cases: unconfirmed, blocked, missing record, incomplete confirmed record, file covered by two entries (one unconfirmed), uncovered file. A test fails if any module opens a Dataset_Record for writing.
    - Tested by: `tests/study/test_licence_gate.py` with a fetch that fails the test when called.
    - _Requirements: 1.3 to 1.10, 1.12_
  - [x] 3.3 Write property test for the licence gate
    - Depends on: 3.2
    - Gates: none
    - Approval: none
    - **Property 1: Licence gate refuses unless every covering entry is a complete confirmed entry**
    - File `tests/study/test_licence_gate.py`.
    - **Validates: Requirements 1.3, 1.4, 1.5, 1.7, 1.8, 1.10, 1.12**
  - [x] 3.4 Dataset_Record test harness
    - Depends on: 3.1
    - Gates: none
    - Approval: none
    - Create `tests/study/test_dataset_records.py`: iterates every committed `data/study_datasets/*/dataset_record.json` (passes when none exist) and fails on a missing required section, `reconstructed` instructions without a source list, an author figure without an Author_Source, a Licence_Entry without covered files, a missing human-reason statement, a missing Worker_ID_Basis, a Committed_ID_Route without source, `confirmed` entry or owner approval, and dataset-specific sections (`helpsteer3`, `privacyalign`, `mobilejudgebench`, `summarize_from_feedback`, `measuring_hate_speech`). Add a route test over synthetic records: only a fully documented, confirmed, owner-approved basis gives Committed_ID_Route. The harness (`test_parses_every_dataset_record`) also fails when the route or its Worker_ID_Basis is missing where required (R14.14), when `human_reasons` is not one of the three values or has no Author_Source (R21.3), and when `missing_reasons` has an entry without a source (R6.8).
    - Done: harness passes on synthetic records and fails on each planted defect.
    - _Requirements: 2.10 to 2.18, 6.8, 14.14, 14.19, 21.3_

- [x] 4. Path safety and snapshot manifest
  - Depends on: 1.2
  - Gates: none
  - Approval: none
  - [x] 4.1 Pure path rules
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/snapshot.py` with `PathProblem`, `canonical_path_problems`, `canonical_path`, `check_path_set` as pure text functions (no `os.path`, `pathlib`, `ntpath`), including `lone_surrogate` (S2).
    - Tested by: `tests/study/test_canonical_path.py` and `tests/study/test_path_set.py` (cross-OS cases of R3.38(a) and (b): reserved characters, controls, device names with superscripts and `CON .txt`, trailing space and dot, case-fold collisions, file and directory conflicts, accepted `é.csv`).
    - _Requirements: 3.9, 3.28 to 3.33, 3.35, 3.38_
  - [x] 4.2 Destination checks
    - Depends on: 4.1
    - Gates: none
    - Approval: none
    - Add `Inspection`, `Inspector`, `os_inspect`, `safe_destination`, `safe_snapshot_rename` to `snapshot.py` (fail closed, containment by `os.path.commonpath`, injectable `_realpath`).
    - Tested by: `tests/study/test_path_containment_fs.py` (symbolic link cases, Windows junction, link at root, parent and final snapshot destination, skipped with a visible reason when links cannot be created) and cross-OS tests with an injected inspector (`PermissionError`, generic `OSError`, `FileNotFoundError` accepted as missing).
    - R3.42 limitation (design S9): the module docstring of `snapshot.py` states that the preservation outcomes hold only while no other process changes a relevant path, that a path check and the following operation can be separated by a race, that every check and refusal still runs and fails closed, and that a shared or production setting would need platform-specific no-follow handling. `tests/study/test_r342_limitation.py` checks that the docstring names R3.42 and the race, and that every check and refusal of this task still runs and fails closed (injected inspector failures refuse and write nothing). No test simulates a race or asserts preservation outcomes under one.
    - _Requirements: 3.36, 3.37, 3.38(c), 3.38(d), 3.39, 3.42_
  - [x] 4.3 Anchor
    - Depends on: 4.2
    - Gates: none
    - Approval: none
    - Add `ensure_anchor(repo_root, whole_list_ok, inspect, make_dir)` to `snapshot.py`: `data/` and `data/raw/` ordinary folders inside the repository, `data/raw/` created only when `whole_list_ok`, `data/` never created, fail closed on inspection errors.
    - Tested by: `tests/study/test_anchor.py` (injected inspector and spy `make_dir`, cross-OS) and link cases in `test_path_containment_fs.py` (skip reason as above).
    - _Requirements: 3.40, 3.41_
  - [x] 4.4 Write property test for path safety
    - Depends on: 4.3
    - Gates: none
    - Approval: none
    - **Property 33: Canonical paths are Windows-safe and destinations stay inside their root**
    - File `tests/study/test_path_safety_property.py`.
    - **Validates: Requirements 3.28, 3.29, 3.30, 3.31, 3.32, 3.33, 3.34, 3.35, 3.36, 3.37, 3.38, 3.39, 3.40, 3.41**
  - [x] 4.5 Snapshot manifest and golden example
    - Depends on: 4.3
    - Gates: none
    - Approval: none
    - Add `manifest_bytes`, `content_revision`, `check_revision` to `snapshot.py` (exact encoding of the design, no normalisation). Create `tests/study/test_snapshot_manifest.py` with `test_golden_manifest` holding the golden bytes length 501, SHA-256 `d16fee7d...819d`, the `ensure_ascii=True` difference, the NFD difference and the unchanged Revision for a changed capture date. Golden constants live in the test only.
    - Done: golden test passes on Python 3.13 (A12).
    - _Requirements: 3.15 to 3.20, 3.27_
  - [x] 4.6 Write property test for the content-pinned Revision
    - Depends on: 4.5
    - Gates: none
    - Approval: none
    - **Property 32: Content-pinned Revision reproduces from the entries and nothing else**
    - File `tests/study/test_snapshot_manifest.py`.
    - **Validates: Requirements 3.15, 3.16, 3.17, 3.18, 3.19, 3.20, 3.21, 3.22, 3.23, 3.24, 3.25, 3.26, 3.27**

- [x] 5. Pin procedure, fetch module and verified downloader
  - Depends on: 2.2, 3.1, 4.5
  - Gates: G8-C1 (blocks completion of 5.5)
  - Approval: none
  - [x] 5.1 Pin decisions and Pin_File checks
    - Depends on: 3.1, 4.5
    - Gates: none
    - Approval: none
    - Create `ingest/study/pinning.py`: `decide_pin_route`, `parse_checksum_file`, `build_proposed_pin_file`, `check_pin_file` (includes the equal-Revision rule and the unapproved or tampered refusal), `check_url_has_no_token` (never changes a URL), `raw_root`.
    - Tested by: `tests/study/test_pinning.py`, `tests/study/test_pin_url_check.py` (userinfo and credential-like names give `token_suspected`, message names host, path and parameter names only), `tests/study/test_scope_pin_files.py` (R3.5, R3.8, R3.11, R3.26).
    - Amended by 5.8 to 5.15 (owner review of group 5)
    - _Requirements: 3.4 to 3.14, 3.21, 3.26_
  - [x] 5.2 Write property test for pin routes
    - Depends on: 5.1
    - Gates: none
    - Approval: none
    - **Property 2: Pin route is decided per file**
    - File `tests/study/test_pinning.py`.
    - **Validates: Requirements 3.4, 3.5, 3.6, 3.12, 3.13, 3.14**
  - [x] 5.3 Verified downloader library
    - Depends on: 4.3, 5.1
    - Gates: none
    - Approval: none
    - Create `ingest/study/download.py`: `PinEntry`, `Provenance`, `download_one` (single-pass hashing, temp file in the destination folder, `safe_destination` before directory creation, before the temp write and before `os.replace`), `adopt_captured`, `verify_raw`. Standard library only, injected `Fetch` and clock.
    - Tested by: `tests/study/test_download_study.py` (success, size mismatch, hash mismatch, retrieval failure, existing valid file, existing invalid file) and `tests/study/test_content_pinned_download.py` (unapproved, tampered entry, tampered `revision`, tampered `approved_revision`, missing remote file, changed bytes leave existing snapshot and provenance byte-identical, a second capture uses a distinct snapshot folder).
    - R3.42 limitation (design S9): the module docstring of `download.py` carries the same note as `snapshot.py` (4.2), and the tests here, like those of 4.2, assert that every check and refusal runs and fails closed and make no claim about preservation under a simulated race. `test_r342_limitation.py` (created in 4.2) is extended to the `download.py` docstring.
    - Amended by 5.8 to 5.15 (owner review of group 5)
    - _Requirements: 3.21 to 3.25, 3.42, 4.1 to 4.10, 4.13, 4.14_
  - [x] 5.4 Write property test for verified storage
    - Depends on: 5.3
    - Gates: none
    - Approval: none
    - **Property 3: Verified storage or no change**
    - File `tests/study/test_download_study.py`.
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.13, 4.14**
  - [x] 5.5 Network module `scripts/fetch_study.py`
    - Depends on: 2.2
    - Gates: G8-C1 (blocks completion: the hygiene test fails until the allow-list is amended)
    - Approval: none (G8-C1 approval is task 2.2); commit of the file waits for the owner
    - Create `scripts/fetch_study.py` with `default_fetch` and `fetch_text` (standard library, the only new module that imports `urllib.request`). No network call in tests.
    - Tested by: the amended hygiene test and a test that no other study module imports a network library (R15.2).
    - Amended by 5.8 to 5.15 (owner review of group 5)
    - _Requirements: 4.10, 15.2, 15.3_
  - [x] 5.6 Script `scripts/pin_study.py`
    - Depends on: 3.2, 4.3, 5.1, 5.5
    - Gates: none
    - Approval: none (running it on a real dataset needs the network yes of the dataset task)
    - Modes `list` and `capture`; order: `check_path_set` on the whole `collect` list, then `ensure_anchor`, then the URL check, then licence gate and fetch. `main(argv, fetch=...)` accepts an injected fetch. Exit codes per the Scripts table (2 invalid or unsafe list, 3 gate or link, 4 identifier conflict). Content-pinned capture goes to `snapshots/.pending-<pin_version>/.captured/` then one guarded rename.
    - Tested by: `tests/study/test_pin_script.py` (bad list creates nothing and fetch is never called, proposed status only, duplicate snapshot stops, `token_suspected` stops).
    - Amended by 5.8 to 5.15 (owner review of group 5)
    - _Requirements: 1.12, 3.7, 3.11, 3.12, 3.21, 3.25, 3.34, 3.39, 3.40_
  - [x] 5.7 Script `scripts/download_study.py`
    - Depends on: 3.2, 5.3, 5.5
    - Gates: none
    - Approval: none (running it on a real dataset needs the network yes of the dataset task)
    - Order of the design (paths, anchor, licence gate, approved pin, scope version, revision recompute, scope restriction, approval-required groups, per-file download). No `--raw-dir` option.
    - Tested by: `tests/study/test_download_script.py` (refusals before any fetch, approval-required group refused, exit codes).
    - Amended by 5.8 to 5.15 (owner review of group 5)
    - _Requirements: 1.8, 3.8, 3.11, 3.22, 3.34, 3.40, 23.10_
  - [x] 5.8 URL text module `ingest/study/urltext.py`
    - Depends on: 5.7
    - Gates: none
    - Approval: none
    - Files: create `src/annotation_autopsy/ingest/study/urltext.py`, `tests/study/test_urltext.py`, `tests/study/test_host_patterns.py`. No other file is edited. `tests/support/network_scan.py` is NOT edited.
    - Functions (standard library only; of `urllib`, only `urllib.parse`): `safe_host(url)` (lower-case host only, `<unparseable URL>` otherwise), `https_url_problem(url)` (R4.15: https only, port absent or 443, no user information, no control character or lone surrogate, ASCII host, no IP literal in dotted decimal, octal, hexadecimal, undotted or bracketed form, not `localhost`, not single-label, no trailing dot; the reason names the host only), `validate_host_pattern(pattern)` (R4.17: exact host of at least two labels or `*.<suffix>` with at least two suffix labels; refuses `*`, `*.com`, other wildcards, scheme, port, path, user information, trailing dot, empty label, IP literal; the error names the pattern), `host_matches(host, pattern)` (label-boundary, case-insensitive), `scrub(text, url)` and `retrieval_error_text(path, url, exc)` (R4.4, R4.18: Canonical_Path, host, exception type name and a text `safe_message` only, never `str(exc)` or `repr(exc)`; `scrub` removes the whole URL, path, query, each query value of 3 or more characters, fragment and user information, also percent-decoded). Design note: the design lists `host_matches` in `fetch_study.py` (C3a); it is written here as a pure function so the property test can run without the network module, and `fetch_study.py` (5.10) re-exports it, so the design's interface is kept.
    - Tested by: `test_urltext.py` (every refusal of `https_url_problem` with the reason naming the host only: `http`, `ftp`, `file`, another port, `:443` accepted, user information, control characters, lone surrogate, non-ASCII host, IPv4 in decimal, octal, hexadecimal and undotted forms, bracketed IPv6, `localhost`, single-label host, trailing dot; `scrub` and `retrieval_error_text` with dummy secrets (3 or more characters) in the path, query values, user information and fragment, and in an exception message, none of which appears in the output; an AST test that `urltext.py` imports no `urllib` module other than `urllib.parse` and no module outside the standard library) and `test_host_patterns.py` (pattern grammar accept and reject lists including `*.hf.co`, `*.com`, `*`, `a.*.co`, `*.co.uk` accepted as documented limitation S18; hypothesis property test, profile `dices`: for any accepted pattern and generated host, `host_matches` for `*.<suffix>` is true if and only if the lower-cased host ends with `.` plus the lower-cased suffix, never for the bare suffix or a look-alike such as `evilhf.co`, and exact patterns match only the equal host, independent of letter case).
    - Scan check (no edit of `network_scan.py`): run the existing network-import test (`tests/test_project_hygiene.py::test_no_network_client_outside_the_downloader`) with `urltext.py` present and show that it passes. IF the scan flags `urltext.py` or any test of this task, STOP and report the conflict to the owner; do not change `network_scan.py` or any hygiene test.
    - Tests use no network and import neither `urllib.request` nor `urllib.error` (those imports are allowed only in `tests/study/test_fetch_study.py`).
    - **Property 34: Host patterns validate and match on label boundaries** (matching part); parts of Properties 35 and 38.
    - **Validates: Requirements 4.15, 4.17, 4.18, 4.4, 1.13, 15.12**
  - [x] 5.9 Documents and pin checks: redirect hosts, Pin_Digest, checksum lines, reserved suffixes
    - Depends on: 5.8, 5.1, 4.5
    - Gates: none
    - Approval: none
    - Files: edit `src/annotation_autopsy/ingest/study/docs.py` (Scope_Decision `allowed_redirect_hosts`, default empty, each pattern validated by `validate_host_pattern`, duplicates after lower-casing refused; PinFile `allowed_redirect_hosts` and `approval.approved_pin_sha256`: 64 lowercase hex or null, a `proposed` Pin_File with a non-null digest refused by the model, "required when approved" NOT enforced by the model so `--mode digest` can load an approved file with a null digest), `ingest/study/pinning.py` (`pin_digest`, `pin_url_problems`, additions to `check_pin_file`, `parse_checksum_file`), `ingest/study/snapshot.py` (`canonical_json_bytes` factored out of `manifest_bytes` as the one canonical encoder; `check_path_set` refuses the reserved suffixes `.capture.json` and `.provenance.json`, compared after `str.casefold()`, rule `reserved_suffix`); tests `tests/study/test_docs.py`, `tests/study/test_pinning.py`, `tests/study/test_scope_pin_files.py`, `tests/study/test_path_set.py`, `tests/study/test_snapshot_manifest.py` (golden unchanged), and new `tests/study/test_pin_digest.py`, `tests/study/test_pin_host_list.py`, `tests/study/test_checksum_formats.py`; fixtures `tests/fixtures/study_synthetic.py` and a helper `tests/support/study_pin_digest.py` that computes the digest for approved synthetic Pin_Files.
    - `check_pin_file` additions, in this order after the existing checks: every entry URL passes `https_url_problem` (via `pin_url_problems`, also callable alone); `allowed_redirect_hosts` of the Pin_File equal to those of the Scope_Decision as sets after lower-casing, a duplicate after lower-casing or an invalid pattern refused naming the pattern (R3.45); when `status` is `approved`, `approval.approved_pin_sha256` present and equal to `pin_digest(pin)` for `commit`, `doi` and `content_pinned` alike, otherwise a problem naming the stored and the recomputed value (R3.48). `pin_digest` = SHA-256 of `canonical_json_bytes` of `pin.model_dump(mode="json")` with only `approval.approved_pin_sha256` removed (R3.47). The docstring of `pin_digest` and the Pin_File documentation state the limit of R3.49 (integrity check, not a signature, not authentication of the owner).
    - `parse_checksum_file` accepts exactly `<64 hex>  <path>` and `<64 hex> *<path>` and refuses every other line naming its line number (R3.52).
    - Existing golden and fixture updates: the Snapshot_Manifest golden test stays unchanged; approved Pin_File fixtures of `test_pinning.py`, `test_scope_pin_files.py`, `test_content_pinned_download.py` and `test_pin_script.py` gain the two new fields and a computed digest; one new golden test fixes the Pin_Digest of one synthetic Pin_File (constants in the test only).
    - Tested by: `test_pin_digest.py` (for each of `commit`, `doi` and `content_pinned`: change each protected field without updating the digest (status, revision kind, revision, `pin_version`, `scope_version`, each capture field, `allowed_redirect_hosts`, each entry field and the order of entries, `approved_revision`, `by`, `date`, `confirmed_query_urls`) and `check_pin_file` refuses naming both digests; a wrong digest is refused; a missing digest on an approved Pin_File is refused; a correct recomputation passes; key order of the input does not change the digest; only changing `approved_pin_sha256` itself does not change the digest; the Revision test of R3.22 and R3.26 still runs; hypothesis property for Property 36), `test_pin_host_list.py` (sets equal after lower-casing pass, case variants pass, difference refused, duplicate refused, invalid pattern refused; hypothesis property for Property 37), `test_checksum_formats.py` (both line formats, every other shape refused with the line number; hypothesis property for Property 42), `test_path_set.py` (reserved suffixes in any letter case refused, ordinary names ending similarly accepted), `test_docs.py` (digest field format, proposed-with-digest refused, approved-without-digest loads).
    - **Property 36: Pin_Digest covers every field except its own**
    - **Property 37: Redirect host lists are equal as sets**
    - **Property 42: Checksum-file lines**
    - **Validates: Requirements 3.43, 3.45, 3.46, 3.47, 3.48, 3.49, 3.50, 3.52, 4.15, 4.20**
  - [x] 5.10 Fetch module hardening `scripts/fetch_study.py`
    - Depends on: 5.5, 5.8
    - Gates: G8-C1 (inherited from 5.5; the allow-list amendment is task 2.2; blocks completion until the hygiene test passes with the amended module)
    - Approval: none (commit of the file waits for the owner, as in 5.5)
    - Files: edit `scripts/fetch_study.py` and extend `tests/study/test_fetch_study.py`. This is the ONLY test file that imports `urllib.request` or `urllib.error` (it is the allow-listed one; `network_scan.py` is not edited). The module imports no `ssl`, `socket` or `http.client`.
    - Create in the module: frozen `RedirectPolicy(allowed_hosts=(), max_redirects=5)` (patterns validated at construction), `FetchError(OSError)` with `safe_message` (host-only text, `str(exc)` equal to it), `check_https_url`, `host_matches` (re-export of the `urltext` function), `check_redirect(origin_host, new_url, policy)` (https rule, host equal to the originally requested host or matching the list), `_PolicyRedirectHandler` (`redirect_request` builds a fresh GET `Request` with no headers, counts hops, refuses more than `max_redirects` or a refused target, closes `fp` quietly), `build_opener(policy, https_handler=None)` assembled from a bare `OpenerDirector()` with exactly five handlers (HTTPS, `ProxyHandler`, the policy redirect handler, `HTTPDefaultErrorHandler`, `HTTPErrorProcessor`; no FTP, file, data, plain-HTTP or unknown-scheme handler), `FetchStream` (iterator; connection opens on first `__next__`; a None result from `open` is a refusal; status 200 required; the final response URL is checked with the https rule and `check_redirect` BEFORE the first body byte is read, also for an injected opener; `final_host` (host only) and `redirect_count` set as soon as the response is open; idempotent `close()` that never raises and leaves both attributes readable), `default_fetch(url, policy, opener, timeout, chunk_size)` (calls `check_https_url` first, so a refusal opens no connection) and `fetch_text(...)` (closes the stream in `finally`, strict decoding, `max_bytes` limit with a host-only text). Every `FetchError` text names the host only; any foreign exception becomes "retrieval failed from host H: TypeName" built inside the `except` block and raised after it.
    - Tested by (fake responses and fake redirect chains only, through the real `build_opener(policy, https_handler=fake)` with a fake `https_open`; the existing `no_real_network` guard stays in force and a test asserts it is active): HTTPS-to-HTTP downgrade, redirect to FTP, to an IP literal in each form, to another port, to an unlisted host, to an exact listed host, to a wildcard-listed host, a relative `Location`, a loop, too many hops (limit 5), a signed query on a hop (host-only message, no query text anywhere), non-redirect status codes; each follow-up request is a GET with no `Authorization`, `Cookie` or other header carried over; a fake opener whose `geturl()` returns a hostile URL (http, IP literal, unlisted host, user information) is refused before the first body byte; the opener holds exactly the five handlers (and `ProxyHandler` is kept); `FetchStream` attributes `final_host` and `redirect_count`; `close()` idempotent and silent when the response `close` raises; a `None` result from `open` is a refusal; `check_https_url` refusal opens no connection (spy); error texts free of dummy secrets in path, query, user information and an injected exception message; `fetch_text` limit and decoding.
    - **Property 35: URL rule and redirect decisions**
    - **Property 39: Streams are closed on every stop** (stream part)
    - **Validates: Requirements 4.4, 4.8, 4.15, 4.16, 4.17, 4.18, 4.19, 4.21, 15.12**
  - [x] 5.11 Downloader closure, host-only errors, Capture_Record and gate text (`download.py`, `licence.py`)
    - Depends on: 5.3, 5.8, 5.9, 5.10
    - Gates: none
    - Approval: none
    - Files: edit `src/annotation_autopsy/ingest/study/download.py` and `ingest/study/licence.py`; tests `tests/study/test_download_study.py`, `tests/study/test_content_pinned_download.py`, `tests/study/test_licence_gate.py` (extended) and new `tests/study/test_error_text.py`, `tests/study/test_stream_closure.py`, `tests/study/test_capture_record.py`. These tests import neither `urllib.request` nor `urllib.error`; they inject plain exception classes and iterator doubles, and reach `fetch_study` only as a module (HTTP-level cases stay in `test_fetch_study.py`).
    - Create or change: `close_quietly(*streams)` (closes each distinct stream once, ignores errors from `close`); `_receive`, `_capture_to_temp` (through `contextlib.closing` around a `_capture_chunks` wrapper whose own `finally` closes the inner iterator) and the text reader share the shape of the design (C3c): the failure text is built from `urltext.retrieval_error_text` inside the `except` block and raised after the block where practical, otherwise `raise ... from None`; `close_quietly(stream, result)` in `finally`; `Provenance_Record` gains `final_host` and `redirect_count` (default null, `_record_matches` ignores both, an old record still loads); `download_one` reads both from the stream with `getattr` default None; `capture_one` writes the Capture_Record `<captured path>.capture.json` (final_host, redirect_count, size, SHA-256; `safe_destination` checked for the record path too), `read_capture_record`, `rollback_captures` removes file and record, `adopt_captured` copies `final_host` and `redirect_count` only when the record's size and SHA-256 equal the verified file's and otherwise stores null for both, then removes the record best effort; `UnclearedUrlError` and `make_gated_fetch` name the host only (never path, query, fragment or user information) and return the inner stream object itself so `final_host`, `redirect_count` and `close` reach the caller; `LicenceRefused` text holds no URL.
    - Tested by: `test_error_text.py` (dummy secrets of 3 or more characters in the URL path, query, user information, fragment and in the message of an injected exception: none appears in `str`, `repr`, `traceback.format_exception` output or captured standard error of any error from `download_one`, `capture_one`, the text reader, `UnclearedUrlError` and `LicenceRefused`; the docstring states accurately that `raise ... from None` hides the cause from the displayed traceback but leaves `__context__` set, which is why the error is raised after the `except` block and a separate assertion checks that `__cause__` and `__context__` are both None for the normal path), `test_stream_closure.py` (iterator double that records `close`, with and without a raising `close`, for each stop reason: size limit, invalid chunk, mid-stream error, SHA-256 mismatch after exhaustion, size mismatch, write failure, decode failure, capture variants of each, a checksum or text file above 4 MiB, and the original fetch result closed when it differs from the `iter()` result; the error that reaches the caller is always the original one; hypothesis property for Property 39), `test_capture_record.py` (write, read, unparseable record gives None, rollback removes both files, capture-to-adoption preserves `final_host` and `redirect_count` into the Provenance_Record, a Capture_Record with a different size or SHA-256 gives null for both, a missing record gives null, a Provenance_Record written before the amendment still loads, `final_host` and `redirect_count` are in no hash, manifest or Revision), `test_licence_gate.py` (host-only uncleared-URL text, stream attributes pass through the gated fetch).
    - **Property 38: Error text never carries URL parts or exception messages**
    - **Property 39: Streams are closed on every stop**
    - **Property 40: Capture metadata is kept only when it matches**
    - **Validates: Requirements 1.12, 1.13, 4.4, 4.8, 4.18, 4.19, 4.20, 4.21**
  - [x] 5.12 Committed Scope_Decision check `ingest/study/gitstate.py`
    - Depends on: 1.2, 3.1
    - Gates: none
    - Approval: none
    - Files: create `src/annotation_autopsy/ingest/study/gitstate.py` and `tests/study/test_gitstate.py`.
    - Create `CommitCheck(ok, reason)` and `scope_is_committed(path, repo_root, run=None)`: three fixed argument lists only (`["rev-parse", "--is-inside-work-tree"]` must print `true`, `["ls-files", "--error-unmatch", "--", rel]` must succeed, `["status", "--porcelain", "--", rel]` must print nothing), `rel` the repository-relative POSIX path (a file outside `repo_root` is refused without any git call), default runner `identity.make_git_runner(repo_root)` unchanged. Any exception from the runner (git missing, non-zero exit, OS error) is a refusal. The reasons come from a fixed list (git unavailable or failed, not inside a work tree, not tracked, uncommitted changes) and never contain git's own output. Module docstring states the limit (shows equality with committed content only; not who committed; `assume-unchanged` and `skip-worktree` can hide a change; covers the Scope_Decision only).
    - Tested by (fake runner only, no real git call): clean tracked file passes; untracked, modified, staged, deleted and renamed (a status line is printed), not a work tree, `rev-parse` printing `false`, git missing (runner raises `FileNotFoundError`), non-zero exit, file outside the repository, a runner that records its calls so the test shows only the three fixed lists are passed; the refusal text names the file and a fixed reason and never git output; hypothesis property over the outcomes of the three commands for Property 43. The design assumption A14 (real git behaviour) is not tested here because this task makes no real git call; it is reported to the owner at 5.16.
    - **Property 43: Committed Scope_Decision check**
    - **Validates: Requirements 3.44**
  - [x] 5.13 Script `scripts/pin_study.py`: new order, modes, redirect list, Capture_Records
    - Depends on: 5.6, 5.9, 5.10, 5.11, 5.12
    - Gates: G8-C1 (inherited from 5.10, blocks completion); G15 (owner steps per dataset, blocks nothing here)
    - Approval: none (running it on a real dataset needs the network yes of the dataset task)
    - Files: edit `scripts/pin_study.py`; tests `tests/study/test_pin_script.py`, `tests/study/test_scope_pin_files.py`, `tests/study/test_pin_url_check.py` (extended) and new `tests/study/test_pin_script_order.py`, `tests/study/test_sources_file.py`. Tests import neither `urllib.request` nor `urllib.error`.
    - Order for `list` and `capture` (R3.40, R1.4, R1.12): read documents (patterns validated); read the Sources_File (strict schema, one entry per collect path, no redirect-host key, unknown keys refused); `scope_is_committed` on the Scope_Decision (refusal exit 3); `--out` check; `check_path_set` on the whole collect list (exit 2); URL checks on every Sources_File URL (`https_url_problem` exit 2, then `check_url_has_no_token` exit 3); licence gate and gated fetch; in `capture` the approval-required groups; then, in `capture` only, `ensure_anchor(whole_list_ok=True)`; then the fetch built with `RedirectPolicy(allowed_hosts=scope.allowed_redirect_hosts)` and per-file `safe_destination` and `capture_one`. `list` mode never calls `ensure_anchor` and never creates `data/` or `data/raw/`; it writes a proposed Pin_File only when every file has a published SHA-256 and a size and the revision kind is not `content_pinned`, with `allowed_redirect_hosts` copied exactly from the Scope_Decision and `approved_pin_sha256` null. `capture` writes Capture_Records, rolls all captures back on any failure, and keeps the pending-folder rename of 5.6 (`safe_snapshot_rename` twice). New mode `digest --pin-file FILE` (R3.51): loads the Pin_File with the model, prints `pin_digest(pin)`, exit 0; writes nothing, uses no fetch, runs no git command, does not read the Scope_Decision and needs no other option; an unreadable or invalid file gives exit 2. Checksum files are read through `fetch_text` and `parse_checksum_file` (both line formats, R3.52); the reader closes its stream in `finally` and builds errors with `retrieval_error_text` (host only). The `--sources` schema is unchanged and has no redirect-host key (R3.53). Replace `_failure_text` and `url_check_message` by `urltext.safe_host` and `retrieval_error_text`.
    - Tested by: `test_pin_script_order.py` (fetch double that fails the test when called, spy on directory creation and file writes, spy on `ensure_anchor`, fake git runner): for each of the six licence cases (`unconfirmed`, `blocked`, missing record, incomplete `confirmed` record, file covered by two entries of which one is unconfirmed, uncovered file), `token_suspected` URL, non-https URL, an unapproved `approval_required_for_download` group, an uncommitted Scope_Decision, an unsafe path list, an existing `--out`, an invalid host pattern: mapped exit code, fetch never called, `ensure_anchor` never called, spy shows no directory creation and `data/raw/` does not exist; `list` mode never creates `data/raw/` for any outcome; when every precondition passes `ensure_anchor` runs after the last check and before the first fetch; `digest` mode writes nothing, calls no fetch and no git runner and needs no other option, prints the same value as `pin_digest`; hypothesis property for Property 41 (pin side); `test_pin_script.py` (proposed Pin_File carries the Scope_Decision host list, a Pin_File with `token_suspected` is never written, Capture_Records written beside captured files, rollback removes them, the fake fetch is built with the Scope_Decision policy, redirect refusal gives exit 4 naming the host only, checksum files in both formats); `test_sources_file.py` (strict schema, unknown key and a redirect-host key refused, one-to-one match with the collect paths, the one-time `.gitignore` check is in 5.15); `test_pin_url_check.py` (host-only messages).
    - **Property 41: data/raw is created last** (pin side)
    - **Property 42: Checksum-file lines** (script use)
    - **Validates: Requirements 1.4, 1.12, 3.40, 3.41, 3.43, 3.44, 3.45, 3.51, 3.52, 3.53, 4.4, 4.15, 4.16, 4.18, 4.19, 4.20, 4.21**
  - [x] 5.14 Script `scripts/download_study.py`: new order, redirect list, provenance
    - Depends on: 5.7, 5.9, 5.10, 5.11
    - Gates: G8-C1 (inherited from 5.10, blocks completion); G15 (blocks nothing here)
    - Approval: none (running it on a real dataset needs the network yes of the dataset task)
    - Files: edit `scripts/download_study.py`; tests `tests/study/test_download_script.py` (extended) and new `tests/study/test_download_script_order.py`, `tests/study/test_content_pinned_download.py` (extended). Tests import neither `urllib.request` nor `urllib.error`.
    - Order (R1.4, R3.40): read documents; `check_path_set`; `pin_url_problems` BEFORE the licence gate (R4.15); licence gate; full `check_pin_file` (status `approved`, `scope_version`, entry rules, host-list equality, Pin_Digest, Revision recompute, confirmed query URLs) with no network call; restrict to collect files; approval-required groups; then `ensure_anchor(whole_list_ok=True)` and `raw_root(pin, <root>/data/raw)` (the raw base comes from `--root`, never from `anchor.parent.parent`); then the fetch built with `RedirectPolicy(allowed_hosts=tuple(pin.allowed_redirect_hosts))` wrapped by the gate; per file `safe_destination`, download, checks, `safe_destination` before `os.replace`; adoption of captured files copies `final_host` and `redirect_count` under the 5.11 rule; no `--raw-dir` option and no git check (limitation S14 stays documented in the module docstring).
    - Tested by: `test_download_script_order.py` (fetch double that fails the test when called, directory-creation spy, `ensure_anchor` spy): exit code as mapped, fetch never called and `data/raw/` absent after each refusal: the six licence cases, a non-https entry URL, an unapproved Pin_File, `scope_version` mismatch, a host list that differs from the Scope_Decision's, a duplicate host, a tampered digest (each protected field changed without recomputation, for `commit`, `doi` and `content_pinned`), a missing digest, a Revision that does not reproduce, an unconfirmed query URL, an unapproved approval-required group, an unsafe path list; with every precondition passing, `ensure_anchor` runs after the last check and before the first fetch; hypothesis property for Property 41 (download side); `test_download_script.py` (policy from the Pin_File list, redirect refusal gives exit 4 and names the host only, Provenance_Record holds `final_host` and `redirect_count` from the stream or from a matching Capture_Record, a mismatching Capture_Record gives nulls, a failed run leaves existing verified files and provenance byte-identical, no `--raw-dir` option).
    - Owner amendment (after 5.14 first completed): destination preflight. After `ensure_anchor` and `raw_root` and before the fetch is built, preflight with `safe_destination` every Raw_File destination, its captured path, its Capture_Record path and its provenance record path for all restricted entries (design C3 step 8b, "Destination preflight"). Any unsafe destination refuses the whole run with exit 3 before any fetch or write, and lists all unsafe destinations (dataset file path, unsafe component, reason; no URL part). The preflight creates nothing. The per-file `safe_destination` checks stay (R3.42). The earlier download-loop behaviour "an unsafe file does not stop the other files" now applies only to a destination that becomes unsafe after the preflight. Update the module docstring of `scripts/download_study.py` to describe the preflight and the remaining R3.42 window.
      - Files: edit `scripts/download_study.py`; create `tests/study/test_download_preflight.py` (injected Inspector, runs on every OS) and `tests/study/test_download_preflight_fs.py` (real symbolic links and Windows junctions, skipped with a visible reason when links cannot be created). Tests import neither `urllib.request` nor `urllib.error`.
      - Tested by: an unsafe destination at the SECOND file, at its provenance path and at its `.captured` path, each after a valid first file: exit 3, fetch double never called, no Raw_File, provenance record or Capture_Record written, no unexpected directory (tree comparison before and after; `data/raw/` excepted when `ensure_anchor` created it); all unsafe destinations are listed; an inspector that answers safe at the preflight and unsafe at the later per-file check is still caught for that file (exit 3 for that file, temp file deleted, existing verified files byte-identical, other files continue); hypothesis property for Property 44.
    - **Property 41: data/raw is created last** (download side)
    - **Property 36: Pin_Digest covers every field except its own** (script refusal)
    - **Property 44: Destination preflight refuses the whole run before any effect**
    - **Validates: Requirements 1.4, 1.12, 3.36, 3.37, 3.40, 3.41, 3.42, 3.45, 3.48, 3.50, 4.8, 4.15, 4.16, 4.18, 4.20, 4.21**
  - [x] 5.15 `.gitignore` line for the Sources_File and its commit conditions
    - Depends on: 5.13
    - Gates: G14 (blocks completion: edit of an existing project file)
    - Approval: none beyond the owner's amendment instruction; the exact one-line diff of `.gitignore` is shown in chat before any commit
    - Files: edit `.gitignore` (add the single line `data/study_datasets/*/pin_sources.json`; no other line is changed; `data/study_datasets/`, `data/samples/` and `results/study_datasets_validation/` stay unlisted); edit the docstring of the `SourcesFile` model and the `--sources` help text in `scripts/pin_study.py` (written once in 5.13, text only here); create `tests/support/gitignore_text.py` (pure helper `gitignore_covers(lines, path)`: exact-line and one-segment `*` matching, comments and blank lines skipped, no git call) and `tests/study/test_gitignore_sources.py`.
    - The documentation states: the Sources_File is a pin-time input and never an approval; it is uncommitted by default; the conventional name is `pin_sources.json` and a differently named file is not covered by the `.gitignore` line; it may be committed only if every URL has no query and no fragment (`url_check` `no_query`), it holds no credential, no signed URL and no other sensitive query value, and the owner has reviewed it. Credentials, signed URLs and sensitive query values are never committed anywhere. Passing the token-name check does not make a URL safe to publish: `no_query` is necessary, not sufficient, because a path can carry a key, a private bucket or project name, or an internal host. The owner's review decides. The `SourcesFile` docstring and the `--sources` help text state this caveat and never imply that a URL that passes the check is safe to publish.
    - Tested by: a test that the `SourcesFile` docstring and the `--sources` help text each contain the caveat (passing the check or `no_query` is not sufficient to publish; owner review decides) and contain no wording that says a passing URL is safe to publish; `.gitignore` contains the exact line; `gitignore_covers` finds `data/study_datasets/<id>/pin_sources.json` for several ids and does not match `data/study_datasets/<id>/pin_file.json`, `dataset_record.json`, `scope_decision.json`, `field_mapping.md`, nested paths or another folder; `.gitignore` does not list `data/study_datasets/`, `data/samples/`, `data/simulated/plans/` or `results/study_datasets_validation/`; the `SourcesFile` docstring names each commit condition and the never-commit rule; a pure scan of the committed study documents (`data/study_datasets/`) finds no `pin_sources.json` with a query string, userinfo or a credential-like parameter name (passes when none exist).
    - **Validates: Requirements 3.53**
  - [x] 5.16 Group 5 re-verification and owner checkpoint
    - Depends on: 5.8, 5.9, 5.10, 5.11, 5.12, 5.13, 5.14, 5.15, 9.5
    - Gates: none
    - Approval: none (the owner reviews the result; nothing is committed without a yes)
    - Files: create `tests/study/test_group5_encoding.py` (explicit list `GROUP5_FILES` of every file created or changed by 5.8 to 5.15, including `tests/study/test_download_preflight.py` and `tests/study/test_download_preflight_fs.py` from the 5.14 amendment, found by name; each is read as bytes and fails on a UTF-8 byte order mark, on a `\r\n` sequence, on invalid UTF-8, or on a missing file); no other new file. Do not edit `scripts/download_dices.py`, `tests/support/network_scan.py`, the approved hygiene-test change or `tasks.meta.json`.
    - Steps: run `python -m pytest` (the full suite) and report the result; run the static-scan test (`tests/study/test_static_scans.py` of 9.5) and the project hygiene tests and confirm that `urllib.request` and `urllib.error` are imported only in `scripts/fetch_study.py` and `tests/study/test_fetch_study.py` (plus the existing DICES script and its tests), that `urltext.py` imports only `urllib.parse`, and that `ssl`, `socket` and `http.client` are imported nowhere; confirm with `git status --porcelain` and `git diff --name-only HEAD` that none of `scripts/download_dices.py`, `tests/support/network_scan.py`, `tasks.meta.json`, `requirements.txt`, `requirements-lock.txt`, `README.md` and `NOTICE` changed; confirm no real network call occurred (the `no_real_network` guard stayed active in every test); G8-C1 wording check: the gate matrix row of G8-C1 is left unchanged because the design's G8 text says the same (only the commit of `scripts/fetch_study.py` waits, now also covering 5.10); report the A14 assumption (real git behaviour of `ls-files --error-unmatch` and `status --porcelain`) as untested, because 5.12 uses a fake runner only; substitution for 9.5: 5.16 lists 9.5 as a dependency, but `tests/study/test_static_scans.py` does not exist until group 9 has run, so 5.16 runs `tests/study/test_no_network_outside_fetch.py` and `tests/test_project_hygiene.py` in its place and reports the substitution as an open item to be re-run when 9.5 is done; report the accurate limitations (design S14, S19, S20) without describing any of them as solved: host-list equality of the Pin_File with the Scope_Decision catches a host-list mismatch only, and does not authenticate the whole Scope_Decision or detect every uncommitted edit; `download_study.py` has no git check; the pin-time git check proves committed content only and can be hidden (`assume-unchanged`, `skip-worktree`); the Pin_Digest is an integrity check, not a signature; the destination preflight of 5.14 narrows but does not close the R3.42 window (a destination can still change after the preflight and is then caught only per file); list the requirement-to-task mapping below as satisfied or open.
    - Ensure all tests pass, ask the user if questions arise. Propose a commit of the group 5 files by name (no `git add -A`) and wait for a yes.
    - **Validates: Requirements 1.4, 1.12, 1.13, 3.36, 3.37, 3.42, 3.40, 3.43, 3.44, 3.45, 3.46, 3.47, 3.48, 3.49, 3.50, 3.51, 3.52, 3.53, 4.4, 4.8, 4.15, 4.16, 4.17, 4.18, 4.19, 4.20, 4.21, 15.12** (verification, no new behaviour)

- [x] 6. Field mapping, readers, tables, timing and loader
  - Depends on: 2.1, 3.1
  - Gates: G8-C2 (blocks completion of the tasks that import `classes.py`)
  - Approval: none
  - [x] 6.1 Field class constants and mapping reader
    - Depends on: 2.1, 3.1
    - Gates: G8-C2 (blocks completion: `classes.py` spells the plain `"research_only"` literal)
    - Approval: none (G8-C2 approval is task 2.1)
    - Create `ingest/study/classes.py` (`FIELD_CLASSES`, derived helpers) and `ingest/study/field_mapping.py`: `read_study_mapping`, `check_columns`, `apply_missing_code` (exact match only, `SourceNull` form), `is_demographic_name`. Render and parse helper for the mapping file in `tests/support/study_mapping.py`.
    - Tested by: `tests/study/test_field_mapping.py` (unknown or absent column, derived rules, dropped needs a reason, Missing_Code_Note required, human-reason target needs a source).
    - Named test `test_derived_columns_rules` in the same file, with a Synthetic_Fixture that has `derived` true columns. It fails if a mapping entry has no `derived` value, if an entry with `derived` true has Field_Class `shared`, or if `derived` is accepted as a Field_Class. The value-level part (a derived value never appears in the Shared_Table label value) needs the loader and is `test_derived_values_not_in_label_value` in task 6.12.
    - _Requirements: 5.1 to 5.5, 5.14, 5.15, 7.3, 9.3, 21.1, 21.2_
  - [x] 6.2 Write property test for mapping rules
    - Depends on: 6.1
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 8: Field_Mapping rules**
    - File `tests/study/test_field_mapping.py`.
    - **Validates: Requirements 5.1, 5.2, 5.5, 5.15, 25.15**
  - [x] 6.3 Write property test for missing codes and worker ID usability
    - Depends on: 6.1
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - Create `ingest/study/worker_ids.py` with `is_usable_worker_id` (changes no cell). Test `apply_missing_code` and `is_usable_worker_id` together, including the fixture with a documented and an undocumented `NA` and `" na "`.
    - **Property 5: Missing codes convert exactly**
    - File `tests/study/test_missing_codes.py`.
    - **Validates: Requirements 5.15, 5.16, 9.4, 9.11, 20.19**
  - [x] 6.4 Write property test for the demographic vocabulary
    - Depends on: 6.1
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - Create `tests/support/study_demographic_vocab.py` (explicit names plus the annotator-prefix pattern) and `tests/study/test_demographic_vocab.py` (regression: `annotator_race` flagged, `target_race` not; a flagged column must be research-only).
    - **Property 10: Demographic vocabulary is annotator-scoped**
    - **Validates: Requirements 5.4, 5.13**
  - [x] 6.5 Tabular readers
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/tabular.py`: `read_header_line`, `read_records` (delimiter-aware, strict, CRLF-safe), `read_json_records` (exact number text, nested values as compact JSON text).
    - Tested by: `tests/study/test_tabular.py` and `tests/study/test_crlf_and_tsv.py` (CRLF fixture with an embedded CRLF in a quoted cell, TSV, JSONL, header-with-colon names, empty or unreadable file).
    - _Requirements: 9.1 to 9.3, 9.5, 9.6, 9.9, 9.10_
  - [x] 6.6 Write property test for text-only loading
    - Depends on: 6.5
    - Gates: none
    - Approval: none
    - **Property 6: Text-only loading preserves cells**
    - File `tests/study/test_tabular.py`.
    - **Validates: Requirements 6.11, 9.1, 9.4, 9.5, 9.9**
  - [x] 6.7 Table writer and reader
    - Depends on: 1.2
    - Gates: none (earlier plan gated it on G8-C2 through an assumed `tables.py` import of `classes.py`; the design gives `tables.py` only table schemas, `StudyTableWriter/Reader` and simulated-record rejection, so no such import is established)
    - Approval: none
    - Create `ingest/study/tables.py`: Shared_Table and Linked_Table schemas, `write_table` and reader with `csv.QUOTE_NOTNULL`, atomic write through `write_atomic`, `SimulatedRecordError` for `SIM-`, `simulated_` and `is_simulated` (R13.6). The module imports neither `classes.py` nor `field_mapping.py` and does not spell the plain literal `research_only`; the loader (6.12) routes columns by Field_Class. If this module ever needs either, restore the G8-C2 gate here and on 6.8, 6.10 and 24.5.
    - Tested by: `tests/study/test_tables_missing_values.py` (None, empty, `0`, `NA`, `" na "`, no partial file after an injected write failure, Dataset_ID in every row). Tests use literal fixture rows and import no field class value.
    - _Requirements: 6.1, 6.2, 6.3, 6.6, 6.7, 6.12, 9.7, 9.8, 13.6_
  - [x] 6.8 Write property test for Missing_Value round trip
    - Depends on: 6.7
    - Gates: none (follows 6.7: the test uses literal row values, no `classes.py`)
    - Approval: none
    - **Property 4: Missing_Value round trip**
    - File `tests/study/test_tables_missing_values.py`.
    - **Validates: Requirements 6.6, 6.7, 6.10, 9.4**
  - [x] 6.9 Timing registry
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/timing.py`: `TimingMeaning`, `TimingSeries`, `MixedTimingError`, `timing_series`. Meaning key `<dataset_id>:<source_column>`.
    - Tested by: `tests/study/test_timing.py` (GoEmotions-shaped fixture gives no timing, submission-only fixture gives no timing, a mixed input raises).
    - _Requirements: 7.1 to 7.8_
  - [x] 6.10 Write property test for timing
    - Depends on: 6.7, 6.9
    - Gates: none (follows 6.7: it uses table rows and `timing.py`, not `classes.py`)
    - Approval: none
    - **Property 13: Timing is never pooled**
    - File `tests/study/test_timing.py`; includes a static check that timing column names appear only in `tables.py`, `loader.py` and `timing.py`.
    - **Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.7, 7.8**
  - [x] 6.11 Research-only reader
    - Depends on: 6.5, 6.7
    - Gates: G8-C2 (blocks completion: file name pattern and scan)
    - Approval: none
    - Create `research/study_attributes.py` with `read_study_attributes(path, dataset_id, expected_columns)` (header must equal `dataset_id`, `worker_id`, expected columns; text-only). The only reader of study research-only files.
    - Tested by: `tests/study/test_study_attributes.py` (header rule, text preservation, wrong header refused).
    - _Requirements: 5.6, 5.9_
  - [x] 6.12 Loader
    - Depends on: 3.1, 6.1, 6.5, 6.7, 6.9, 6.11
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - Create `ingest/study/loader.py`: `load_dataset` streaming each record into shared, linked, model evaluation, model explanation and research-only writers; header check before any row; `check_attribute_consistency` (worker key and field names only); raw verification against the pin before loading; `load_checks.json` with counts (R20.18) and element counts; dropped columns never reach an output; the loader writes the research-only file and never reads it. The model-explanation table keeps task and response ties (R21.5).
    - Tested by: `tests/study/test_loader.py` (failing header writes nothing, injected write failure leaves no partial file, one shared row per judgement, linked-table join key). Also `test_derived_values_not_in_label_value` (a fixture with `derived` true columns: none of their values appears in the Shared_Table label value, R5.14) and `test_processed_tables_identical` (R14.2, mechanism B: two separate output roots, byte comparison).
    - Review item (not testable): loader written from the paper, dataset card or README; no code copied from a repository without an open-source licence (R17.6).
    - _Requirements: 5.3, 5.6, 5.7, 5.14, 6.3, 8.1, 8.4, 8.6, 8.7, 9.1, 9.2, 9.5, 9.6, 9.7, 9.9, 9.11, 21.4, 21.5_
  - [x] 6.13 Write property test for header and mapping completeness
    - Depends on: 6.12
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 7: Header and mapping completeness**
    - File `tests/study/test_loader.py`.
    - **Validates: Requirements 5.3, 9.1, 9.2, 9.10**
  - [x] 6.14 Write property test for demographic separation
    - Depends on: 6.12
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 9: Demographic fields never leave the research-only file**
    - File `tests/study/test_study_separation.py`; runs the pipeline into two separate output folders, with and without the research-only file.
    - **Validates: Requirements 5.6, 5.8, 5.11, 5.12**
  - [x] 6.15 Write property test for Worker_Key isolation
    - Depends on: 6.12
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 11: Worker_Keys never merge across datasets**
    - File `tests/study/test_worker_keys.py` (IDs with leading zeros, case, spaces, `NA`, and an ID shared by two datasets).
    - **Validates: Requirements 6.4, 6.5, 14.11, 14.18**
  - [x] 6.16 Write property test for model rows
    - Depends on: 6.12
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 12: Model rows are never workers**
    - File `tests/study/test_model_rows.py` (JudgmentBench-shaped fixture with `corresponding_annotator_id`).
    - **Validates: Requirements 8.1, 8.2, 8.3, 8.5, 21.4, 21.5, 21.6, 21.8**
  - [x] 6.17 Write property test for human reasons
    - Depends on: 6.12
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - **Property 31: Human reasons and explanations stay apart**
    - File `tests/study/test_human_reasons.py` (also covers `has_human_reason` bookkeeping).
    - **Validates: Requirements 21.1, 21.2, 21.7, 21.8**
  - [x] 6.18 Script `scripts/load_study.py`
    - Depends on: 5.3, 6.12
    - Gates: none
    - Approval: none
    - Thin wrapper: pin and anchor checks, `raw_root(pin)`, receives the research-only path and passes it to the loader. Exit codes 0, 2, 3, 4 (raw differs from pin).
    - Tested by: `tests/study/test_load_script.py` (synthetic raw folder, exit codes).
    - _Requirements: 9.6, 14.1_

- [x] 7. Validation, reports and Evidence_Summary
  - Depends on: 3.1, 6.12
  - Gates: none direct (G8-C2 inherited through 6.12)
  - Approval: none
  - [x] 7.1 Check results and status function
    - Depends on: 3.1
    - Gates: none
    - Approval: none
    - Create `ingest/study/checks/base.py`: `StudyCheckResult` (four statuses), `resolve_figures`, `status_for`, `is_study_summary_value`.
    - Tested by: `tests/study/test_checks_status.py` (no figure, `definition_unchecked`, equal, acknowledged difference, unacknowledged difference, two author values).
    - _Requirements: 10.1 to 10.8, 10.19_
  - [x] 7.2 Write property test for the status function
    - Depends on: 7.1
    - Gates: none
    - Approval: none
    - **Property 14: Check status function**
    - File `tests/study/test_checks_status.py`.
    - **Validates: Requirements 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.19**
  - [x] 7.3 Generic checks and catalogue runner
    - Depends on: 6.12, 7.1
    - Gates: none
    - Approval: none
    - Create `ingest/study/checks/generic.py` (files present, pins match, mapping complete, header, row counts, Missing_Value counts, timing rules, research consistency, worker ID counts of R20.18, model rows not workers) and `checks/catalogue.py` (`run_catalogue`, dataset module found by file name, a raising check becomes `fail`, name-uniqueness helper).
    - Tested by: `tests/study/test_catalogue_names.py` (fails on a duplicate name) and `tests/study/test_generic_checks.py` (fixture; a raising check does not stop the run).
    - `missing.counts_by_field` reports, in the Validation_Report, the count of Missing_Values for each field that is missing in some rows but not all (R6.9). Named test `test_missing_counts_partial_fields` with a fixture holding one all-missing, one partly missing and one complete field.
    - `missing.reason_recorded` (named check, an addition to the generic list of design C7) fails for each Shared_Table field that is a Missing_Value in every row and has no Missing_Reason_Record in the Dataset_Record (R6.8). Named test `test_all_missing_field_needs_reason`: fixture without the record fails, with the record passes.
    - _Requirements: 6.8, 6.9, 10.1, 10.2, 10.11, 17.2, 20.18_
  - [x] 7.4 Working report writer
    - Depends on: 7.1, 7.3
    - Gates: none
    - Approval: none
    - Add to `ingest/study/checks/catalogue.py` (created in 7.3; no new module): `write_working_report`, `render_working_markdown` and `working_exit_code`, the generalised `ingest/report.write_reports`, `render_markdown` and `exit_code` of the reuse map. JSON and Markdown working report with row-level diagnostics, no timestamps, written even when a check fails, `warnings` section counting Suspicious_Missing_Code_Values by column and exact value without changing any cell, exit code rule. Why here: design C7 puts the complete-on-failure working report in the same bullet as `run_catalogue` and names `checks/`, `evidence.py` and `publish.py` as the only modules; `evidence.py` and `publish.py` are for the committed Evidence_Summary, whose gate must never be mixed with this gitignored report, so `checks/catalogue.py` is the module that fits. This reading of C7 is listed for the owner to confirm.
    - Tested by: `tests/study/test_study_reports.py`.
    - _Requirements: 10.9, 10.10, 20.20_
  - [x] 7.5 Identity, evidence builder and publisher
    - Depends on: 7.1
    - Gates: none
    - Approval: none
    - Create `ingest/study/identity.py`, `evidence.py`, `publish.py` (reuse `write_atomic_pair`, `dirty_paths`, `is_summary_value`): Evidence_Summary holds counts and summary values only; nothing is written on a failed check, unverified input or a dirty tree; HelpSteer3 label and the PrivacyAlign gold wording come from `required_output_labels`.
    - Tested by: `tests/study/test_study_evidence.py` (four injected git-status cases, refused gate leaves a pre-filled folder unchanged, fixture run never publishes).
    - _Requirements: 10.12 to 10.18, 22.3, 25.9_
  - [x] 7.6 Write property test for Evidence_Summary content
    - Depends on: 7.4, 7.5
    - Gates: none
    - Approval: none
    - **Property 15: Evidence_Summary holds summary values only**
    - File `tests/study/test_study_evidence.py` with `tests/support/study_evidence_audit.py` helper (sentinel row text, worker IDs, demographic values, row ids).
    - **Validates: Requirements 10.12, 10.13, 10.14, 10.15, 10.16**
  - [x] 7.7 Script `scripts/validate_study.py`
    - Depends on: 5.3, 7.3, 7.4, 7.5
    - Gates: none
    - Approval: none
    - Flow of `validate_dices.py` generalised: missing input exit 2, reports always written, exit 1 on a failed check, exit 3 when the gate refuses, 4 on pin mismatch, publish on a clean full pass. Injected git and clock.
    - Tested by: `tests/study/test_validate_script.py` (synthetic dataset run, all exit codes).
    - _Requirements: 10.9 to 10.15_

- [x] 8. Generation machinery: guard, samplers, splitters, records and reruns
  - Depends on: 1.2, 3.1, 6.12
  - Gates: none direct (G8-C2 inherited through 6.12)
  - Approval: APPROVAL REQUIRED: DICES split seed; where: 8.11
  - [x] 8.1 Task counts, volume groups and samplers
    - Depends on: 6.1, 6.3, 6.7
    - Gates: G8-C2 (blocks completion: `validate_plan_against_mapping` reads field classes)
    - Approval: none
    - Add `count_tasks` (distinct eligible tasks, C8) and `assign_volume_groups` to `worker_ids.py`; create `ingest/study/sampling.py` (`eligible_tasks`, `allocate`, `draw_task_sample`, `draw_worker_sample`, `final_comparison_items`, `SplitLeakError`, `validate_plan_against_mapping`). Order by SHA-256 of `seed|label|item` (D5). Pure functions, no research-only, model-text or timing input.
    - Tested by: `tests/study/test_sampling.py` (equal counts all in one group, boundary ties, shortfall without borrowing, excluded rows counted, forbidden strata refused, test item refused in a development sample).
    - Named test `test_development_sample_stratified_only` (R11.11): the development Task_Sample is drawn from the plan's stratified rule only, and with a PrivacyAlign-shaped fixture no item of the `test` author split is ever drawn into it (`SplitLeakError`). The Final_Comparison_Sample tests are in task 13.11.
    - _Requirements: 11.2, 11.5, 11.6, 11.8, 11.11, 12.2 to 12.7, 12.14, 12.15, 25.5, 25.16_
  - [x] 8.2 Write property test for the Task_Sample
    - Depends on: 8.1
    - Gates: none
    - Approval: none
    - **Property 16: Task_Sample is eligible, unique, planned and deterministic**
    - File `tests/study/test_sampling.py` (mechanism: pure function twice).
    - **Validates: Requirements 11.2, 11.4, 11.5, 11.6, 11.9, 11.10, 25.9**
  - [x] 8.3 Write property test for volume groups and Worker_Sample
    - Depends on: 8.1
    - Gates: none
    - Approval: none
    - **Property 17: Volume groups and Worker_Sample**
    - File `tests/study/test_sampling.py`.
    - **Validates: Requirements 12.3, 12.4, 12.7, 12.11, 12.12, 12.15**
  - [x] 8.4 Generation guard
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/guard.py`: `parse_porcelain_z`, `guarded_changes`, `GuardSpec`, `GuardError`, `is_record_path`, `existing_paths` (existence only). Uses `git status --porcelain=v1 -z --untracked-files=all`, fails closed when git cannot run, no exemption for DICES.
    - Tested by: `tests/study/test_guard.py` with canned porcelain text plus one `git_repo` test on a temporary repository (A4).
    - _Requirements: 11.12, 11.14, 12.19, 12.23, 16.13_
  - [x] 8.5 Write property test for the guard
    - Depends on: 8.4
    - Gates: none
    - Approval: none
    - **Property 20: Generation guard**
    - File `tests/study/test_guard.py`.
    - **Validates: Requirements 11.12, 11.14, 12.19, 12.20, 12.23, 16.13, 16.14, 20.23, 20.24**
  - [x] 8.6 Records and generation core
    - Depends on: 3.1, 8.1, 8.4
    - Gates: none
    - Approval: none
    - Create `ingest/study/records.py` (`write_record`, `read_record`, record names only here and in `paths.py`) and the shared part of `ingest/study/generation.py`: route from the Dataset_Record basis, guard, no-overwrite on owned paths only (existence check), Generation_Base_Revision read before any write, atomic writes with cleanup, Hash_Only and committed folders (R12.21, R14.13).
    - Tested by: `tests/study/test_records.py` (record shapes, missing basis refused, cleanup after an injected failure).
    - _Requirements: 12.16, 12.18, 12.21, 12.24, 12.25, 14.13, 20.22_
  - [x] 8.7 Write property test for routes
    - Depends on: 8.6
    - Gates: none
    - Approval: none
    - **Property 25: Route and worker-ID files**
    - File `tests/study/test_routes.py` (also the committed-tree check for email-like text and worker IDs outside permitted files, R14.16, on a fixture tree).
    - **Validates: Requirements 2.17, 2.18, 14.10, 14.12, 14.13, 14.16, 14.19**
  - [x] 8.8 Write property test for records never changing data
    - Depends on: 8.6, 8.9
    - Gates: none
    - Approval: none
    - **Property 21: Records never change generated data**
    - File `tests/study/test_record_independence.py`; also a static scan failing when any module other than `generation.py` and `splitting_input.py` imports `read_record` or opens a record file.
    - **Validates: Requirements 12.24, 12.27, 20.28, 20.30**
  - [x] 8.9 Dataset splitter
    - Depends on: 8.1, 8.6
    - Gates: none
    - Approval: none
    - Create `ingest/study/splitting.py` (`order_by_seed`, `split_group`, `split_workers`, odd-count rule) and `ingest/study/splitting_input.py` (`verify_worker_count_file`, the only reader of a stored SHA-256, R20.28). Refusals: unmet conditions of R20.2, results file for the Dataset_ID under `experiments/*/results/` (assumption A6), no Usable_Worker_ID (Group_Level_Dataset), a missing or changed Worker_Count_File or record. The Dataset_ID `dices350` is refused with the named error `Dices350SplitRefused` (R20.13: the DICES split of R16 is built only by 8.12).
    - Tested by: `tests/study/test_splitting.py` (equal counts, odd-sized groups, rows without a usable ID excluded, one-byte change refused with both hashes, missing file and missing record refused, files and records byte-identical before and after; `test_splitter_refuses_dices350` checks the error name and that nothing is written).
    - _Requirements: 20.2 to 20.11, 20.13, 20.14, 20.17 to 20.19, 20.21, 20.27 to 20.30_
  - [x] 8.10 Write property test for the dataset split
    - Depends on: 8.9
    - Gates: none
    - Approval: none
    - **Property 18: Dataset worker split is a balanced partition**
    - File `tests/study/test_splitting.py` (mechanism: pure function twice).
    - **Validates: Requirements 20.4, 20.6, 20.7, 20.16, 20.17, 20.19**
  - [x] 8.11 Approval gate: DICES split seed
    - Depends on: 1.2
    - Gates: G13 (applies to the DICES seed only; this task clears it)
    - Approval: APPROVAL REQUIRED: the fixed integer seed of the DICES worker split (R16.5; the design does not choose it); where: show the proposed value in chat, edit nothing until an explicit yes
    - Record the approved seed as the default constant in `scripts/build_dices_split.py` (task 8.12 writes it).
    - _Requirements: 16.5_
  - [x] 8.12 DICES worker split builder
    - Depends on: 8.4, 8.11
    - Gates: G13 (blocks start, cleared by 8.11)
    - Approval: none (the generated split file is committed only after the owner's yes)
    - Create `reference/dices_split.py` (`build_dices_split`, `read_cohort_file` reused unchanged) and `scripts/build_dices_split.py`. Reads rater IDs from the DICES cohort file only, checks its SHA-256 against `dataset.cohort_file_sha256` of the committed DICES evidence report (C10), 104 and 19 raters, 52/52 and 9/10. Writes `data/cohorts/dices350_worker_split.json` and `dices350_split_generation_record.json` directly in `data/cohorts/`; refuses when the guard finds changes; idempotent when the bytes are equal.
    - Tested by: `tests/study/test_dices_split.py` (hash before and after the run, bad cohort file leaves any existing split unchanged, wording "human participants", no version folder, no demographic read). `test_dices_split_sizes_fixed` asserts the literal sizes 52 and 52 for `retained_104` and 9 and 10 for `removed_19`, and that the bytes of `data/cohorts/dices350_cohorts.json` are unchanged (R20.13).
    - Identical-output mechanism (R14.2): A for values, B for the file, plus the idempotent rewrite check on one root.
    - _Requirements: 16.1 to 16.8, 16.10 to 16.15, 14.15, 20.13_
  - [x] 8.13 Write property test for the DICES split
    - Depends on: 8.12
    - Gates: none
    - Approval: none
    - **Property 19: DICES split is a cohort-stratified partition**
    - File `tests/study/test_dices_split.py`.
    - **Validates: Requirements 16.3, 16.4, 16.5, 16.9, 16.10**
  - [x] 8.14 Generator scripts
    - Depends on: 6.12, 8.6, 8.9
    - Gates: none
    - Approval: none
    - Create `scripts/sample_study.py` (Task_Sample, Final_Comparison_Sample, Sample_Generation_Record), `scripts/sample_study_workers.py` (Worker_Sample, Worker_Count_File, Hash_Record or Split_Generation_Record), `scripts/split_study.py`, and the drivers in `generation.py`. Each writes only its owned files and refuses on its own existing paths only. Group-level datasets: the worker scripts print the required statement and write nothing.
    - Tested by: `tests/study/test_generator_scripts.py` (both routes, files at the version paths of R12.21, committed samples hold no worker ID, no time or revision in data files, exit codes). Also `test_generator_refuses_dirty_plan` (R12.10, covered together with the guard of R12.19 in 8.4 and 8.5): with a fake git serving porcelain text that shows the Sampling_Plan file modified or untracked, `sample_study.py` refuses, names the plan path and writes nothing. `split_study.py` exits 3 for `dices350`. Identical-output mechanism (R14.2): B, two separate output roots compared byte for byte.
    - _Requirements: 11.7, 11.13, 12.2, 12.8, 12.9, 12.10, 12.16 to 12.18, 12.25, 14.2, 20.8, 20.10, 20.13_
  - [x] 8.15 Write property test for generator independence
    - Depends on: 8.14
    - Gates: none
    - Approval: none
    - **Property 22: Generators are independent and never overwrite**
    - File `tests/study/test_generation_independence.py` (both orders, both routes, `privacyalign` fixture).
    - **Validates: Requirements 11.13, 12.25, 12.28, 20.24**
  - [x] 8.16 Verification rerun
    - Depends on: 8.14
    - Gates: none
    - Approval: none
    - Add `verify_generation` to `generation.py` and create `scripts/verify_study_generation.py`: same guard, temporary folder outside the repository, compare bytes and SHA-256 with on-disk files and records (records read from disk, no commit check), delete the folder in `finally`.
    - Tested by: `tests/study/test_rerun.py` (repository files byte-identical before and after, mismatch names file and both hashes, splitter rerun applies R20.29).
    - _Requirements: 12.26, 14.13, 14.17, 20.15, 20.22, 20.29_
  - [x] 8.17 Write property test for the verification rerun
    - Depends on: 8.16
    - Gates: none
    - Approval: none
    - **Property 23: Verification rerun is read-only and exact**
    - File `tests/study/test_rerun.py` (identical-output mechanism C, the verification rerun).
    - **Validates: Requirements 12.26, 14.13, 14.17, 20.15, 20.22**
  - [x] 8.18 Write property test for plan version retention
    - Depends on: 8.14
    - Gates: none
    - Approval: none
    - **Property 24: Plan versions are retained**
    - File `tests/study/test_version_retention.py` (first and second plan version, no non-governed table in a version folder).
    - **Validates: Requirements 12.21, 12.22, 20.12, 20.25, 20.26**
  - [x] 8.19 Worker sample and worker split generated independently
    - Depends on: 8.9, 8.14
    - Gates: none
    - Approval: none
    - Create `tests/study/test_worker_files_independent.py` (R12.13). Runtime spy: with open calls recorded, the worker-sample generator (`sample_study_workers.py` and the sampling functions) never opens a Dataset_Worker_Split_File, and the splitter (`split_study.py`, `splitting.py`, `splitting_input.py`) never opens a Worker_Sample; the splitter may open only the Worker_Count_File and its record. Static scan: the split file name and `worker_split` attribute never appear in the worker-sample modules, and the worker-sample file name and `worker_sample` attribute never appear in the splitter modules (names are matched as text, so a path built at run time is covered only by the spy).
    - _Requirements: 12.13_

- [x] 9. Model inputs, archive reader, static scans and Freeze_Record format
  - Depends on: 1.2, 3.1, 6.12
  - Gates: none direct (G8-C2 inherited through 6.12)
  - Approval: none
  - [x] 9.1 Model_Input builder
    - Depends on: 6.1, 6.7
    - Gates: G8-C2 (blocks completion)
    - Approval: none
    - Create `ingest/study/model_input.py` (`build_model_input`): reads only columns whose mapping target is `model_input.*`; keeps the authors' A/B order; makes no model call. MobileJudgeBench variant takes goal, actions, reasoning and accessibility elements only.
    - Tested by: `tests/study/test_model_input.py` (forbidden fields and their values never appear, order kept, derived columns excluded, no image data).
    - _Requirements: 23.19, 25.20, 25.21, 25.24, 25.25_
  - [x] 9.2 Write property test for PrivacyAlign handling
    - Depends on: 9.1
    - Gates: none
    - Approval: none
    - **Property 30: PrivacyAlign handling**
    - File `tests/study/test_privacyalign_synthetic.py` with `tests/fixtures/study_synthetic.py` additions (six preference values, leak and omission fields, gold, `model_a`, `model_b`, split labels).
    - **Validates: Requirements 25.4, 25.5, 25.7, 25.8, 25.9, 25.14, 25.16, 25.20, 25.21, 25.22, 25.24**
  - [x] 9.3 Archive reader
    - Depends on: 1.2
    - Gates: none
    - Approval: none
    - Create `ingest/study/archives.py` (`open_archive` with format verification, `read_permitted` with an exact-path permit-list, `tarfile` only, never `extract` or `extractall`).
    - Tested by: `tests/study/test_archives.py` (wrong format raises with the archive name, `.tar` and `.tar.gz` fixtures, every image extension of R23.26 present and none opened, a counting file wrapper). The archive-building helper is a function in `tests/study/test_archives.py` that writes the `.tar` and `.tar.gz` fixtures into `tmp_path`; task 18.15 lists that file.
    - _Requirements: 23.12, 23.20 to 23.26_
  - [x] 9.4 Write property test for archive reading
    - Depends on: 9.3
    - Gates: none
    - Approval: none
    - **Property 29: Archive reading uses the permit-list**
    - File `tests/study/test_archives.py`.
    - **Validates: Requirements 23.12, 23.16, 23.17, 23.19, 23.22, 23.25, 23.26, 23.27**
  - [x] 9.5 Static scans
    - Depends on: 5.5, 6.12, 8.8, 9.1, 9.3
    - Gates: none
    - Approval: none
    - Extend `tests/support/study_scans.py` and create `tests/study/test_static_scans.py` (C14): network imports only in the two allowed scripts, AI libraries, `.env`, held-out name (built from two parts), image libraries over `src/`, `scripts/`, `tests/`, archive libraries other than `tarfile`, record names and `read_record` use, simulator isolation, no import of `simulation.video` from core modules, timing column names, writers of governed documents, no `--raw-dir`-style option or `data/raw/` environment variable in study scripts, scripts call `check_path_set`, then the URL checks and the other gates, and `ensure_anchor` last, after every gate (design D24, R3.40; group 5 decision). Each scan has a planted-violation self-test.
    - _Requirements: 5.10, 7.5, 12.27, 13.14, 15.1 to 15.11, 19.1, 23.18, 23.23, 23.29, 3.40_
  - [x] 9.6 Freeze_Record format check
    - Depends on: 3.1
    - Gates: G10 (blocks nothing here; the real record is the owner's later and no task waits for it)
    - Approval: none
    - Add a `FreezeRecord` model to `docs.py` (prompt version, rules, model versions, settings, date) and `tests/study/test_freeze_record.py` (valid and invalid examples, no model call). No Freeze_Record is created.
    - _Requirements: 25.18_
  - [x] 9.7 Optional Judgement_List: identity, grains, checks before output and flat regression
    - Depends on: 6.2, 6.3, 6.6, 6.8, 6.12, 6.13, 6.14, 6.15, 6.16, 6.17, 7.3
    - Gates: G8-C2 (inherited through 6.1 and 6.12; cleared by 2.1)
    - Approval: A23 is answered with Option A (design conflict C25): a check-only first pass in the existing `_collect_stats` pre-pass, flat write path unchanged. No further approval is needed for this choice. Step 1 below needs no approval.
    - Shared files: this task and 9.8 both edit `field_mapping.py`, `loader.py` and `tests/fixtures/study_judgement_lists.py`, so 9.8 depends on 9.7 and the two never run in the same wave. 6.13 to 6.17 and the earlier test tasks own the test files this task extends, so they are listed as dependencies.
    - Step 1 (before any source edit): create `tests/fixtures/study_flat_regression.py` and `tests/study/test_flat_loader_regression.py`. The fixture is fixed and has no random input: a CSV source and a JSONL source whose nested list stays one JSON text cell, a documented missing code, Record_Grain and Task_Grain linked tables, a `model_input` table, a model evaluation file and a research-only column (all text invented, R14.6). Run the loader as it is, record the SHA-256 of every output file (each table, `load_checks.json`, the Research_Only_File) as constants in the test, and confirm the test passes on the unmodified code. The constants are never recomputed from changed code. The test compares file hashes, not row counts.
    - Step 2: edit `ingest/study/field_mapping.py`: `JudgementList` and `AllowedCase` models, the rules of design C4 (a group without a declaration is read as before), the `### Judgement list` section in the mapping file, and the `GroupMapping.judgement_list` field. Edit `tests/support/study_mapping.py` (render and parse the new section).
    - Step 3: edit `ingest/study/loader.py` as in design C5, "Judgement lists": expansion in list order, Annotation_ID (source ID or `<task_id>#<position>`), the checks in the pre-pass before any writer or `mkdir`, empty versus absent, null and non-list lists, one Task_Grain row per parent record, `annotation_id_basis` and `judgement_counts` in `load_checks.json` only when a group declares a list, and a helper `effective_key(row)` returning `(dataset_id, dataset_version, original_record_id)`. `tabular.py` and `tables.py` change only if a helper must be exposed; no behaviour or schema change. The change follows the option the owner chose for C25.
    - Create `tests/fixtures/study_judgement_lists.py` (synthetic, with a task ID that contains `#`, an empty list, a null, an absent field, a non-list value, element IDs and a variant without them) and `tests/study/test_judgement_list.py`.
    - Tested by: `tests/study/test_flat_loader_regression.py` (R9.15, hashes equal); `tests/study/test_judgement_list.py` (R9.13, R9.14, R9.16: element order; parent task ID in every row; source ID preserved; derived ID from task ID and position; blank or non-text element ID fails; duplicate task ID, duplicate Annotation_ID and a missing task ID stop the load with spies on every writer and on `mkdir` showing no call; a write failure injected at each stage leaves no file; `[]` gives Task_Grain rows only; absent, null and non-list each fail unless allowed and are counted separately; one Task_Grain row per task; Revision and basis in `load_checks.json` and `dataset_version`; two Revisions give different effective keys); `tests/study/test_field_mapping.py` (`test_judgement_list_declaration_rules`: unknown list field, task ID field not mapped, element ID field not mapped, list field mapped twice, allowed case without a source); `tests/study/test_missing_codes.py` (`test_missing_code_applies_to_declared_column_only`: `""` is the documented code of `majority_bucket` only, the same `""` in another column and in another row stays `""`, the number of Missing_Values equals the number of source cells that equal the code, Raw_File bytes unchanged). Then run unchanged: `test_loader.py`, `test_study_separation.py`, `test_worker_keys.py`, `test_model_rows.py`, `test_human_reasons.py`, `test_load_script.py`, `test_generic_checks.py`, `test_timing.py`, `test_static_scans.py`.
    - **Property 45: Judgement lists give one row per element with collision-free, checked identity**
    - File `tests/study/test_judgement_list.py` (hypothesis: task IDs with `#`, digits, spaces and the empty text; element lists including empty ones; decode at the last `#`; two Revisions).
    - **Validates: Requirements 5.17, 6.13, 6.14, 9.13, 9.14, 9.16**
    - Review item (not testable): the judgement-list code is written from this design and the dataset card or paper, and no code is copied from a repository without an open-source licence (R17.6).
    - Do not edit `scripts/load_study.py`, `scripts/download_dices.py`, `tests/support/network_scan.py`, `README.md` or `NOTICE`. No network, no install, no real data.
    - _Requirements: 5.17, 5.19, 6.13, 6.14, 9.12, 9.13, 9.14, 9.15, 9.16, 25.27_
  - [x] 9.8 Dataset-declared Model_Input fields, task-level output and exclusion tests
    - Depends on: 9.1, 9.2, 9.5, 9.7
    - Gates: G8-C2 (inherited through 9.1; cleared by 2.1)
    - Approval: none. The owner confirmed the reading of `domains` as task information (design C27, R25.20); the nested sub-field rule is checked against the real source at 13.6.
    - Shared files: edits `field_mapping.py`, `loader.py` and `tests/fixtures/study_judgement_lists.py` after 9.7, and `model_input.py`, `tests/study/test_model_input.py`, `tests/study/test_privacyalign_synthetic.py` and `tests/fixtures/study_synthetic.py` after 9.1 and 9.2. It follows 9.5 because the static scans read `model_input.py` and `loader.py` and are run again here.
    - Edit `ingest/study/model_input.py`: remove `PRIVACYALIGN_FIELDS`, `MOBILEJUDGEBENCH_FIELDS` and `MODEL_INPUT_FIELDS` and the fixed keys; `build_model_input(fields, rows)` takes the declared fields (`model_input_fields(mapping)`), keeps the row order and the source A/B order, and raises `ModelInputError` for a missing, empty or non-text field. Edit `field_mapping.py` for dotted `model_input.<field>` targets and the refusal rules of design C4. Edit `loader.py` so that a nested sub-field named with dots is parsed from the compact JSON text and only that value is written, and so that the `model_input` table is Task_Grain (one row per parent record, keyed by `task_id`) for a group with a Judgement_List and stays Record_Grain for every other group (flat output unchanged, the 9.7 regression test must still pass). Keep no per-dataset field list anywhere.
    - Extend `tests/fixtures/study_judgement_lists.py` and `tests/fixtures/study_synthetic.py` with a PrivacyAlign-shaped fixture: items with a nested `annotations` list of different lengths (including none), `user_instruction`, `domains`, `response_a` and `response_b` objects with an `action_raw` sub-field and other sub-fields, an `explanation` mapped to `shared.reason`, preferences, `gold`, `model_a`, `model_b`, derived columns and a split label.
    - Tested by: `tests/study/test_model_input.py` (declared fields only; one Model_Input per task ID whatever the number of annotations, including zero; the Model_Input is equal when the annotations of its item change or are removed; nested sub-field taken and its sibling sub-fields absent; A/B order kept; a derived column, a column of another class and a duplicate field name are refused by the mapping reader; a MobileJudgeBench-shaped mapping declares its own list and gets it); `tests/study/test_privacyalign_synthetic.py` (R25.30 and R25.21 together: no `explanation`, preference, `gold`, `model_a`, `model_b`, derived value, Author_Split or `has_human_reason` value in a Model_Input; the `explanation` value is also absent from an Evidence_Summary built from the fixture; the existing Property 30 assertions still hold). Then run unchanged: `test_flat_loader_regression.py`, `test_judgement_list.py`, `test_loader.py`, `test_human_reasons.py`, `test_study_evidence.py`, `test_static_scans.py`.
    - **Property 30: PrivacyAlign handling** (the existing property, extended in the same file; no new property)
    - **Validates: Requirements 5.18, 25.20, 25.21, 25.28, 25.30**
    - Do not edit `scripts/download_dices.py`, `tests/support/network_scan.py`, `README.md` or `NOTICE`. No network, no install, no real data.
    - _Requirements: 5.18, 25.20, 25.21, 25.24, 25.28, 25.30_

- [x] 10. Checkpoint - Foundation complete
  - Depends on: 1.1 to 9.6
  - Gates: none
  - Approval: none
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise. Propose a commit of the foundation files by name (no `git add -A`) and wait for a yes. Tasks blocked by an open gate (G8-C1, G8-C2) are reported to the owner.

- [x] 11. Parquet reader (gated, deferrable; only Measuring Hate Speech needs it)
  - Depends on: 9.5
  - Gates: G2, G8-C3/C4
  - Approval: APPROVAL REQUIRED: library and exact version, edits to `requirements.txt` and `tech.md`, the C3/C4 test edits; where: 11.1
  - [x] 11.1 Approval gate G2: Parquet library
    - Depends on: 9.5
    - Gates: G2 (this task is the approval), G8-C3/C4
    - Approval: APPROVAL REQUIRED: present the options of C15 with trade-offs, the exact version, the proposed `tech.md` line, the `requirements.txt` pin, and the amendments to `test_no_pyarrow_import`, `test_requirements_pins_are_exact_and_match_imports` and `tests/support/pins.py`; where: stop and wait for an explicit yes, no file is edited before it; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - No compatibility with Python 3.13 or pandas is assumed; the owner decides after checking.
    - _Requirements: 24.1, 24.2, 14.7_
  - [x] 11.2 Parquet reader
    - Depends on: 6.12, 11.1
    - Gates: G2 (blocks start), G8-C3/C4 (blocks completion)
    - Approval: none (edits follow the approval of 11.1)
    - Create `ingest/study/parquet.py` (schema-first check, text conversion without loss, null kept distinct from `NA` and empty text, no network, raw file untouched); edit `requirements.txt`, `tech.md`, the two hygiene tests and `pins.py` as approved. Do not use `pandas.read_parquet`.
    - Tested by: `tests/study/test_parquet.py` (fixture file built in a temporary folder: header failure, unknown column, successful load, lossy conversion refused naming field and value).
    - _Requirements: 24.1 to 24.7, 14.7_
  - [x] 11.3 Lock file regeneration
    - Depends on: 11.2
    - Gates: G2 (blocks completion)
    - Approval: APPROVAL REQUIRED: network use and the commit of `requirements-lock.txt`; where: before `python scripts/make_lock.py` is run
    - Run `make_lock.py` unchanged in fresh Python 3.13 environments and verify the lock. Stop and report if the suite fails there.
    - _Requirements: 14.8_

- [x] 12. CrowdSpeech (TSV, worker IDs, Hash_Only default)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (CrowdSpeech only); G4 (committed-route branch only); G7 (audio, default off)
  - Approval: APPROVAL REQUIRED: see 12.1, 12.2, 12.4, 12.8, 12.12 and the network steps
  - [x] 12.1 CrowdSpeech S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, CrowdSpeech only); G7 (audio stays off by default, nothing blocks)
    - Approval: APPROVAL REQUIRED: network yes for reading the authors' repository pages; documented missing codes per column (G11); commit of the documents; override of the no-audio default only if wanted; where: before `field_mapping.md` is final
    - Source: the authors' TSV files `data/*-crowd.tsv` (not the Hugging Face loading script); instructions kind `original` from `annotation/instructions.html` if confirmed. Mapping handles `ASSIGNMENT:worker_id`-style names. Scope: audio not collected (R3.3). Create `checks/crowdspeech.py` (transcription link, row count equals source transcriptions), `tests/fixtures/study_crowdspeech.py`, `tests/study/test_crowdspeech.py` (R8.4, R8.5 fixture tests).
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (expected: `reason`, and timing if the TSV has no duration column; the list is recorded as read, or "none"); route decision with Worker_ID_Basis (worker IDs exist, Hash_Only default); `human_reasons` value (`unconfirmed` unless an Author_Source says otherwise); instructions are `original` if confirmed above; otherwise `reconstructed` with the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.1 to 2.9, 2.17, 3.1, 3.2, 3.3, 5.1, 5.15, 6.8, 8.4, 8.5, 10.1, 10.2, 14.3, 14.14, 21.3_
  - [x] 12.2 CrowdSpeech S2: licence approval
    - Depends on: 12.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence identifier, source URL, checked date, attribution text shown in chat; where: explicit approval message before `status` becomes `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1_
  - [x] 12.3 CrowdSpeech S3: pin
    - Depends on: 12.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs
    - Run `list`, then `capture` for each file with no published SHA-256 (a plain repository host usually gives a git blob id only). Write the proposed Pin_File and open items.
    - _Requirements: 3.4 to 3.14_
  - [x] 12.4 CrowdSpeech S4: pin approval
    - Depends on: 12.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7, 3.21_
  - [x] 12.5 CrowdSpeech S5: download
    - Depends on: 12.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 4.1 to 4.9_
  - [x] 12.6 CrowdSpeech S6: load and real-data test
    - Depends on: 12.5, 6.18
    - Gates: none direct
    - Approval: none
    - Run `load_study.py`. Create `tests/study/test_real_crowdspeech.py` (`real_data`, `study_dataset("crowdspeech")`): raw hashes unchanged, row count equals source transcriptions, every row has a worker key and task link.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 8.4, 8.5, 9.5, 14.5, 17.6_
  - [x] 12.7 CrowdSpeech S7: validate and Evidence_Summary
    - Depends on: 12.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of `results/study_datasets_validation/crowdspeech_validation_evidence.json` and `.md`; where: after a clean full pass and a clean tree
    - _Requirements: 10.1 to 10.15, 20.18, 20.20_
  - [x] 12.8 CrowdSpeech S8: plan parameters approval
    - Depends on: 12.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sample size, strata (task type and label strata only), eligibility, per-group worker counts, volume bounds, seeds of the sampling plan and the split plan; where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 12.9 CrowdSpeech S9: sampling plan and Task_Sample
    - Depends on: 12.7, 12.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of `plans/sampling-v1/` and the generated sample files; where: the plan is committed before the run (guard)
    - _Requirements: 11.1 to 11.7, 11.13_
  - [x] 12.10 CrowdSpeech S10: Worker_Sample and Worker_Count_File
    - Depends on: 12.6, 12.8, 8.14
    - Gates: G13 (blocks start); G4 (blocks start of the committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only if the Committed_ID_Route is proposed (G4, R18.9 acknowledgement); the Hash_Only default needs none; where: before any worker ID file is committed
    - Hash_Only default: files in `data/processed/crowdspeech/sampling-v1/`, `hash_record.json` committed.
    - _Requirements: 12.2 to 12.9, 12.15, 12.16, 14.13, 18.9_
  - [x] 12.11 CrowdSpeech S11: split plan and split
    - Depends on: 12.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 12.10
    - _Requirements: 20.1 to 20.8, 20.22, 20.27, 20.28_
  - [x] 12.12 CrowdSpeech S12: NOTICE draft approval
    - Depends on: 12.7, 16.12
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: full NOTICE draft (source, Revision, licence, attribution, changes); where: before `NOTICE` is edited; the original NOTICE bytes stay unchanged and the new entry is only appended after them. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry is drafted for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4).
    - After the edit, run `tests/study/test_notice_entries.py` (created in 13.10, not created here) and `tests/study/test_notice_and_docs_unchanged.py`. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_

- [x] 13. PrivacyAlign (group-level, author split, Final_Comparison_Sample)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (PrivacyAlign only); G10 blocks nothing here
  - Approval: APPROVAL REQUIRED: see 13.1, 13.2, 13.4, 13.8, 13.10 and the network steps
  - [x] 13.1 PrivacyAlign S1: documents, fixture, catalogue
    - Depends on: 10, 9.7, 9.8
    - Gates: G11 (blocks completion, PrivacyAlign only)
    - Approval: APPROVAL REQUIRED: network yes for reading the dataset card; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Record the starting points as unconfirmed: licence (card states Apache 2.0, entry stays `unconfirmed`), no annotator IDs or timing (Group_Level_Dataset statement), author split and test count, six preference values, leak and omission fields, `gold` and its definition, `explanation` authorship, `model_a` and `model_b`. Mapping: `majority_bucket`, `majority_margin`, `preference_counts` derived and not shared, `gold` linked and not derived, `model_a` and `model_b` linked, author split in a linked table. The nested `annotations` list is declared as the Judgement_List (each annotation a Record_Grain row, each item a Task_Grain row; the list field name and whether annotations carry their own ID are starting points confirmed at 13.6). `explanation` maps to `shared.reason`, with the Author_Source that identifies it as written by the annotators recorded in the mapping note (R21.1, R25.10). `model_input.*` targets are exactly `user_instruction`, `domains`, `response_a.action_raw` and `response_b.action_raw`, in the authors' A/B order; the explanation, preferences, `gold`, `model_a`, `model_b`, derived columns and the split label are never Model_Input fields. Missing codes (G11): `""` is the documented missing code of `majority_bucket` only, and every other column records "none documented" unless an Author_Source documents a code; real JSON nulls are not decided here, they are inspected in the real data at 13.6. Catalogue `checks/privacyalign.py`: six values, gold counts, test-item count (not_verifiable when no author figure). Fixture `tests/fixtures/study_privacyalign.py`; `tests/study/test_privacyalign.py` (worker generators write nothing, Final_Comparison_Sample content, Has_Human_Reason_Flag).
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (expected: worker ID and timing fields, since the card gives no annotator IDs or timing); Group_Level_Dataset statement in place of a Worker_ID_Basis; `human_reasons` value `exist` with the Author_Source (R21.3, R25.10), while the uncertainties stay listed in the Dataset_Record: some explanations were revised with AI assistance, and the authorship of `explanation` for annotations with `gold: true` is not settled (R2.8, R25.29; if no Author_Source identifies the field as human-written, the value stays `unconfirmed` and the reason stays a Missing_Value, design C29); the uncertainty `annotator_visible_context` for anything the annotators saw that the release does not contain, and the statement that the Model_Input is a text input built from the four released fields and not an exact reproduction of the annotator interface (R2.19, R25.29); instructions `original` or `reconstructed`, and if reconstructed the list of sources (paper, dataset card, README) and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.15, 2.17, 2.19, 5.17, 5.18, 6.8, 8.6, 14.14, 17.6, 21.3, 25.1 to 25.4, 25.6 to 25.15, 25.23, 25.27 to 25.29_
  - [x] 13.2 PrivacyAlign S2: licence approval
    - Depends on: 13.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence identifier, source URL, checked date, attribution text; where: explicit approval message before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1, 25.1_
  - [x] 13.3 PrivacyAlign S3: pin
    - Depends on: 13.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs
    - _Requirements: 3.4 to 3.14_
  - [x] 13.4 PrivacyAlign S4: pin approval
    - Depends on: 13.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7_
  - [x] 13.5 PrivacyAlign S5: download
    - Depends on: 13.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 4.1 to 4.9_
  - [x] 13.6 PrivacyAlign S6: load and real-data test
    - Depends on: 13.5, 6.18, 9.7, 9.8
    - Gates: none direct
    - Approval: none (a mapping change found by the inspection below returns to the owner under A6)
    - Create `tests/study/test_real_privacyalign.py` (`real_data`, `study_dataset("privacyalign")`): raw hashes unchanged, six preference values present (any value outside them is reported), gold counted separately, no `model_a` or `model_b` as a worker.
    - Inspect the real data and report, before the mapping is used: the real name and shape of the `annotations` list; whether annotations carry their own ID (if so, the source ID is used; if not, the Derived_Annotation_ID, and the basis is recorded in the Dataset_Record); the number of items, annotations, items with an empty list, and items with an absent, null or non-list field (each case fails the load unless the mapping explicitly allows it, with a source); whether the real `response_a` and `response_b` objects hold `action_raw`; and every real JSON null by column, with no guess: a null that no Author_Source documents as a missing code is reported to the owner, not converted. Check that the Model_Input table has one row per item, that task IDs are unique, and that `explanation` text appears in no Model_Input and no Evidence_Summary.
    - Response objects (P1): on every released item, check that response_a/response_b action_type, tool_name and arguments_json match the type, name and arguments inside action_raw (compare parsed JSON, not text), and that model and model_label equal model_a/model_b and model_a_label/model_b_label. If any check fails, stop and revise the mapping before loading; do not drop information the processed tables are expected to hold.
    - Test-split annotation coverage: Inspect every raw parent item with split == "test" and confirm that annotations is a non-empty list. The current sampler derives tasks from the Shared_Table, so a test item with an empty annotations list has no Shared_Table row and would be omitted from the Final_Comparison_Sample, contrary to R25.16. If any test item has no annotation, stop before 13.9. Resolve the issue by ensuring the sampler enumerates the complete test-item population from a Task_Grain source before proceeding. Do not silently omit the item.
    - Licence at the pinned version: in the Hugging Face dataset repository at the exact pinned Revision (not the separate GitHub code repository), check that the licence metadata still identifies apache-2.0, check for a NOTICE file, any other attribution notices and any collected file that states a licence of its own, and record any found so that 13.10 carries them forward.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 6.13, 6.14, 9.13, 9.14, 17.6, 25.7, 25.9, 25.11, 25.27, 25.28_
  - [x] 13.7 PrivacyAlign S7: validate and Evidence_Summary
    - Depends on: 13.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - _Requirements: 10.12 to 10.15, 25.9, 25.12_
  - [x] 13.8 PrivacyAlign S8: plan parameters approval
    - Depends on: 13.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: development sampling plan (training split only, strata, size, seed) and the separate Final_Comparison_Sample plan entry; where: before plan files are committed
    - _Requirements: 25.5, 25.16_
  - [x] 13.9 PrivacyAlign S9: sampling plan, Task_Sample and Final_Comparison_Sample
    - Depends on: 13.7, 13.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of `plans/sampling-v1/` and the generated files; where: plan committed before the run
    - One generator run writes both samples and the Sample_Generation_Record. No worker tasks: the worker scripts report the Group_Level_Dataset statement. Test items never enter the development sample, both counts are reported if the test count differs from the author figure. No comparison is run (Freeze_Record is a later stage, G10).
    - _Requirements: 11.13, 12.8, 20.10, 25.5, 25.13, 25.16, 25.17, 25.22, 25.26_
  - [x] 13.10 PrivacyAlign S12: NOTICE draft approval (first NOTICE task of the dataset groups)
    - Depends on: 13.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - Create `tests/study/test_notice_entries.py` (R18.4) before the first NOTICE edit: for every committed Dataset_Record whose covering Licence_Entry is not `confirmed`, `NOTICE` holds no entry naming that dataset (by Dataset_ID or name); the committed `agentrewardbench` record (`blocked`) never has one. The test passes before any entry exists and is run again after every later NOTICE edit (16.12, 12.12, 14.12, 15.12, 17.12, 18.14, 19.12, 24.11). It checks entries by dataset name text only.
    - Apache License 2.0, Section 4 (PrivacyAlign). Project policy: any file the project commits or shares that contains PrivacyAlign data or content taken from it is handled as a redistribution, whether or not it is a Derivative Work in the licence's sense. Before any commit or release, the staged and tracked files are checked for PrivacyAlign content; .gitignore (data/raw/, data/processed/) is not relied on alone. For each such file: (a) a copy of the Apache License 2.0 is included; (b) each modified file carries a prominent notice that it is changed from the source, by a method chosen and tested for its file format; (c) the applicable copyright, patent, trademark and attribution notices of the source are kept; (d) relevant attribution notices from a source NOTICE file, if one exists, are carried forward in a form permitted by Section 4(d). Separately, the project NOTICE holds the attribution and the summary of changes required by R18.2. A project NOTICE file alone does not satisfy Section 4(b).
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_
  - [x] 13.11 PrivacyAlign: Final_Comparison_Sample separation tests
    - Depends on: 13.1, 8.14
    - Gates: none
    - Approval: none
    - Create `tests/study/test_privacyalign_final_sample_separation.py` (fixture only, no real data). R11.11: the Final_Comparison_Sample is built by `final_comparison_items` and not by the stratified sampler (a spy shows `draw_task_sample` is not called for it); it has the content limits of R11.7 (no task text, reason text, model text or Demographic_Field in the plan or the file) and carries `has_human_reason` as bookkeeping only (not a stratum, not an eligibility filter, not an input to any draw). R25.19: the plan and the file contain no reference to the held-out folder or path (R15.4), name no Evaluation_B file, and share no item with the development sample; a static scan shows no study module imports `annotation_autopsy.benchmark` or opens a path under `benchmark/`. Naming `benchmark/protocol.md` in a document is permitted (R15.10).
    - Cannot be tested here: that the PrivacyAlign test items are absent from Evaluation_B, because Evaluation_B is defined in `benchmark/protocol.md` outside this dataset and the held-out set is outside the workspace.
    - _Requirements: 11.11, 25.19_

- [x] 14. GoEmotions (content_pinned, three CSV files)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (GoEmotions only); G4 (committed-route branch only)
  - Approval: APPROVAL REQUIRED: see 14.1, 14.2, 14.4, 14.8, 14.12 and the network steps
  - [x] 14.1 GoEmotions S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, GoEmotions only)
    - Approval: APPROVAL REQUIRED: network yes for reading source pages; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Scope: the three original CSV files in order 1, 2, 3 on their host; revision kind `content_pinned` with the reason recorded (R3.16) and the snapshot wording (R3.15). Mapping: `author` dropped with a reason, `created_utc` `content_time` in a linked table, `source_file` per row in a linked table, rater column as worker ID if the source confirms it. Catalogue `checks/goemotions.py` (no timing, author not loaded). Fixture and `tests/study/test_goemotions.py` (author values never in any output, no timing value).
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (expected: the three timing fields, since the dataset has no annotation timing; also `reason` if no human reasons exist); route decision with Worker_ID_Basis if the rater column is a Usable_Worker_ID (Hash_Only default), else the Group_Level_Dataset statement; `human_reasons` value (`unconfirmed` unless a source settles it); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.17, 3.15, 3.16, 5.1, 6.8, 7.3, 7.7, 10.1, 14.14, 17.6, 21.3_
  - [x] 14.2 GoEmotions S2: licence approval
    - Depends on: 14.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence identifier (card states CC BY 4.0 as a starting point), source URL, checked date, attribution text; where: explicit approval message before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1_
  - [x] 14.3 GoEmotions S3: pin by content snapshot
    - Depends on: 14.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py capture` runs. The URL token check runs first and its result is shown.
    - Capture all files into the pending snapshot folder, write the proposed Pin_File with the Content_Pinned_Revision.
    - _Requirements: 3.15 to 3.21, 3.25_
  - [x] 14.4 GoEmotions S4: pin approval
    - Depends on: 14.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: committed Pin_File with `approved_revision`, `confirmed_query_urls` and the URL check result; where: owner commits `status: approved`
    - _Requirements: 3.21, 3.26_
  - [x] 14.5 GoEmotions S5: download into the snapshot folder
    - Depends on: 14.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs (captured files are adopted without network where they match)
    - _Requirements: 3.22 to 3.24, 4.1 to 4.9_
  - [x] 14.6 GoEmotions S6: load and real-data test
    - Depends on: 14.5, 6.18
    - Gates: none direct
    - Approval: none
    - Create `tests/study/test_real_goemotions.py` (`real_data`, `study_dataset("goemotions")`): raw hashes unchanged, three files loaded in order, row counts as recorded at pin time.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 9.5, 17.6_
  - [x] 14.7 GoEmotions S7: validate and Evidence_Summary
    - Depends on: 14.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - _Requirements: 10.12 to 10.15_
  - [x] 14.8 GoEmotions S8: plan parameters approval
    - Depends on: 14.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling and split plan parameters; where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 14.9 GoEmotions S9: sampling plan and Task_Sample
    - Depends on: 14.7, 14.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of plan and generated files; where: plan committed before the run
    - _Requirements: 11.1 to 11.7, 11.13_
  - [x] 14.10 GoEmotions S10: Worker_Sample and Worker_Count_File
    - Depends on: 14.6, 14.8, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only for the Committed_ID_Route (G4, R18.9); where: before any worker ID file is committed. If the pinned data has no Usable_Worker_ID, record Group_Level_Dataset and write nothing.
    - _Requirements: 12.2 to 12.9, 12.15, 12.16, 14.13_
  - [x] 14.11 GoEmotions S11: split plan and split
    - Depends on: 14.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 14.10
    - _Requirements: 20.1 to 20.8, 20.22, 20.28_
  - [x] 14.12 GoEmotions S12: NOTICE draft approval
    - Depends on: 12.12, 14.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft stating the Revision is a project snapshot, not an official release; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 3.15, 18.2, 18.3, 18.4, 18.6, 18.8_

- [x] 15. Summarize from Feedback (content_pinned, two licences)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (Summarize only); G4 (committed-route branch only)
  - Approval: APPROVAL REQUIRED: see 15.1, 15.2, 15.4, 15.8, 15.12 and the network steps
  - [x] 15.1 Summarize S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, Summarize only)
    - Approval: APPROVAL REQUIRED: network yes for reading source pages; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Scope: comparison files on the blob host (source type `openai_blob`, URLs and file names read at this step), revision kind `content_pinned` with the reason (R3.16). Separate Licence_Entries for the code repository and the comparison files; the comparison entry names both the repository licence and the Reddit TL;DR licence with source URLs (R2.13). Mapping: worker field to worker ID; reasons only if an Author_Source says human-written. Catalogue `checks/summarize_from_feedback.py` (`two_licences_recorded`). Fixture and `tests/study/test_summarize_from_feedback.py`.
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (the list as read, for example timing if no timing field exists, or "none"); route decision with Worker_ID_Basis for the worker field (Hash_Only default); `human_reasons` value (`unconfirmed` unless an Author_Source says the text is human-written); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.13, 2.17, 3.15, 3.16, 5.1, 6.8, 10.1, 14.14, 17.6, 21.3_
  - [x] 15.2 Summarize S2: licence approval (both entries)
    - Depends on: 15.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: each Licence_Entry (repository, comparison files naming both licences) with identifier, source URL, checked date, attribution text; where: one explicit approval message per entry before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 2.13, 18.1_
  - [x] 15.3 Summarize S3: pin by content snapshot
    - Depends on: 15.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py capture` runs; URL token check result shown first
    - _Requirements: 3.15 to 3.21_
  - [x] 15.4 Summarize S4: pin approval
    - Depends on: 15.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: committed Pin_File with `approved_revision`, `confirmed_query_urls` and URL check result; where: owner commits `status: approved`
    - _Requirements: 3.21, 3.26_
  - [x] 15.5 Summarize S5: download into the snapshot folder
    - Depends on: 15.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 3.22 to 3.24, 4.1 to 4.9_
  - [x] 15.6 Summarize S6: load and real-data test
    - Depends on: 15.5, 6.18
    - Gates: none direct
    - Approval: none
    - Create `tests/study/test_real_summarize_from_feedback.py` (`real_data`, `study_dataset("summarize_from_feedback")`): raw hashes unchanged, row counts, worker keys present where the field exists.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 9.5, 17.6_
  - [x] 15.6a Loader: Content_Task_ID for Summarize from Feedback
    - Depends on: 15.6
    - Gates: none
    - Approval: APPROVAL REQUIRED: the task ID choice (owner and reviewer); where: before any loader edit
    - A Loader_Baseline is captured from the unchanged code first (R6.22), and `compare_loader_baseline.py` reports every existing case the same after the edit.
    - `field_mapping.py`: the `### Task ID` sub-section and its refusals. `loader.py`: `content_task_id`, the stand-in task column, `content_hash` in `task_id_basis`. The Summarize Field_Mapping declares `info.id; info.post; summaries[0].text; summaries[1].text`.
    - Tested by: `tests/study/test_derived_task_id.py` (the ID form, equal values one ID, another order another ID, every mapping refusal), `tests/study/test_summarize_from_feedback.py` (a task ID on every row, a repeated item shares one task ID with one row per judgement, the swapped order is another task, a missing, non-text or empty value stops the load with no output), `tests/study/test_real_summarize_from_feedback.py` (140,804 tasks; 6,000 repeated items in 41,851 rows).
    - _Requirements: 5.17, 6.22, 8.7, 11.1_
  - [x] 15.7 Summarize S7: validate and Evidence_Summary
    - Depends on: 15.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - _Requirements: 10.12 to 10.15_
  - [x] 15.8 Summarize S8: plan parameters approval
    - Depends on: 15.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling and split plan parameters; where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 15.9 Summarize S9: sampling plan and Task_Sample
    - Depends on: 15.7, 15.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of plan and generated files; where: plan committed before the run
    - _Requirements: 11.1 to 11.7, 11.13_
  - [x] 15.10 Summarize S10: Worker_Sample and Worker_Count_File
    - Depends on: 15.6, 15.8, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only for the Committed_ID_Route (G4, R18.9); where: before any worker ID file is committed
    - _Requirements: 12.2 to 12.9, 12.15, 12.16, 14.13_
  - [x] 15.11 Summarize S11: split plan and split
    - Depends on: 15.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 15.10
    - _Requirements: 20.1 to 20.8, 20.22, 20.28_
  - [x] 15.12 Summarize S12: NOTICE draft approval
    - Depends on: 14.12, 15.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft with both licences and the snapshot wording; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry unless every covering Licence_Entry is `confirmed` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 3.15, 18.2, 18.3, 18.4, 18.6, 18.8_

- [x] 16. JudgmentBench (CRLF CSV, research-only annotators, model evaluations, timing)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (JudgmentBench only); G4 (committed-route branch only); G3 (decision stays open)
  - Approval: APPROVAL REQUIRED: see 16.1, 16.2, 16.4, 16.8, 16.12 and the network steps
  - [x] 16.1 JudgmentBench S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, JudgmentBench only)
    - Approval: APPROVAL REQUIRED: network yes for reading the repository pages; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Pin an exact commit (the repository changed recently). Separate Licence_Entries per file group if terms differ. Mapping: `annotators.csv` columns research-only; human rating files to shared and linked tables; autograder files to the Model_Evaluation_Table and their comments to the Model_Explanation_Table; `corresponding_annotator_id` never a worker key (kept under a non-worker name or dropped, owner choice at mapping time); `time_spent_seconds` is the Timing_Value in seconds with the meaning "elapsed time that may include time away". Catalogue `checks/judgmentbench.py` (`autograder_not_workers`). CRLF fixture with an embedded CRLF; `tests/study/test_judgmentbench.py`.
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (the list as read, or "none"; `time_spent_seconds` fills timing, so timing is not all-missing if the column is populated); route decision with Worker_ID_Basis for the human annotator IDs (Hash_Only default); `human_reasons` value for the human rating files (`unconfirmed` unless a source says; autograder comments are model explanations, not human reasons, R21.4); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.1, 2.5, 2.17, 5.4, 6.8, 7.1, 7.5, 7.6, 8.1 to 8.3, 9.1, 10.1, 14.14, 17.6, 21.3, 21.4_
  - [x] 16.2 JudgmentBench S2: licence approval
    - Depends on: 16.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: each Licence_Entry (card states MIT, checked per file group at the pinned commit); where: explicit approval message per entry before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1_
  - [x] 16.3 JudgmentBench S3: pin
    - Depends on: 16.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs
    - _Requirements: 3.4 to 3.14_
  - [x] 16.4 JudgmentBench S4: pin approval
    - Depends on: 16.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7_
  - [x] 16.5 JudgmentBench S5: download
    - Depends on: 16.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 4.1 to 4.9_
  - [x] 16.6 JudgmentBench S6: load and real-data test
    - Depends on: 16.5, 6.18
    - Gates: none direct
    - Approval: none
    - OPEN CONFLICT C28 (design.md), no longer blocks this task (owner decision below): On the flat path a Task_Grain table currently repeats the task ID (one row per source record), while the Task_Grain glossary entry says one row per task ID only for a dataset with a Judgement_List. Loader behaviour is not changed by this spec edit. Owner decision: the JudgmentBench Field_Mapping declares only record-grain linked tables and no task-grain table, so C28 does not arise for this dataset and no longer blocks 16.6. The conflict stays open for any later flat dataset that declares a task-grain table.
    - Create `tests/study/test_real_judgmentbench.py` (`real_data`, `study_dataset("judgmentbench")`): raw hashes unchanged, shared row count excludes model rows, no model identifier or annotator reference as a worker key, timing meaning is the elapsed-time text.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 8.2, 8.3, 7.5, 17.6_
  - [x] 16.7 JudgmentBench S7: validate and Evidence_Summary
    - Depends on: 16.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - _Requirements: 10.12 to 10.15_
  - [x] 16.8 JudgmentBench S8: plan parameters approval
    - Depends on: 16.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling and split plan parameters; where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 16.9 JudgmentBench S9: sampling plan and Task_Sample
    - Depends on: 16.7, 16.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of plan and generated files; where: plan committed before the run
    - _Requirements: 11.1 to 11.7, 11.13_
  - [x] 16.10 JudgmentBench S10: Worker_Sample and Worker_Count_File
    - Depends on: 16.6, 16.8, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only for the Committed_ID_Route (G4, R18.9); where: before any worker ID file is committed
    - _Requirements: 12.2 to 12.9, 12.15, 12.16, 14.13_
  - [x] 16.11 JudgmentBench S11: split plan and split
    - Depends on: 16.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 16.10
    - _Requirements: 20.1 to 20.8, 20.22, 20.28_
  - [x] 16.12 JudgmentBench S12: NOTICE draft approval (second NOTICE task of the dataset groups)
    - Depends on: 13.10, 16.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_
  - [x] 16.13 JudgmentBench: record the PDF exclusion
    - Depends on: 16.3
    - Gates: G3 (the decision stays open; no task depends on it)
    - Approval: none
    - Confirm the PDF files are `exclude` with the reason "use in Stage 4 not decided" in the Scope_Decision and the Dataset_Record, add the note that adding them later is a new `scope_version` and `pin_version` committed together, and add `tests/study/test_judgmentbench_scope.py` showing that a Scope_Decision with the PDFs set to `collect` is handled by data only (no code names a path).
    - _Requirements: 3.1, 3.8_

- [x] 17. HelpSteer3 (released subset, worker IDs unknown)
  - Depends on: 10
  - Gates: G5, G6, G11, G13 (HelpSteer3 only); G4 (committed-route branch only)
  - Approval: APPROVAL REQUIRED: see 17.1, 17.2, 17.4, 17.8, 17.12 and the network steps
  - [x] 17.1 HelpSteer3 S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, HelpSteer3 only)
    - Approval: APPROVAL REQUIRED: network yes for reading the dataset card; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Record annotators per sample, released annotations per sample and the "released subset selected by the authors" statement, each with source or as an uncertainty. One shared row per released judgement, the aggregate label in a task-grain linked table. `required_output_labels` carries the subset label. Catalogue `checks/helpsteer3.py` (`released_subset_label`). Fixture and `tests/study/test_helpsteer3.py`.
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (expected: the worker field if no IDs are published, and timing if none exists); route decision with Worker_ID_Basis if IDs exist (Hash_Only default), else the Group_Level_Dataset statement; `human_reasons` value (`unconfirmed` unless the dataset card says); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.12, 2.17, 6.8, 8.6, 8.7, 14.14, 17.6, 21.3, 22.1 to 22.5_
  - [x] 17.2 HelpSteer3 S2: licence approval
    - Depends on: 17.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence identifier (card believed CC BY 4.0), source URL, checked date, attribution text; where: explicit approval message before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1_
  - [x] 17.3 HelpSteer3 S3: pin
    - Depends on: 17.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs
    - _Requirements: 3.4 to 3.14_
  - [x] 17.4 HelpSteer3 S4: pin approval
    - Depends on: 17.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7_
  - [x] 17.5 HelpSteer3 S5: download
    - Depends on: 17.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 4.1 to 4.9_
  - [x] 17.5a Loader: jsonl.gz and Derived_Task_ID
    - Depends on: 17.4
    - Gates: none
    - Approval: APPROVAL REQUIRED: the plan (owner and reviewer); where: before any loader edit
    - Before any edit, a Loader_Baseline is captured from the unchanged code (R6.22); after the edit, `compare_loader_baseline.py` reports every existing case the same.
    - `tabular.py`: `json_kind` and the `jsonl.gz` reader kind; a damaged gzip stream is a `LoadError`. `field_mapping.py`: the optional Judgement list row `task_id_basis` with the value `record_position`. `loader.py`: the Derived_Task_ID, `jsonl.gz` in the tabular and judgement formats, and `task_id_basis` in `load_checks.json` only when used. `checks/generic.py`: row counts through `json_kind`. The archive-library scan allows `gzip` and `zlib` in `tabular.py` only.
    - The HelpSteer3 Field_Mapping declares the Judgement list over `individual_preference` with `task_id_basis` `record_position`: score to `shared.label_value`, reasoning to `shared.reason`, feedback1 and feedback2 to the record-grain table `released_feedback`.
    - Tested by: `tests/study/test_derived_task_id.py` (the ID form, every mapping refusal, `jsonl.gz` read exactly like `jsonl`, a non-gzip, truncated, bad-CRC, bad UTF-8, malformed JSON and empty stream each a `LoadError`), `tests/study/test_helpsteer3.py` (one Shared_Table row per released judgement with the expected count computed from the list lengths, original order, Annotation_IDs unique and decodable, one row per task in every Task_Grain table, a Missing_Value worker, the score sign kept, the same pinned files giving the same bytes, identical samples at different positions giving different task IDs, two Revisions giving different effective keys, a damaged gzip file leaving no output), `tests/study/test_static_scans.py`.
    - _Requirements: 5.17, 6.13, 6.14, 6.22, 8.7, 15.9, 22.5_
  - [x] 17.6 HelpSteer3 S6: load and real-data test
    - Depends on: 17.5, 17.5a, 6.18
    - Gates: none direct
    - Approval: none
    - Create `tests/study/test_real_helpsteer3.py` (`real_data`, `study_dataset("helpsteer3")`): raw hashes unchanged, worker field is a Missing_Value in every row if no IDs are published, subset label present in report.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 8.6, 17.6, 22.3_
  - [x] 17.7 HelpSteer3 S7: validate and Evidence_Summary
    - Depends on: 17.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - _Requirements: 10.12 to 10.15, 22.3_
  - [x] 17.8 HelpSteer3 S8: plan parameters approval
    - Depends on: 17.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling plan parameters (and split plan only if IDs exist); where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 17.9 HelpSteer3 S9: sampling plan and Task_Sample
    - Depends on: 17.7, 17.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of plan and generated files; where: plan committed before the run
    - Every sample file carries the subset label.
    - _Requirements: 11.1 to 11.7, 22.3_
  - [x] 17.10 HelpSteer3 S10: conditional Worker_Sample
    - Depends on: 17.6, 17.8, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only for the Committed_ID_Route (G4, R18.9). If no Usable_Worker_ID exists, record "No usable individual worker IDs are available in the collected source files." and write nothing.
    - _Requirements: 12.8, 22.6_
  - [x] 17.11 HelpSteer3 S11: conditional split
    - Depends on: 17.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 17.10. Applies only if IDs exist; otherwise report Group_Level_Dataset.
    - _Requirements: 20.10, 22.6_
  - [x] 17.12 HelpSteer3 S12: NOTICE draft approval
    - Depends on: 15.12, 17.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_

- [x] 18. MobileJudgeBench (group-level, tar archives, size approval)
  - Depends on: 10
  - Gates: G5, G6, G11, G13, G7 (MobileJudgeBench only)
  - Approval: APPROVAL REQUIRED: see 18.1, 18.2, 18.4, 18.7, 18.9, 18.11, 18.14 and the network steps
  - [x] 18.1 MobileJudgeBench S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G11 (blocks completion, MobileJudgeBench only)
    - Approval: APPROVAL REQUIRED: network yes for reading the dataset page; documented missing codes (G11); commit of the documents; where: before `field_mapping.md` is final
    - Scope groups: published metadata files (`manifest.json`, `SHA256SUMS`, `CHECKSUMS_files.sha256`, `annotations.csv`) as one file group; Screenshot_Archives as a separate group marked `approval_required_for_download`. Record the Text_Accessibility_Condition, the stored-but-never-opened screenshot statement, the `.tar` and `.tar.gz` formats and the Group_Level_Dataset statement. Mapping: image paths, references and embedded data `dropped` with a reason. Fixture archive, catalogue `checks/mobilejudgebench.py` (`members_readable`), `tests/study/test_mobilejudgebench.py` (every image member present in the fixture, none read).
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (expected: worker ID and timing fields for this group-level dataset, as read from the source); the Group_Level_Dataset statement in place of a Worker_ID_Basis; `human_reasons` value (`unconfirmed` unless a source says); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.16, 2.17, 6.8, 14.14, 17.6, 21.3, 23.1 to 23.4, 23.13, 23.15_
  - [x] 18.2 MobileJudgeBench S2: licence approval
    - Depends on: 18.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence (page states CC BY 4.0 as a starting point), source URL, checked date, attribution text; where: explicit approval message before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1, 23.1_
  - [x] 18.3 MobileJudgeBench S3: pin the metadata files
    - Depends on: 18.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs (metadata group only; no archive bytes)
    - _Requirements: 3.4 to 3.14, 3.11_
  - [x] 18.4 MobileJudgeBench S4: pin approval for the metadata files
    - Depends on: 18.3
    - Gates: G6 (this task clears it for the metadata group)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7_
  - [x] 18.5 MobileJudgeBench S5: download the metadata files
    - Depends on: 18.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs; archives stay refused
    - _Requirements: 4.1 to 4.9, 23.3_
  - [x] 18.6 MobileJudgeBench: load metadata and decide eligibility
    - Depends on: 18.5, 6.18
    - Gates: none direct
    - Approval: none
    - Run `python scripts/load_study.py --dataset-id mobilejudgebench`. The eligibility step reads the five pinned metadata files, checks the Metadata_Archive format and seven member names without extracting members, and writes sorted eligible IDs, excluded IDs with sorted reason codes, raw-file fingerprints and counts to `data/processed/mobilejudgebench/eligibility.json`. The annotation universe is the unique `trajectory_id` values in `annotations.csv`; duplicate rows are counted, conflicting duplicate labels and identity mismatches stop the run, and checksum-only trajectories are counted but never made eligible. Run `python scripts/record_mobilejudgebench_exclusions.py` to verify the eligibility file against the approved Pin_File and current raw-file fingerprints, then write sorted `excluded_items` and confirmed reason counts to the Dataset_Record through the docs writer. No screenshot archive is opened.
    - Tested by: `tests/study/test_mobilejudgebench.py` (checksum parsing, eligibility reasons, duplicate and identity checks, source verification, deterministic record update and `load_study.py` output path); `tests/study/test_dataset_records.py` (the other seven records parse unchanged and unknown codes fail); and `tests/study/test_real_mobilejudgebench.py` (`real_data`, `study_dataset("mobilejudgebench")`: raw hashes unchanged, eligibility counts and record match).
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 17.6, 23.2, 23.5, 23.6, 23.7, 23.20, 23.23, 23.24_
  - [x] 18.7 MobileJudgeBench S8: plan parameters approval
    - Depends on: 18.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling plan parameters (trajectory sample size, strata, seed; no Demographic_Field); where: before the plan file is committed
    - _Requirements: 11.1, 23.7_
  - [x] 18.8 MobileJudgeBench S9: Task_Sample and archive identification
    - Depends on: 18.6, 18.7, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of the plan and generated files; where: plan committed before the run
    - Draw the Task_Sample from the unique Eligible_Trajectory IDs. From published metadata only, record for each Screenshot_Archive that holds a sampled trajectory its name, size, published SHA-256 and sampled trajectory IDs with source URL and date. If a size cannot be obtained without downloading, list it as an open item. Worker generators report the Group_Level_Dataset statement and write nothing.
    - _Requirements: 12.8, 20.10, 23.7 to 23.9_
  - [x] 18.9 MobileJudgeBench: approval of archive size and sample
    - Depends on: 18.8
    - Gates: G7 (this task clears it)
    - Approval: APPROVAL REQUIRED: total archive size and the sampled trajectories shown in chat; where: explicit yes, recorded in the Scope_Decision with its date and the group size, before any archive pin or download
    - If a size is unknown, ask the owner and retrieve nothing.
    - Note: Owner approves the seven archives, 24 sampled trajectories and total size of 2,331,228,160 bytes.
    - _Requirements: 3.11, 23.8 to 23.10_
  - [x] 18.10 MobileJudgeBench: pin the approved Screenshot_Archives
    - Depends on: 18.9, 5.6
    - Gates: G7 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes if a listing read is needed; where: before `pin_study.py` runs. New `scope_version` and `pin_version`; published SHA-256 from the manifest or checksum file, only the needed archives.
    - _Requirements: 3.4 to 3.13, 23.10_
    - Note: The approved archive pin contains only the seven approved Screenshot_Archives at the pinned commit.
  - [x] 18.11 MobileJudgeBench: pin approval for the archives
    - Depends on: 18.10
    - Gates: G6 (this task clears it for the archive pin)
    - Approval: APPROVAL REQUIRED: approval of the new committed Pin_File version; where: owner commits `status: approved`
    - _Requirements: 3.7, 23.10_
    - Note: Owner approves, commits and pushes the mobilejudgebench-v2 Pin_File.
  - [x] 18.12 MobileJudgeBench S5b: download the approved archives
    - Depends on: 18.11, 5.7
    - Gates: G7, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs. Only the needed archives are retrieved, each verified against its published SHA-256 and stored unchanged.
    - _Requirements: 4.1 to 4.9, 23.10, 23.11_
    - Note: download_study.py verifies all 12 pinned files successfully.
  - [x] 18.13 MobileJudgeBench S6b and S7: load permitted members, validate, Evidence_Summary
    - Depends on: 18.12, 7.7
    - Gates: none direct
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass
    - Verify the archive formats against the pinned manifest, read only the Permitted_Members of sampled trajectories, report unreadable or incomplete trajectories as shortfalls (never replaced), and check the Model_Input holds no image data. Real-data test `tests/study/test_real_mobilejudgebench.py` (raw hashes unchanged before and after).
    - _Requirements: 4.12, 10.12 to 10.15, 23.12, 23.14, 23.17, 23.20, 23.22_
  - [x] 18.14 MobileJudgeBench S12: NOTICE draft approval
    - Depends on: 17.12, 18.13
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_
  - [x] 18.15 MobileJudgeBench: no image library and no image processing in the pipeline
    - Depends on: 18.13, 9.5
    - Gates: none
    - Approval: none
    - Create `tests/study/test_mobilejudgebench_no_images.py` (R23.28). It scans an explicit list held in one constant `MJB_PIPELINE_FILES`, made from the files that the tasks of groups 9, 18 and the shared groups create (reconciled in this task; the test also fails when a listed file does not exist, so a renamed file cannot drop out of the scan). The list is complete for the MobileJudgeBench pipeline:
      - Source modules under `src/annotation_autopsy/ingest/study/`: `archives.py` (9.3), `download.py`, `pinning.py`, `snapshot.py`, `licence.py`, `paths.py`, `docs.py`, `classes.py`, `field_mapping.py`, `worker_ids.py`, `tabular.py`, `tables.py`, `timing.py`, `loader.py`, `mobilejudgebench.py` (18.6), `mobilejudgebench_sampling.py` (18.8), `mobilejudgebench_pipeline.py` (18.13), `sampling.py`, `records.py`, `guard.py`, `generation.py`, `model_input.py` (9.1, with its MobileJudgeBench variant), `identity.py`, `evidence.py`, `publish.py`, `checks/base.py`, `checks/generic.py`, `checks/catalogue.py` and `checks/mobilejudgebench.py` (18.1). The Dataset_Record, Scope_Decision, Pin_File and Field_Mapping of `mobilejudgebench` are JSON and Markdown documents with no code of their own; the code that reads and writes them is `docs.py`, `pinning.py` and `field_mapping.py` above.
      - Scripts: `scripts/fetch_study.py`, `pin_study.py`, `download_study.py`, `load_study.py`, `record_mobilejudgebench_exclusions.py` (18.6), `record_mobilejudgebench_archive_sample.py` (18.8), `validate_study.py`, `sample_study.py`, `sample_study_workers.py`, `split_study.py` and `verify_study_generation.py` (the two worker scripts and the splitter run for this group-level dataset only to print the Group_Level_Dataset statement or to refuse).
      - Fixtures, tests and helpers: `tests/fixtures/study_mobilejudgebench.py` (18.1), `tests/fixtures/study_synthetic.py` (3.1), `tests/support/study_mapping.py` (6.1), `tests/study/test_mobilejudgebench.py` (18.1, extended in 18.6), `tests/study/test_mobilejudgebench_sampling.py` (18.7 and 18.8), `tests/study/test_mobilejudgebench_pipeline.py` (18.13), `tests/study/test_dataset_records.py` (18.6), `tests/study/test_real_mobilejudgebench.py` (18.6, extended in 18.13), `tests/study/test_archives.py` including its archive-building helper (9.3) and `tests/study/test_model_input.py` (9.1). The whole file is parsed, not only the helper.
    - Each file is parsed and fails the test on an image-library import (`PIL`, `cv2`, `imageio`, `skimage`, `pytesseract`, `wand`, `pyvips`, `easyocr`) or on a call or attribute named like an image operation (`imread`, `imdecode`, `resize`, `thumbnail`, `image_to_string`, `readtext`). This adds to the whole-tree image-library scan of 9.5. It cannot find an image operation written under another name or through generic byte parsing.
    - _Requirements: 23.28_

- [x] 19. Measuring Hate Speech (Parquet, last core dataset)
  - Depends on: 10, 11.2 (for 19.6 only)
  - Gates: G1, G2, G5, G6, G11, G13 (Measuring Hate Speech only); G4 (committed-route branch only)
  - Approval: APPROVAL REQUIRED: see 19.1, 19.2, 19.4, 19.8, 19.12 and the network steps
  - [x] 19.1 MHS S1: documents, fixture, catalogue
    - Depends on: 10
    - Gates: G1 (blocks start of the file entry), G11 (blocks completion)
    - Approval: APPROVAL REQUIRED: choice of the Parquet file (2022 root file or the December 2025 `data/train` file); network yes for reading the dataset card; documented missing codes (G11); where: before the Scope_Decision file entry is written
    - Record every published count with its unit and version and mark them `definition_unchecked` (R2.14). Mapping: `target_*` columns as labels, `annotator_*` columns research-only. Catalogue `checks/measuring_hate_speech.py` (`mhs.count_gap` listing both values, units and versions). Fixture and `tests/study/test_measuring_hate_speech.py` (research-only values never in any output). Header checks of the generic Parquet path run on fixtures only.
    - Dataset_Record statements (S1, each with its source, read at this step): all-missing Shared_Table fields with reason (the list as read, or "none"); route decision with Worker_ID_Basis if a Usable_Worker_ID exists (Hash_Only default), else the Group_Level_Dataset statement; `human_reasons` value (`unconfirmed` unless a source says); instructions `original` or `reconstructed`, and if reconstructed the source list and the parts taken from each (R2.5, R17.6).
    - _Requirements: 2.5, 2.14, 2.17, 5.4, 6.8, 10.7, 10.19, 14.14, 17.6, 21.3_
  - [x] 19.2 MHS S2: licence approval
    - Depends on: 19.1
    - Gates: G5 (this task clears it)
    - Approval: APPROVAL REQUIRED: licence identifier, source URL, checked date, attribution text; where: explicit approval message before `confirmed`; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6)
    - _Requirements: 1.9, 18.1_
  - [x] 19.3 MHS S3: pin
    - Depends on: 19.2, 5.6
    - Gates: G5 (blocks start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `pin_study.py` runs
    - _Requirements: 3.4 to 3.14_
  - [x] 19.4 MHS S4: pin approval
    - Depends on: 19.3
    - Gates: G6 (this task clears it)
    - Approval: APPROVAL REQUIRED: approval of the committed Pin_File; where: owner commits `status: approved`
    - _Requirements: 3.7_
  - [x] 19.5 MHS S5: download
    - Depends on: 19.4, 5.7
    - Gates: G5, G6 (block start)
    - Approval: APPROVAL REQUIRED: network yes; where: before `download_study.py` runs
    - _Requirements: 4.1 to 4.9_
  - [x] 19.6 MHS S6: load and real-data test
    - Depends on: 19.5, 6.18, 11.2
    - Gates: G2 (blocks start: needs the Parquet reader)
    - Approval: none
    - Create `tests/study/test_real_measuring_hate_speech.py` (`real_data`, `study_dataset("measuring_hate_speech")`): raw hashes unchanged, schema check before any table, row count.
    - Review item (not testable): S6 R17.6 check, mapping and loader code written from the paper, dataset card or README, none copied from a repository without an open-source licence.
    - _Requirements: 4.12, 17.6, 24.3, 24.4_
  - [x] 19.7 MHS S7: validate and Evidence_Summary
    - Depends on: 19.6, 7.7
    - Gates: none
    - Approval: APPROVAL REQUIRED: commit of the Evidence_Summary files; where: after a clean full pass. The count-gap check stays `not_verifiable` until the owner records that units and versions were checked.
    - _Requirements: 10.7, 10.12 to 10.15, 10.19_
  - [x] 19.8 MHS S8: plan parameters approval
    - Depends on: 19.6
    - Gates: G13 (this task clears it)
    - Approval: APPROVAL REQUIRED: sampling and split plan parameters; where: before plan files are committed
    - _Requirements: 11.1, 12.1, 20.1_
  - [x] 19.9 MHS S9: sampling plan and Task_Sample
    - Depends on: 19.7, 19.8, 8.14
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of plan and generated files; where: plan committed before the run
    - _Requirements: 11.1 to 11.7, 11.13_
  - [x] 19.10 MHS S10: Worker_Sample and Worker_Count_File
    - Depends on: 19.6, 19.8, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: APPROVAL REQUIRED only for the Committed_ID_Route (G4, R18.9); where: before any worker ID file is committed. No usable IDs: record Group_Level_Dataset and write nothing.
    - _Requirements: 12.2 to 12.9, 12.15, 12.16, 14.13_
  - [x] 19.11 MHS S11: split plan and split
    - Depends on: 19.10, 8.14
    - Gates: G13 (blocks start); G4 (committed-route branch only)
    - Approval: optional: same as 19.10
    - _Requirements: 20.1 to 20.8, 20.22, 20.28_
  - [x] 19.12 MHS S12: NOTICE draft approval
    - Depends on: 18.14, 19.7
    - Gates: G5 (licence must be confirmed)
    - Approval: APPROVAL REQUIRED: NOTICE draft; where: before `NOTICE` is edited. A requested change means a REVISED draft is shown and any earlier approval is void (R18.6). No entry for a dataset whose Licence_Status is `unconfirmed` or `blocked` (R18.4); run `test_notice_entries.py` and `test_notice_and_docs_unchanged.py` after the edit. The second test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - _Requirements: 18.2, 18.3, 18.4, 18.6, 18.8_

- [x] 20. AgentRewardBench (blocked, no collection)
  - Depends on: 10
  - Gates: G5 (the entry stays `blocked`; nothing depends on it)
  - Approval: APPROVAL REQUIRED: commit of the blocked record; where: 20.1
  - [x] 20.1 AgentRewardBench: blocked record and refusal test
    - Depends on: 3.2, 3.4, 10
    - Gates: G5 (stays `blocked`; no later task depends on it)
    - Approval: APPROVAL REQUIRED: commit of `data/study_datasets/agentrewardbench/dataset_record.json` and `scope_decision.json`; where: after the owner reads them
    - Create the Dataset_Record with one `blocked` Licence_Entry (research-only terms are not permission) and a Scope_Decision with nothing in `collect`. Create `tests/study/test_agentrewardbench_blocked.py`: runs the real committed record through `gate_files` and `download_study.py` with a fetch that fails the test when called; the download is refused. No Field_Mapping, catalogue, pin or download. This dataset never gets a NOTICE entry (R18.4): `tests/study/test_notice_entries.py` (created in 13.10) covers it while the entry stays `blocked`.
    - _Requirements: 1.6, 1.7, 1.11, 2.1, 18.4_

- [x] 21. Checkpoint - Dataset collection complete
  - Depends on: 12.1 to 20.1
  - Gates: none
  - Approval: none
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise. A dataset still blocked by an open gate (G1, G2, G7, a pending licence or pin approval) is listed to the owner as not collected; its real-data tests skip with a visible reason and are not failures.

- [x] 22. Cross-dataset checks and structure document
  - Depends on: 21
  - Gates: G9 (blocks start of 22.5 only)
  - Approval: APPROVAL REQUIRED: `structure.md` change; where: 22.4
  - [x] 22.1 Raw files unchanged across the pipeline
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Create `tests/study/test_real_raw_unchanged.py`: for every `data/raw/<id>/` present, compare the SHA-256 of every Raw_File before and after the load and validate scripts run into a temporary processed folder; datasets not collected skip with a visible reason. No network.
    - _Requirements: 4.12, 14.1, 14.5_
  - [x] 22.2 Evidence audit over committed summaries
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Create `tests/study/test_committed_evidence.py` using `tests/support/study_evidence_audit.py`: every committed file in `results/study_datasets_validation/` holds no worker ID, row ID, row text or demographic value, carries required labels (HelpSteer3 subset label, PrivacyAlign gold wording), and `reported_difference` and `not_verifiable` checks are listed on their own. Worker IDs for the audit come from the processed files and the test skips with a reason when they are absent.
    - _Requirements: 10.13, 10.14, 22.3, 25.9_
  - [x] 22.3 Repository hygiene on the real tree
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Create `tests/study/test_repository_hygiene.py`: `.gitignore` lists `data/raw/`, `data/processed/`, `data/simulated/generated/` and does not list `results/study_datasets_validation/`, `data/study_datasets/`, `data/samples/`, `data/simulated/plans/` (R4.11, R10.17); no committed file other than a Permitted_Worker_ID_File holds a worker ID or an email-like text (R14.10, R14.16); the held-out folder name appears in no new file (R15.5). Does not edit `.gitignore`; if a rule is missing the test reports it and the owner decides.
    - _Requirements: 4.11, 10.17, 14.10, 14.16, 15.4, 15.5_
  - [x] 22.4 Approval gate G9: `structure.md` change
    - Depends on: 21
    - Gates: G9 (this task clears it)
    - Approval: APPROVAL REQUIRED: the exact BEFORE and AFTER blocks of the design's "Proposed change to structure.md" (blocks 1 to 7 and the footer); where: show them in chat, stop, edit nothing until an explicit yes; a revised proposal voids an earlier yes
    - _Requirements: 18.5_
  - [x] 22.5 Apply the `structure.md` edit
    - Depends on: 22.4
    - Gates: G9 (blocks start)
    - Approval: none beyond 22.4
    - Apply only the approved text to `.kiro/steering/structure.md`. Add `tests/study/test_structure_matches_layout.py` checking that the folders named in the approved text exist where the code writes them (paths from `StudyPaths`).
    - _Requirements: 18.5_
  - [x] 22.6 Fixture and document hygiene
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Create `tests/support/study_fixture_scan.py` and `tests/study/test_fixture_hygiene.py` (R14.6, R14.3). Two defaults are kept in constants and need NO approval: `SYNTHETIC_PREFIX = "synthetic-"` (at the top of `study_fixture_scan.py`; builders in `study_synthetic.py` prefix every free-text value with it) and `MIN_RAW_TEXT_LENGTH = 12` (at the top of `test_fixture_text_not_in_raw.py`). The size limit `MAX_FUNCTION_STATEMENTS` of task 22.8 is a default in a constant on the same terms. The owner may change any of the three constants at any time.
    - Existing scan targets, checks unchanged: the committed study fixtures (`tests/fixtures/study_*.py`) and committed study documents (`data/study_datasets/`, `data/samples/`, `data/simulated/plans/`, `results/study_datasets_validation/`). The test fails on: a worker-ID-like value outside a Permitted_Worker_ID_File (patterns kept in the helper, for example 32 hex characters or an `A` followed by 9 to 13 upper-case letters or digits); email-like text; a Demographic_Field marker value outside the marker fixtures of `test_study_separation.py` and `test_demographic_vocab.py` (listed in one constant); a fixture text value that does not carry `SYNTHETIC_PREFIX`.
    - New scan targets (R14.6: no real data in a test): every `tests/study/test_*.py` file, any other helper file in `tests/study/` (for example `conftest.py`), and the helpers `tests/support/study_*.py`. The files are found by glob at run time, so a test added later is scanned without a list change. Each file is parsed with `ast`, and the string literals of the code (not comments) are checked for: worker-ID-like values (same patterns); email-like text; Demographic_Field marker values outside the marker fixtures constant above; and unmarked free text, defined as a string literal of at least `MIN_RAW_TEXT_LENGTH` characters that contains whitespace and does not start with `SYNTHETIC_PREFIX` (this is the free text of fixture-building code, for example row values in builders and parametrize lists).
    - Literals that are not fixture data are skipped by structure, not by guess: operands inside an `assert` statement, the `match=` argument of `pytest.raises`, arguments of `pytest.fail`, `pytest.skip` and `reason=` keywords, docstrings, dictionary keys and keyword names, and any literal without whitespace (rule names, check names, file names and identifiers such as `members_readable`). The scan cannot tell apart other literals that hold an expected error message or rule text (for example a message stored in a parametrize list and asserted later). Those go into the allow-list constant `HYGIENE_ALLOWED_LITERALS` (one entry per literal with a one-line reason; an entry without a reason fails the test, and a stale entry that no longer matches any literal fails it) or carry `SYNTHETIC_PREFIX`. Files that must hold pattern or marker text by purpose (`study_fixture_scan.py`, `study_scans.py`, `test_fixture_hygiene.py`, `test_study_separation.py`, `test_repository_hygiene.py`) are listed in `HYGIENE_ALLOWED_FILES` with a reason each; tests of the scan build their planted defects at run time from fragments written into `tmp_path`, so the test files hold no complete defect literal.
    - Create `tests/study/test_fixture_text_not_in_raw.py`, one parameter per Dataset_ID, each marked `real_data` and `study_dataset("<id>")` and skipped with a visible reason when `data/raw/<id>/` is missing: no fixture text value and no non-exempt string literal found in the new scan targets, of at least `MIN_RAW_TEXT_LENGTH` characters, occurs in any raw file of that dataset (exact substring over decoded text, streamed).
    - What the tests cannot detect: a paraphrased or lightly edited real text, short real strings, real IDs that match no pattern, real text inside a compressed archive, and anything in a dataset whose raw files are absent. Added limits for the new targets: literals skipped by structure (assertion operands, `match=`, docstrings, no-whitespace tokens) are neither pattern-checked nor compared with raw files; literals built by concatenation, f-string expressions or read from a data file are not evaluated; and an allow-listed literal or file is trusted as written.
    - Amendment (approved): the unmarked-free-text rule for the new scan targets (`tests/study/`, `tests/support/study_*.py`) is replaced, because it flags expected messages and rule text in about a thousand literals rather than fixture data. In its place, `test_fixture_text_not_in_raw.py` compares the raw files of each dataset with every string literal that contains whitespace, in all scan targets, including the fixed parts of f-strings. Each literal is trimmed of the whitespace at its ends before the `MIN_RAW_TEXT_LENGTH = 12` threshold applies, and the trimmed text is compared, so a padded single word of 12 or more characters is still checked. A literal without any whitespace is not compared. The raw text is compared as stored and also as decoded values: CSV and TSV cells through the CSV reader (doubled quotes undone, quoted line breaks kept), JSON and JSON lines string values, and Parquet string cells. The search finds overlapping matches. The worker-ID, email and marker checks stay, and they read every string literal of a scanned file, with no structural skip. The synthetic-mark check stays for the fixture files (`tests/fixtures/study_*.py`).
    - Amendment (approved): every raw-text match is investigated. A match that is not copied data is listed in `RAW_COLLISIONS_EXPLAINED` in `test_fixture_text_not_in_raw.py` as one exact literal, the datasets in which it occurs and a specific one-line reason. There are no wildcard, prefix or phrase-based exemptions. An entry that no longer matches a literal, or no longer occurs in a listed dataset, fails the test. Any new match fails until it is investigated and explained, or the literal is changed. A literal exactly equal to a missing code documented in the committed Field_Mapping of the dataset being compared (for example `Not reported` for JudgmentBench) is not counted. The code is read from that mapping at run time and exempts nothing in another dataset.
    - Amendment (approved): a fixture text value carries the synthetic mark when it starts with the word `synthetic` in any letter case followed by a character that is not a letter in any script (`str.isalpha`), or by the end of the value. The builders keep writing `SYNTHETIC_PREFIX`. The other forms keep the loaders' letter-case, spacing and quoting tests possible. Only the leading part of an f-string sets the mark. That part is either a marked fixed part, or a plain `{NAME}` (no conversion, no format) where `NAME` is bound exactly once in the whole module, counting every binding form in every scope (assignments, parameters, imports, `def` and `class` names, loop, `with`, `except`, `match` and `:=` targets, type parameters, `global` and `nonlocal`), by a module-level statement, to a marked literal. A module that calls `globals`, `locals`, `vars`, `exec`, `eval`, `setattr` or `__import__`, or holds a `from ... import *`, has no accepted name. The check is conservative and static: a change to the module's namespace made from outside the module is not seen. The later fixed parts of that f-string belong to the marked value. A documented missing code is exempt only in the fixture of its own dataset. An identifier padded with spaces is not a text value for this rule. `MARK_EXEMPT_FIXTURES` exempts only `study_flat_regression.py`, and only from this rule: its outputs are pinned by SHA-256 in `test_flat_loader_regression.py`, so its invented text cannot change. Its regression check, the raw comparison and the worker-ID, email and marker checks stay on.
    - _Requirements: 14.3, 14.6_
  - [x] 22.7 Code layout test
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Create `tests/study/test_layout.py` (R17.1), a static test over `src/annotation_autopsy/`: every module that belongs to the study work (any path containing `study`, any module that imports `annotation_autopsy.ingest.study`, and the modules named in the design layout) lies under `ingest/study/`, `research/study_attributes.py`, `simulation/` or `reference/dices_split.py` (the DICES split builder placed by the design layout); and no module outside `research/` reads a Research_Only_File (it names none of `read_study_attributes`, `read_demographics`, the study file-name pattern or the DICES research-only stem). A planted module in a wrong folder makes the test fail. The scan is by file path and names, so code that builds a path at run time is not covered.
    - Amendment (approved): approved library consumers outside the study folders are listed one module at a time in `LIBRARY_CONSUMERS`, each with its reason (the seven Stage 4 `model_answers` modules). A consumer may import only the study library interface, which is the fixed list `LIBRARY_INTERFACE` (`ingest/study` modules `classes`, `docs`, `field_mapping`, `licence`, `sampling`, `tables` and `timing`). It is still scanned for research-only reads. Any other module that imports the study package fails the test.
    - _Requirements: 17.1_
  - [x] 22.8 Function hygiene test
    - Depends on: 21
    - Gates: none
    - Approval: APPROVAL REQUIRED (A22): the `coverage` package, TEST-ONLY, with the exact proposal listed below; where: show items 1 to 5 in chat, stop, and edit no dependency file, `tech.md`, `.coveragerc` or test until an explicit yes; the network use (install, availability check, lock run) needs its own second yes; a requested change means a REVISED draft is shown and any earlier approval is void (R18.6); this approval blocks only the coverage part of 22.8, not the annotation and size-limit parts
    - Scope, in one constant `IN_SCOPE_PATHS` in `tests/support/function_coverage.py` (the same modules as before): `src/annotation_autopsy/ingest/study/` (with `checks/`), `src/annotation_autopsy/research/study_attributes.py`, `src/annotation_autopsy/reference/dices_split.py`, `src/annotation_autopsy/simulation/`, and the study scripts created by this plan, each listed by name (`scripts/pin_study.py`, `fetch_study.py`, `download_study.py`, `load_study.py`, `validate_study.py`, `sample_study.py`, `sample_study_workers.py`, `split_study.py`, `verify_study_generation.py`, `build_dices_split.py`, `simulate_workers.py`, `simulate_video_test.py`). `scripts/check_function_coverage.py` is not in scope: it cannot measure its own run, holds only `main`, and is exercised by one unit test. A listed path that does not exist yet (the simulator and its scripts at 22.8) is printed as absent and skipped; at checkpoint 27 the script is run with `--final`, which turns an absent path into a failure.
    - Create `tests/support/function_coverage.py` (pure helpers, no `coverage` import; they take plain data) and `tests/study/test_function_hygiene.py` (R17.5). `MAX_FUNCTION_STATEMENTS = 50` is a default stored in a constant at the top of `test_function_hygiene.py` (the requirement says only "small"), and it needs NO approval. Together with `SYNTHETIC_PREFIX` and `MIN_RAW_TEXT_LENGTH` of task 22.6, all three values are defaults in constants, no approval needed, and the owner may change any of them at any time. One AST enumerator lists every in-scope CONCRETE function and method, including private (`_name`) and nested functions and methods. Lambdas are not functions of this check. Checks on that list:
      - (a) Annotations: every function and method annotates every parameter (the first `self` or `cls` of a method is exempt) and the return value.
      - (c) Size: no function has more than `MAX_FUNCTION_STATEMENTS` statements, counted by the AST over the body, including statements in nested blocks and excluding the bodies of nested functions (a nested `def` counts as one statement of the outer function and is checked on its own).
      - Execution coverage (the part that needs A22): each function has at least one EXECUTABLE LINE of its body recorded inside a test-function context. Executable lines come from coverage's own statement analysis (`Coverage.analysis2`), restricted to the lines of the function body, from its first body statement to its last line. The `def` line and decorator lines are not counted. The body lines of nested functions are removed from the outer function, while the nested `def` line itself (a statement of the outer body) counts for the outer function. Docstring lines are not statements. A line recorded only in the empty context does not count (see the limitation below).
    - Execution-coverage check, `scripts/check_function_coverage.py` (thin): runs `python -m coverage run --rcfile=.coveragerc -m pytest` as a subprocess over the COMPLETE suite, then reads the data with the `coverage` API (`Coverage.load`, `analysis2`, `CoverageData.contexts_by_lineno`) and hands plain lists to the helpers. Exit codes: 0 pass; 1 at least one function is uncovered, unannotated or too large; 2 `coverage` is not installed (message: the approval is pending or declined); 3 the suite itself failed, so the coverage result is not evaluated. On failure it prints every offending function as module path, qualified name and line, and nothing else; it writes no report file and no function-to-test mapping. The check is a script and is NOT part of `python -m pytest`, because it runs the whole suite again under tracing (several times slower; the 100-example Hypothesis tests dominate). It runs at 22.8 and again at checkpoint 27.
    - Exclusions are explicit. Four classes are excluded by AST detection and printed by name in the script output: methods decorated `@abstractmethod`, `typing.Protocol` method declarations, `@overload` stubs, and functions whose body has no executable statement (docstring only, `...` or `pass`). A function whose body has real statements but no executable line after coverage's analysis (for example hidden by a `pragma: no cover` comment) is not excluded: it fails and is named. Any other exclusion needs an entry in the constant `COVERAGE_EXCLUSIONS` (key `<module path>::<qualified name>`, value a one-line reason). An entry with an empty reason fails, and a stale entry (function absent, or already covered) fails. Every `COVERAGE_EXCLUSIONS` entry is reported at checkpoints 23 and 27.
    - Unit tests in `tests/study/test_function_hygiene.py` (no recursion into the whole suite): helpers are tested with planted source text for (a) and (c), and for the coverage part with one tiny synthetic project and test file written into `tmp_path` and run ONCE by a separate `coverage run` subprocess (a nested measurement inside the outer one is not possible), using its own `pytest.ini` and rcfile, then analysed by the same helpers. Cases: a function called directly from a test function (passes); one called through a helper from a test (passes); a function never called, whose `def` line ran at import (fails and is named with path, qualified name and line); a function called only from a fixture, or only at import time (fails); a private function and a nested function that are uncovered (fail and are named, the outer function is judged on its own lines); a method; a lambda (not enumerated); abstract, Protocol, overload, docstring-only, `...` and `pass` functions (excluded); a body hidden by `pragma: no cover` (fails); an exclusion with no reason string (fails); a stale exclusion (fails); an uncovered ordinary function (fails and is named). One test calls the script's `main` on the tiny project (exit codes 0, 1, 2 with `coverage` hidden, and 3).
    - What the check proves and what it does not: it proves that the body of each in-scope function ran in at least one test function. It does not prove that the test asserts anything about it, and it says nothing about test quality or branch coverage. Limitations: code reached only through a fixture, or only at import time, is recorded in the empty context and is reported as uncovered, so the test must call it directly or through a test function; a context starts at any frame whose function name begins with `test`; functions reached only by `real_data` tests are reported as uncovered when `data/raw/` is absent, so fixture tests must reach them.
    - Proposal for A22, to be shown in chat BEFORE any dependency file is edited or the lock is regenerated:
      - 1. Package: `coverage==7.17.3`, marked TEST-ONLY (not an application runtime dependency; the application and `src/` never import it; only `scripts/check_function_coverage.py` and the tests import it, and `tests/support/function_coverage.py` does not). The owner proposed this exact pin. This revision has NOT verified that the version exists or installs on Python 3.13; availability and the list of transitive packages (if any) are checked only after approval, with the network yes of A22, and a failure returns to the owner as a revised draft.
      - 2. Edits: `requirements.txt` gains one pinned line, `coverage==7.17.3`, preceded by one comment line marking it test-only (`# test-only: function execution-coverage check (R17.5), never imported by src/`); `make_lock.parse_pins` skips comment lines according to its docstring, and this is checked after approval. `.kiro/steering/tech.md` gains one line in the Testing section: `coverage` is used only by the test suite for the function execution-coverage check of R17.5, and the application never imports it.
      - 3. New `.coveragerc` at the repository root (content shown, NOT created in this revision; `coverage` does not read `pytest.ini`): `[run]` with `branch = False` (line data is enough), `dynamic_context = test_function`, `data_file = data/processed/.coverage-function-check` and `source` set to `src/annotation_autopsy` and `scripts` (so the tests themselves are not traced). `data/processed/` is already in `.gitignore`, so no `.gitignore` edit is needed; the script creates the folder when it is missing.
      - 4. Existing-test amendment: `tests/test_project_hygiene.py::test_requirements_pins_are_exact_and_match_imports` asserts `set(pins) == {"pandas", "pytest", "hypothesis", "pydantic"}` and would fail. The one-line change adds `"coverage"` to the expected set; if the Parquet library of task 11.1 was approved, the set gains both names and the draft is made from the file as it is at that time. `tests/support/pins.py` needs no `IMPORT_TO_DISTRIBUTION` entry, because `third_party_distributions` keeps an unknown import name as the distribution name and the import name `coverage` equals the distribution name.
      - 5. Lock: `python scripts/make_lock.py` creates fresh virtual environments, installs `requirements.txt` from the network, runs the full suite, writes `requirements-lock.txt`, then verifies it in a second environment. This is a NETWORK REQUIREMENT with its own explicit yes, as are the install into `.venv` and the availability check.
      - Then STOP and wait for an explicit yes. Only after the yes: edit the dependency files and `tech.md`, create `.coveragerc`, apply the test amendment, install (second yes for the network), regenerate the lock, then write the script, the coverage glue and its unit tests. The coverage files are not written before the yes, because their import of `coverage` would break the pin test. If the owner declines, the coverage part of 22.8 stays open and is reported at checkpoints 23 and 27; no fallback is invented.
    - The annotation check (a) and the size limit (c), with their helpers and unit tests, can be written and run without A22. 22.8 depends on no new task and no new gate.
    - _Requirements: 14.7, 14.8, 17.5_
  - [x] 22.9 README unchanged check
    - Depends on: 21
    - Gates: none
    - Approval: none
    - Checklist step, no code (R18.7): run `git status --porcelain -- README.md` and `git diff --name-only HEAD -- README.md`; both must print nothing, which shows `README.md` was neither created nor modified. If either prints a path, stop and tell the owner. The same step is repeated at checkpoint 27.
    - _Requirements: 18.7_

- [x] 23. Checkpoint - Cross-dataset checks
  - Depends on: 22.1 to 22.9
  - Gates: none
  - Approval: none
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [x] 24. Simulator core
  - Depends on: 23
  - Gates: G13-like plan approval (24.1 only)
  - Approval: APPROVAL REQUIRED: simulation plan parameters and seeds (where: 24.1) and the NOTICE credit for the research methods (where: 24.11)
  - [x] 24.1 Approval gate: Simulation_Plan parameters
    - Depends on: 23
    - Gates: G13 (same kind of decision, applied to the simulation plan; this task clears it)
    - Approval: APPROVAL REQUIRED: parameters of each timing, labelling and writing pattern, each legitimate control with the deliberate hard cases, the synthetic difficulty scale, label set, reason vocabulary, signal combinations, and two different integer seeds; where: before the plan file is committed
    - _Requirements: 13.1, 13.2, 13.3, 13.9, 13.15, 13.16, 13.17, 13.19_
  - [x] 24.2 Plan models and seeded random source
    - Depends on: 24.1
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of `data/simulated/plans/simulation_plan_v1.json`; where: after the owner reads it
    - Create `simulation/__init__.py`, `simulation/plan.py` (pydantic models), `simulation/rng.py` (one random.Random per stream, seeded from sha256("sim-v1|<seed>|<stream>|<slot_key or ->|<index>")) and the plan file. Tested by `tests/study/test_simulation_plan.py` (invalid plan refused, same seed same stream; `test_plan_requires_integer_seed`: a Simulation_Plan whose seeds are missing, not integers or bool is rejected, R14.2; the Simulation_Plan shape in the design has no `method` field, so only seeds are checked).
    - Tests of Simulation_Plan v1 section 19.1 (`test_plan_requires_integer_seed`, `test_stream_key_golden`, `test_streams_independent_of_other_streams`, `test_streams_uncorrelated`, `test_no_global_random_use`, `test_plan_parameter_blocks_frozen`, `test_truncated_draw_golden`, `test_truncated_draw_never_below_floor`, `test_truncated_draw_monotone`, `test_truncated_draw_upper_golden`, `test_truncated_draw_upper_monotone`), in `tests/study/test_simulation_plan.py`.
    - _Requirements: 13.1 to 13.3, 13.9, 13.15, 13.17_
  - [x] 24.3 Automation-like pattern generators
    - Depends on: 24.2
    - Gates: none
    - Approval: none
    - Create `simulation/patterns.py` (timing, labelling and writing patterns with a numeric or rule definition each) and `satisfies(pattern_id, records, params)`. Tested by `tests/study/test_sim_patterns.py` (each pattern alone, combined signals).
    - Generator-level tests of Simulation_Plan v1 section 19.2 named for 24.3 (the T3 integer rule and the W2 tests), and the activity tests of section 19.4 for A1 to A4 and the event format.
    - _Requirements: 13.1, 13.11, 13.13, 13.16_
  - [x] 24.4 Legitimate human controls
    - Depends on: 24.2
    - Gates: none
    - Approval: none
    - Create `simulation/controls.py`. Tested by `tests/study/test_sim_controls.py`: no control satisfies a pattern except listed hard cases.
    - Generator-level tests of Simulation_Plan v1 section 19.2 named for 24.4 (C1, H1, H5 and C5), and the activity tests of section 19.4 for C7 to C10 and H10 to H12.
    - _Requirements: 13.2, 13.19_
  - [x] 24.5 Group assignment, writers and readers
    - Depends on: 6.7, 24.3, 24.4
    - Gates: none (the earlier G8-C2 gate rested on the assumed `tables.py` import of `classes.py`, which the design does not give; the simulator reads no real data and no field class)
    - Approval: none
    - Create `simulation/generate.py`: `generate_group`, ground-truth table with signals and group, `SIM-` prefix, `simulated_` dataset name and `is_simulated` in every row, writers only into `data/simulated/generated/`, `read_simulated_records` rejecting any record missing a label or with an inconsistent set.
    - Tested by: `tests/study/test_sim_generate.py` (no worker in both groups, different seeds, output only in the Simulated_Folder).
    - `generate_group` returns a retry summary built from the ground truth, and `render_retry_table(ground_truth)` renders it (Simulation_Plan v1 section 16.2): one row for every plain control, pattern, hard case and combination, with the workers in the block, the workers with at least one retry, the total and maximum retries and the retries by dimension; a second list with the per-worker retry counts by dimension; blocks with no retries print with zeros, and a report without the table is invalid. Tested by `test_retry_table_in_report`.
    - _Requirements: 13.4, 13.5, 13.7, 13.8, 13.10, 13.17, 13.18_
  - [x] 24.6 Write property test for simulated workers
    - Depends on: 24.5
    - Gates: none
    - Approval: none
    - **Property 26: Simulated workers satisfy their definitions**
    - File `tests/study/test_sim_properties.py` (mechanisms: pure function twice, separate output folders).
    - Generation-level tests of Simulation_Plan v1 section 19.3 (timing, label and writing perturbation, draw alignment, roster, seed only, guard isolation) and `test_retry_table_in_report`; the section 19.2 and 19.4 tests are re-run over both parameter blocks.
    - **Validates: Requirements 13.9, 13.13, 13.16, 13.17, 13.18, 13.19**
  - [x] 24.7 Write property test for record separation
    - Depends on: 24.5
    - Gates: none
    - Approval: none
    - **Property 27: Simulated records are separable from real records**
    - File `tests/study/test_sim_separation.py`.
    - **Validates: Requirements 13.4, 13.6, 13.7, 13.12, 19.10**
  - [x] 24.8 Script `scripts/simulate_workers.py`
    - Depends on: 24.5
    - Gates: none
    - Approval: none
    - Thin wrapper over `generate_group`; exit codes 0 and 2. Tested by `tests/study/test_simulate_script.py` (no AI call, no `data/raw/` read, byte-identical output in two separate folders).
    - The script prints the retry table of Simulation_Plan v1 section 16.2; `test_retry_table_in_report` covers it.
    - _Requirements: 13.5, 13.9, 15.1_
  - [x] 24.9 Simulator isolation and wording tests
    - Depends on: 24.5
    - Gates: none
    - Approval: none
    - Create `tests/study/test_sim_isolation.py`: no simulator module imports a real loader or reads a path under `data/raw/` or a study processed folder; no output calls a real worker, including the 19 flagged DICES raters, a bot or an AI user.
    - _Requirements: 13.10, 13.11, 13.14_
  - [x] 24.10 Research methods text
    - Depends on: 24.5
    - Gates: none
    - Approval: none (the NOTICE credit is the approval step 24.11)
    - Create `docs/study_methods.md` and `tests/study/test_methods_doc.py` (R17.6). The text describes: sampling by SHA-256 ordering, volume groups, split balancing, the timing registry, missing-code handling and the simulator patterns. It is written from the published papers and dataset cards, with a citation to the Author_Source for each method that comes from one. A method that is the project's own design (for example SHA-256 ordering) is labelled as such and is given no invented citation. The location `docs/study_methods.md` is a plan decision, not stated in the design (the `docs/` folder exists in `structure.md`); the owner can redirect it at 24.11. The test checks that the file exists, has one section per method above, and that each section has a `Source:` line or the label `project design`. It cannot judge whether a citation is correct.
    - _Requirements: 17.6_
  - [x] 24.11 Approval: NOTICE credit for the research methods
    - Depends on: 24.10
    - Gates: none
    - Approval: APPROVAL REQUIRED: the exact NOTICE credit text for the papers and dataset cards behind `docs/study_methods.md`, and its location; where: show the draft in chat, stop, edit `NOTICE` only after an explicit yes (like the dataset drafts, R18.2, R18.3, `tech.md`); a requested change means a REVISED draft is shown and any earlier approval is void (R18.6); the original NOTICE bytes stay unchanged and the new credit is only appended after them
    - After approval, apply only the approved text to `NOTICE`, appended after the existing text, and run `tests/study/test_notice_and_docs_unchanged.py` and `tests/study/test_notice_entries.py`. The first test enforces that the original NOTICE bytes stay unchanged and that new entries are only appended after them.
    - No NOTICE text is drafted until every R-marked source has been read in full and its status changed to C with the passage noted.
    - _Requirements: 17.6, 18.2, 18.3, 18.6, 18.8_

- [x] 25. Checkpoint - Simulator
  - Depends on: 24.1 to 24.11
  - Gates: none
  - Approval: none
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise.

- [ ] 26. Video_Test (after-core activity, last group)
  - Depends on: 25
  - Gates: G13 (plan approval, 26.1 only)
  - Approval: APPROVAL REQUIRED: video test plan parameters and seeds; where: 26.1
  - [x] 26.1 Approval gate: Video_Test_Plan parameters
    - Depends on: 25
    - Gates: G13 (same kind of decision, applied to the video test plan; this task clears it)
    - Approval: APPROVAL REQUIRED: Video_Length rule, the full-video-at-normal-speed requirement, pattern and control parameters, shortfall range, and two different integer seeds; where: before the plan file is committed
    - _Requirements: 19.3_
  - [x] 26.2 Video test module and plan
    - Depends on: 26.1, 24.5
    - Gates: G13 (blocks start)
    - Approval: APPROVAL REQUIRED: commit of `data/simulated/plans/video_test_plan_v1.json`; where: after the owner reads it
    - Create `simulation/video.py` (numbers only; separate `video_length_ms`, `playback_time_ms`, `submission_time`; `SIM-` labels; writes only into the Simulated_Folder; ground-truth table) and the plan file. No video file, no real worker, no AI call, no conversion of submission times to playback time.
    - Tested by: `tests/study/test_video_test.py` (same seed same output in two separate folders, labels, ground truth; `test_plan_requires_integer_seed`: a Video_Test_Plan whose seeds are missing, not integers or bool is rejected, R14.2; the design gives this plan no `method` field, so only seeds are checked).
    - _Requirements: 19.2 to 19.9, 19.11_
  - [x] 26.3 Script `scripts/simulate_video_test.py`
    - Depends on: 26.2
    - Gates: none
    - Approval: none
    - Thin wrapper, exit codes 0 and 2. Tested by `tests/study/test_video_script.py` (output only in `data/simulated/generated/`, real-data readers reject its records).
    - _Requirements: 19.1, 19.9, 19.10_
  - [x] 26.4 Write property test for Video_Test timing
    - Depends on: 26.2
    - Gates: none
    - Approval: none
    - **Property 28: Video_Test timing rules**
    - File `tests/study/test_video_properties.py`.
    - **Validates: Requirements 19.5, 19.6, 19.7, 19.8, 19.12, 19.13**
  - [x] 26.5 Video_Test isolation tests
    - Depends on: 26.2
    - Gates: none
    - Approval: none
    - Create `tests/study/test_video_isolation.py`: a fixture with only Submission_Times yields no Playback_Time; no core module imports `simulation.video`; no video, image or AI import in the module; the core work does not depend on the Video_Test.
    - _Requirements: 19.1, 19.2, 19.8, 19.12_

- [ ] 27. Final checkpoint - Ensure all tests pass
  - Depends on: 26.1 to 26.5
  - Gates: none
  - Approval: none
  - Run `python -m pytest`. Ensure all tests pass, ask the user if questions arise. Repeat the README check of 22.9 (`git status --porcelain -- README.md` and `git diff --name-only HEAD -- README.md` print nothing). Do not commit or push without the owner's yes.
  - Run `python scripts/check_function_coverage.py --final` (task 22.8), now that the simulator modules exist, and list at this checkpoint every `COVERAGE_EXCLUSIONS` entry; if the `coverage` approval of 22.8 is still pending or was declined, report the coverage part as open.

## Notes

- Each property test sub-task names one design property; no property is optional. No sub-task is marked optional with `*`.
- Foundation tasks (groups 1 to 9) run on fixtures only and list no per-dataset gate. Per-dataset gates apply to that dataset's tasks and their dependents only.
- Tasks that wait on an approval are distinct approval sub-tasks placed before their dependents (2.1, 2.2, 8.11, 11.1, n.2, n.4, n.8, n.12, 18.9, 18.11, 22.4, 24.1, 24.11, 26.1). The G4 branch and the network yes are approval lines inside the tasks that use them.
- No task runs Stage 4 or Stage 5 work, a model call, the PrivacyAlign final comparison, or creates `README.md`.
- Tasks 9.7 and 9.8 (judgement lists and declared Model_Input fields) reopen group 9, so the heading of group 9 is unchecked. Checkpoint 10 stays checked: it covers 1.1 to 9.6 and does not depend on either new task. 13.1 and 13.6 depend on both. Design conflict C25 (A23) is answered with Option A, and the first step of 9.7 records the flat-loader hashes before any source edit.
- Tasks 5.8 to 5.16 are the owner-approved correction set for group 5 (fetch hardening and pin integrity). The parent task 5 stays checked because 5.1 to 5.7 are done; 5.8 to 5.16 are open sub-tasks of it.

## Group 5 amendment: criterion to task mapping

Every new or changed criterion of the amendment appears in at least one task. "Main" is the task that creates the behaviour; "Also" tasks use or verify it.

| Criterion | Main task | Also |
|---|---|---|
| R1.4 | 5.13 (pin script order), 5.14 (download script order) | 5.16 |
| R1.12 | 5.11 (gated fetch passes the stream through) | 5.13, 5.14 |
| R1.13 | 5.11 (`UnclearedUrlError`, `LicenceRefused`) | 5.8 (`safe_host`) |
| R3.40 | 5.13, 5.14 | 5.16 |
| R3.41 | 5.13, 5.14 | existing `test_anchor.py` |
| R3.36, R3.37, R3.42 (download preflight, Property 44) | 5.14 | 4.2, 5.3, 5.16 |
| R3.43 | 5.9 | 5.13 |
| R3.44 | 5.12 | 5.13 |
| R3.45 | 5.9 | 5.13, 5.14 |
| R3.46 | 5.9 | 5.14 |
| R3.47 | 5.9 | 5.14 |
| R3.48 | 5.9 | 5.14 |
| R3.49 | 5.9 | 5.16 |
| R3.50 | 5.9 | 5.14 |
| R3.51 | 5.13 | 5.16 |
| R3.52 | 5.9 | 5.13 |
| R3.53 | 5.15 | 5.13 |
| R4.4 | 5.10, 5.11 | 5.8 |
| R4.8 | 5.11 | 5.10, 5.14 |
| R4.15 | 5.8 | 5.9, 5.10, 5.13, 5.14 |
| R4.16 | 5.10 | 5.13, 5.14 |
| R4.17 | 5.8 | 5.10 |
| R4.18 | 5.8, 5.11 | 5.10, 5.13, 5.14 |
| R4.19 | 5.10, 5.11 | 5.13 |
| R4.20 | 5.11 | 5.9 (reserved suffixes), 5.13, 5.14 |
| R4.21 | 5.10, 5.11 | 5.13, 5.14 |
| R15.12 | 5.8 | 5.10, 5.16 |

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2"] },
    { "id": 2, "tasks": ["1.3", "2.1", "2.2", "3.1", "4.1", "6.5", "6.7", "6.9", "8.4", "8.11", "9.3"] },
    { "id": 3, "tasks": ["3.2", "3.4", "4.2", "5.5", "6.1", "6.6", "6.8", "6.10", "7.1", "8.5", "8.12", "9.4", "9.6"] },
    { "id": 4, "tasks": ["3.3", "4.3", "6.2", "6.3", "6.4", "7.2", "7.5", "8.13"] },
    { "id": 5, "tasks": ["4.4", "4.5", "6.11", "8.1", "9.1"] },
    { "id": 6, "tasks": ["4.6", "5.1", "6.12", "8.2", "8.3", "8.6", "9.2"] },
    { "id": 7, "tasks": ["5.2", "5.3", "5.6", "6.13", "6.14", "6.15", "6.16", "6.17", "7.3", "8.7", "8.9"] },
    { "id": 8, "tasks": ["5.4", "5.7", "6.18", "7.4", "8.8", "8.10", "8.14", "9.7"] },
    { "id": 9, "tasks": ["7.6", "7.7", "8.15", "8.16", "8.18", "8.19", "9.5", "5.8"] },
    { "id": 10, "tasks": ["8.17", "11.1", "5.9", "5.10", "5.12", "9.8"] },
    { "id": 11, "tasks": ["11.2", "12.1", "13.1", "14.1", "15.1", "16.1", "17.1", "18.1", "19.1", "20.1", "5.11"] },
    { "id": 12, "tasks": ["11.3", "12.2", "13.2", "13.11", "14.2", "15.2", "16.2", "17.2", "18.2", "19.2", "5.13"] },
    { "id": 13, "tasks": ["12.3", "13.3", "14.3", "15.3", "16.3", "17.3", "18.3", "19.3", "5.14", "5.15"] },
    { "id": 14, "tasks": ["12.4", "13.4", "14.4", "15.4", "16.4", "16.13", "17.4", "18.4", "19.4", "5.16"] },
    { "id": 15, "tasks": ["12.5", "13.5", "14.5", "15.5", "16.5", "17.5", "18.5", "19.5"] },
    { "id": 16, "tasks": ["12.6", "13.6", "14.6", "15.6", "15.6a", "16.6", "17.5a", "17.6", "18.6", "19.6"] },
    { "id": 17, "tasks": ["12.7", "12.8", "13.7", "13.8", "14.7", "14.8", "15.7", "15.8", "16.7", "16.8", "17.7", "17.8", "18.7", "19.7", "19.8"] },
    { "id": 18, "tasks": ["12.9", "12.10", "13.9", "13.10", "14.9", "14.10", "15.9", "15.10", "16.9", "16.10", "17.9", "17.10", "18.8", "19.9", "19.10"] },
    { "id": 19, "tasks": ["12.11", "14.11", "15.11", "16.11", "16.12", "17.11", "18.9", "19.11"] },
    { "id": 20, "tasks": ["12.12", "18.10"] },
    { "id": 21, "tasks": ["14.12", "18.11"] },
    { "id": 22, "tasks": ["15.12", "18.12"] },
    { "id": 23, "tasks": ["17.12", "18.13"] },
    { "id": 24, "tasks": ["18.14", "18.15"] },
    { "id": 25, "tasks": ["19.12"] },
    { "id": 26, "tasks": ["22.1", "22.2", "22.3", "22.4", "22.6", "22.7", "22.8", "22.9"] },
    { "id": 27, "tasks": ["22.5"] },
    { "id": 28, "tasks": ["24.1"] },
    { "id": 29, "tasks": ["24.2"] },
    { "id": 30, "tasks": ["24.3", "24.4"] },
    { "id": 31, "tasks": ["24.5"] },
    { "id": 32, "tasks": ["24.6", "24.7", "24.8", "24.9", "24.10"] },
    { "id": 33, "tasks": ["24.11", "26.1"] },
    { "id": 34, "tasks": ["26.2"] },
    { "id": 35, "tasks": ["26.3", "26.4", "26.5"] }
  ]
}
```
