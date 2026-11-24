"""Task 4.2: notices, case header and outcome panel."""

from __future__ import annotations

import ast
import copy
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import CATALOGUE, OUTCOME_MEANINGS, OUTCOME_NAMES, BlockedMessageError
from annotation_autopsy.app.vm_dossier import build_outcome_panel
from annotation_autopsy.app.vm_screens import build_dossier_view
from annotation_autopsy.report.constructed_samples import minimal_valid_dossier, serialise, with_changes
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from tests.support.dossier_tools import make_unavailable
from tests.support.vm_tools import CAT, view_of

APP = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy" / "app"


def dossier_for(outcome: str) -> dict:
    """A valid dossier for each outcome, built from the minimal sample."""
    base = minimal_valid_dossier()
    if outcome == "supported":
        return base
    if outcome == "insufficient_evidence":
        return with_changes(make_unavailable(base, "timing_anomaly"), ["system_assessment", "provisional_outcome"], outcome)
    if outcome == "contradicted":
        obj = with_changes(base, ["system_assessment", "provisional_outcome"], outcome)
        obj["evidence_cards"][0]["findings"][0]["direction"] = "contradicts_reviewer_reason"
        obj["system_assessment"]["contradicting_evidence"] = obj["system_assessment"]["supporting_evidence"]
        obj["system_assessment"]["supporting_evidence"] = []
        return obj
    obj = with_changes(base, ["system_assessment", "provisional_outcome"], outcome)
    obj["evidence_cards"][0]["detail"]["clauses"][0]["role"] = "ambiguous_wording"
    return obj


OUTCOMES = ["supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence"]


@pytest.mark.parametrize("outcome", OUTCOMES)
def test_outcome_panel_order_is_display_name_label_meaning(outcome: str) -> None:
    panel = view_of(dossier_for(outcome)).outcome
    assert panel.display_name.value == OUTCOME_NAMES[outcome]
    assert panel.internal_label.value == outcome
    assert panel.meaning.value == OUTCOME_MEANINGS[outcome]
    names = [f for f in type(panel).__dataclass_fields__]
    assert names.index("display_name") < names.index("internal_label") < names.index("meaning")


def test_each_outcome_has_its_own_css_class_and_shape() -> None:
    panels = [view_of(dossier_for(o)).outcome for o in OUTCOMES]
    assert len({p.css_class for p in panels}) == 4 and len({p.shape for p in panels}) == 4


def test_outcome_panel_is_marked_provisional() -> None:
    assert view_of(minimal_valid_dossier()).outcome.provisional is True


def test_outcome_panel_heading_is_the_approved_heading() -> None:
    assert view_of(minimal_valid_dossier()).outcome.heading.value == "Provisional outcome from the evidence (not a final decision)"


def test_constructed_banner_present_only_for_constructed_provenance() -> None:
    assert [n.key for n in view_of(minimal_valid_dossier()).notices] == ["constructed"]
    engine = with_changes(with_changes(minimal_valid_dossier(), ["generator", "kind"], "investigation_engine"), ["data_provenance", "kind"], "user_supplied")
    assert view_of(engine).notices == ()


def test_notice_N1_present_only_for_newer_minor() -> None:
    newer = with_changes(minimal_valid_dossier(), ["dossier_format_version"], "1.1")
    assert [n.key for n in view_of(newer).notices] == ["constructed", "N1"]
    assert "N1" not in [n.key for n in view_of(minimal_valid_dossier()).notices]


def test_case_header_shows_ids_task_type_version_and_time() -> None:
    items = {i.label.value: i.value.value for i in view_of(minimal_valid_dossier()).case_header.items}
    assert items == {
        "Task ID": "DEMO-T-001",
        "Annotation ID": "DEMO-A-001",
        "Task type": "demo_safety_rating",
        "Guideline version": "1.0",
        "Dossier ID": "DEMO-DOSSIER-001",
        "Generated at": "2026-01-15T12:00:00Z",
    }


def test_action_label_comes_from_the_catalogue_and_note_is_plain_text() -> None:
    note = "<script>alert(1)</script> **bold**"
    obj = with_changes(minimal_valid_dossier(), ["system_assessment", "recommended_human_action", "note"], note)
    panel = view_of(obj).outcome
    assert panel.next_step_label.value == "Check the guideline clause" and panel.next_step_label.origin == "catalogue"
    assert panel.next_step_note is not None and panel.next_step_note.value == note and panel.next_step_note.origin == "data"
    assert panel.next_step_heading.value == "Suggested next step (a person decides)"


def test_view_model_is_pure_and_does_not_mutate_input() -> None:
    result = validate_dossier_bytes(serialise(minimal_valid_dossier()))
    before = copy.deepcopy(result.dossier.model_dump())
    first = build_dossier_view(result, catalogue=CAT)
    second = build_dossier_view(result, catalogue=CAT)
    assert first == second and result.dossier.model_dump() == before


def test_view_model_imports_no_flask_jinja2_or_validator_rules() -> None:
    for name in ("viewmodel.py", "vm_dossier.py", "vm_cards.py", "vm_decision.py", "vm_screens.py"):
        tree = ast.parse((APP / name).read_text(encoding="utf-8"))
        imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not {m for m in imported if m.split(".")[0] in {"flask", "jinja2", "werkzeug"}}, name
        # the view model may read the validator's result types, never call its rules
        assert "validate_dossier_bytes" not in (APP / name).read_text(encoding="utf-8"), name


def test_release_catalogue_shows_only_approved_wording() -> None:
    """Until Q20 is approved the dossier view cannot be built with the release catalogue."""
    result = validate_dossier_bytes(serialise(minimal_valid_dossier()))
    with pytest.raises(BlockedMessageError):
        build_dossier_view(result, catalogue=CATALOGUE)
    panel = build_outcome_panel(result.dossier, CATALOGUE)  # the outcome panel uses approved wording only
    assert panel.display_name.value == OUTCOME_NAMES["supported"]
