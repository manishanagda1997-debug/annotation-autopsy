"""Case_Loader: the engine-facing reader of a Case_Input_File (Req 17; design Mechanism 1).

It takes one file path and nothing else: no gold path, no search for another file. It checks the envelope
``kind`` (a gold key file is refused by it), then looks in every record for a Hidden_Field name, then for missing
and extra fields, and only then validates. Any problem rejects the whole file. Errors carry only a ``case_id``
(when the record has a valid one) and a registered field name, never a value. This module imports only
``vocab``, ``case.schema``, ``case.hidden_names``, pydantic and the standard library.
"""
from __future__ import annotations

import json
from enum import Enum
from pathlib import Path

from pydantic import ValidationError

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.case.schema import CASE_INPUT_FIELDS, KIND, SCHEMA_VERSION, CaseInput
from annotation_autopsy.benchmark.vocab import CaseId, FieldName


class Problem(str, Enum):
    NOT_A_CASE_FILE = "not_a_case_file"
    HIDDEN_FIELD = "hidden_field"
    MISSING_FIELD = "missing_field"
    EXTRA_FIELD = "extra_field"
    INVALID_FIELD = "invalid_field"
    DUPLICATE_CASE = "duplicate_case"


class CaseLoadError(ValueError):
    """The whole file is rejected. Holds a problem kind, and a case id and field name when known."""

    def __init__(self, problem: Problem, case_id: CaseId | None = None, field: FieldName | None = None) -> None:
        self.problem, self.case_id, self.field = problem, case_id, field
        super().__init__(problem.value)

    def __str__(self) -> str:
        return " ".join(str(x) for x in (self.case_id, self.field, self.problem.value) if x is not None)


def _case_id(record: dict) -> CaseId | None:
    value = record.get("case_id")
    try:
        return CaseId(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _field(name: object) -> FieldName | None:
    try:
        return FieldName(name) if isinstance(name, str) else None
    except ValueError:
        return None


def check_record(record: object) -> CaseInput:
    if not isinstance(record, dict):
        raise CaseLoadError(Problem.NOT_A_CASE_FILE)
    case_id = _case_id(record)
    annotation = record.get("annotation")
    keys = list(record) + (list(annotation) if isinstance(annotation, dict) else [])
    hidden = [k for k in keys if k in HIDDEN_FIELD_NAMES]
    if hidden:
        raise CaseLoadError(Problem.HIDDEN_FIELD, case_id, FieldName(hidden[0]))
    missing = [f for f in CASE_INPUT_FIELDS if f not in record]
    if missing:
        raise CaseLoadError(Problem.MISSING_FIELD, case_id, FieldName(missing[0]))
    extra = [k for k in record if k not in CASE_INPUT_FIELDS]
    if extra:
        raise CaseLoadError(Problem.EXTRA_FIELD, case_id, _field(extra[0]))
    try:
        return CaseInput.model_validate(record)
    except ValidationError as error:
        details = error.errors(include_input=False, include_url=False, include_context=False)
        location = details[0]["loc"] if details else ()
        raise CaseLoadError(Problem.INVALID_FIELD, case_id, _field(location[0]) if location else None) from None


def load_cases(path: Path) -> tuple[CaseInput, ...]:
    """Every case of the file at ``path``, or ``CaseLoadError`` for the first problem."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CaseLoadError(Problem.NOT_A_CASE_FILE) from None
    if not isinstance(document, dict) or document.get("kind") != KIND or document.get("schema_version") != SCHEMA_VERSION \
            or set(document) != {"kind", "schema_version", "cases"} or not isinstance(document["cases"], list):
        raise CaseLoadError(Problem.NOT_A_CASE_FILE)
    cases = tuple(check_record(record) for record in document["cases"])
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise CaseLoadError(Problem.DUPLICATE_CASE, CaseId(case.case_id), FieldName("case_id"))
        seen.add(case.case_id)
    return cases
