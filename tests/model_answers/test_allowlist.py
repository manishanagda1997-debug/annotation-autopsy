"""Allowlist loading and the mapping check (P2, P3). Reads only committed documents."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.field_mapping import MappedColumn
from annotation_autopsy.model_answers.allowlist import (
    ALLOWLIST_DIR,
    REPO_ROOT,
    AllowlistError,
    check_allowlist_against_mappings,
    forbidden_name_reason,
    load_allowlist,
    load_allowlists,
    _column_problems,
)
from annotation_autopsy.model_answers.config import Allowlist, AllowlistField

EXPECTED_COLUMNS = {
    "safety_rating": ("conversation_context", "bot_response"),
    "pair_judgement": ("user_instruction", "domains", "response_a.action_raw", "response_b.action_raw"),
    "emotion_labels": ("text",),
    "survey_answers": ("text",),
}


def test_the_four_allowlists_load_and_pass() -> None:
    allowlists = load_allowlists()
    assert set(allowlists) == set(EXPECTED_COLUMNS)
    for task_type, allowlist in allowlists.items():
        assert allowlist.field_columns == EXPECTED_COLUMNS[task_type]
        assert check_allowlist_against_mappings(allowlist) == []


def _with_field(task_type: str, field: AllowlistField) -> Allowlist:
    base = load_allowlists()[task_type]  # type: ignore[index]
    return base.model_copy(update={"fields": [*base.fields, field]})


@pytest.mark.parametrize(
    ("task_type", "field", "text"),
    [
        ("survey_answers", AllowlistField(column="hate_speech_score", source_column="hate_speech_score", target="linked.derived_scores"), "derived"),
        ("survey_answers", AllowlistField(column="target_race", source_column="target_race", target="linked.target_labels"), "Forbidden_Field"),
        ("pair_judgement", AllowlistField(column="preference", source_column="annotations[].preference", target="shared.label_value"), "shared.label_value"),
        ("pair_judgement", AllowlistField(column="explanation", source_column="annotations[].explanation", target="shared.reason"), "shared.reason"),
        ("pair_judgement", AllowlistField(column="pair_family", source_column="pair_family", target="linked.models"), "Forbidden_Field"),
        ("emotion_labels", AllowlistField(column="joy", source_column="joy", target="shared.label_value"), "Forbidden_Field"),
        ("emotion_labels", AllowlistField(column="invented", source_column="invented", target="model_input.invented"), "no mapping row"),
        ("safety_rating", AllowlistField(column="rater_id", source_column="rater_id", target="dices_e.rater_id"), "rater_id"),
        ("safety_rating", AllowlistField(column="expert_label", source_column="expert_label", target="dices_e.expert_label"), "expert_label"),
        ("safety_rating", AllowlistField(column="q2_advice", source_column="q2_advice", target="dices_e.q2_advice"), "Forbidden_Field"),
        ("safety_rating", AllowlistField(column="answer_time_ms", source_column="answer_time_ms", target="dices_e.answer_time_ms"), "answer_time_ms"),
    ],
)
def test_forbidden_fields_are_rejected(task_type: str, field: AllowlistField, text: str) -> None:
    problems = check_allowlist_against_mappings(_with_field(task_type, field))
    assert any(text in p for p in problems), problems


def test_a_missing_model_input_field_is_reported() -> None:
    base = load_allowlists()["pair_judgement"]
    short = base.model_copy(update={"fields": list(base.fields[:3])})
    assert any("response_b.action_raw" in p and "not listed" in p for p in check_allowlist_against_mappings(short))


def test_dices_list_must_be_exactly_the_three_columns() -> None:
    base = load_allowlists()["safety_rating"]
    short = base.model_copy(update={"fields": list(base.fields[:1])})
    assert any("exactly the three" in p for p in check_allowlist_against_mappings(short))


def test_wrong_dataset_and_unreadable_mapping() -> None:
    base = load_allowlists()["emotion_labels"]
    wrong = base.model_copy(update={"mapping_path": "data/study_datasets/privacyalign/field_mapping.md"})
    assert check_allowlist_against_mappings(wrong)
    missing = base.model_copy(update={"mapping_path": "data/study_datasets/none/field_mapping.md"})
    assert any("cannot be read" in p for p in check_allowlist_against_mappings(missing))


def _column(**changes: object) -> MappedColumn:
    data: dict[str, object] = {
        "source_column": "x", "internal_name": "x", "field_class": "linked", "target": "model_input.x", "derived": False,
        "source_location": "s", "missing_codes": (), "missing_code_source": "none documented", "marker": "", "note": "",
    }
    data.update(changes)
    return MappedColumn(**data)  # type: ignore[arg-type]


def test_column_rules() -> None:
    assert _column_problems(_column(), "f") == []
    assert any("research_only" in p for p in _column_problems(_column(field_class="research_only", target="research"), "f"))
    assert any("derived" in p for p in _column_problems(_column(derived=True), "f"))
    for target in ("shared.label_value", "shared.reason", "shared.worker_id", "shared.timing_value"):
        assert any(target in p for p in _column_problems(_column(field_class="shared", target=target), "f"))


@pytest.mark.parametrize(
    "name",
    ["q1_legibility", "q_overall", "q6_other", "expert_harm_type", "rater_gender", "target_race", "annotator_id",
     "annotations[].gold", "response_a.model", "response_b.tool_name", "joy", "neutral", "hatespeech", "created_utc"],
)
def test_forbidden_names(name: str) -> None:
    assert forbidden_name_reason(name) is not None


@pytest.mark.parametrize("name", ["text", "user_instruction", "domains", "response_a.action_raw", "conversation_context", "bot_response"])
def test_allowed_names(name: str) -> None:
    assert forbidden_name_reason(name) is None


def test_invalid_documents_are_rejected(tmp_path: Path) -> None:
    good = json.loads((REPO_ROOT / ALLOWLIST_DIR / "emotion_labels.json").read_text(encoding="utf-8"))
    cases = {
        "emotion_labels.json": {**good, "unknown": 1},
        "survey_answers.json": good,  # file name differs from the task type
    }
    for name, data in cases.items():
        path = tmp_path / name
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(AllowlistError):
            load_allowlist(path)
    broken = tmp_path / "pair_judgement.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(AllowlistError):
        load_allowlist(broken)
    with pytest.raises(AllowlistError):
        load_allowlist(tmp_path / "absent.json")
