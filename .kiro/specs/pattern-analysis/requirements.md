# Requirements Document

## Introduction

This feature is Stage 5 of Annotation Autopsy: pattern analysis on all datasets, including false alerts and fairness. It builds the simulator of `.kiro/specs/study-datasets-collection/` (tasks 24.2 to 24.11) under the approved plan `simulation_plan_v1_parameters.md`, adds one shared work-activity event format, turns each of the fourteen pattern definitions into one detector, measures the detectors on simulated workers with known patterns and honest behaviour, describes how often each detector fires among real workers of the collected datasets, and checks whether detector firing falls unevenly across rater groups.

A detector result is a signal for a human to investigate. It is never a finding that a person used AI, acted dishonestly or is a bot. A simulated worker is constructed test data. No real worker, including the 19 raters removed by the DICES authors, is described by any pattern.

The feature follows the conventions of `study-datasets-collection` (committed plans, fixed seeds, hash records, approval gates) and the steering files. It does not edit the requirements or design of another spec except through the edits listed in the approved simulation plan (section 20) and the task-status updates of `study-datasets-collection` tasks 22 to 25.

## Glossary

- **Definition**: one of the fourteen numeric pattern definitions of the simulation plan: T1 to T5 (timing), L1 to L3 (labelling), W1 and W2 (writing), A1 to A4 (activity).
- **Detector**: code that applies one Definition to the records of one worker and returns whether it fires, with the values behind the decision. One Detector per Definition.
- **Rules_File**: `data/pattern_analysis/rules_v1.json`, the versioned file that holds every threshold the Detectors use.
- **Logical_Task**: one unit of one worker's work. For simulated workers it is (`worker_id`, `task_id`). For a real dataset it is the Logical_Task key of design section 4, which for JudgmentBench is one annotation record, because one worker annotates several outputs of the same task.
- **Development_Group** and **Evaluation_Group**: the two simulated groups of the plan (seeds 410731 and 958264), and for a real dataset the two halves of its committed worker split.
- **Freeze_Record**: `data/pattern_analysis/freeze_record.json`, written once and never changed, which fixes by SHA-256 every source file and data artefact that can affect generation, applicability, Detector output or evaluation (design section 5) before any Evaluation_Group result exists.
- **Evaluation_Record**: `data/pattern_analysis/evaluation_record.jsonl`, an append-only file. Each evaluation step adds one line with the SHA-256 of its outputs and never changes an earlier line.
- **Eligible_Worker**: a worker with at least 15 Logical_Tasks in the analysed group of a dataset.
- **Firing_Rate**: among the Eligible_Workers of a group, the number on whom a Detector fires, divided by their number. Each worker counts once.
- **Applicability_Record**: `results/pattern_analysis/applicability.json`, which states for each dataset and Definition whether the Definition can be evaluated, with the reason.

## Requirement 1: Wording and scope

**User Story:** As the project owner, I want every result described as a signal and never as a verdict.

1. THE feature SHALL use the terms "simulated worker", "automation-like pattern", "detector fires" and "flag for review". It SHALL NOT use "bot", "cheater", "spammer", "AI user" or "caught" for any worker, real or simulated, in any output, report or file name.
2. THE feature SHALL NOT produce a combined score, a ranking of workers or a worker-level statement that AI was used.
3. THE feature SHALL keep the 19 removed DICES raters as human participants and SHALL report them as their own cohort.
4. THE feature SHALL NOT feed any result into the investigation engine, the dossier or the app in this stage.

## Requirement 2: Shared activity-event format

**User Story:** As the project owner, I want the simulator, the dossier card and the browser demonstration to use one event format, so the three never drift apart.

1. THE module `annotation_autopsy/activity/events.py` SHALL define the event row and the capture-status row exactly as sections 22 and 23 of the simulation plan state, including `seq`, the event types, the sources and the five statuses.
2. THE readers SHALL refuse any field for text, key identity, clipboard contents, application name or window title; a row whose `source` and `is_simulated` disagree; an `application_switch` row from `simulator` or `browser_demo`; and any task whose `at_ms` decreases as `seq` increases.
3. THE readers SHALL never combine events of different sources in one count.

