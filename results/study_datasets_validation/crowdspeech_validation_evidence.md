# crowdspeech validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `7a43b79ef02bd91790b9d499136e3b9697e1123d` |
| Validated at (UTC) | 2026-11-25T05:18:06Z |
| Project revision | `38cd470de125b05db4b5d7ac3e0beb5978d31813` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| data/crowdspeech-dev-clean-crowd.tsv | 3469829 | `1f4f71afab68528d45c58a3292f7246ba7e7b82c1c0d35e7a6ebd955eaf0e8cb` |
| data/crowdspeech-dev-other-crowd.tsv | 3356749 | `25985223d43eb2108ba0b30bfb83b53ab13e8befdece1c57af56ab991e382cf7` |
| data/crowdspeech-test-clean-crowd.tsv | 3364479 | `7ad3834d014ac46eded1dbb574872398bc93b532208f7df2e73eaab0ffceb77c` |
| data/crowdspeech-test-other-crowd.tsv | 3463680 | `fc63b0b099eca0dd5d131ece1c55fa0acfb6dd2b7a42b82074ddc55fffecfc70` |
| data/crowdspeech-train-clean-crowd.tsv | 19870038 | `62633247c3e9323857db096bc600a37592b2dae4b673f093681a862550fabc12` |
| data/crowdspeech-dev-clean-gt.txt | 490070 | `a57b56c235f206ec208379f10cc42234ab306fbd2c2df8de485253d7074dc67d` |
| data/crowdspeech-dev-other-gt.txt | 479640 | `8014ff4cea0e92dce77790d33f2ba537a5aeb5ad4ccbe16df862e15c246e45c4` |
| data/crowdspeech-test-clean-gt.txt | 479539 | `c8fffc106d66792737c4789817be5089eccbd81df794f862392ed895824e7a14` |
| data/crowdspeech-test-other-gt.txt | 495011 | `cb41e33548d8347cffa3c917c4d60dce43549687e322b3fd0bb328c7f8214c48` |
| data/crowdspeech-train-clean-gt.txt | 2860604 | `925cdfe3237e84968c9bd962aa5880c346884e55930db2f13dcba20fe1bd0ed9` |

## Labels

- transcriptions as typed by individual crowd workers, not verified ground truth
- passing the entrance exam is worker-selection context, not evidence that a released transcription is accurate
- reference transcriptions are dataset-provided LibriSpeech texts, not expert reviews and not judgements about a worker

18 checks: 16 pass, 0 reported difference, 2 not verifiable, 0 fail.

Reported differences: []

Not verifiable:

- rows.source_count: No author-published total of all source rows is recorded in the Dataset_Record, so the observed count has no published total to compare against.
- crowdspeech.distinct_workers: The author figure has no checked definition, so the observed count cannot be compared with it.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 10 | 10 | [] |
| files.pins_match | pass | 10.1, 10.2 | 10 | 10 | [] |
| mapping.complete | pass | 5.1, 10.11 | 7 | 7 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 5 | 5 | [] |
| rows.source_count | not_verifiable | 10.1, 10.2, 10.3 | null | 177008 | [] |
| tables.row_counts | pass | 10.1, 10.11 | 177008 | 177008 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 8 | 8 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 154882, "usable_rows": 154882, "missing_rows": 0, "unique_usable_workers": 3994, "included_rows": 154882, "excluded_rows": 0} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| crowdspeech.transcription_links | pass | 8.4, 8.5, 10.1 | 0 | 0 | [] |
| crowdspeech.row_count_equals_transcriptions | pass | 8.5, 9.5, 10.1 | 0 | 0 | [] |
| crowdspeech.no_audio | pass | 3.2, 3.3, 10.1 | 0 | 0 | [] |
| crowdspeech.no_annotation_time | pass | 7.2, 10.1 | 0 | 0 | [] |
| crowdspeech.distinct_workers | not_verifiable | 2.9, 10.1, 10.4 | 3994 | 3994 | ["Paper arXiv:2107.01091v2, Section 1, Our Contributions: annotations of English speech from 3,994 crowd workers."] |
| crowdspeech.reference_links | pass | 8.4, 10.1 | 0 | 0 | [] |
