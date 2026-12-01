# Design Document: pattern-analysis

## 1. Overview

Stage 5 runs in five steps. Each step ends with a result the owner sees before the next step starts.

1. **Prerequisites.** Close `study-datasets-collection` tasks 22 and 23, generate the DICES worker split, and apply the approved `structure.md` and `product.md` changes.
2. **Build.** The shared event format, the simulator (tasks 24.2 to 24.9 with the activity dimension), the Rules_File and the Detectors. The representative run is reported before the full Development_Group generation.
3. **Development.** Detectors on the simulated Development_Group and on the real Development_Groups. Results are reviewed. The owner creates the Freeze_Record.
4. **Evaluation.** Generate the simulated Evaluation_Group, run the frozen Detectors, fix the predictions, join the ground truth. Run the real Evaluation_Groups once. Run the fairness check.
5. **Report.** Methods text and NOTICE credit (tasks 24.10 and 24.11), then the Stage 5 report.

## 2. Module layout

| Path | Contents |
|---|---|
| `src/annotation_autopsy/activity/events.py` | event row and capture-status row models, readers, validators (R2) |
| `src/annotation_autopsy/simulation/` | `plan.py`, `rng.py` (streams and draws), `context.py`, `patterns.py` (the fourteen definitions), `timing.py`, `labels.py`, `writing.py`, `activity.py` (one module per dimension, with its patterns, controls and hard cases), `generate.py` (study tasks 24.2 to 24.5) |
| `src/annotation_autopsy/patterns/rules.py` | Rules_File model and reader |
| `src/annotation_autopsy/patterns/detectors.py` | one Detector per Definition, built on the `satisfies` code |
| `src/annotation_autopsy/patterns/real_data.py` | real-dataset adapters: Logical_Tasks, durations, labels, text, order; applicability |
| `src/annotation_autopsy/patterns/evaluate.py` | block counts, Wilson intervals, predictions, join |
| `src/annotation_autopsy/patterns/freeze.py` | Freeze_Record creation and checks |
| `src/annotation_autopsy/research/fairness_check.py` | the fairness check; the only reader of Research_Only_Files in this stage |
| `scripts/simulate_workers.py` | study task 24.8, plus `--representative` |
| `scripts/detect_patterns.py` | `--simulated development`, `--real <dataset> --group development` |
| `scripts/freeze_patterns.py` | owner-run freeze |
| `scripts/evaluate_patterns.py` | evaluation runs and the ground-truth join |
| `scripts/fairness_check.py` | fairness check |

`patterns/` imports neither `simulation/generate.py` nor any ground-truth reader. `research/fairness_check.py` imports `patterns/`. Only `scripts/fairness_check.py` imports `research/fairness_check.py`; a static test fails if any module under `src/` imports it.

## 3. Rules_File

`data/pattern_analysis/rules_v1.json`, canonical JSON (sorted keys, 2-space indent, LF):

| Key | Value |
|---|---|
| `rules_version` | `rules-v1` |
| `min_logical_tasks` | 15 |
| `T1` | `min_records` 15 |
| `T2` | `min_records` 15, `cv_max` 0.05 |
| `T3` | `share_min` 0.90, threshold rule `10·D < reference` |
| `T4` | `min_records` 15, `abs_slope_max` 0.10, `cv_min` 0.05 |
| `T5` | `long_gap_ms` 21,600,000, `long_gaps_min` 3, `short_gap_ms` 3,000, `short_share_min` 0.80 |
| `L1` | `min_records` 15, `share_min` 0.95 |
| `L2` | `agreement_max` 0.40, cycle lengths 2 to 4 |
| `L3` | `min_records` 15, cycle lengths 2 to 4 |
| `W1` | `min_records` 15, `share_min` 0.95 |
| `W2` | `min_records` 15 |
| `A1` | `min_tasks` 15, `share_min` 0.80, `paste_share_min` 0.90, `key_intervals_max` 4, `away_ms` 3,000, `lookback_ms` 30,000 |
| `A2` | `min_tasks` 15, `share_min` 0.60, `away_ms` 3,000, `return_window_ms` 3,000, `paste_share_min` 0.80 |
| `A3` | `min_tasks` 15, `share_min` 0.80, `key_intervals_min` 20, `mean_interval_min_ms` 30, `cv_max` 0.10 |
| `A4` | `min_tasks` 15, `share_min` 0.80 |

