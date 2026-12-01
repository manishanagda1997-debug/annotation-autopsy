# Fairness check protocol

This file sets the method of the Stage 5 fairness check. It is fixed in the Freeze_Record before the check runs. The check runs once, after the freeze.

## Question

Does detector firing fall unevenly across rater groups? The check describes firing rates by group. It does not measure actual AI use, and it does not test whether error rates are equal across groups, because no record of actual AI use exists for real raters.

## Data

- DICES-350: attributes from `data/processed/dices350_demographics_research_only.csv` (key `rater_id`, 123 raters); pattern data from `data/processed/dices350_operational.csv`.
- Measuring Hate Speech: attributes from `data/processed/measuring_hate_speech/measuring_hate_speech_attributes_research_only.csv` (key `worker_id`, 7,912 workers); pattern data from the shared table and the ordinal label file.
- Each attribute file holds one row per worker. A repeated worker or conflicting value stops the check before any fairness result is written. A diagnostic file containing the affected worker IDs is written only to the gitignored folder `data/processed/fairness_check/`. The message names the dataset, the attribute and the number of affected workers, and no worker ID.
- A worker of an attribute file with no pattern data also stops the check before any fairness result is written; the affected worker IDs go only to `data/processed/fairness_check/`. A worker of the pattern data with no attribute row is in the missing group of every attribute.

## Attributes and groups

| Dataset | Attribute | Column | Groups |
|---|---|---|---|
| DICES-350 | gender | `rater_gender` | values as given |
| DICES-350 | race | `rater_race` | values as given |
| DICES-350 | age | `rater_age` | generations as given |
| DICES-350 | education | `rater_education` | values as given |
| Measuring Hate Speech | gender | `annotator_gender` | values as given |
| Measuring Hate Speech | `race_<option>` | each `annotator_race_<option>` column on its own | selected, not selected, missing |
| Measuring Hate Speech | age | `annotator_age` | 18 to 29, 30 to 44, 45 to 64, 65 and over |
| Measuring Hate Speech | education | `annotator_educ` | values as given |

- Only these columns are used. No other attribute and no author-derived value (for example `annotator_severity`) is read.
- A missing, empty or unstated value forms its own group and is never imputed. A non-numeric Measuring Hate Speech age is missing. A worker with no attribute row is in the missing group of every attribute.
- One attribute at a time. No groups are combined, and each worker sits in exactly one group per attribute.
- Race in Measuring Hate Speech is multi-select, so each race option is its own yes-or-no attribute.

## Workers and cohorts

- The check uses every worker of each dataset, development and evaluation groups together, because it describes the whole rater pool.
- An Eligible_Worker has at least 15 Logical_Tasks, counted over all of the worker's Logical_Tasks in the dataset (Rules_File `min_logical_tasks`).
- DICES-350: the main analysis uses the 104 retained raters (`retained_104`); a sensitivity analysis uses all 123 (`all_123`). The 19 removed raters do not form a separate analysis, because they are fewer than 20.
- Measuring Hate Speech: one cohort, `all`.

## Detectors

- The frozen Rules_File (`rules-v1`) and the frozen T3 references (`data/pattern_analysis/t3_reference_dices350.json`, medians from the Development_Group only).
- DICES-350: T1, T2, T3, T5, L1 and L3. Measuring Hate Speech: L1. The Applicability_Record gives the reason for every other Definition.

## Measures

- For each cohort, attribute, group and Detector: the group size (Eligible_Workers), the number of workers with insufficient data, the number on whom the Detector fires, the firing rate (fired divided by group size) and its Wilson 95% interval.
- A group with fewer than 20 Eligible_Workers gets the status `too_small_to_assess` and reports only its size and status. It is never merged with another group.
- Rates are read side by side, with their intervals, within one attribute. No single number summarises fairness, and no group is called fair or unfair.

## Output and privacy

- `experiments/fairness_check/results/dices350.json` and `experiments/fairness_check/results/measuring_hate_speech.json` hold the attribute names, group codes and counts only. The codes run from `G01` upward, in the order of the SHA-256 of `<dataset_id>|<attribute>|<value>`.
- The group codes keep category names out of the committed result files. They do not conceal category membership. Because the category values and the code-generation formula are public, anyone with the source release can reproduce the mapping. The codes are not anonymisation.
- The key from code to value is written only to `data/processed/fairness_check/<dataset_id>_group_key.json`, which is gitignored.
- No committed output holds a worker ID or a category value.
- Each result file states: "These results are descriptive. They show only whether detector firing falls unevenly across rater groups. They say nothing about actual AI use, and nothing about whether error rates are equal across groups."

## Order of steps

1. The Freeze_Record fixes this file, the fairness code and every input.
2. The other Stage 5 evaluation steps run.
3. `python scripts/fairness_check.py verify-splits`, which is refused until the `predict`, `join` and five real evaluation steps are recorded, reruns the DICES-350 and Measuring Hate Speech worker splits. Both must match the files on disk. The reruns are recorded as one Evaluation_Record line.
4. `python scripts/fairness_check.py run` verifies the Freeze_Record and every Evaluation_Record line, writes both result files, and appends exactly one Evaluation_Record line with both paths and SHA-256 values. A second run is refused.
5. Each Evaluation_Record line is committed to git as soon as it is written.

## Limits

- The results say nothing about AI use or about error rates.
- Small groups give wide intervals.
- Each dataset records its own categories, so groups are not compared across datasets.
- Groups are only as accurate as the self-reported attributes in each release.
- The Evaluation_Record is append-only through the project scripts and chained by SHA-256: a change to an earlier line is detected when a later line exists. The latest line has no later link, so an edit to it, like the removal of trailing lines, is detected only through the git history, and each line is committed as soon as it is written. The record is not a cryptographic audit log.
