# Implementation Plan: app-results (Stage 11)

## Overview

The plan builds the source loaders first, then the three pages shown in the demonstration video (rubric, engine dev, watch report), then the theme, the held-out page, the outcome and feedback flow, and finally the journeys and close. Pages are built on constructed fixtures and connected to real results through the App configuration; a page with no real source shows the Pending_State.

Rules for every task:
- No network use in any task except the one optional, separately approved step in task 10. No model, engine or scorer run. Constructed fixtures only in tests.
- Tasks that run `git commit` ask the user first. Never create or change anything under `src/annotation_autopsy/engine`, `src/annotation_autopsy/evaluation`, `src/annotation_autopsy/watch`, `.kiro/specs/investigation-engine` or `.kiro/specs/annotator-watch-report`.
- Never open, list or read the held-out folder in a test; the Heldout_Page reads it only at run time from the configured path.

- [x] 1. Sources and configuration
  - `ResultsConfig`, `results_config_from_env`, `SourceState`, `load_json_checked`, `sha256_file`.
  - Files: `src/annotation_autopsy/app/results/__init__.py`, `app/results/sources.py`, `app/web/config.py`, `tests/app/results/test_sources.py`.
  - Tests: `test_absent_file_is_pending`, `test_invalid_file_is_error_without_content`, `test_invalid_beats_missing_in_any_loader_order`, `test_all_failed_checks_are_listed`, `test_demo_config_has_no_results_folders`.
  - _Requirements: 2.1 to 2.5, 4.10_

- [x] 2. Rubric page
  - Loader, view model, route and template; lock SHA-256 check.
  - Files: `app/results/rubric.py`, `app/web/routes_results.py`, `app/web/templates/results_rubric.html`, `app/web/templates/results_macros.html`, `tests/app/results/test_rubric_page.py`, fixtures.
  - Tests: `test_minor_or_major_and_exact_severity_are_separate`, `test_lock_mismatch_is_error`, `test_a2_counts_and_timing_note_are_shown`, `test_no_ai_detection_statement_is_shown`, `test_pending_without_comparison`.
  - _Requirements: 6.1 to 6.4, 2.6_

- [x] 3. Engine dev page
  - Loader for metrics, Run_Records, per-case records and dossiers; consistency checks; case table; Judgement view with highlighted spans.
  - Files: `app/results/engine_dev.py`, `app/web/routes_results.py`, `app/web/templates/results_engine_dev.html`, `results_engine_case.html`, `tests/app/results/test_engine_dev_page.py`, fixtures.
  - Tests: `test_case_route_uses_the_index_and_refuses_traversal`, `test_unknown_case_is_not_found`, `test_hostile_dossier_text_is_escaped`, `test_mismatched_span_is_listed_unmatched`, `test_failed_configuration_hides_all_its_figures`, `test_incomplete_run_record_is_error`, `test_hash_mismatch_is_error`, `test_figures_are_copied_with_denominators`, `test_judgement_view_shows_rules_quotes_and_spans`, `test_engine_failure_shows_failed_checks_not_an_outcome`, `test_no_rater_or_worker_id_rendered`, `test_pending_without_metrics`.
  - _Requirements: 5.1 to 5.7, 2.3, 2.6_

- [x] 4. Watch report page
  - Loader through the Stage 6 published schemas and manifest hashes; signal panels; coverage; constructed panel; limitation statement.
  - Depends on: Stage 6 task 11 (handoff). Until then the page is built and tested on fixtures that follow the Stage 6 design and shows the Pending_State in the app.
  - Files: `app/results/watch.py`, `app/web/templates/results_watch.html`, `tests/app/results/test_watch_page.py`, fixtures.
  - Tests: `test_only_manifest_listed_files_are_read`, `test_constructed_provenance_required`, `test_constructed_ref_linked_to_simulated_annotator_is_error`, `test_manifest_hash_mismatch_is_error`, `test_each_signal_has_a_text_label`, `test_unavailable_and_expected_states_stay_visible`, `test_missing_signal_is_never_a_conclusion`, `test_real_cohorts_aggregate_only`, `test_constructed_examples_labelled_and_unlinked`, `test_limitation_statement_exact`.
  - _Requirements: 3.1 to 3.6_