## Requirement 3: Simulator build

**User Story:** As a researcher, I want the simulator built exactly as the approved plan states.

1. THE feature SHALL implement tasks 24.2 to 24.9 of `study-datasets-collection` under plan v1 as amended, including the activity dimension, the 264-worker roster and every test of plan section 19.
2. THE feature SHALL complete tasks 22 and 23 of `study-datasets-collection` first, because task 24 depends on them, with their approvals (G9 and A22) asked separately.
3. BEFORE any full generation, THE feature SHALL run the representative run of plan section 27 (one worker of each of the 47 blocks in each group) and SHALL report the generation time, the peak memory and the output size to the owner. Full generation SHALL start only after the owner approves it.
4. THE Development_Group SHALL be generated before the freeze. THE Evaluation_Group SHALL be generated only after the Freeze_Record exists.

## Requirement 4: Rules file and detectors

**User Story:** As the project owner, I want thresholds kept in a versioned file, so that a later rule change is a new tested version and never a silent code edit.

1. THE Rules_File SHALL hold every threshold of the fourteen Definitions and the minimum-data rule, and SHALL carry a version identifier.
2. THE project SHALL include a test that fails IF any threshold of the Rules_File differs from the Definition in the simulation plan.
3. THE Detectors SHALL read their thresholds only from the Rules_File and SHALL reuse the same Definition code as the simulator's `satisfies`.
4. EACH Detector SHALL return, per worker: fires or not, the values behind the decision, and "unavailable" with a reason when a needed signal or field is missing or its capture status is not `recorded` or `observed_no_event`.
5. THE Detectors SHALL read worker records, activity events and capture status only. THE project SHALL include tests that no Detector module imports a ground-truth reader or names `ground_truth.csv`, and that Detector output is byte-identical with the ground-truth file absent, present and altered.
6. Several Detectors firing on one worker SHALL be listed separately and never added up.

## Requirement 5: Simulated results

**User Story:** As a researcher, I want detection and false alerts reported block by block, so that a weak result cannot hide inside an average.

1. FOR the Development_Group and, after the freeze, the Evaluation_Group, THE report SHALL give for each Detector: the count of its own pattern workers on whom it fires, alone and in each combination; the count of each honest control C1 to C10 on whom it fires, separately; and the count of each hard case, reported apart.
2. EACH count SHALL carry its denominator and a Wilson 95% interval. No overall accuracy figure SHALL be produced.
3. THE report SHALL state that simulated results show whether the Detectors find constructed patterns, that they are not real-world detection rates, and that simulated workers carry no demographic information.
4. THE Evaluation_Group predictions SHALL be written, and their SHA-256 appended to the Evaluation_Record, before a separate join step reads `ground_truth.csv`. THE join step SHALL recompute the SHA-256 of the predictions file and refuse to run IF it differs from the Evaluation_Record. THE Freeze_Record SHALL never be changed by any evaluation step.

## Requirement 6: Real datasets

**User Story:** As the project owner, I want to know how often each detector fires among real workers, and where a detector cannot be used at all.

