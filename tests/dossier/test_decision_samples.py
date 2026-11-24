"""Task 5.3: decision file samples D01 to D15 and the sample import results."""

from __future__ import annotations

import json

import pytest

from annotation_autopsy.app.import_result import find_selectable, import_result_from_dict, needs_mapping, selectable_submissions
from annotation_autopsy.report.constructed_samples import serialise, sha256_hex
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.sample_dossiers import sample
from annotation_autopsy.report.sample_fixtures import DECISIONS_BY_ID, IMPORT_RESULTS, dossier_bytes, s06_variant_bytes


def content(sample_id: str) -> dict:
    return json.loads(DECISIONS_BY_ID[sample_id].content())


def test_D01_to_D15_build() -> None:
    assert sorted(DECISIONS_BY_ID) == sorted([f"D{n:02d}" for n in range(1, 16)] + ["D15M"])
    for d in DECISIONS_BY_ID.values():
        assert d.content().endswith(b"}\n")


@pytest.mark.parametrize(("sample_id", "dossier"), [("D01", "S17"), ("D02", "S01"), ("D03", "S02"), ("D04", "S04")])
def test_D01_to_D04_hash_equals_sha256_of_the_paired_sample_bytes(sample_id: str, dossier: str) -> None:
    decision = content(sample_id)
    assert decision["dossier_sha256"] == sha256_hex(dossier_bytes(dossier)) and decision["dossier_id"] == sample(dossier)["dossier_id"]


def test_D01_to_D04_hold_the_four_decision_values() -> None:
    assert [content(d)["decision"] for d in ("D01", "D02", "D03", "D04")] == [
        "uphold_reviewer_decision",
        "overturn_reviewer_decision",
        "need_more_information",
        "refer_for_second_review",
    ]


def test_D05_hash_is_over_reserialised_json_and_differs_from_the_original_bytes_hash() -> None:
    decision = content("D05")
    compact = json.dumps(sample("S05"), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    assert json.loads(compact) == json.loads(dossier_bytes("S05"))  # same content
    assert decision["dossier_sha256"] == sha256_hex(compact) != sha256_hex(dossier_bytes("S05"))


def test_D06_hash_is_of_the_original_S06_bytes_not_the_variant() -> None:
    assert content("D06")["dossier_sha256"] == sha256_hex(dossier_bytes("S06")) != sha256_hex(s06_variant_bytes())
    assert sum(a != b for a, b in zip(dossier_bytes("S06"), s06_variant_bytes(), strict=True)) == 1


def test_D07_uses_another_dossier_id() -> None:
    assert content("D07")["dossier_id"] != sample("S01")["dossier_id"]


@pytest.mark.parametrize(("sample_id", "rule"), [("D08", "DS4"), ("D09", "DS4"), ("D10", "DS6")])
def test_D08_to_D10_each_fail_the_expected_DS_rule(sample_id: str, rule: str) -> None:
    result = validate_decision_bytes(DECISIONS_BY_ID[sample_id].content())
    assert [i.code for i in result.issues] == [rule] and result.issues[0].error_view == "E6"


def test_the_tie_and_order_samples_have_the_planned_times() -> None:
    assert content("D12")["recorded_at"] == content("D13")["recorded_at"] == content("D03")["recorded_at"]
    assert content("D12")["decision"] != content("D03")["decision"] == content("D13")["decision"]
    assert content("D11")["recorded_at"] < content("D02")["recorded_at"] < content("D14")["recorded_at"]
    assert content("D15M")["recorded_at"] < content("D15")["recorded_at"]
    assert content("D15")["dossier_sha256"] != sha256_hex(dossier_bytes("S05")) == content("D15M")["dossier_sha256"]


def test_every_valid_decision_sample_uses_a_role_and_no_name() -> None:
    for sample_id, d in DECISIONS_BY_ID.items():
        result = validate_decision_bytes(d.content())
        if result.ok:
            assert result.decision.decided_by_role in {"qa_lead", "project_manager", "reviewer", "other"}, sample_id


@pytest.mark.parametrize("name", sorted(IMPORT_RESULTS))
def test_sample_import_results_follow_the_contract(name: str) -> None:
    import_result_from_dict(IMPORT_RESULTS[name]())


def test_demo_import_lists_rejected_and_disputed_samples_and_keeps_the_rest_apart() -> None:
    result = import_result_from_dict(IMPORT_RESULTS["demo"]())
    listed = {s.task_id for s in selectable_submissions(result)}
    assert {f"DEMO-T-{n:03d}" for n in range(1, 26)} - listed == {"DEMO-T-009", "DEMO-T-025"}  # no review record
    assert "DEMO-T-090" not in listed  # accepted
    assert [s.task_id for s in needs_mapping(result)] == ["DEMO-T-091"]
    assert find_selectable(result, "DEMO-T-016", None).qc_status == "ambiguous"


def test_no_sidecar_import_creates_no_review_record() -> None:
    result = import_result_from_dict(IMPORT_RESULTS["no-sidecar"]())
    assert result.sidecar.reason_code == "qc_sidecar_missing"
    assert all(s.decision_class is None and s.qc_status == "unavailable" for s in result.submissions)
    assert "DEMO-T-009" in {s.task_id for s in result.submissions}


def test_demographic_column_import_names_the_rejected_column() -> None:
    result = import_result_from_dict(IMPORT_RESULTS["demographic-column-rejected"]())
    assert result.files[0].status == "rejected" and result.files[0].rejected_columns == ("worker_age_band",)
    assert serialise(IMPORT_RESULTS["demographic-column-rejected"]()).count(b"worker_age_band") == 1