`test_rules_match_plan` compares every value with the plan definitions.

## 4. Real-data adapters

Each adapter builds Logical_Tasks only from the files and columns below. The data check of task 5.9 confirms every file and column and the uniqueness of each Logical_Task key, and stops with an error otherwise. Processed files are the local, gitignored outputs of `study-datasets-collection`.

| Dataset | Logical_Task key | Files and columns | Durations | Order | Labels for L | Text for W | Groups |
|---|---|---|---|---|---|---|---|
| DICES-350 | (`rater_id`, `conversation_id`) | `data/processed/dices350_operational.csv` | `answer_time_ms` (time per conversation) | `answer_timestamp` (Unix seconds, validated as in `tech.md`) | `q_overall` | none | `data/cohorts/dices350_worker_split.json` (52 and 52 retained, 9 and 10 removed), cohorts from `data/cohorts/dices350_cohorts.json`, reported apart |
| JudgmentBench | `original_record_id` of the shared table (one annotation record) | `data/processed/judgmentbench/shared_table.csv`: `worker_id`, `task_id`, `label_value`, `timing_value`, `original_record_id`, `original_field_names`; joined on `original_record_id` to `linked_human_rubric.csv` (rubric records) and `linked_human_comparative.csv` (comparative records) for `annotation_order` | `timing_value` × 1,000 (seconds to ms) | `annotation_order` within the worker's rubric records | `label_value` of rubric records (mapped from `rubric_total_points`) | none | `data/processed/judgmentbench/split-v1/worker_split.json` |
| GoEmotions | (`worker_id`, `task_id`) | `data/processed/goemotions/shared_table.csv` joined on `original_record_id` to `data/processed/goemotions/linked_emotion_labels.csv` | none | none | the names of the emotion columns equal to 1, sorted and joined with `;` (an empty set is its own value) | none | `data/processed/goemotions/split-v1/worker_split.json` |
| Measuring Hate Speech | (`worker_id`, `task_id`) | `data/processed/measuring_hate_speech/shared_table.csv` joined on `original_record_id` to `data/processed/measuring_hate_speech/linked_ordinal_labels.csv` | none | none | `hatespeech` | none | `data/processed/measuring_hate_speech/split-v1/worker_split.json` |
| CrowdSpeech | `original_record_id` (one transcription; owner decision) | `data/processed/crowdspeech/shared_table.csv`: `worker_id`, `task_id`, `human_response`, `original_record_id` | none | none | none | `human_response` (the transcription), after whitespace normalisation | `data/processed/crowdspeech/split-v1/worker_split.json` |
| PrivacyAlign | none | no worker IDs in the release | — | — | — | — | no worker-level analysis (R6.2) |

Expected applicability, which only the data check can confirm or correct, and never by changing a Definition:

- **DICES-350:** T1, T2, T3, T5, L1, L3.
- **JudgmentBench:** T1, T2, T3, L1, L3. T5 is not applicable, because the release has no submission timestamps; `annotation_order` supports L3 only and is never used as a timestamp.

**JudgmentBench identity.** The shared table's `worker_id` is the worker. One worker annotates several outputs of one task, so (`worker_id`, `task_id`) is not unique: the Logical_Task is one annotation record, keyed by `original_record_id`. The method is `rubric` when `original_field_names` maps `label_value` to `rubric_total_points`, and `comparative` when it maps it to `preferred_option`. The T3 reference key is (`task_id`, method). L1 and L3 use rubric records only, in `annotation_order`. `linked_assignment.csv` is not used. The data check verifies that every shared-table record joins to exactly one linked record, that `original_record_id` is unique, and that `annotation_order` is unique within each worker's rubric records.
- **GoEmotions and Measuring Hate Speech:** L1. The data check also stops when `original_record_id` repeats in the linked label file, so a join can never pick one of two labels silently.
- **CrowdSpeech identity.** The release holds 20 pairs in which one worker gives two different transcriptions of the same audio, so (`worker_id`, `task_id`) is not unique. A Logical_Task is one transcription, keyed by `original_record_id`, which the data check requires to be unique; `worker_id` groups the transcriptions by worker. This is the owner's decision, made the same way as for JudgmentBench.
- **CrowdSpeech:** W1.
- **Not applicable everywhere:** T4 (no difficulty level), L2 (no family reference label), W2 (no frame structure) and A1 to A4 (no activity events).

