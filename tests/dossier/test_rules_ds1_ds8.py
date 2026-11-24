"""Task 2.10: decision file rules DS1 to DS8."""

from __future__ import annotations

from typing import Any

import pytest

from annotation_autopsy.report.constructed_samples import minimal_decision, minimal_valid_dossier, serialise, with_changes, without
from annotation_autopsy.report.decision_validate import DecisionValidationResult, validate_decision_bytes

DOSSIER_BYTES = serialise(minimal_valid_dossier())


def good() -> dict[str, Any]:
    return minimal_decision(DOSSIER_BYTES)


def run(obj: dict[str, Any], **kwargs: Any) -> DecisionValidationResult:
    return validate_decision_bytes(serialise(obj), **kwargs)


def codes(result: DecisionValidationResult) -> list[str]:
    return [i.code for i in result.issues]


def test_a_valid_decision_file_has_no_issue() -> None:
    result = run(good())
    assert result.ok and result.issues == () and result.decision is not None and result.decision.decision == "uphold_reviewer_decision"


# ---------------------------------------------------------------- DS1


def test_DS1_rejects_invalid_utf8() -> None:
    result = validate_decision_bytes(b"\xff\xfe{")
    assert [i.code for i in result.issues] == ["DS1"] and result.issues[0].error_view == "E6" and result.decision is None


def test_DS1_rejects_invalid_json() -> None:
    assert [i.code for i in validate_decision_bytes(b"{not json").issues] == ["DS1"]


def test_DS1_rejects_file_over_256_KiB() -> None:
    result = validate_decision_bytes(b" " * (256 * 1024 + 1))
    assert [i.code for i in result.issues] == ["DS1"] and "larger than the limit" in result.issues[0].message


def test_DS1_rejects_json_that_is_not_an_object() -> None:
    assert [i.code for i in validate_decision_bytes(b"[1]").issues] == ["DS1"]


def test_DS1_accepts_valid_bytes() -> None:
    assert run(good()).ok


# ---------------------------------------------------------------- DS2


def test_DS2_rejects_wrong_format_id() -> None:
    result = run(with_changes(good(), ["format_id"], "annotation-autopsy-dossier"))
    assert codes(result) == ["DS2"] and result.issues[0].error_view == "E6"


def test_DS2_rejects_missing_format_id() -> None:
    assert codes(run(without(good(), ["format_id"]))) == ["DS2"]


# ---------------------------------------------------------------- DS3


def test_DS3_rejects_missing_version() -> None:
    assert codes(run(without(good(), ["decision_format_version"]))) == ["DS3"]


@pytest.mark.parametrize("value", ["1", "1.x", 1.0, "", "1.0.0"])
def test_DS3_rejects_malformed_version(value: object) -> None:
    assert codes(run(with_changes(good(), ["decision_format_version"], value))) == ["DS3"]


def test_DS3_rejects_unsupported_major() -> None:
    result = run(with_changes(good(), ["decision_format_version"], "2.0"))
    assert codes(result) == ["DS3"] and "2.0" in result.issues[0].message and "1.x" in result.issues[0].message


def test_DS3_accepts_1_0() -> None:
    assert "DS3" not in codes(run(good()))


# ---------------------------------------------------------------- DS4


def test_DS4_rejects_missing_required_field() -> None:
    result = run(without(good(), ["decision"]))
    assert codes(result) == ["DS4"] and result.issues[0].plain_path == "decision" and "four decisions" in result.issues[0].message


def test_DS4_rejects_wrong_type() -> None:
    assert codes(run(with_changes(good(), ["dossier_id"], 12))) == ["DS4"]


def test_DS4_rejects_decision_outside_the_four() -> None:  # D08
    result = run(with_changes(good(), ["decision"], "reject_annotation"))
    assert codes(result) == ["DS4"] and "value not allowed" in result.issues[0].message


def test_DS4_rejects_role_outside_the_four() -> None:
    assert codes(run(with_changes(good(), ["decided_by_role"], "auditor"))) == ["DS4"]


def test_DS4_rejects_free_text_role_that_looks_like_a_name() -> None:
    result = run(with_changes(good(), ["decided_by_role"], "Jane Smith"))
    assert codes(result) == ["DS4"] and "Jane" not in " ".join(i.message for i in result.issues)


def test_DS4_accepts_each_of_the_four_decisions_and_roles() -> None:
    for decision in ("uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review"):
        assert run(with_changes(good(), ["decision"], decision)).ok
    for role in ("qa_lead", "project_manager", "reviewer", "other"):
        assert run(with_changes(good(), ["decided_by_role"], role)).ok


# ---------------------------------------------------------------- DS5


def test_DS5_missing_recorded_at_is_refused_as_a_missing_field_DS4() -> None:  # D09
    # A missing key is a DS4 problem (required field). DS5 judges the value of a key that is present.
    result = run(without(good(), ["recorded_at"]))
    assert codes(result) == ["DS4"] and result.issues[0].plain_path == "recorded_at" and result.issues[0].error_view == "E6"


def test_DS5_rejects_impossible_date() -> None:
    assert codes(run(with_changes(good(), ["recorded_at"], "2026-02-30T10:00:00Z"))) == ["DS5"]


def test_DS5_rejects_timestamp_without_Z() -> None:
    assert codes(run(with_changes(good(), ["recorded_at"], "2026-01-16T09:00:00"))) == ["DS5"]


def test_DS5_accepts_whole_second_utc() -> None:
    assert run(with_changes(good(), ["recorded_at"], "2026-12-31T23:59:59Z")).ok


# ---------------------------------------------------------------- DS6


def test_DS6_rejects_uppercase_hash() -> None:  # D10
    assert codes(run(with_changes(good(), ["dossier_sha256"], "A" * 64))) == ["DS6"]


def test_DS6_rejects_short_hash() -> None:
    assert codes(run(with_changes(good(), ["dossier_sha256"], "a" * 63))) == ["DS6"]


def test_DS6_rejects_non_hex_characters() -> None:
    assert codes(run(with_changes(good(), ["dossier_sha256"], "g" * 64))) == ["DS6"]


def test_DS6_accepts_64_lowercase_hex() -> None:
    assert run(with_changes(good(), ["dossier_sha256"], "0123456789abcdef" * 4)).ok


# ---------------------------------------------------------------- DS7


def test_DS7_rejects_demographic_key_at_top_level() -> None:
    result = run(with_changes(good(), ["rater_gender"], "x"))
    assert codes(result) == ["DS7"] and result.issues[0].error_view == "E6"


def test_DS7_rejects_demographic_key_nested() -> None:
    assert codes(run(with_changes(good(), ["data_provenance", "age"], 30))) == ["DS7"]


# ---------------------------------------------------------------- DS8


def test_DS8_rejects_unknown_key_at_equal_minor() -> None:
    result = run(with_changes(good(), ["extra_field"], 1))
    assert codes(result) == ["DS8"] and result.decision is None


def test_DS8_ignores_unknown_optional_key_at_newer_minor() -> None:
    obj = with_changes(with_changes(good(), ["decision_format_version"], "1.1"), ["extra_field"], 1)
    result = run(obj)
    assert result.ok and result.decision is not None and result.notices == ("N1",)


def test_DS8_newer_minor_still_rejects_a_missing_required_field() -> None:
    obj = without(with_changes(good(), ["decision_format_version"], "1.1"), ["decision"])
    assert "DS4" in codes(run(obj))
