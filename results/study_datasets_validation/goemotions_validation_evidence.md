# goemotions validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `content-sha256:21bfbb2fee7d2d4a5b7796805e64964802586d2bbd24d2b3e6e49a11e4950e56` |
| Validated at (UTC) | 2026-11-24T13:26:50Z |
| Project revision | `2bb15f0e38f7f8596bd75d7847a0452041f3d718` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| goemotions_1.csv | 14174600 | `cac049036bad5d68d1081f72b65f2cc51e4df82af05e3e22cfa747051cac1af3` |
| goemotions_2.csv | 14173154 | `f699ecc5aa425c1720c1d02475f1e41815244b680bd75b282eb770d2c76cd84d` |
| goemotions_3.csv | 14395164 | `467f1e7191af00f2e76cc7f425885c2dc304bea8aff284b10e8c460d22f2e1af` |

## Labels

- emotion labels as marked by individual raters, not verified ground truth
- example_very_unclear is a rater flag and is not the Neutral label

17 checks: 16 pass, 0 reported difference, 1 not verifiable, 0 fail.

Reported differences: []

Not verifiable:

- rows.source_count: No author-published total of all source rows is recorded in the Dataset_Record, so the observed count has no published total to compare against.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 3 | 3 | [] |
| files.pins_match | pass | 10.1, 10.2 | 3 | 3 | [] |
| mapping.complete | pass | 5.1, 10.11 | 38 | 38 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 3 | 3 | [] |
| rows.source_count | not_verifiable | 10.1, 10.2, 10.3 | null | 211225 | [] |
| tables.row_counts | pass | 10.1, 10.11 | 1056125 | 1056125 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 9 | 9 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 211225, "usable_rows": 211225, "missing_rows": 0, "unique_usable_workers": 82, "included_rows": 211225, "excluded_rows": 0} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| goemotions.author_not_loaded | pass | 5.1, 5.2, 10.1 | 0 | 0 | [] |
| goemotions.no_annotation_time | pass | 7.3, 7.7, 10.1 | 0 | 0 | [] |
| goemotions.label_columns_separate | pass | 5.1, 10.1 | 0 | 0 | [] |
| goemotions.record_ids | pass | 6.1, 10.1 | 0 | 0 | [] |
| goemotions.rater_comment_pairs_unique | pass | 6.1, 10.1, 14.14 | 0 | 0 | [] |
