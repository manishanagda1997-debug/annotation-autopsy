"""Task 1.3: the strict dossier models (design 5.3 to 5.5)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.report.constructed_samples import minimal_valid_dossier, with_changes, without
from annotation_autopsy.report.dossier_format import Dossier


def parse(obj: dict[str, Any]) -> Dossier:
    return Dossier.model_validate(obj)


def test_model_accepts_the_builder_minimal_dossier() -> None:
    dossier = parse(minimal_valid_dossier())
    assert dossier.system_assessment.provisional_outcome == "supported"
    assert [c.card_type for c in dossier.evidence_cards] == ["guideline", "peer_expert_reference", "timing_anomaly"]


def test_model_forbids_unknown_keys() -> None:
    with pytest.raises(ValidationError) as caught:
        parse(with_changes(minimal_valid_dossier(), ["unexpected"], 1))
    assert caught.value.errors()[0]["type"] == "extra_forbidden"
    with pytest.raises(ValidationError):
        parse(with_changes(minimal_valid_dossier(), ["case", "unexpected"], 1))


REQUIRED_PATHS: list[tuple[str | int, ...]] = [
    ("format_id",),
    ("dossier_format_version",),
    ("dossier_id",),
    ("generated_at",),
    ("generator",),
    ("generator", "kind"),
    ("data_provenance",),
    ("data_provenance", "statement"),
    ("case",),
    ("case", "task_id"),
    ("case", "annotation_id"),
    ("case", "submission"),
    ("case", "submission", "answer_text"),
    ("case", "submission", "submitted_at"),
    ("guideline_ref",),
    ("guideline_ref", "status"),
    ("guideline_ref", "requested_version"),
    ("guideline_ref", "resolved_version"),
    ("guideline_ref", "source_file"),
    ("reviewer_record",),
    ("reviewer_record", "availability"),
    ("reviewer_record", "reason_code"),
    ("reviewer_record", "decision_class"),
    ("reviewer_record", "reason_category"),
    ("reviewer_record", "reason_category_source"),
    ("system_assessment",),
    ("system_assessment", "assessment_status"),
    ("system_assessment", "provisional_outcome"),
    ("system_assessment", "supporting_evidence"),
    ("system_assessment", "contradicting_evidence"),
    ("system_assessment", "context_evidence"),
    ("system_assessment", "missing_information"),
    ("system_assessment", "recommended_human_action"),
    ("system_assessment", "recommended_human_action", "action"),
    ("system_assessment", "recommended_human_action", "note"),
    ("evidence_cards",),
    ("evidence_cards", 0, "card_id"),
    ("evidence_cards", 0, "availability"),
    ("evidence_cards", 0, "what_it_supports"),
    ("evidence_cards", 0, "cannot_establish"),
    ("evidence_cards", 0, "findings"),
    ("evidence_cards", 0, "unavailable_parts"),
    ("evidence_cards", 0, "detail"),
    ("evidence_cards", 0, "detail", "clauses"),
    ("evidence_cards", 0, "detail", "clauses", 0, "text_sha256"),
    ("evidence_cards", 0, "detail", "clauses", 0, "line_start"),
    ("evidence_cards", 1, "detail", "reference_kind"),
    ("evidence_cards", 1, "detail", "peer"),
    ("evidence_cards", 2, "detail", "duration_basis"),
    ("evidence_cards", 2, "detail", "history_window"),
    ("evidence_cards", 2, "detail", "observations"),
]


@pytest.mark.parametrize("path", REQUIRED_PATHS, ids=lambda p: ".".join(str(x) for x in p))
def test_model_requires_every_required_field(path: tuple[str | int, ...]) -> None:
    with pytest.raises(ValidationError) as caught:
        parse(without(minimal_valid_dossier(), path))
    locations = [tuple(e["loc"]) for e in caught.value.errors()]
    assert any(loc[: len(path)] == path or loc[-1] == path[-1] for loc in locations)


OPTIONAL_PATHS: list[tuple[str | int, ...]] = [
    ("notes",),
    ("case", "worker_ref"),
    ("case", "task_type"),
    ("guideline_ref", "source_file_sha256"),
    ("reviewer_record", "ambiguous_match_count"),
    ("evidence_cards", 0, "detail", "clauses", 0, "source_tag"),
]


@pytest.mark.parametrize("path", OPTIONAL_PATHS, ids=lambda p: ".".join(str(x) for x in p))
def test_model_allows_absent_optional_fields(path: tuple[str | int, ...]) -> None:
    base = minimal_valid_dossier()
    parent: Any = base
    for key in path[:-1]:
        parent = parent[key]
    parent.pop(path[-1], None)  # the builder may not set the key at all
    parse(base)


def test_model_has_no_human_decision_field() -> None:
    assert "human_decision" not in Dossier.model_fields
    with pytest.raises(ValidationError):
        parse(with_changes(minimal_valid_dossier(), ["human_decision"], {"status": "pending"}))


def test_model_has_no_demographic_field() -> None:
    forbidden = {"gender", "race", "ethnicity", "age", "religion", "nationality", "orientation"}

    def names(model: type) -> set[str]:
        return {n for n in getattr(model, "model_fields", {})}

    for key in Dossier.model_fields:
        assert not (set(key.split("_")) & forbidden)
    assert names(Dossier)


def test_strict_types_reject_wrong_json_types() -> None:
    with pytest.raises(ValidationError):
        parse(with_changes(minimal_valid_dossier(), ["dossier_format_version"], 1.0))
    with pytest.raises(ValidationError):
        parse(with_changes(minimal_valid_dossier(), ["case", "task_id"], 7))


def test_timestamp_with_an_impossible_date_is_refused_with_its_own_error_type() -> None:
    with pytest.raises(ValidationError) as caught:
        parse(with_changes(minimal_valid_dossier(), ["generated_at"], "2026-13-40T00:00:00Z"))
    error = caught.value.errors()[0]
    assert error["type"] == "value_error" and "timestamp_date" in error["msg"]


def test_clause_line_end_may_not_precede_line_start() -> None:
    with pytest.raises(ValidationError) as caught:
        parse(with_changes(minimal_valid_dossier(), ["evidence_cards", 0, "detail", "clauses", 0, "line_end"], 1))
    assert any("range_order" in e["msg"] for e in caught.value.errors())
