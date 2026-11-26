"""The committed schema files must equal the Output_Schemas of schemas.py."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.schemas import (
    SCHEMA_VERSION,
    TASK_FIELDS,
    json_schema,
    schema_json_text,
    write_schema_files,
)

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "data" / "model_answers" / "schemas"


def test_exactly_the_four_files_exist() -> None:
    expected = {f"{name}.{SCHEMA_VERSION}.json" for name in TASK_FIELDS}
    assert {p.name for p in SCHEMA_DIR.iterdir()} == expected


@pytest.mark.parametrize("task_type", sorted(TASK_FIELDS))
def test_committed_file_matches_schema(task_type: str) -> None:
    path = SCHEMA_DIR / f"{task_type}.{SCHEMA_VERSION}.json"
    assert json.loads(path.read_text(encoding="utf-8")) == json_schema(task_type)
    assert path.read_text(encoding="utf-8") == schema_json_text(task_type)


@pytest.mark.parametrize("task_type", sorted(TASK_FIELDS))
def test_required_fields_match_validator_fields(task_type: str) -> None:
    schema = json_schema(task_type)
    assert tuple(schema["required"]) == TASK_FIELDS[task_type]
    assert set(schema["properties"]) == set(TASK_FIELDS[task_type])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["rationale"]["maxLength"] == 400


def test_a_changed_file_is_detected(tmp_path: Path) -> None:
    paths = write_schema_files(tmp_path)
    target = next(p for p in paths if p.name.startswith("emotion_labels"))
    data = json.loads(target.read_text(encoding="utf-8"))
    data["properties"]["rationale"]["maxLength"] = 401
    target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    assert target.read_text(encoding="utf-8") != schema_json_text("emotion_labels")


def test_unknown_task_type_raises() -> None:
    with pytest.raises(ValueError):
        json_schema("other")
