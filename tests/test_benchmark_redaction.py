"""Unit tests for tools/redaction.py: redacted printing and value-free pydantic errors.

Brought forward from task 5.2 so that the pydantic pin is used before the lock is regenerated.
"""
from __future__ import annotations

import pprint

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from annotation_autopsy.benchmark.tools.redaction import RedactedModel, safe_errors

MARKER = "GOLDMARKER"


class Holder(RedactedModel):
    case_id: str
    expected_outcome: str
    expected_rules: list[str]
    rationale: str


class NoCase(RedactedModel):
    rationale: str


def _printed_forms(obj: object) -> list[str]:
    return [repr(obj), str(obj), format(obj), f"{obj}", f"{obj!r}", f"{obj:>40}", pprint.pformat(obj), pprint.pformat([obj, {"k": obj}])]


@given(text=st.text(min_size=1, max_size=30))
def test_printed_forms_hold_no_values(text: str) -> None:
    value = MARKER + text
    holder = Holder(case_id="abcdefghijkl", expected_outcome=value, expected_rules=[value, "2.1"], rationale=value)
    for form in _printed_forms(holder):
        assert MARKER not in form
        assert "2.1" not in form
        assert form.startswith("<Holder case_id=abcdefghijkl redacted>") or "<Holder case_id=abcdefghijkl redacted>" in form


def test_invalid_case_id_is_not_shown() -> None:
    holder = Holder(case_id=MARKER, expected_outcome="x", expected_rules=[], rationale="y")
    assert repr(holder) == "<Holder redacted>"
    assert repr(NoCase(rationale=MARKER)) == "<NoCase redacted>"


def test_model_dump_still_gives_values_for_writers() -> None:
    holder = Holder(case_id="abcdefghijkl", expected_outcome=MARKER, expected_rules=[], rationale="r")
    assert holder.model_dump()["expected_outcome"] == MARKER


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        NoCase.model_validate({"rationale": "r", "extra": "x"})


@given(text=st.text(min_size=1, max_size=30))
def test_validation_errors_never_echo_input(text: str) -> None:
    bad = {"case_id": 5, "expected_outcome": [MARKER + text], "expected_rules": MARKER + text, "rationale": {"x": MARKER}, "spare": MARKER}
    with pytest.raises(ValidationError) as caught:
        Holder.model_validate(bad)
    assert MARKER not in str(caught.value)
    errors = safe_errors(caught.value)
    assert errors
    for loc, kind in errors:
        assert isinstance(kind, str) and MARKER not in kind
        assert all(MARKER not in str(part) for part in loc)
    assert {loc[0] for loc, _ in errors} >= {"case_id", "expected_outcome", "expected_rules", "rationale", "spare"}