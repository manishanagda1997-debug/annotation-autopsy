"""Task 1.4: the decision file models (design 5.7)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.report import decision_format as d
from annotation_autopsy.report.constructed_samples import minimal_decision, minimal_valid_dossier, serialise, with_changes, without


def minimal_file() -> dict[str, Any]:
    return minimal_decision(serialise(minimal_valid_dossier()))


def test_decision_values_are_exactly_the_four() -> None:
    from typing import get_args

    assert d.DECISIONS == ("uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review")
    assert get_args(d.DecisionValue) == d.DECISIONS


def test_roles_are_exactly_the_four_and_have_no_free_text() -> None:
    from typing import get_args

    assert d.ROLES == ("qa_lead", "project_manager", "reviewer", "other")
    assert get_args(d.RoleValue) == d.ROLES
    with pytest.raises(ValidationError):
        d.DecisionFile.model_validate(with_changes(minimal_file(), ["decided_by_role"], "Jane Smith"))


@pytest.mark.parametrize(
    "field",
    ["format_id", "decision_format_version", "decision_id", "dossier_id", "dossier_sha256", "decision", "recorded_at", "decided_by_role", "rationale", "data_provenance"],
)
def test_decision_model_requires_every_required_field(field: str) -> None:
    with pytest.raises(ValidationError):
        d.DecisionFile.model_validate(without(minimal_file(), [field]))


def test_decision_model_forbids_unknown_keys() -> None:
    with pytest.raises(ValidationError) as caught:
        d.DecisionFile.model_validate(with_changes(minimal_file(), ["unexpected"], 1))
    assert caught.value.errors()[0]["type"] == "extra_forbidden"


def test_decision_model_accepts_the_builder_minimal_file() -> None:
    parsed = d.DecisionFile.model_validate(minimal_file())
    assert parsed.decision == "uphold_reviewer_decision"
    assert "app_version" not in minimal_file()
    assert parsed.app_version is None
    assert d.DecisionFile.model_validate(with_changes(minimal_file(), ["app_version"], "1.0")).app_version == "1.0"


def test_decision_hash_must_be_lowercase_hex() -> None:
    with pytest.raises(ValidationError):
        d.DecisionFile.model_validate(with_changes(minimal_file(), ["dossier_sha256"], "A" * 64))
