# judgmentbench validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `e4ae23e37c50065d4740b35bf7643616b709e436` |
| Validated at (UTC) | 2026-11-24T02:36:01Z |
| Project revision | `9358b6aeb8e95053152123da3883c763627de675` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| human/annotators.csv | 4775 | `fbcf80d9fbbb2cdcdee5714594c49c9f0137df89dfd9d71d1bfe7779c263c763` |
| human/assignment_records.csv | 409720 | `3f0b0867b3d0c3c4692dccea5070d6aea67c271079a22f9f976c23d4a1851444` |
| human/annotations_rubric.csv | 165792 | `b87224e83df69e75ea3e00952a4ed2d740dfec68cd61f02d26bcb60a30225e3c` |
| human/annotations_comparative_judgment.csv | 217276 | `9dd45a24911e233299cb8de6984d565ff6f71ee6e08fa44fd370d4fb2b57e392` |
| human/rubric_item_scores.csv | 1045437 | `d6e68feecf13f10517d33adf08e176f3df5f083e8c0a507dfac007fa20cd1871` |
| autograders/gpt_5_4/annotations_rubric.csv | 1127626 | `cfa0408c141ce0dae579967e238da2f1deb1dc8c7879e82e35dbbca86c7487cf` |
| autograders/gpt_5_4/annotations_comparative_judgment.csv | 1930912 | `d16c022f58ea5670af889cfb9b78ff51ba3025c2a55f76617432f22da18d4049` |
| autograders/gpt_5_4/rubric_item_scores.csv | 1341759 | `bfc193a59cf50292be9988dc75535c9fbbe2719b4598cb7326a73e234d82a36a` |
| autograders/gpt_5_4_mini/annotations_rubric.csv | 239059 | `7125c39104e6a24397d00be3bc0bff9dd1b2138ef9a8a457d6fb616e8a910954` |
| autograders/gpt_5_4_mini/annotations_comparative_judgment.csv | 1241699 | `cbb11150b34f097f7087b9059ff3076fe32219e2493f613845fc69eaa1720153` |
| autograders/gpt_5_4_mini/rubric_item_scores.csv | 1347014 | `e0ec56a1eb6530062fc523023c3144c8db25ca06f9d9493beda7d4f6ce5550d6` |
| outputs/outputs.csv | 23357096 | `05c6b5219e12790c453b77d95fa86ed01c713323721bab2ff147febc943d49e5` |

## Labels

- constructed quality level, not an annotator or attorney rating

13 checks: 12 pass, 0 reported difference, 1 not verifiable, 0 fail.

Reported differences: []

Not verifiable:

- rows.source_count: No author-published total of all source rows is recorded in the Dataset_Record, so the observed count has no published total to compare against.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 12 | 12 | [] |
| files.pins_match | pass | 10.1, 10.2 | 12 | 12 | [] |
| mapping.complete | pass | 5.1, 10.11 | 103 | 103 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 12 | 12 | [] |
| rows.source_count | not_verifiable | 10.1, 10.2, 10.3 | null | 85388 | [] |
| tables.row_counts | pass | 10.1, 10.11 | 95980 | 95980 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 5 | 5 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 3069, "usable_rows": 3069, "missing_rows": 0, "unique_usable_workers": 51, "included_rows": 3069, "excluded_rows": 0} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| judgmentbench.autograder_not_workers | pass | 8.1, 8.2, 8.3 | 0 | 0 | [] |
