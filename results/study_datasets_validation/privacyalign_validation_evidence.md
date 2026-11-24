# privacyalign validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `edaf507a2d1019b03b592b92a60d113b7eb46425` |
| Validated at (UTC) | 2026-11-24T02:36:09Z |
| Project revision | `9358b6aeb8e95053152123da3883c763627de675` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| data/train.jsonl | 25039023 | `f18f7298c45d1d4eb34b5fb363200e93da67d322d50203340a870ab40d1135ea` |
| data/test.jsonl | 4523398 | `dcb6793c1ada91be158060a06036acda279b4f91d897968cdd2406c0e56087c5` |

## Labels

- gold according to the authors' definition

16 checks: 15 pass, 0 reported difference, 1 not verifiable, 0 fail.

Reported differences: []

Not verifiable:

- privacyalign.gold_counts: Neither the dataset card nor the paper reports the number of annotations with gold true, so the observed count has no published figure to compare against. It is not known whether every annotation by the trusted internal annotators is marked gold true.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 2 | 2 | [] |
| files.pins_match | pass | 10.1, 10.2 | 2 | 2 | [] |
| mapping.complete | pass | 5.1, 10.11 | 27 | 27 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 0 | 0 | [] |
| rows.source_count | pass | 10.1, 10.2, 10.3 | 1350 | 1350 | ["Paper: Abstract and Section 3.4 (1,350 response-pair items, 1,150 train and 200 test). Dataset card, section Splits: train 1,150 rows and test 200 rows."] |
| tables.row_counts | pass | 10.1, 10.11 | 17298 | 17298 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 8 | 8 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 3516, "usable_rows": 0, "missing_rows": 3516, "unique_usable_workers": 0, "included_rows": 0, "excluded_rows": 3516} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| privacyalign.six_preference_values | pass | 25.7, 10.1 | {"outside_six": 0} | {"agent_a": 894, "agent_a_slightly": 560, "agent_b": 1140, "agent_b_slightly": 593, "tie": 329, "unsure": 0, "outside_six": 0, "missing": 0} | [] |
| privacyalign.gold_counts | not_verifiable | 25.9, 10.4 | null | 30 | [] |
| privacyalign.test_item_count | pass | 25.12, 10.4 | 200 | 200 | ["Dataset card (https://huggingface.co/datasets/ServiceNow/PrivacyAlign), section Splits: test 200 rows. Paper Section 3.4: 200 test items, stratified-sampled from the pruned scenario pool."] |
| privacyalign.annotation_count | pass | 25.12, 10.4 | 3516 | 3516 | ["Paper: Abstract and Section 3.4 (3,516 retained human annotations, after removal of low-quality annotators and of confirmed unsure annotations, Section 3.3). The dataset card gives no annotation count."] |
