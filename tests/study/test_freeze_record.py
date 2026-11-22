"""Format check of the Freeze_Record model (task 9.6). No model call, no record file."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.ingest.study.docs import FreezeRecord, dumps_document


def _valid() -> dict[str, Any]:
    return {
        "prompt_version": "prompt-v1",
        "rules": ["rule-1", "rule-2"],
        "model_versions": ["model-a-2025-01-01", "model-b-3"],
        "settings": {"temperature": 0.0, "max_tokens": 512, "seed": 7},
        "date": "2025-06-30",
    }


def test_valid_record_is_accepted_and_serialises() -> None:
    record = FreezeRecord.model_validate(_valid())
    assert record.prompt_version == "prompt-v1"
    assert dumps_document(record).endswith("\n")


@pytest.mark.parametrize("field", ["prompt_version", "rules", "model_versions", "settings", "date"])
def test_missing_field_is_rejected(field: str) -> None:
    data = _valid()
    del data[field]
    with pytest.raises(ValidationError):
        FreezeRecord.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("prompt_version", "  "),
        ("rules", []),
        ("model_versions", []),
        ("model_versions", [""]),
        ("settings", {}),
        ("date", "2025-02-30"),
        ("date", "30-06-2025"),
        ("date", "2025-06-30T10:00:00Z"),
    ],
)
def test_invalid_value_is_rejected(field: str, value: object) -> None:
    data = _valid()
    data[field] = value
    with pytest.raises(ValidationError):
        FreezeRecord.model_validate(data)


def test_unknown_field_is_rejected() -> None:
    data = _valid()
    data["extra"] = 1
    with pytest.raises(ValidationError):
        FreezeRecord.model_validate(data)