1. THE feature SHALL analyse DICES-350, JudgmentBench, GoEmotions, Measuring Hate Speech and CrowdSpeech by worker.
2. FOR PrivacyAlign, no worker-level Detector SHALL run, no Eligible_Worker count and no Firing_Rate SHALL be produced, and the Applicability_Record SHALL state that worker-level pattern analysis is unavailable because the release has no worker IDs. No other PrivacyAlign result SHALL be produced in this stage.
3. THE Logical_Tasks of each dataset SHALL be built only from the exact files and columns of design section 4. A data check SHALL confirm that every named file and column exists and that each Logical_Task key is unique, and SHALL stop with an error naming the file and column otherwise. A mismatch SHALL be brought to the owner as a spec change and never resolved by guessing a column.
4. BEFORE any real-data result is computed, THE DICES worker split SHALL be generated with `scripts/build_dices_split.py` and its owner-approved seed.
5. THE Applicability_Record SHALL state, for each dataset and Definition, "applicable" or "not applicable" with the reason. A Definition SHALL NOT be changed to fit a dataset. WHERE a Definition needs an input that the dataset lacks (a difficulty level, a family reference label, a frame, a presentation order, a timestamp, or activity events), the Definition SHALL be not applicable for that dataset.
6. THE activity Definitions A1 to A4 SHALL be not applicable to every real dataset, because no real dataset contains recorded worker activity.
7. FOR T3 on real data, THE reference duration of a task SHALL be the median duration of that task over the Development_Group workers, and a task with fewer than 3 such durations SHALL have no reference and SHALL not count. THE references SHALL be written to `data/pattern_analysis/t3_reference_<dataset_id>.json` (task IDs and medians only) and fixed in the Freeze_Record.
8. THE minimum-data rule SHALL be 15 Logical_Tasks in the analysed group, equal to the record minimum of the Definitions, and SHALL apply the same way to both groups. Workers below it SHALL be counted as "insufficient data" and SHALL not count as workers on whom a Detector does not fire. The rule applies to every worker-level Detector, including a Definition without its own record minimum.
9. Before the freeze, only the Development_Group of each real dataset SHALL be analysed. After the freeze, the Evaluation_Group SHALL be analysed once.
10. THE output SHALL be counts and Firing_Rates with Wilson 95% intervals, with no worker ID, and SHALL describe each Firing_Rate as "the share of eligible real workers on whom the detector fires", never as detection or false alerts.

## Requirement 7: Freeze

**User Story:** As the project owner, I want the rules fixed before any evaluation result exists.

1. THE owner SHALL create the Freeze_Record by running `scripts/freeze_patterns.py` after the Development_Group results are reviewed.
2. THE Freeze_Record SHALL hold the SHA-256 of every item of design section 5: the source files of the event format, simulator, Definitions, Detectors, real-data adapters, evaluation, the fairness check and their scripts; the lock file; the simulation plan and plan file; the Rules_File; the worker-split files with their records; the exact real source files of design section 4; the T3 reference files; the Applicability_Record; and the development outputs. IT SHALL refuse to be created IF any Evaluation_Group output or the Evaluation_Record already exists, and SHALL refuse to be overwritten.
3. EVERY evaluation script SHALL refuse to run IF any current SHA-256 value differs from the Freeze_Record, naming each changed item, and SHALL refuse to run IF an earlier line of the Evaluation_Record no longer matches its files.
4. No Rules_File change SHALL follow an evaluation result. A change needs a new Rules_File version, the owner's approval and a new evaluation.

## Requirement 8: Fairness check (research only)

**User Story:** As a researcher, I want to see whether detector firing falls unevenly across rater groups, without any demographic data entering the product.

