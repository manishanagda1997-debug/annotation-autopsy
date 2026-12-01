# Implementation Plan: pattern-analysis

## Overview

Stage 5. Tasks run in order. No task commits; the owner commits after each approved step. The owner runs every command. No network use is needed except the approved install of task 5.2 (A22, its own yes).

## Cross-cutting rules

- Wording of R1 in every output, test name and file name.
- No worker ID, text or demographic value in any committed output.
- No Rules_File change after an evaluation result (R7.4).
- Every function is small, typed and tested (`tech.md`).
- A revised draft of anything shown for approval voids the earlier approval of that item.

## Tasks

- [x] 5.1 Spec approval
  - Approval: APPROVAL REQUIRED: owner and reviewer agree on this requirements, design and tasks set; then the three files are written to `.kiro/specs/pattern-analysis/`.

- [x] 5.2 Study prerequisites: tasks 22 and 23 of `study-datasets-collection`
  - Approval: APPROVAL REQUIRED: G9 (`structure.md` BEFORE and AFTER blocks of that spec, extended with the four folders of R9.4) and A22 (`coverage` test-only package; the network install is a second yes).
  - Done: checkpoint 23 passes (full suite).
  - _Requirements: 3.2, 9.4_

- [x] 5.3 DICES worker split
  - The owner runs `python scripts/build_dices_split.py` (seed 20261121, approved in study task 8.11). Commit approval as in that spec.
  - _Requirements: 6.2_

- [x] 5.4 `product.md` fairness line
  - Approval: APPROVAL REQUIRED: the one-line change naming DICES-350 and Measuring Hate Speech in the fairness section.
  - _Requirements: 8.8_

- [x] 5.5 Shared event format
  - Create `activity/events.py` and `tests/activity/test_events.py`: the forbidden fields, the `source` and `is_simulated` agreement, the `application_switch` sources, `seq` and `at_ms` order, one capture-status row per Logical_Task and signal, and status consistency with events.
  - _Requirements: 2.1 to 2.3_

- [x] 5.6 Simulator core (study tasks 24.2 to 24.9)
  - Approval: APPROVAL REQUIRED at study task 24.2 (commit of `data/simulated/plans/simulation_plan_v1.json` after the owner reads it).
  - Tested by every test of plan section 19, including 19.4.
  - _Requirements: 3.1_

- [x] 5.7 Representative run
  - The owner runs `python scripts/simulate_workers.py --representative`: one worker of each of the 47 blocks per group. Report generation time, peak memory and output size.
  - Approval: APPROVAL REQUIRED: the owner approves the full Development_Group generation after seeing the measurements.
  - _Requirements: 3.3_

- [x] 5.8 Full Development_Group generation, Rules_File and Detectors
  - The owner runs `simulate_workers.py --group development`. Create `rules_v1.json`, `patterns/rules.py`, `patterns/detectors.py`. Tests: `test_rules_match_plan`, one test per Detector on planted records, `test_detectors_never_read_ground_truth`, `test_predictions_independent_of_ground_truth`, separate listing of several firing Detectors.
  - _Requirements: 3.4, 4.1 to 4.6_

- [x] 5.9 Simulated and real development results
  - `patterns/evaluate.py`, `patterns/real_data.py`, `scripts/detect_patterns.py`. The data check confirms every file and column of design section 4 and the uniqueness of each Logical_Task key, and writes the Applicability_Record; PrivacyAlign is recorded as unavailable for worker-level analysis. Tests: Wilson intervals, block counts with denominators, minimum-data handling, the T3 task-specific reference, DICES cohorts apart, no worker ID in output.
  - The owner runs the development commands. The results are shown in chat.
  - _Requirements: 5.1 to 5.3, 6.1 to 6.8, 6.10, 9.1 to 9.3_

