# helpsteer3 validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `f6d145777bcbde96137596340fab89793acd1031` |
| Validated at (UTC) | 2026-12-02T08:49:57Z |
| Project revision | `b4bad7d4d1251d7430dc35923a69da45a5c8192c` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| preference/train.jsonl.gz | 106484475 | `32b52e1d378f8dab1e4c9ae549da49a5d6fc0875aeafe3f9139e6053beb906bb` |
| preference/validation.jsonl.gz | 5487516 | `cd0d8b6efd7869a44c1b5ff91701232062555829b3c838abfd770d7dab6c7861` |

## Labels

- released subset selected by the authors: the released judgements do not represent the full original disagreement
- released judgements are not the complete annotator responses, and their number is not the number of annotators

13 checks: 13 pass, 0 reported difference, 0 not verifiable, 0 fail.

Reported differences: []

Not verifiable: []

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 2 | 2 | [] |
| files.pins_match | pass | 10.1, 10.2 | 2 | 2 | [] |
| mapping.complete | pass | 5.1, 10.11 | 11 | 11 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 0 | 0 | [] |
| rows.source_count | pass | 10.1, 10.2, 10.3 | 40476 | 40476 | ["Card, section Preference: HelpSteer3 contains 40,476 preference samples. Paper arXiv:2505.11475, section 2.2: 40476 samples."] |
| tables.row_counts | pass | 10.1, 10.11 | 360676 | 360676 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 8 | 8 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 119624, "usable_rows": 0, "missing_rows": 119624, "unique_usable_workers": 0, "included_rows": 0, "excluded_rows": 119624} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| helpsteer3.released_subset_label | pass | 22.2, 22.3, 22.4, 10.1 | 0 | 0 | [] |