1. THE fairness check SHALL live in `annotation_autopsy/research/fairness_check.py` and SHALL be the only code that reads a Research_Only_File in this stage. Only `scripts/fairness_check.py` SHALL import it; no module under `src/` SHALL import it. THE fairness code SHALL be written and tested before the freeze and fixed in the Freeze_Record, although the check runs after the freeze.
2. IT SHALL run once, after the freeze, on DICES-350 and on Measuring Hate Speech, using only the gender, race, age and education columns named in design section 6. For DICES-350 the main analysis SHALL use the 104 retained raters and a sensitivity analysis SHALL use all 123, as `tech.md` sets; the 19 removed raters SHALL not form a separate analysis, because they are fewer than 20. For both datasets the denominators SHALL be Eligible_Workers (the minimum of 15 Logical_Tasks of R6.8), counted over all of a worker's Logical_Tasks in the dataset, and each assessed group SHALL also report its count of workers with insufficient data. It SHALL NOT use any other attribute and SHALL NOT use author-derived values such as `annotator_severity`.
3. IT SHALL use one attribute at a time, with no combined groups. A group with fewer than 20 distinct Eligible_Workers SHALL be reported with its size and the status `too_small_to_assess` only: its `insufficient_data`, `fired`, `firing_rate`, `wilson_low` and `wilson_high` fields SHALL be empty. It SHALL NOT be merged with another group.
4. FOR each assessed group and each applicable Detector, IT SHALL report the group size, the number of workers on whom the Detector fires, the Firing_Rate and a Wilson 95% interval.
5. THE committed output SHALL name each attribute but SHALL identify each group only by an opaque identifier (design section 6). The key that maps identifiers to category values SHALL be written only to the gitignored `data/processed/fairness_check/` folder.
6. A missing or unstated attribute value SHALL form its own group, SHALL never be imputed, and SHALL follow the same size rule. Category values SHALL be used as the dataset gives them, except the Measuring Hate Speech numeric age, which SHALL use the fixed bands of design section 6.
7. THE output SHALL state that the results are descriptive, that they show only whether firing falls unevenly, and that they say nothing about actual AI use or error rates.
8. THE `product.md` fairness section SHALL name both datasets before the check runs, as an approved steering change.
9. THE DICES and Measuring Hate Speech split verification reruns SHALL run and be recorded before any fairness output is written under `experiments/fairness_check/results/`.
10. THE method SHALL be written to `experiments/fairness_check/protocol.md`, as `structure.md` sets, shown in chat and approved before the freeze, and fixed in the Freeze_Record.
11. BEFORE it runs, the fairness script SHALL verify the Freeze_Record and every earlier Evaluation_Record line. THE fairness check SHALL be one evaluation step: after both output files (DICES-350 and Measuring Hate Speech) are written, it SHALL append exactly one Evaluation_Record line holding the path and SHA-256 of each file. It SHALL change neither the Freeze_Record nor any earlier line.
12. EACH worker SHALL have exactly one value per attribute. THE fairness check SHALL read attributes only from the one-row-per-worker files of design section 6 and SHALL stop, writing no fairness output, IF a worker appears in more than one row or has conflicting values for an attribute. THE error message SHALL name the dataset, the attribute and the number of affected workers; the affected worker IDs SHALL be written only to the gitignored `data/processed/fairness_check/` folder. A worker of the pattern data with no attribute row SHALL fall into the missing group of every attribute.

## Requirement 9: Outputs and safety

1. Committed outputs in `results/pattern_analysis/` and `experiments/fairness_check/results/` SHALL hold counts, rates and intervals, identified only by these fields: in pattern-analysis outputs, dataset, group (development or evaluation), DICES cohort (retained or removed), Detector ID and status; in fairness outputs, dataset, cohort (`retained_104`, `all_123` or `all`, the population analysed), attribute name, opaque group ID, Detector ID and status. They SHALL hold no worker ID, row ID, text or demographic category value.
2. Generated simulated records SHALL stay in the gitignored `data/simulated/generated/`.
3. THE project SHALL include a test that every committed output passes the evidence audit of `study-datasets-collection` (no worker ID, no text, no demographic value).
4. THE `structure.md` change for the new folders (`src/annotation_autopsy/activity/`, `src/annotation_autopsy/patterns/`, `data/pattern_analysis/`, `results/pattern_analysis/`) SHALL be shown and approved before it is applied. `src/annotation_autopsy/research/` and `experiments/fairness_check/` (with `protocol.md` and `results/`) are already in `structure.md` and need no change.

## Requirement 10: Stage 5 report

1. THE Stage 5 report SHALL be shown in chat and approved before it is written to `results/pattern_analysis/report.md`.
2. IT SHALL state the limits of Requirement 5, criterion 3, list every not-applicable Definition with its reason, give the insufficient-data counts, and pass a wording test for the terms of Requirement 1.
