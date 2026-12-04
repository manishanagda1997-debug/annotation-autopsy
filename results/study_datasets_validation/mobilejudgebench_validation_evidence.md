# mobilejudgebench validation evidence

No check failed. Counts and summary values only.

| Item | Value |
|---|---|
| Dataset revision | `2170e51c79ba52d8c8d1e0e224c8f7f42b004324` |
| Validated at (UTC) | 2026-12-04T11:14:27Z |
| Project revision | `34285ea8135eb523f04af36f9ab3d1689ff4321f` |

## Raw files

| Name | Size (bytes) | SHA-256 |
|---|---|---|
| annotations.csv | 197715 | `bfa396037ec7509de285c8e9cf93f49833d61298b0e606a06ecc01b94f8c7886` |
| manifest.json | 47500 | `7fe2b73cd96028ed01d4d05ca5dafbe1e4e119248389d8f15376acba19ee52b4` |
| SHA256SUMS | 2910 | `a0c31c66e32362778fdeaa7abd6d34eaa0f35d06a594ec732e32fedd56051d73` |
| CHECKSUMS_files.sha256 | 1921832 | `a77b81d922449ee24e7fb33de187db95433839910c992efe9c74f2873602c356` |
| MobileJudgeBench-v1.0.0-metadata.tar.gz | 47143 | `f2c769e686b3d365c0205eb2754be235bd0057b470e3b145de341d2a51c19eb6` |
| MobileJudgeBench-v1.0.0-android_world-llama-3.3-70b.tar | 229591040 | `ed8f43e2cd49bb6f615daeb22a6516e026e07ba674b5b2917b2adfc1e979f37b` |
| MobileJudgeBench-v1.0.0-android_world-qwen2.5-vl-72b.tar | 830146560 | `4bf715b17abe89e38b9c072e5980a4c98ef29b9580dc64e93184df2bd2e4f2d7` |
| MobileJudgeBench-v1.0.0-bmoca-llama-3.3-70b.tar | 74670080 | `6f2fb41c4e84c828fce44bf504fcbd5d6b46f84b79804fd0c5dfc37919d679d6` |
| MobileJudgeBench-v1.0.0-bmoca-qwen2.5-vl-72b.tar | 77383680 | `593f6222594ee702c1249fe6020596e39f3dd0a3050c445fbaa1b48c7137c05e` |
| MobileJudgeBench-v1.0.0-spa_bench-gpt-5-mini.tar | 384778240 | `46b8d6553d9784154c26e4d1efcaf13c29d91a917c799e9e10d69b50edc1fdda` |
| MobileJudgeBench-v1.0.0-spa_bench-llama-3.3-70b.tar | 401111040 | `917f8e496c387a975c017002848cbe0d12dc7fb47fddab58f181d55a14ae24a3` |
| MobileJudgeBench-v1.0.0-spa_bench-qwen2.5-vl-72b.tar | 333547520 | `7268050f8310fb5ee759feec21c9846719b4de4821d4c811f6bee07af2aac98a` |

## Labels

- final success labels agreed by the annotators after discussion, not individual annotator judgements
- Text_Accessibility_Condition: model inputs hold the goal, actions, agent reasoning and accessibility-tree elements, not the screenshots that the annotators saw
- group-level dataset: no comparison between individual annotators is possible

13 checks: 11 pass, 1 reported difference, 1 not verifiable, 0 fail.

Reported differences: ["mobilejudgebench.members_readable"]

Not verifiable:

- rows.source_count: No author-published total of all source rows is recorded in the Dataset_Record, so the observed count has no published total to compare against.

| Check | Status | Requirements | Expected | Observed | Author sources |
|---|---|---|---|---|---|
| files.present | pass | 10.1, 10.2 | 12 | 12 | [] |
| files.pins_match | pass | 10.1, 10.2 | 12 | 12 | [] |
| mapping.complete | pass | 5.1, 10.11 | 11 | 11 | [] |
| header.matches_mapping | pass | 5.3, 10.11 | 1 | 1 | [] |
| rows.source_count | not_verifiable | 10.1, 10.2, 10.3 | null | 931 | [] |
| tables.row_counts | pass | 10.1, 10.11 | 1862 | 1862 | [] |
| missing.counts_by_field | pass | 6.9, 10.11 | null | {} | [] |
| missing.reason_recorded | pass | 6.8, 10.11 | 9 | 9 | [] |
| timing.rules | pass | 7.1, 7.3, 7.4, 10.11 | 0 | 0 | [] |
| research.consistent_per_worker | pass | 5.7, 10.11 | 0 | 0 | [] |
| worker_ids.counts | pass | 10.11, 20.18 | null | {"total_rows": 931, "usable_rows": 0, "missing_rows": 931, "unique_usable_workers": 0, "included_rows": 0, "excluded_rows": 931} | [] |
| quality.model_rows_not_workers | pass | 8.1, 10.11 | 0 | 0 | [] |
| mobilejudgebench.members_readable | reported_difference | 23.14, 23.17, 10.1 | {"permitted_members": 48, "trajectory_shortfalls": 0, "model_input_image_fields": 0} | {"opened_members": 48, "trajectory_shortfalls": 2, "model_input_image_fields": 0} | [] |
