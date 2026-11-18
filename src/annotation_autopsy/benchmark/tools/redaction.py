"""Redaction helpers: models that never print their values, and value-free pydantic errors.

Gold-bearing models derive from RedactedModel. Their repr, str and format
show only the class name and, when present, the case_id. Pydantic errors
pass through safe_errors, which keeps only the location and the error type,
never the input value or the error message.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from annotation_autopsy.benchmark.vocab import CaseId

ErrorLocation = tuple[str | int, ...]
SafeError = tuple[ErrorLocation, str]


def _safe_case_id(model: BaseModel) -> str | None:
    """The model's case_id if it has one and it is a valid CaseId; otherwise None."""
    value = model.__dict__.get("case_id")
    try:
        return CaseId(value) if isinstance(value, str) else None
    except ValueError:
        return None


class RedactedModel(BaseModel):
    """A pydantic model whose printed forms carry no field values."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    def _redacted(self) -> str:
        case_id = _safe_case_id(self)
        shown = f" case_id={case_id}" if case_id is not None else ""
        return f"<{type(self).__name__}{shown} redacted>"

    def __repr__(self) -> str:
        return self._redacted()

    def __str__(self) -> str:
        return self._redacted()

    def __format__(self, format_spec: str) -> str:
        return self._redacted()

    def __repr_args__(self) -> Iterator[tuple[str | None, Any]]:
        case_id = _safe_case_id(self)
        if case_id is not None:
            yield "case_id", case_id

    def __rich_repr__(self) -> Iterator[tuple[str, Any]]:
        case_id = _safe_case_id(self)
        if case_id is not None:
            yield "case_id", case_id


def safe_errors(exc: ValidationError) -> tuple[SafeError, ...]:
    """Location and type of each error, without input values, messages, context or URLs."""
    details = exc.errors(include_input=False, include_url=False, include_context=False)
    return tuple((tuple(item["loc"]), str(item["type"])) for item in details)