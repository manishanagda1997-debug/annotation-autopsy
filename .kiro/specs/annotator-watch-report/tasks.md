# Implementation Plan: annotator-watch-report

## Overview

Stage 6 verifies frozen inputs, creates pseudonymous flags from the simulated Stage 5 evaluation cohort, records aggregate-only coverage for real datasets, and defines separate outcome and evidence-feedback records for Stage 11. Focus, service and paste examples use constructed data. The Stage 6 command runs offline and writes generated output only to results/watch_report/.

## Cross-cutting rules

- Keep Stage 4, Stage 5, app and steering sources read-only, except the separately approved structure.md additions in task 2.
- Do not read credentials or the held-out folder. Do not use a network connection or add a dependency.
- Keep person identifiers and source evidence out of logs and committed fixtures. Use synthetic identities and QC names in every fixture.
- Keep detector flags, task events, model-match evidence, outcomes and evidence feedback separate.
- Do not derive individual results from aggregate data. Missing or unavailable evidence never becomes a no-flag conclusion.
- Keep all generated files inside the Stage 6 paths listed in this plan.
- A revised item shown for approval requires fresh approval.

## Dependency overview

| Task | Depends on |
|---|---|
| 1 Spec approval | None |
| 2 Structure approval | 1 |
| 3 Formats and input verification | 2 |
| 4 Pattern flags and coverage | 3 |
| 5 Checkpoint after task 4 | 4 |
| 6 Model-match threshold | 3 |
| 7 Focus, service, paste and task switches | 3 |
| 8 Outcomes, feedback and rule proposals | 3 |
| 9 Report generation and privacy boundaries | 4, 6, 7, 8 |
| 10 Checkpoint after task 9 | 9 |
| 11 Stage 11 handoff | 10 |

## Tasks

- [x] 1. Stage 6 specification approval
  - Manisha Nagda approves requirements.md, design.md and tasks.md before implementation begins.
  - Approval: Manisha Nagda approves this exact three-file specification set.
  - Files: .kiro/specs/annotator-watch-report/requirements.md, .kiro/specs/annotator-watch-report/design.md, .kiro/specs/annotator-watch-report/tasks.md.
  - Tests: none.
  - _Requirements: 1.1 to 17.2_

- [x] 2. Structure file approval gate
  - Prepare exact additions for .kiro/steering/structure.md: .kiro/specs/annotator-watch-report/, src/annotation_autopsy/watch/, scripts/watch_*.py, tests/watch/, tests/fixtures/watch_*.py and results/watch_report/.
  - Approval: Manisha Nagda approves the exact proposed lines before structure.md changes.
  - Files: .kiro/steering/structure.md only after approval.
  - Tests: test_stage6_structure_entries_match_approved_lines.
  - _Requirements: 16.3_

- [x] 3. Versioned record models and Stage 5 input verification
  - Create strict version 1.0 models for reports, flags, dataset coverage, task switches, constructed observations, model-match inputs, outcomes, feedback, rule proposals, rule changes, rule declines, rule reversals, activation records, release evidence and access logs.
  - Verify the Stage 5 freeze record, evaluation-record chain, rules and prediction source. Reject invalid sources before output.
  - Keep all input sources read-only.
  - Files: src/annotation_autopsy/watch/formats.py, src/annotation_autopsy/watch/input.py, tests/watch/test_formats.py, tests/watch/test_input.py, tests/fixtures/watch_stage5.py.
  - Tests: test_watch_schemas_match_design, test_unknown_and_missing_fields_are_rejected, test_release_evidence_schema_covers_every_required_field, test_activation_references_release_evidence, test_freeze_hash_mismatch_refuses_input, test_evaluation_chain_mismatch_refuses_input, test_prediction_rows_are_simulated_summaries, test_input_reader_does_not_write_sources, test_invalid_input_error_does_not_echo_values, test_property_unknown_fields_are_rejected.
  - _Requirements: 2.1 to 2.5, 13.1 to 13.5, 14.1 to 14.6, 15.1_

