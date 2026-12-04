"""Task 4.5: Import, Select and error view models."""

from __future__ import annotations

import pytest

from annotation_autopsy.app.import_result import import_result_from_dict, import_result_to_dict
from annotation_autopsy.app.messages import CATALOGUE
from annotation_autopsy.app.vm_screens import build_changed_dossier_view, build_error_view, build_import_view, build_select_view
from annotation_autopsy.report.constructed_samples import minimal_valid_dossier, serialise, with_changes, without
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from tests.support.dossier_tools import make_unavailable
from tests.support.vm_tools import CAT, all_strings, sample_import


def no_sidecar():
    raw = import_result_to_dict(sample_import())
    raw["sidecar"] = {"status": "missing", "reason_code": "qc_sidecar_missing"}
    raw["files"][1].update(status="missing", missing_fields=[])
    raw["unmapped_values"] = []
    for s in raw["submissions"]:
        s.update(qc_status="unavailable", reason_code="qc_sidecar_missing", reviewer_decision=None, decision_class=None, reviewed_at=None, guideline_version=None)
    raw["join_counts"] = {"joined": 0, "ambiguous": 0, "no_matching_record": 0}
    return import_result_from_dict(raw)


def errors_for(obj: dict | bytes):
    data = obj if isinstance(obj, bytes) else serialise(obj)
    return build_error_view(validate_dossier_bytes(data).issues, CAT)


# ---------------------------------------------------------------- import view


def test_import_view_shows_the_defined_qc_sidecar_sentence_when_the_sidecar_is_missing() -> None:
    view = build_import_view(no_sidecar(), CAT)
    assert view.sidecar_message.value == "Annotation information imported. QC decision evidence unavailable."
    assert build_import_view(sample_import(), CAT).sidecar_message is None


def test_import_view_creates_no_review_record_when_the_sidecar_is_missing() -> None:
    assert build_import_view(no_sidecar(), CAT).review_records_created == 0
    assert all(s.decision_class is None for s in no_sidecar().submissions)


def test_import_view_lists_each_missing_field_by_name_and_file() -> None:
    rows = {r.name.value: [m.value for m in r.missing_fields] for r in build_import_view(sample_import(), CAT).files}
    assert rows == {"records.csv": [], "qc.csv": ["reviewed_at"], "manifest.json": []}


def test_import_view_names_a_rejected_demographic_column() -> None:
    raw = import_result_to_dict(sample_import())
    raw["files"][0].update(status="rejected", rejected_columns=["worker_age_band"])
    row = build_import_view(import_result_from_dict(raw), CAT).files[0]
    assert row.status.value == "Rejected" and [c.value for c in row.rejected_columns] == ["worker_age_band"]


def test_import_view_reports_guideline_version_not_found_without_fallback() -> None:
    raw = import_result_to_dict(sample_import())
    raw["guideline_versions"] = [{"requested_version": "9.9", "status": "version_not_found", "reason_code": "guideline_version_not_found"}]
    messages = [m.value for m in build_import_view(import_result_from_dict(raw), CAT).guideline_messages]
    assert messages == ["Guideline evidence unavailable: version 9.9 was not found in the guideline manifest. No other version was used."]


def test_import_view_lists_unmapped_values_with_rows_and_the_approved_message() -> None:
    view = build_import_view(sample_import(), CAT)
    assert view.needs_mapping_heading.value == "Needs mapping"
    row = view.unmapped[0]
    assert row.message.value == CATALOGUE.render("decision_value_unmapped", value="PENDING")
    assert row.row_count == 1 and [s.value for s in row.submissions] == ["DEMO-T-004/DEMO-A-004"]


# ---------------------------------------------------------------- select view


def test_select_view_columns_and_marks() -> None:
    view = build_select_view(sample_import(), CAT)
    assert [r.key for r in view.rows] == ["DEMO-T-001/DEMO-A-001", "DEMO-T-002/DEMO-A-002", "DEMO-T-005"]
    first = view.rows[0]
    assert (first.task_id.value, first.annotation_id.value, first.reviewer_decision.value, first.decision_class.value, first.reviewed_at.value) == (
        "DEMO-T-001",
        "DEMO-A-001",
        "REJ",
        "Rejected",
        "15 Jan 2026, 11:00 UTC",  # stored as 2026-01-15T11:00:00Z, shown readably
    )
    ambiguous = view.rows[2]
    assert ambiguous.ambiguous and ambiguous.selectable and ambiguous.qc_message.value == CATALOGUE.render("qc_join_ambiguous")
    assert ambiguous.annotation_id.value == "Not provided"


