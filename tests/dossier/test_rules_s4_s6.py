"""Task 2.4: rules S4, S5 and S6 through the models."""

from __future__ import annotations

import pytest

from annotation_autopsy.report.constructed_samples import with_changes, without
from annotation_autopsy.report.dossier_format import OUTCOMES
from tests.support.dossier_tools import codes, error_codes, run, valid

# ---------------------------------------------------------------- S4


def test_S4_rejects_missing_required_field() -> None:  # I06
    result = run(without(valid(), ["system_assessment", "provisional_outcome"]))
    assert codes(result) == ["S4"]
    issue = result.issues[0]
    assert issue.plain_path == "system_assessment, provisional_outcome" and issue.error_view == "E4"
    assert "missing" in issue.message and "four outcomes" in issue.message


def test_S4_rejects_wrong_type() -> None:
    result = run(with_changes(valid(), ["case", "task_id"], 7))
    assert codes(result) == ["S4"] and "wrong type" in result.issues[0].message


def test_S4_rejects_outcome_not_one_of_the_four() -> None:  # I07
    result = run(with_changes(valid(), ["system_assessment", "provisional_outcome"], "rejected"))
    assert codes(result) == ["S4"] and "value not allowed" in result.issues[0].message


def test_S4_rejects_action_not_in_the_five() -> None:  # I23
    result = run(with_changes(valid(), ["system_assessment", "recommended_human_action", "action"], "reject_annotation"))
    assert codes(result) == ["S4"] and result.issues[0].plain_path == "system_assessment, recommended_human_action, action"


def test_S4_rejects_decision_class_outside_the_three() -> None:
    assert codes(run(with_changes(valid(), ["reviewer_record", "decision_class"], "pending"))) == ["S4"]


def test_S4_rejects_reason_category_outside_its_values() -> None:
    assert codes(run(with_changes(valid(), ["reviewer_record", "reason_category"], "sometimes"))) == ["S4"]


def test_S4_rejects_card_type_or_availability_outside_enumeration() -> None:
    assert "S4" in codes(run(with_changes(valid(), ["evidence_cards", 0, "card_type"], "unknown_card")))
    result = run(with_changes(valid(), ["evidence_cards", 1, "availability"], "half"))
    assert codes(result) == ["S4"] and result.issues[0].plain_path == "evidence_cards, item 2, availability"


def test_S4_rejects_part_code_not_valid_for_the_card_type() -> None:
    result = run(with_changes(valid(), ["evidence_cards", 0, "findings", 0, "part"], "short_duration"))
    assert codes(result) == ["S4"] and "not a part of the guideline evidence card" in result.issues[0].message


def test_S4_accepts_all_four_outcomes() -> None:
    for outcome in OUTCOMES:
        result = run(with_changes(valid(), ["system_assessment", "provisional_outcome"], outcome))
        assert "S4" not in codes(result), outcome


# ---------------------------------------------------------------- S5


def test_S5_rejects_identifier_over_128_characters() -> None:
    assert codes(run(with_changes(valid(), ["dossier_id"], "A" * 129))) == ["S5"]
    assert "S5" not in codes(run(with_changes(valid(), ["dossier_id"], "A" * 128)))


def test_S5_rejects_identifier_pattern_violation() -> None:
    for bad in ("has space", "semi;colon", "slash/inside", ""):
        assert codes(run(with_changes(valid(), ["case", "task_id"], bad))) == ["S5"], bad


def test_S5_rejects_free_text_over_20000_characters() -> None:
    result = run(with_changes(valid(), ["system_assessment", "outcome_summary"], "x" * 20_001))
    assert codes(result) == ["S5"] and "20000" in result.issues[0].message
    assert "S5" not in codes(run(with_changes(valid(), ["system_assessment", "outcome_summary"], "x" * 20_000)))


def test_S5_rejects_line_start_below_1_and_line_end_below_start() -> None:
    clause = ["evidence_cards", 0, "detail", "clauses", 0]
    assert codes(run(with_changes(valid(), [*clause, "line_start"], 0))) == ["S5"]
    result = run(with_changes(valid(), [*clause, "line_end"], 1))
    assert codes(result) == ["S5"] and "line_end" in result.issues[0].message


@pytest.mark.parametrize(
    "path",
    [
        ["evidence_cards", 1, "detail", "peer", "rater_count"],
        ["evidence_cards", 1, "detail", "peer", "compared"],
        ["evidence_cards", 1, "detail", "expert", "expert_label_count"],
        ["evidence_cards", 2, "detail", "reference", "record_count"],
        ["evidence_cards", 0, "detail", "clauses", 0, "line_start"],
    ],
)
def test_S5_rejects_count_fields_below_their_minimum(path: list[str | int]) -> None:
    assert "S5" in codes(run(with_changes(valid(), path, 0)))


def test_S5_rejects_ambiguous_match_count_below_2() -> None:
    assert codes(run(with_changes(valid(), ["reviewer_record", "ambiguous_match_count"], 1))) == ["S5"]


def test_S5_rejects_text_sha256_that_is_not_64_hex() -> None:
    path = ["evidence_cards", 0, "detail", "clauses", 0, "text_sha256"]
    for bad in ("abc", "g" * 64, "a" * 63, "a" * 65):
        assert codes(run(with_changes(valid(), path, bad))) == ["S5"], bad


# ---------------------------------------------------------------- S6


def test_S6_rejects_impossible_date() -> None:  # I18
    result = run(with_changes(valid(), ["generated_at"], "2026-13-40T00:00:00Z"))
    assert codes(result) == ["S6"] and "real UTC date" in result.issues[0].message


def test_S6_rejects_timestamp_without_Z() -> None:
    assert codes(run(with_changes(valid(), ["generated_at"], "2026-01-15T10:00:00"))) == ["S6"]


def test_S6_rejects_non_utc_offset() -> None:
    assert codes(run(with_changes(valid(), ["generated_at"], "2026-01-15T10:00:00+02:00"))) == ["S6"]


def test_S6_accepts_whole_second_utc() -> None:
    assert error_codes(run(with_changes(valid(), ["generated_at"], "2026-02-28T23:59:59Z"))) == []


def test_S6_rejects_timestamps_in_nested_fields() -> None:
    assert codes(run(with_changes(valid(), ["reviewer_record", "reviewed_at"], "yesterday"))) == ["S6"]
    assert codes(run(with_changes(valid(), ["case", "submission", "submitted_at"], "2026-02-30T00:00:00Z"))) == ["S6"]