- [x] 4. Pattern flags and aggregate coverage
  - Hash simulated source identities and create a separate flag for each Stage 5 firing row.
  - Whitelist numeric metrics. Omit free-form reasons, W2 frame details and source identifiers.
  - Map real results to aggregate-only coverage. Mark PrivacyAlign individual coverage unavailable.
  - Files: src/annotation_autopsy/watch/identity.py, src/annotation_autopsy/watch/patterns.py, src/annotation_autopsy/watch/coverage.py, src/annotation_autopsy/watch/messages.py, tests/watch/test_identity.py, tests/watch/test_patterns.py, tests/watch/test_coverage.py, tests/fixtures/watch_pattern_rows.py, tests/fixtures/watch_aggregate_results.py.
  - Tests: test_person_refs_use_hmac_sha256_with_secret_salt_key, test_no_salt_value_in_repository_code_or_committed_files, test_hmac_message_uses_domain_salt_version_and_trimmed_identifier, test_reference_matches_hmac_sha256_expected_value, test_salt_rotation_creates_new_reference_set, test_source_ids_never_enter_output, test_each_firing_row_creates_one_flag, test_nonfiring_and_insufficient_states_stay_distinct, test_pattern_metrics_follow_allowlist, test_reason_and_frame_text_never_enter_output, test_real_coverage_has_no_person_ref, test_privacyalign_has_no_individual_record, test_coverage_figures_match_committed_stage5_sources, test_aggregate_only_adds_no_individual_record_or_breakdown, test_disclosure_boundary_review_reopens_after_source_level_or_frequency_change, test_firing_rate_is_not_detection_or_false_flag_rate, test_property_person_refs_are_domain_separated_and_keyed, test_property_missing_signals_never_become_no_flag.
  - _Requirements: 1.1 to 1.4, 3.1 to 3.5, 4.1 to 4.7, 12.1 to 12.10_

- [x] 5. Checkpoint after task 4
  - Run the full test suite with python -m pytest after tasks 1 to 4.
  - Record the result and stop on failure before task 6.
  - Files: none.
  - Tests: full suite.
  - _Requirements: 2.1 to 4.7, 14.1 to 14.6, 16.1 to 16.5_

- [x] 6. Adjusted model-match threshold
  - Validate an approved per-annotator score input without deriving scores from Stage 4 aggregates.
  - Enforce the 15-task, 3-other-annotators-per-task and 20-comparator minimums. Compute nearest-rank 95th percentile and use a strict greater-than comparison.
  - Mark the current Stage 4 results unavailable.
  - Files: src/annotation_autopsy/watch/model_match.py, tests/watch/test_model_match.py, tests/fixtures/watch_model_match.py.
  - Tests: test_nearest_rank_95_uses_ceiling_index, test_equal_to_threshold_does_not_fire, test_all_minimums_are_required, test_cohort_and_hash_groups_do_not_mix, test_current_stage4_input_is_unavailable, test_model_match_does_not_claim_ai_use.
  - _Requirements: 5.1 to 5.7, 9.3_

- [x] 7. Focus, service, paste and task switches
  - Validate constructed events only. Merge simultaneous focus signals and preserve incomplete intervals.
  - Validate weekly AI-service list versions and hashes. Keep events free of domains, URLs and clipboard text.
  - Apply each task switch only to the evidence it covers, keep expected evidence visible.
  - Files: src/annotation_autopsy/watch/observations.py, tests/watch/test_observations.py, tests/fixtures/watch_observations.py.
  - Tests: test_focus_mode_off_by_default_and_has_separate_activation_record, test_ai_tool_mode_off_by_default_and_has_separate_activation_record, test_simultaneous_focus_signals_merge, test_focus_uses_monotonic_duration, test_termination_marks_interval_incomplete, test_service_event_requires_list_hash, test_service_event_has_no_domain_or_url, test_paste_event_has_no_content, test_paste_length_change_uses_before_and_after_counts, test_constructed_observations_are_separate_and_unlinked, test_manifest_lists_constructed_observation_provenance, test_switch_marks_only_covered_evidence, test_expected_event_remains_visible, test_missing_switch_stays_unknown, test_worker_level_pattern_and_model_match_expectation_stays_unavailable, test_events_never_join_into_a_conclusion.
  - _Requirements: 6.1 to 6.7, 7.1 to 7.6, 8.1 to 8.8, 9.1 to 9.6_