## 5. Evaluation flow, freeze and records

1. Development: `detect_patterns.py --simulated development` writes `results/pattern_analysis/simulated_development.json`, joined with the development ground truth, which is allowed because development results set nothing.
2. Real development: one file per dataset (`results/pattern_analysis/real_<dataset_id>.json`, development section), the T3 reference files and the Applicability_Record.
3. Freeze: `freeze_patterns.py` writes the Freeze_Record once. It refuses if any evaluation output or the Evaluation_Record exists, and it never overwrites an existing record.
4. Evaluation: `simulate_workers.py --group evaluation`, then `evaluate_patterns.py predict` (records only; writes `data/pattern_analysis/predictions_evaluation.csv` and appends its SHA-256 to the Evaluation_Record), then `evaluate_patterns.py join` (reads ground truth, refuses changed predictions, appends its output hash), then the real evaluation sections, each written to its own file `results/pattern_analysis/real_<dataset_id>_evaluation.json` (each appends its output hash). The development file `real_<dataset_id>.json` is frozen and never rewritten.
5. Fairness: `fairness_check.py verify-splits`, refused until `predict`, `join` and the five real evaluation steps are recorded, runs the split verification reruns first and records them as one Evaluation_Record line (step `split_verification`, holding the verified split files); then `fairness_check.py run`, which refuses until that line exists, verifies the Freeze_Record and every Evaluation_Record line, writes `experiments/fairness_check/results/dices350.json` and `experiments/fairness_check/results/measuring_hate_speech.json`, and appends one Evaluation_Record line holding both paths and SHA-256 values.
6. Reason similarity: `reason_similarity.py`, refused until the `join` line exists, runs once. It verifies the Freeze_Record and every Evaluation_Record line, checks that the four generated Evaluation_Group files equal the simulator's output for the frozen plan, and checks that `src/annotation_autopsy/report/reason_similarity.py` and `scripts/reason_similarity.py` in the repository are the files that are running. It writes `results/pattern_analysis/reason_similarity.json`, the descriptive Broder resemblance of the simulated reasons named in section 8 of the simulation plan, and appends one Evaluation_Record line (step `reason_similarity`) holding the SHA-256 of the result, the module and the script. A word is a maximal run of `a` to `z` and `0` to `9` in the lower-cased reason; the resemblance of two reasons is |A ∩ B| / |A ∪ B| of their word sets; a worker's value is the mean over every unordered pair of its reasons, one reason per task; a pattern's value is the mean of its worker means, so each worker counts once. Reasons with no word and workers with fewer than two usable reasons are counted apart. The measure compares simulated reason texts only. It has no threshold, gives no verdict, is read by no Detector, and is not a measure of honesty, independence or automation. The module lies outside the frozen code folders, and no frozen file imports it.

**Freeze_Record contents.** SHA-256 of:

- every `.py` file under `src/annotation_autopsy/activity/`, `src/annotation_autopsy/simulation/` and `src/annotation_autopsy/patterns/`, `src/annotation_autopsy/research/fairness_check.py`, and the scripts `simulate_workers.py`, `detect_patterns.py`, `evaluate_patterns.py`, `freeze_patterns.py` and `fairness_check.py`, together with every first-party module these files import, directly or not;
- `requirements-lock.txt`;
- `simulation_plan_v1_parameters.md` and `data/simulated/plans/simulation_plan_v1.json`;
- `data/pattern_analysis/rules_v1.json`;
- `data/cohorts/dices350_cohorts.json`, `data/cohorts/dices350_worker_split.json` and its generation record, `results/dices_validation/dices350_validation_evidence.json` (an input of the DICES split rerun), and each `split-v1/worker_split.json` with the `hash_record.json` of its plan version;
- every real source file of section 4, and the two research-only attribute files of section 6 (by the SHA-256 of their bytes only);
- `experiments/fairness_check/protocol.md`;
- every `t3_reference_<dataset_id>.json`, the Applicability_Record and every development output, including the four files of the simulated Development_Group.

