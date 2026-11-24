"""Task 1.2: constants, enumerations and version handling of the dossier format (design 5.2 to 5.6)."""

from __future__ import annotations

import pytest

from annotation_autopsy.report import dossier_format as f


def test_format_id_and_first_version() -> None:
    assert f.FORMAT_ID == "annotation-autopsy-dossier"
    assert f.FIRST_VERSION == "1.0"
    assert f.SUPPORTED_MAJORS == ("1",)
    assert f.APP_MINOR == 0


def test_outcomes_are_exactly_the_four_product_labels() -> None:
    assert f.OUTCOMES == ("supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence")


def test_card_types_are_the_three_in_display_order() -> None:
    assert f.CARD_TYPES == ("guideline", "peer_expert_reference", "timing_anomaly")


def test_recommended_actions_are_exactly_the_five() -> None:
    assert f.RECOMMENDED_ACTIONS == (
        "check_guideline_clause",
        "request_more_evidence",
        "discuss_with_reviewer",
        "refer_for_second_review",
        "no_further_action",
    )


def test_decision_classes_are_exactly_three() -> None:
    assert f.DECISION_CLASSES == ("accepted", "rejected", "disputed")


def test_reason_categories_are_the_two_values_and_null() -> None:
    assert f.REASON_CATEGORIES == ("time_related", "not_time_related")


def test_reason_codes_match_design_table_5_6() -> None:
    assert set(f.REASON_CODES) == {
        "qc_sidecar_missing",
        "qc_join_ambiguous",
        "qc_no_matching_record",
        "timing_data_unavailable",
        "timing_single_submission",
        "timing_no_reference_data",
        "guideline_version_not_found",
        "guideline_manifest_missing",
        "guideline_no_applicable_clause",
        "peer_expert_no_data",
        "peer_expert_benchmark_not_relevant",
        "peer_data_missing",
        "expert_data_missing",
    }
    assert len(f.REASON_CODES) == len(set(f.REASON_CODES))
    assert "decision_value_unmapped" not in f.REASON_CODES
    assert "timing_elapsed_notice" not in f.REASON_CODES


def test_reason_code_contexts_match_design() -> None:
    assert f.REVIEWER_REASON_CODES == {
        "unavailable": ("qc_sidecar_missing", "qc_no_matching_record"),
        "ambiguous": ("qc_join_ambiguous",),
    }
    assert set(f.REASON_CODE_PARTS) == set(f.REASON_CODES) - {"qc_sidecar_missing", "qc_join_ambiguous", "qc_no_matching_record"}
    assert f.REASON_CODE_PARTS["timing_single_submission"] == ("timing_variation", "submission_intervals", "unusual_gaps")
    assert "short_duration" not in f.REASON_CODE_PARTS["timing_single_submission"]
    assert f.REASON_CODE_PARTS["peer_data_missing"] == ("peer_reference",)
    assert f.REASON_CODE_PARTS["expert_data_missing"] == ("expert_reference",)
    assert f.REASON_CODE_PARTS["guideline_no_applicable_clause"] == ("applicable_clauses",)


def test_part_codes_per_card_type() -> None:
    assert f.PART_CODES == {
        "guideline": ("guideline_version", "applicable_clauses"),
        "peer_expert_reference": ("peer_reference", "expert_reference"),
        "timing_anomaly": ("short_duration", "timing_variation", "submission_intervals", "unusual_gaps"),
    }


def test_literal_types_carry_the_same_values_as_the_tuples() -> None:
    from typing import get_args

    assert get_args(f.Outcome) == f.OUTCOMES
    assert get_args(f.Action) == f.RECOMMENDED_ACTIONS
    assert get_args(f.ReasonCode) == f.REASON_CODES
    assert get_args(f.DecisionClass) == f.DECISION_CLASSES
    assert get_args(f.ReasonCategory) == f.REASON_CATEGORIES
    assert get_args(f.Availability) == f.AVAILABILITY_VALUES
    assert get_args(f.Direction) == f.DIRECTIONS
    assert get_args(f.ClauseRole) == f.CLAUSE_ROLES


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1.0", (1, 0)), ("1.12", (1, 12)), ("10.3", (10, 3)), ("1", None), ("1.x", None), ("1.0.0", None), ("", None), (1.0, None), (None, None), ("v1.0", None), (" 1.0", None)],
)
def test_parse_version_accepts_1_0_and_rejects_1_x_1_and_numeric(value: object, expected: tuple[int, int] | None) -> None:
    assert f.parse_format_version(value) == expected


def test_classify_version_missing() -> None:
    assert f.classify_version(None) == "missing"


@pytest.mark.parametrize("value", ["1", "1.x", 1.0, "", "1.0.0", 3])
def test_classify_version_malformed(value: object) -> None:
    assert f.classify_version(value) == "malformed"


@pytest.mark.parametrize("value", ["2.0", "0.9", "10.0"])
def test_classify_version_unsupported_major(value: str) -> None:
    assert f.classify_version(value) == "unsupported_major"


def test_classify_version_newer_minor() -> None:
    assert f.classify_version("1.1") == "newer_minor"
    assert f.classify_version("1.5", app_minor=4) == "newer_minor"


def test_classify_version_equal_and_older_minor() -> None:
    assert f.classify_version("1.0") == "ok"
    assert f.classify_version("1.2", app_minor=3) == "ok"
    assert f.classify_version("1.3", app_minor=3) == "ok"