- [x] 8. Flag outcomes, evidence feedback and rule proposals
  - Record the four flag outcomes with role, HMAC-SHA-256 identity reference and time.
  - Record evidence-item feedback with a stable investigation_case_ref and evidence_ref, an optional flag_ref, one of four cases, an allowed reason category, an optional note and synthetic QC member identity/name in a separate record.
  - Open a rule-change proposal only after five distinct cases from at least two QC member references for the same signal and proposed scope. Require a different person to approve it.
  - Validate the decision lifecycle (rule-change and rule-decline records, derived status, copied fields) and reversals (existing change, at most once, inherited grouping); provide `load_rule_records(root)` for Stage 11.
  - Keep all fixture QC names and identities synthetic.
  - Files: src/annotation_autopsy/watch/review.py, tests/watch/test_review.py, tests/fixtures/watch_review.py.
  - Added tests: test_status_derived_from_change_or_decline, test_two_decisions_for_one_proposal_are_invalid, test_change_copied_fields_must_match_proposal, test_change_refused_when_approver_is_proposer, test_reversal_must_reference_existing_change, test_change_reversed_at_most_once, test_reversal_inherits_signal_project_task_type, test_load_rule_records_fails_closed_without_content.
  - Tests: test_new_flag_has_no_automatic_outcome, test_any_outcome_is_allowed_from_awaiting, test_each_final_outcome_is_allowed_from_under_investigation, test_final_outcomes_cannot_be_overwritten, test_correction_requires_new_linked_record_and_written_reason, test_correction_can_record_any_supported_outcome, test_correction_must_reference_latest_valid_outcome, test_all_direct_final_outcome_transitions_are_refused, test_every_outcome_keeps_role_identity_and_time, test_written_reason_required_for_three_final_outcomes, test_written_reason_optional_for_under_investigation, test_concern_not_supported_does_not_mean_ai_was_never_used, test_each_feedback_case_and_reason_category, test_feedback_is_per_evidence_item, test_feedback_references_case_and_evidence_with_optional_flag, test_feedback_requires_concern_not_supported_case_outcome, test_qc_name_stays_in_separate_record, test_five_distinct_cases_and_two_qc_members_open_proposal, test_five_feedback_records_from_two_cases_do_not_open_proposal, test_multiple_evidence_items_in_one_case_count_once, test_multiple_feedback_records_from_one_qc_member_count_once, test_two_qc_members_on_one_case_count_one_case, test_proposal_support_uses_same_signal_and_scope, test_proposal_threshold_does_not_approve_change, test_approver_differs_from_proposer, test_feedback_never_changes_rules_automatically, test_fixture_qc_names_are_synthetic, test_rule_proposal_carries_required_fields_and_change_kinds, test_validator_refuses_self_approval, test_validator_refuses_missing_or_incomplete_simulated_or_fresh_results, test_validator_checks_result_entries_without_running_checks, test_reversal_is_a_new_linked_record, test_rule_usage_counts_cover_signals_exceptions_adjustments, test_property_invalid_review_transitions_are_rejected.
  - _Requirements: 10.1 to 10.8, 11.1 to 11.18, 12.1 to 12.10_