- [x] 5. Theme and mascot
  - Dark lab theme, stitched-seam panels, green evidence accents, re-tuned outcome colours, original ghost SVG; contrast tests extended.
  - Files: `app/web/static/theme.css`, `app/web/static/ghost.svg`, `app/web/templates/base.html`, `tests/app/test_contrast.py` (extend), `.kiro/specs/investigation-app/accessibility-checklist.md` (extend).
  - Tests: `test_theme_text_and_states_meet_4_5_to_1`, `test_mascot_only_in_empty_loading_and_pending`, `test_mascot_has_alt_text`, `test_no_brand_artwork_in_static_files`.
  - _Requirements: 8.1 to 8.5_

- [x] 6. Checkpoint: the three video pages on real results
  - The user approves the exact source paths in chat before they are set. The step only reads existing results: it runs no engine, scorer or model, opens no held-out case content and changes or regenerates no source file. Open each page with the user and record the state shown.
  - Files: none.
  - _Requirements: 2.1 to 2.6_

- [x] 7. Held-out page
  - Files: `app/results/heldout.py`, `app/web/templates/results_heldout.html`, `tests/app/results/test_heldout_page.py`, fixtures.
  - Tests: `test_pending_until_metrics_exist`, `test_requires_engine_v1_commit_and_complete_records`, `test_no_case_id_in_output` (property), `test_groups_under_five_marked`.
  - _Requirements: 7.1 to 7.4_

- [x] 8. Outcome form, feedback, rule review and Protected_Store
  - Files: `app/results/feedback.py`, `app/web/templates/results_outcome_form.html`, `results_feedback.html`, `results_rule_review.html`, `scripts/feedback_cleanup.py`, `tests/app/results/test_feedback.py`.
  - Tests: `test_csrf_required`, `test_repeat_submission_key_writes_nothing`, `test_concurrent_submission_for_a_case_is_refused`, `test_references_checked_against_the_report`, `test_partial_write_is_reported_and_completed_on_resubmission`, `test_store_with_link_or_inside_repo_is_refused`, `test_posix_mode_checked`, `test_access_log_failure_shows_and_exports_nothing`, `test_cleanup_needs_confirm`, `test_cleanup_started_record_failure_removes_nothing`, `test_interrupted_cleanup_is_completed_by_the_next_run`, `test_lock_released_after_success_and_failure`, `test_lock_released_only_with_own_token`, `test_submission_aborts_after_the_hard_limit`, `test_live_holder_lock_is_never_taken_over`, `test_other_host_lock_is_never_taken_over`, `test_missing_rule_folder_is_unavailable_and_unsafe_or_invalid_is_error_before_the_loader`, `test_stale_lock_takeover_is_atomic_and_logged`, `test_access_logged_before_each_rule_record_type_is_shown`, `test_loader_not_called_when_store_check_or_log_fails`, `test_rule_changes_and_declines_folders_required`, `test_missing_rule_record_folders_are_unavailable_not_zero`, `test_loader_failure_is_error`, `test_approved_not_approved_and_proposed_shown_apart`, `test_reversals_grouped_by_their_change`, `test_rule_use_is_unavailable_and_never_from_feedback_or_proposals`, `test_outcome_records_validated_and_append_only`, `test_reason_required_and_final_never_overwritten`, `test_feedback_box_only_for_concern_not_supported`, `test_feedback_page_shows_no_names`, `test_access_log_per_read_and_export`, `test_store_missing_or_in_repo_refuses_writes`, `test_retention_cleanup_logs_removals`, `test_rule_review_groups_by_signal_project_task_type`.
  - _Requirements: 4.1 to 4.11_