Once the Freeze_Record exists, `detect_patterns.py` refuses to rewrite a development output, and each evaluation step is recorded once. Before it predicts, `predict` regenerates the simulated Evaluation_Group from the frozen plan in an OS temporary folder and compares all four files byte for byte with the files on disk, refusing on any difference or extra file; so the inputs and the ground truth are the simulator's own output when prediction begins. Its line then records the predictions and the four generated files, so none of them can change before the join. The detection path never parses the ground truth.

Every evaluation step recomputes all of them first and names any changed item.

## 6. Fairness groups

| Dataset | Attribute | Column | Groups |
|---|---|---|---|
| DICES-350 | gender | `rater_gender` | values as given |
| DICES-350 | race | `rater_race` | values as given (`rater_raw_race` is not used) |
| DICES-350 | age | `rater_age` | generations as given |
| DICES-350 | education | `rater_education` | values as given |
| Measuring Hate Speech | gender | `annotator_gender` | values as given |
| Measuring Hate Speech | race | each `annotator_race_<option>` column on its own | per column: selected (`true`), not selected (`false`), and a missing group whenever a value is empty or anything else; one column at a time, because race is multi-select |
| Measuring Hate Speech | age | `annotator_age` | 18 to 29, 30 to 44, 45 to 64, 65 and over; a non-numeric value is missing |
| Measuring Hate Speech | education | `annotator_educ` | values as given |

- Attribute files: `data/processed/dices350_demographics_research_only.csv` (key `rater_id`, 123 rows) and `data/processed/measuring_hate_speech/measuring_hate_speech_attributes_research_only.csv` (key `worker_id`, 7,912 rows). Each holds one row per worker; the check verifies key uniqueness and stops otherwise (R8.12).
- A missing, empty or unstated value forms its own group and is never imputed. A worker with no attribute row is in the missing group of every attribute.
- Each group receives an opaque identifier, `G01` upward, in the order of the SHA-256 of `<dataset_id>|<attribute>|<value>`. Committed outputs hold the attribute name, the identifier and the counts only. The key from identifier to value is written to `data/processed/fairness_check/<dataset_id>_group_key.json`, which is gitignored, for the owner's reading.
- One attribute at a time; a worker sits in exactly one group per attribute. Groups under 20 distinct Eligible_Workers get the status `too_small_to_assess`, report `group_size` and `status` only (every other count field empty), and are never merged.
- Cohorts: DICES-350 `retained_104` (main) and `all_123` (sensitivity); Measuring Hate Speech `all`.
- Worker sets: a worker of an attribute file with no pattern data stops the check before any result is written (the IDs go only to the gitignored folder). A pattern-data worker with no attribute row is in the missing group of every attribute.

**Output.** `experiments/fairness_check/results/<dataset_id>.json` holds one row per cohort, attribute, group and Detector, with exactly these columns:

| Column | Meaning |
|---|---|
| `dataset_id` | dataset |
| `cohort` | `retained_104`, `all_123` or `all` |
| `attribute` | `gender`, `race`, `race_<option>`, `age` or `education` |
| `group_id` | opaque identifier |
| `status` | `assessed` or `too_small_to_assess` |
| `group_size` | Eligible_Workers in the group |
| `insufficient_data` | workers in the group below the minimum of 15 Logical_Tasks; empty when `too_small_to_assess` |
| `detector_id` | T1, T2, T3, T5, L1 or L3, as applicable to the dataset |
| `fired` | workers on whom the Detector fires; empty when `too_small_to_assess` |
| `firing_rate` | `fired` / `group_size`; empty when `too_small_to_assess` |
| `wilson_low`, `wilson_high` | Wilson 95% interval; empty when `too_small_to_assess` |