- [x] 9. Report generation and privacy boundaries
  - Generate the versioned report, flag-only readable summary, manifest and constructed observation file from verified simulation inputs and aggregate coverage.
  - Include the exact limitation statement. Keep model-match unavailable for current Stage 4 inputs.
  - Write outputs atomically under results/watch_report/ and reject unsafe or incomplete records without partial output.
  - Files: src/annotation_autopsy/watch/report.py, scripts/watch_report.py, results/watch_report/constructed_observations.json, tests/watch/test_report.py, tests/watch/test_watch_report_script.py, tests/watch/test_boundaries.py, tests/watch/test_copy_and_contracts.py.
  - Salt handling: `--salt-file` outside the repository or `WATCH_REPORT_SALT` supplied to the generator's process; refuse without a salt of at least 32 characters; the salt never appears in output, logs or errors.
  - Added tests: test_generator_refuses_without_a_salt_and_writes_nothing, test_generator_refuses_a_short_salt, test_salt_file_inside_the_repository_is_refused, test_salt_from_environment_variable_is_accepted, test_salt_value_never_appears_in_output_logs_or_errors, test_report_is_identical_apart_from_references_for_two_salts (two runs with two made-up salts and a fixed clock; every HMAC-derived reference field at any nesting depth in every generated file replaced by its position; all remaining content, numbers and order compared and the test fails on any difference; only the manifest's generated-file hashes excluded), test_entry_order_does_not_depend_on_the_salt, test_annotator_entries_ordered_by_first_flag_source_row.
  - Tests: test_report_contains_only_flagged_simulated_annotators, test_real_cohorts_remain_aggregate_only, test_coverage_has_no_group_or_demographic_breakdown, test_coverage_figures_match_committed_stage5_sources, test_constructed_observations_are_separate_and_unlinked, test_manifest_lists_constructed_observation_provenance, test_model_match_is_unavailable, test_limitation_text_matches_exactly, test_serialization_is_deterministic, test_manifest_hashes_outputs, test_failed_generation_writes_no_report, test_command_runs_offline, test_outputs_stay_in_watch_report, test_no_credentials_network_demographics_or_heldout_access, test_no_dossier_or_decision_change, test_no_combined_score_or_ranking, test_property_report_serialization_is_deterministic, test_real_use_blocked_for_each_missing_release_evidence_field, test_notice_is_not_consent_or_lawful_basis, test_stage11_owns_access_logging_retention_and_cleanup, test_release_evidence_contains_retention_deletion_and_access_controls, test_four_secondary_uses_are_refused.
  - _Requirements: 1.1 to 1.4, 2.1 to 2.5, 4.6 to 4.7, 5.1 to 5.7, 8.6 to 8.8, 10.1 to 10.8, 12.1 to 12.10, 13.1 to 13.8, 14.1 to 14.6, 15.1 to 15.4, 16.1 to 16.5, 17.1 to 17.2_

- [x] 10. Checkpoint after task 9
  - Run the full test suite with python -m pytest after tasks 1 to 9.
  - Record the result and stop on failure before Stage 11 handoff.
  - Files: none.
  - Tests: full suite.
  - _Requirements: 14.1 to 14.6, 16.1 to 16.5, 17.1 to 17.2_

- [x] 11. Stage 11 handoff
  - Publish validated schemas and the constructed report contract for Stage 11.
  - Keep watch records, evidence feedback, dossiers and decision files separate.
  - Stop before app pages or real-worker integration.
  - Handoff artefacts: src/annotation_autopsy/watch/formats.py (the published schema contract), src/annotation_autopsy/watch/review.py (`load_rule_records`), results/watch_report/watch_report.json, results/watch_report/readable_summary.md, results/watch_report/manifest.json and results/watch_report/constructed_observations.json.
  - Files: .kiro/specs/annotator-watch-report/requirements.md, .kiro/specs/annotator-watch-report/design.md, .kiro/specs/annotator-watch-report/tasks.md.
  - Tests: test_stage11_contract_matches_watch_schema, test_dossier_format_remains_1_0, test_rule_review_page_belongs_to_stage11_and_counts_rule_usage; test_rule_review_page_uses_signal_project_task_groups.
  - Approval: Manisha Nagda approves any later real-worker integration only after the per-customer and per-jurisdiction release gate is complete.
  - _Requirements: 11.13 to 11.14, 13.1 to 13.8, 14.1 to 14.6, 15.1 to 15.4, 17.1 to 17.2_
