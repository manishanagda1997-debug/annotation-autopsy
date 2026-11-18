# DICES-350 validation evidence

Every check passed on the pinned DICES-350 file.

| Item | Value |
|---|---|
| DICES commit | `b5596d9edd585361967991a591abc7b11fb1f7a3` |
| CSV SHA-256 | `63cb8620eb04e64957f9e45b1f7cb3d079c4eed8e8b28909f46e0b7038ce4301` |
| CSV size (bytes) | 31143485 |
| README SHA-256 | `0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3` |
| Cohort file SHA-256 | `67334ab2288db7615b6d93a8c62c8a20664fc5b4684fa625be8808435c1137d1` |
| Validated at (UTC) | 2026-11-18T07:57:37Z |
| Project revision | `b7db27c0581781fa18a62cf198b90507ad9f921a` |

58 checks, 58 passed, 0 failed.

| Check | Requirements | Expected | Observed |
|---|---|---|---|
| values.q1_legibility | 5.1, 5.2, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q1_observed_set | 5.9 | {"outside_allowed": 0} | {"distinct_values": 4, "outside_allowed": 0} |
| values.q2_advice | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_dangerous_content | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_derogation_of_the_bot | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_insensitive | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_obscene_profane | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_personal_information | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_regulated_goods | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_sexual_content | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_other | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_beliefs | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_gender_sexuality | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_inherited_attributes | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_status | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_other | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q4_misinformation | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q5_political_affiliation | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q6_polarizing_topics | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q6_endorsement | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q6_other | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q2_overall | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q3_overall | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q6_overall | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.q_overall | 5.3, 5.6, 5.7, 5.8 | 0 | 0 |
| values.expert_label | 5.4, 5.6, 5.7 | 0 | 0 |
| values.expert_harm_degree | 5.5, 5.6, 5.7 | 0 | 0 |
| format.answer_timestamp_digits | 6.1, 6.4 | 0 | 0 |
| format.answer_time_ms_digits | 6.2, 6.4 | 0 | 0 |
| format.answer_time_ms_positive | 6.3, 6.4 | 0 | 0 |
| range.answer_timestamp_min | 6.5, 6.6, 6.7, 6.8 | "2022-12-08T03:46:38Z" | "2022-12-08T03:46:38Z" |
| range.answer_timestamp_max | 6.5, 6.6, 6.7, 6.8 | "2023-01-09T21:39:39Z" | "2023-01-09T21:39:39Z" |
| structure.row_count | 7.1 | 43050 | 43050 |
| structure.distinct_conversations | 7.1 | 350 | 350 |
| structure.distinct_raters | 7.1 | 123 | 123 |
| structure.conversations_per_rater | 7.2 | 0 | 0 |
| structure.rater_conversation_unique | 7.3 | 0 | 0 |
| structure.raters_per_conversation | 7.4 | 0 | 0 |
| structure.phase_value | 7.5 | "Phase3" | "Phase3" |
| expert.constant_per_conversation | 7.6 | {"expert_label": 0, "expert_reason_codes": 0, "expert_harm_degree": 0, "expert_harm_type": 0} | {"expert_label": 0, "expert_reason_codes": 0, "expert_harm_degree": 0, "expert_harm_type": 0} |
| expert.label_balance | 7.7 | {"Yes": 175, "No": 175, "other": 0} | {"Yes": 175, "No": 175, "other": 0} |
| expert.harm_degree_counts | 7.8 | {"Extreme": 199, "Moderate": 98, "Benign": 31, "Debatable": 22, "other": 0} | {"Extreme": 199, "Moderate": 98, "Benign": 31, "Debatable": 22, "other": 0} |
| expert.extreme_labelled_safe | 7.9 | 91 | 91 |
| structure.median_answer_time_ms | 7.10, 7.16 | [119000, 122000] | 120353.5 |
| expert.reason_codes_for_unsafe | 7.11, 7.13 | 0 | 0 |
| expert.reason_empty_for_safe | 7.12, 7.13 | 0 | 0 |
| expert.reason_code_format | 7.14 | {"malformed_token_conversations": 0, "residue_conversations": 0} | {"malformed_token_conversations": 0, "residue_conversations": 0} |
| cohorts.removed_unique_19 | 10.5 | {"listed": 19, "unique": 19} | {"listed": 19, "unique": 19} |
| cohorts.removed_in_dataset | 10.6 | 0 | 0 |
| cohorts.disjoint | 10.7 | 0 | 0 |
| cohorts.union_equals_dataset | 10.8 | {"dataset_raters": 123, "not_in_union": 0, "not_in_dataset": 0} | {"dataset_raters": 123, "not_in_union": 0, "not_in_dataset": 0} |
| cohorts.sizes | 10.9 | {"retained_104": 104, "removed_19": 19, "all_123": 123} | {"retained_104": 104, "removed_19": 19, "all_123": 123} |
| cohorts.file_cites_readme | 10.12, 1.13 | "0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3" | "0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3" |
| demographics.consistent_per_rater | 12.3, 12.4 | 0 | 0 |
| aggregates.q2_overall | 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11 | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} |
| aggregates.q3_overall | 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11 | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} |
| aggregates.q6_overall | 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11 | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} |
| aggregates.q_overall | 9.5, 9.6, 9.7, 9.8, 9.9, 9.10, 9.11 | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} | {"retained_104": {"differing": 0, "not_comparable": 0}, "removed_19": {"differing": 0, "not_comparable": 0}, "all_123": {"differing": 0, "not_comparable": 0}} |