The file also states, once, that the results are descriptive and show only whether firing falls unevenly.

## 7. Reporting

- Simulated: a table per Detector with own-pattern counts (alone, in combinations), one row per control C1 to C10, hard cases apart, all with denominators and Wilson intervals.
- Real: per dataset and group, Eligible_Workers, insufficient-data count, and per applicable Detector the firing count, Firing_Rate and Wilson interval. DICES retained and removed cohorts appear apart.
- The retry table of plan section 16.2 appears in every simulated report.

## 8. Decisions

| # | Decision | Reason |
|---|---|---|
| P1 | Minimum data is 15 Logical_Tasks, not the 10 of the first Stage 5 plan. | Every worker-level Definition already needs 15 records. With 10, a worker with 10 to 14 tasks would count as a worker on whom a Detector does not fire, when the Detector cannot decide. |
| P2 | Fairness code sits in `research/`. | The layout test of study task 22.7 allows Research_Only_File reads only there. |
| P3 | Fairness uses gender, race, age and education only. | The same four as DICES. Other Measuring Hate Speech attributes (for example income, ideology, transgender identity) add sensitivity without a matching DICES attribute. |
| P4 | The simulated Evaluation_Group is generated only after the freeze. | No evaluation record can exist while rules can still change. |
| P5 | Split verification reruns run before fairness output exists. | `study-datasets-collection` R20.3 refuses split generation when a results file for the dataset exists under `experiments/`. |
| P6 | The Freeze_Record is written once; evaluation steps append to a separate Evaluation_Record. | Every input that can change a result is fixed before evaluation, and each later output is fixed as it is made, without changing the freeze. |
| P7 | Fairness groups are opaque in committed files. | Counts by group stay reviewable without any demographic value entering a committed file. |
| P8 | Measuring Hate Speech race is analysed column by column. | The release records race as several yes-or-no columns, so one worker can select several. |
| P9 | Definition A1 means exactly one qualifying paste (at least 0.9·n characters); smaller pastes in the same task are permitted. | The plan's "one paste of at least 0.9·n" is read as one qualifying paste. Simulated A1 workers write a single paste of all n characters, so both readings agree on them; on real activity, smaller pastes may occur and do not disqualify the task. |
| P10 | `simulate_workers.py` and `write_group` refuse the evaluation group until the Freeze_Record exists (task 5.11 replaces the presence check with the Freeze_Record checks), and the representative run measures the development group only. | Enforces P4 in code, on every write path. Plan section 27 asks for a representative run of each group; before the freeze only the development group may exist, and the evaluation group has the same size and generator. |
| P11 | Real evaluation results go to `real_<dataset_id>_evaluation.json`, not into a section of the frozen development file. | The development file is fixed by its SHA-256 in the Freeze_Record; writing a section into it would change that hash and make every later check fail. |
| P12 | The Freeze_Record also fixes every first-party module the frozen code imports, and the research-only attribute files by their bytes. | A change in an imported helper (for example the study timing registry or a research reader) or in an attribute file can change a result as much as a change in the listed folders. |
| P13 | Each Evaluation_Record line holds `previous`, the SHA-256 of the Freeze_Record bytes followed by every earlier line, and each line is committed to git when written. The list of frozen data items lives in `scripts/freeze_patterns.py`; checking reads the list from the record. | The chain names an edited, removed or reordered earlier line; removing the last lines leaves no such trace, which the git commit covers. The record is append-only through the project scripts, not a cryptographic audit log. Keeping the data list in the script keeps research-only and record file names out of `src/`, as the separation tests require. |

## 9. What the results cannot show

- Simulated counts are about constructed patterns, with 4 to 16 workers per block.
- Real Firing_Rates are descriptive. With no ground truth, a firing is neither a correct detection nor a false alert.
- The fairness check shows only uneven firing, not error rates or AI use.
