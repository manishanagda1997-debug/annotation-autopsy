"""Unit tests for tools/output.py: closed messages, typed slots, safe errors (task 5.2; Req 21.1 to 21.5)."""
from __future__ import annotations

import io

import pytest

from annotation_autopsy.benchmark.tools.output import CATALOGUE, BenchmarkError, ClassName, Reporter, excepthook
from annotation_autopsy.benchmark.vocab import CaseId, CheckName, FieldName, FileLabel, MsgId

MARKER = "GOLDMARKER"


def _reporter() -> tuple[Reporter, io.StringIO, io.StringIO]:
    out, err = io.StringIO(), io.StringIO()
    return Reporter(out, err), out, err


def test_every_catalogue_id_has_a_template() -> None:
    assert set(CATALOGUE) == set(MsgId)


def test_a_message_with_safe_values_is_printed() -> None:
    reporter, out, err = _reporter()
    reporter.say(MsgId.CASE_FIELD_PROBLEM, case_id=CaseId("abcdefghijkl"), field=FieldName("rationale"))
    reporter.say(MsgId.COUNT_REPORTED, file=FileLabel("case_input.json"), count=20)
    assert err.getvalue() == "abcdefghijkl: rationale is not valid\n"
    assert out.getvalue() == "case_input.json: 20\n"


@pytest.mark.parametrize("fields", [
    {"case_id": MARKER, "field": FieldName("rationale")},                 # plain str, not a CaseId
    {"case_id": CaseId("abcdefghijkl"), "field": MARKER},                 # plain str, not a FieldName
    {"case_id": CaseId("abcdefghijkl")},                                  # a slot left empty
    {"case_id": CaseId("abcdefghijkl"), "field": FieldName("rationale"), "value": MARKER},  # an extra slot
])
def test_a_free_value_is_refused_before_anything_prints(fields: dict) -> None:
    reporter, out, err = _reporter()
    with pytest.raises(TypeError):
        reporter.say(MsgId.CASE_FIELD_PROBLEM, **fields)
    with pytest.raises(TypeError):
        BenchmarkError(MsgId.CASE_FIELD_PROBLEM, **fields)
    assert out.getvalue() == err.getvalue() == ""


def test_counts_must_be_plain_integers() -> None:
    reporter, _, _ = _reporter()
    for bad in (True, 2.0, "3"):
        with pytest.raises(TypeError):
            reporter.say(MsgId.COUNT_REPORTED, file=FileLabel("a.json"), count=bad)


def test_no_free_text_method_exists() -> None:
    public = {name for name in dir(Reporter) if not name.startswith("_")}
    assert public == {"say", "error", "errors", "internal", "emit_conversation", "disclose"}


def test_an_error_prints_its_message_and_returns_its_exit_code() -> None:
    reporter, _, err = _reporter()
    assert reporter.error(BenchmarkError(MsgId.FILE_EXISTS, file=FileLabel("gold_key.json"))) == 2
    assert reporter.error(BenchmarkError(MsgId.LOCK_REFUSED, reason=CheckName("lock_missing"), file=FileLabel("lock_record.r1.json"))) == 3
    assert "gold_key.json already exists" in err.getvalue()


def test_an_error_text_holds_only_the_message_id() -> None:
    error = BenchmarkError(MsgId.RATIONALE_LABEL_PROBLEM, case_id=CaseId("abcdefghijkl"))
    assert str(error) == "rationale_label_problem" and "abcdefghijkl" not in repr(error)


def test_an_internal_error_shows_the_class_name_only() -> None:
    reporter, out, err = _reporter()
    assert reporter.internal(KeyError(MARKER)) == 70
    assert err.getvalue() == "internal error: KeyError\n" and out.getvalue() == ""


def test_the_excepthook_prints_no_text_or_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    try:
        raise ValueError(MARKER)
    except ValueError as exc:
        excepthook(type(exc), exc, exc.__traceback__)
    captured = capsys.readouterr()
    assert captured.err == "internal error: ValueError\n" and MARKER not in captured.out + captured.err


@pytest.mark.parametrize("value", ["", "1abc", "a b", "x" * 81, "a.b"])
def test_class_names_are_checked(value: str) -> None:
    with pytest.raises(ValueError):
        ClassName(value)