- [x] 8a. Home page, two sections and the constructed timeline
  - Home page with two product cards, `/autopsy` and `/watch` landing pages with their own navigation, the constructed timeline page and alert cards on the watch report page.
  - Files: `app/web/routes_results.py`, `app/web/templates/home.html`, `section_autopsy.html`, `section_watch.html`, `results_timeline.html`, `results_watch.html`, `app/web/static/theme.css`, `app/web/__init__.py`, `tests/app/results/test_home_and_sections.py`, `tests/app/test_stylesheet.py` (the card-transition exception).
  - Tests: `test_home_has_two_product_cards_linking_to_their_sections`, `test_cards_are_keyboard_links_with_original_drawings`, `test_card_focus_keeps_visible_focus_ring`, `test_card_transition_only_under_reduced_motion_no_preference`, `test_mascot_float_only_under_reduced_motion_no_preference_within_limits` (at most 6 px peak to peak, cycle at least 3 s, transform only), `test_stylesheets_reject_any_other_animation_or_transition` (all files under `static/`, shorthand and longhand), `test_existing_import_select_dossier_flow_unchanged`, `test_section_navigation_stays_within_its_section_and_links_home`, `test_every_results_page_reachable_from_home_in_two_steps`, `test_timeline_lists_constructed_events_in_time_order`, `test_timeline_renders_kind_time_and_task_expectation`, `test_timeline_is_labelled_constructed_and_shows_no_url_title_domain_or_clipboard`, `test_timeline_has_no_flag_or_annotator_reference_and_no_link_to_flags`, `test_alert_cards_list_evidence_supports_and_limits`, `test_alert_cards_offer_all_four_stage6_outcomes`, `test_alert_actions_open_outcome_form_preselected_without_submitting`, `test_unknown_preselection_is_ignored` (no outcome preselected), `test_outcome_link_get_writes_nothing_to_protected_store`, `test_final_outcome_not_overwritten_from_alert_action_only_corrected`, `test_proposed_text_hidden_and_approved_text_rendered`, `test_no_video_watch_signal_is_shown`.
  - _Requirements: 10.1 to 10.5, 11.1 to 11.5_

- [x] 9. Navigation, boundaries and journeys
  - Navigation links; import-boundary scan; journeys for every new page in each state with sockets blocked.
  - Files: `app/web/templates/base.html`, `tests/app/test_boundaries.py` (extend), `tests/app/results/test_results_journeys.py`.
  - Tests: `test_results_import_no_engine_evaluation_gold_provider_or_detector`, `test_opening_a_results_page_writes_nothing`, `test_journey_each_results_page_pending_error_loaded`.
  - _Requirements: 1.1 to 1.5, 9.2_

- [ ] 10. Close investigation-app task 9 and the Stage 6 handoff
  - Offline: run the full suite and the hook timings of investigation-app 9.6. Tick 9.6 and task 9 only for work that is done and tested; change no other checkbox.
  - Optional, network: `python scripts/make_lock.py verify` checks the lock file against the package index, so it needs the network. It runs only after the user's separate explicit yes in chat, and the offline close does not depend on it; if it is not approved, 9.6 records it as not run.
  - Record the Stage 6 items consumed and not implemented in the design.
  - Files: `.kiro/specs/investigation-app/tasks.md`, `.kiro/specs/app-results/design.md`.
  - _Requirements: 9.1, 9.3, 9.4_

- [x] 11. Published development summary in `--demo`
  - New loader and template first, then the shared files: `ResultsConfig.engine_dev_published_summary`, `scripts/run_app.py`, `messages.py` (proposed entries), `routes_results.py`, `layout.py`, `results_engine_dev.html`.
  - Files: `app/results/engine_dev_summary.py`, `app/web/templates/results_engine_dev_summary.html`, `app/results/config.py`, `scripts/run_app.py`, `app/results/messages.py`, `app/web/routes_results.py`, `app/web/layout.py`, `app/web/templates/results_engine_dev.html`, `tests/app/results/test_engine_dev_summary.py`, `tests/app/test_run_app_script.py` (extend).
  - Tests: `test_every_figure_shown_equals_the_recorded_value`, `test_route_is_not_found_without_the_setting`, `test_no_case_run_id_or_hash_on_the_page`, `test_page_does_not_need_record_folders`, `test_pending_and_error_states`, `test_unapproved_wording_hides_page_and_link`, `test_full_page_unchanged_with_setting_off`, `test_demo_build_config_sets_the_setting`.
  - _Requirements: 12.1 to 12.9_
- [x] 12. Back link to the section page
  - Files: `app/web/layout.py`, `app/web/templates/base.html`, `app/results/messages.py`, `tests/app/test_back_link.py`, `tests/app/test_a11y_screens.py` (extend).
  - Tests: `test_back_link_on_every_in_section_page`, `test_no_back_link_on_home_and_section_pages`, `test_back_link_is_a_plain_keyboard_link`, `test_back_link_hidden_while_wording_is_proposed`.
  - _Requirements: 13.1 to 13.5_