- [x] 5.10 Fairness code (written before the freeze, run after it)
  - Approval: APPROVAL REQUIRED: `experiments/fairness_check/protocol.md` (the method of R8 and design section 6), shown in chat before it is written.
  - `research/fairness_check.py`, `scripts/fairness_check.py`. Tests on synthetic attribute tables: the exact output columns of design section 6; a `too_small_to_assess` row has only `group_size` and `status` filled; opaque identifiers and no category value in the committed output; the key only in the gitignored folder; missing values as their own group; the Measuring Hate Speech age bands; race columns with selected, not selected and missing groups; a duplicate worker row or conflicting value stops the check with no output, and the message holds no worker ID; a worker with no attribute row falls into the missing groups; one attribute at a time; groups under 20 with size and status only; Eligible_Worker denominators and insufficient-data counts; DICES `retained_104` and `all_123`; only the named columns; no author-derived value; the descriptive statement present; a static test that only the script imports the module.
  - _Requirements: 8.1 to 8.7, 8.10, 8.12_

- [x] 5.11 Freeze
  - `patterns/freeze.py`, `scripts/freeze_patterns.py`. The evaluation gate of `simulation/generate.py` (`check_evaluation_allowed`, decision P10) changes from the Freeze_Record's presence to the Freeze_Record checks built here. Tests: refused when an evaluation output or the Evaluation_Record exists; never overwritten; every item of design section 5 is in the record, including the fairness files; evaluation scripts and the fairness script name each changed frozen item and refuse; a changed earlier Evaluation_Record line is refused.
  - Approval: APPROVAL REQUIRED: the owner runs the freeze after reviewing the 5.9 results.
  - _Requirements: 7.1 to 7.4_

- [x] 5.12 Evaluation
  - `scripts/evaluate_patterns.py`. Tests: the predict step writes no ground-truth value and appends the predictions hash to the Evaluation_Record; `test_join_refuses_changed_predictions`; the Freeze_Record is byte-identical before and after every evaluation step.
  - The owner generates the simulated Evaluation_Group, runs predict, join and the real evaluation sections once.
  - _Requirements: 3.4, 5.4, 6.9_

- [x] 5.13 Fairness run
  - The owner runs the DICES and Measuring Hate Speech split verification reruns, then `scripts/fairness_check.py`. Tests (written in 5.10): the script refuses on a changed frozen item or Evaluation_Record line, and appends exactly one line holding both output paths and hashes.
  - _Requirements: 8.2 to 8.12_

- [x] 5.14 Methods text and NOTICE (study tasks 24.10 and 24.11)
  - Approval: APPROVAL REQUIRED: the NOTICE credit text, shown in chat first; every R-marked source read in full first.

- [x] 5.15 Stage 5 report
  - Shown in chat, approved, then written to `results/pattern_analysis/report.md`, with a wording test for R1 and the statements of R10.2.
  - _Requirements: 10.1, 10.2_

- [x] 5.17 Reason similarity (simulation plan, section 8)
  - `src/annotation_autopsy/report/reason_similarity.py`, `scripts/reason_similarity.py`, design section 5, step 6. Tests (`tests/patterns/test_reason_similarity.py`): hand-computed identical, disjoint and partly overlapping word sets; words and punctuation; worker and pattern means with each worker counted once; reasons with no word and workers with fewer than two reasons counted apart; refused before `join`, a second time, with a result file but no line, with a changed generated Evaluation_Group, and when the stored code is not the running code; a later edit to the recorded code breaks the chain check; no frozen code imports the measure.
  - Approval: APPROVAL REQUIRED: the owner runs the step once, after the test checkpoint on the repository.
  - _Requirements: 5.4, 7.3_

- [ ] 5.16 Checkpoint and commit
  - Full suite passes. The three development-time tests of `test_evaluate.py` and `test_real_data.py` copy `data/pattern_analysis` without `freeze_record.json`, `evaluation_record.jsonl` and `predictions_evaluation.csv`, so they start from the state before the freeze. The owner commits the approved list of files.

## Not in Stage 5

- Study task 26 (simulated video-viewing timing test) stays open in its own spec as an after-core activity.
- Study tasks 15, 17 and 18 (Summarize from Feedback, HelpSteer3, MobileJudgeBench) stay as recorded in that spec; Stage 5 analyses the collected datasets.