def test_select_view_keeps_unmapped_apart_and_not_selectable() -> None:
    view = build_select_view(sample_import(), CAT)
    assert [r.key for r in view.needs_mapping] == ["DEMO-T-004/DEMO-A-004"]
    assert view.needs_mapping[0].selectable is False
    assert view.needs_mapping[0].qc_message.value == CATALOGUE.render("decision_value_unmapped", value="PENDING")
    assert "DEMO-T-004/DEMO-A-004" not in [r.key for r in view.rows]


def test_select_view_shows_an_empty_message_when_nothing_is_selectable() -> None:
    view = build_select_view(no_sidecar(), CAT)
    assert view.rows == () and view.empty_message.value == "No rejected or disputed submissions were found."


# ---------------------------------------------------------------- error views


def test_error_view_E1_to_E7_headings_and_bodies() -> None:
    e1 = errors_for(b"not json")
    assert (e1.error_view, e1.heading.value, e1.body.value) == ("E1", "This file cannot be shown", "The file is not valid JSON.")
    e2 = errors_for(without(minimal_valid_dossier(), ["dossier_format_version"]))
    assert (e2.error_view, e2.heading.value, e2.body.value) == ("E2", "This dossier has no readable format version", "The app can only show dossiers that state a format version such as 1.0.")
    e3 = errors_for(with_changes(minimal_valid_dossier(), ["dossier_format_version"], "2.0"))
    assert (e3.error_view, e3.heading.value, e3.body.value) == ("E3", "This dossier uses an unsupported format version", "Version found: 2.0. This app reads version 1.x.")
    e4 = errors_for(without(minimal_valid_dossier(), ["system_assessment", "provisional_outcome"]))
    assert (e4.error_view, e4.heading.value) == ("E4", "This dossier is incomplete or damaged")
    assert [p.value for p in e4.problems] == ["system_assessment, provisional_outcome: missing. Expected one of the four outcomes."]
    e5 = errors_for(make_unavailable(minimal_valid_dossier(), "guideline"))
    assert (e5.error_view, e5.heading.value, e5.body.value) == ("E5", "This dossier contradicts itself", "The outcome is 'supported' but the guideline evidence is unavailable.")
    e6 = build_error_view(validate_decision_bytes(b"{").issues, CAT)
    assert (e6.error_view, e6.heading.value) == ("E6", "This decision file cannot be used")
    e7 = build_changed_dossier_view(CAT)
    assert (e7.error_view, e7.heading.value, e7.body.value) == ("E7", "The dossier changed after it was opened", "No decision was recorded. Reload the dossier and try again.")


def test_error_view_says_nothing_was_shown_from_the_file() -> None:
    view = errors_for(b"not json")
    assert view.nothing_shown.value == "Nothing from this file is shown." and view.back_link.value == "Back to Select"


def test_error_view_keeps_rule_codes_in_technical_details_only() -> None:
    view = errors_for(without(minimal_valid_dossier(), ["system_assessment", "provisional_outcome"]))
    assert [(t.code, t.path) for t in view.technical] == [("S4", "system_assessment/provisional_outcome")]
    visible = [view.heading.value, *(p.value for p in view.problems)] + ([view.body.value] if view.body else [])
    assert not any("S4" in s for s in visible) and view.technical_heading.value == "Technical details"


def test_error_view_names_no_person() -> None:
    obj = with_changes(minimal_valid_dossier(), ["reviewer_record", "reviewer_id"], "Jane Smith " * 20)
    strings = " ".join(all_strings(errors_for(obj)))
    assert "Jane" not in strings


def test_error_view_needs_an_error() -> None:
    with pytest.raises(ValueError):
        build_error_view((), CAT)
