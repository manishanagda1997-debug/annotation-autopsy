"""Task 2.7: cross-field rules C11 to C14."""

from __future__ import annotations

from annotation_autopsy.report.constructed_samples import with_changes
from tests.support.dossier_tools import codes, run, valid

RECORD = "reviewer_record"
EMPTY_FIELDS = {
    "reviewer_id": None,
    "reviewer_decision": None,
    "decision_class": None,
    "reviewer_reason": None,
    "guideline_version": None,
    "reviewed_at": None,
    "reason_category": None,
    "reason_category_source": None,
}


def record(availability: str, reason_code: str | None, **fields: object) -> dict[str, object]:
    base = dict(valid()[RECORD])
    base.update(availability=availability, reason_code=reason_code)
    if availability != "available":
        base.update(EMPTY_FIELDS)
    base.update(fields)
    return base


# ---------------------------------------------------------------- C11


def test_C11_rejects_available_record_with_reason_code() -> None:
    assert codes(run(with_changes(valid(), [RECORD, "reason_code"], "qc_sidecar_missing"))) == ["C11"]


def test_C11_rejects_unavailable_record_without_reason_code() -> None:
    assert codes(run(with_changes(valid(), [RECORD], record("unavailable", None)))) == ["C11"]


def test_C11_rejects_ambiguous_record_with_the_wrong_code() -> None:
    result = run(with_changes(valid(), [RECORD], record("ambiguous", "qc_sidecar_missing")))
    assert codes(result) == ["C11"] and "does not fit" in result.issues[0].message


def test_C11_rejects_unavailable_record_with_a_card_code() -> None:
    assert "C11" in codes(run(with_changes(valid(), [RECORD], record("unavailable", "timing_data_unavailable"))))


def test_C11_rejects_unavailable_record_with_fields_set() -> None:
    obj = with_changes(valid(), [RECORD], record("unavailable", "qc_sidecar_missing", reviewer_id="reviewer-demo-01"))
    result = run(obj)
    assert codes(result) == ["C11"] and "reviewer_id" in result.issues[0].message


def test_C11_rejects_available_record_with_a_null_field() -> None:
    result = run(with_changes(valid(), [RECORD, "reviewer_reason"], None))
    assert codes(result) == ["C11"] and "reviewer_reason" in result.issues[0].message


def test_C11_accepts_each_valid_record_shape() -> None:
    assert "C11" not in codes(run(valid()))
    for availability, code in (("unavailable", "qc_sidecar_missing"), ("unavailable", "qc_no_matching_record"), ("ambiguous", "qc_join_ambiguous")):
        assert "C11" not in codes(run(with_changes(valid(), [RECORD], record(availability, code)))), code


# ---------------------------------------------------------------- C12


def test_C12_rejects_constructed_sample_generator_with_public_provenance() -> None:
    assert codes(run(with_changes(valid(), ["data_provenance", "kind"], "public_dataset_demonstration"))) == ["C12"]


def test_C12_rejects_engine_generator_with_constructed_provenance() -> None:
    assert codes(run(with_changes(valid(), ["generator", "kind"], "investigation_engine"))) == ["C12"]


def test_C12_accepts_matching_pairs() -> None:
    assert "C12" not in codes(run(valid()))
    obj = with_changes(with_changes(valid(), ["generator", "kind"], "investigation_engine"), ["data_provenance", "kind"], "user_supplied")
    assert "C12" not in codes(run(obj))


# ---------------------------------------------------------------- C13


def test_C13_rejects_assessment_status_final() -> None:  # I08
    result = run(with_changes(valid(), ["system_assessment", "assessment_status"], "final"))
    assert codes(result) == ["C13"] and result.issues[0].error_view == "E5"


def test_C13_accepts_provisional() -> None:
    assert "C13" not in codes(run(valid()))


# ---------------------------------------------------------------- C14


def test_C14_rejects_decision_class_null_on_available_record() -> None:
    assert codes(run(with_changes(valid(), [RECORD, "decision_class"], None))) == ["C14"]


def test_C14_rejects_decision_class_set_on_unavailable_record() -> None:
    obj = with_changes(valid(), [RECORD], record("unavailable", "qc_sidecar_missing", decision_class="rejected"))
    assert codes(run(obj)) == ["C14"]


def test_C14_rejects_reason_category_set_on_unavailable_record() -> None:
    obj = with_changes(valid(), [RECORD], record("unavailable", "qc_sidecar_missing", reason_category="time_related", reason_category_source="sidecar column"))
    assert codes(run(obj)) == ["C14"]


def test_C14_rejects_category_without_source() -> None:  # I24
    assert codes(run(with_changes(valid(), [RECORD, "reason_category"], "not_time_related"))) == ["C14"]


def test_C14_rejects_source_without_category() -> None:
    assert codes(run(with_changes(valid(), [RECORD, "reason_category_source"], "sidecar column"))) == ["C14"]


def test_C14_accepts_null_category_with_null_source() -> None:
    assert "C14" not in codes(run(valid()))
    obj = with_changes(with_changes(valid(), [RECORD, "reason_category"], "time_related"), [RECORD, "reason_category_source"], "sidecar column reason_type")
    assert "C14" not in codes(run(obj))
