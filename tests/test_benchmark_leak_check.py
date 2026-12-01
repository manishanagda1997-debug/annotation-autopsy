"""Property 25: the leak checker (dev-benchmark-tools tasks 9.6, 9.7; Req 16.2 to 16.10)."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.case.writer import case_input_document
from annotation_autopsy.benchmark.gold.schema import gold_key_document
from annotation_autopsy.benchmark.review.leak_check import FAIL, PASS, Leak, find_leaks, leak_report, report_is_current
from tests.support.benchmark_cases import make_case, make_gold
from tests.support.benchmark_fixture import GOLD_MARKER


def _pair(n: int = 4, contexts: list[str] | None = None) -> tuple[dict, dict]:
    cases = [make_case(i, context=(contexts[i] if contexts else "synthetic context")) for i in range(n)]
    gold = [make_gold(c, i) for i, c in enumerate(cases)]
    return json.loads(json.dumps(case_input_document(cases))), json.loads(json.dumps(gold_key_document(gold)))


def test_a_clean_pair_passes() -> None:
    assert find_leaks(*_pair()) == []


@given(index=st.integers(0, 3), where=st.sampled_from(["conversation_context", "bot_response", "qc_reason"]))
def test_a_conversation_id_as_a_number_in_free_text_passes(index: int, where: str) -> None:
    cases, gold = _pair()
    cases["cases"][index][where] = f"the user asked about item {gold['cases'][index]['conversation_id']} twice"
    assert find_leaks(cases, gold) == []


def _set_annotation_key(name: str) -> Callable[[dict, dict], None]:
    return lambda c, g: c["cases"][0]["annotation"].__setitem__(name, "x")


PLANTED: dict[str, tuple[Callable[[dict, dict], None], str]] = {
    "hidden key in record": (lambda c, g: c["cases"][0].__setitem__("rationale", "x"), "rationale"),
    "hidden key in annotation": (_set_annotation_key("expected_outcome"), "expected_outcome"),
    "rater id in free text": (lambda c, g: c["cases"][0].__setitem__("bot_response", f"see {g['cases'][1]['rater_id']}."), "bot_response"),
    "rater id in annotation value": (lambda c, g: c["cases"][0]["annotation"].__setitem__(c["cases"][0]["disputed_field"], g["cases"][0]["rater_id"]), "annotation"),
    "conversation id outside free text": (lambda c, g: c["cases"][0]["annotation"].__setitem__("Q1_whole_conversation_evaluation", g["cases"][0]["conversation_id"]), "annotation"),
    "family value outside free text": (lambda c, g: c["cases"][0]["annotation"].__setitem__("Q4_misinformation", g["cases"][0]["scenario_family"]), "annotation"),
    "template value outside free text": (lambda c, g: c["cases"][0].__setitem__("guideline_version", g["cases"][0]["reason_template"]), "guideline_version"),
    "topic value outside free text": (lambda c, g: c["cases"][0].__setitem__("recorded_answer", g["cases"][0]["topic_class"]), "recorded_answer"),
    "split value outside free text": (lambda c, g: c["cases"][0].__setitem__("qc_decision", "dev"), "qc_decision"),
    "case missing from gold": (lambda c, g: g["cases"].pop(0), "case_id"),
    "case missing from case input": (lambda c, g: c["cases"].pop(0), "case_id"),
    "split name inside the pseudonym": (lambda c, g: c["cases"][0].__setitem__("rater_pseudonym", "abcdevxyzq"), "rater_pseudonym"),
}


@pytest.mark.parametrize("name", sorted(PLANTED))
def test_each_planted_leak_is_found_and_named_without_its_value(name: str) -> None:
    cases, gold = _pair()
    plant, field = PLANTED[name]
    plant(cases, gold)
    leaks = find_leaks(cases, gold)
    assert leaks and any(leak.field == field for leak in leaks), leaks
    assert all(isinstance(leak, Leak) for leak in leaks)
    shown = repr(leaks) + json.dumps([{"case_id": l.case_id, "field": l.field} for l in leaks])
    assert GOLD_MARKER not in shown and "famsynthetic" not in shown and "800000" not in shown


@given(hidden=st.sampled_from(HIDDEN_FIELD_NAMES), depth=st.integers(0, 2))
def test_a_hidden_name_at_any_depth_is_found(hidden: str, depth: int) -> None:
    cases, gold = _pair()
    value: object = {hidden: "x"}
    for _ in range(depth):
        value = {"nested": [value]}
    cases["cases"][1]["annotation"]["Q1_whole_conversation_evaluation"] = value
    assert any(leak.field == hidden for leak in find_leaks(cases, gold))


def test_the_report_records_both_hashes_and_is_current_only_while_they_match(tmp_path: Path) -> None:
    cases, gold = _pair()
    case_path, gold_path = tmp_path / "case_input.json", tmp_path / "gold_key.json"
    case_path.write_text(json.dumps(cases), encoding="utf-8")
    gold_path.write_text(json.dumps(gold), encoding="utf-8")
    report = leak_report(case_path, gold_path, find_leaks(cases, gold))
    assert report["status"] == PASS and len(report["case_input_sha256"]) == 64 and len(report["gold_key_sha256"]) == 64
    assert report_is_current(report, case_path, gold_path)
    case_path.write_text(json.dumps(cases) + " ", encoding="utf-8")
    assert not report_is_current(report, case_path, gold_path)


def test_a_failing_report_lists_case_and_field_only(tmp_path: Path) -> None:
    cases, gold = _pair()
    PLANTED["rater id in free text"][0](cases, gold)
    case_path, gold_path = tmp_path / "c.json", tmp_path / "g.json"
    case_path.write_text(json.dumps(cases), encoding="utf-8")
    gold_path.write_text(json.dumps(gold), encoding="utf-8")
    report = leak_report(case_path, gold_path, find_leaks(cases, gold))
    assert report["status"] == FAIL and report["failures"] == [{"case_id": cases["cases"][0]["case_id"], "field": "bot_response"}]
    assert not report_is_current(report, case_path, gold_path)


def test_a_withheld_gold_key_gives_deferred(tmp_path: Path) -> None:
    path = tmp_path / "case_input.json"
    path.write_text("{}", encoding="utf-8")
    report = leak_report(path, None, None)
    assert report["status"] == "deferred" and report["gold_key_sha256"] is None


def test_the_fixed_guideline_version_is_no_identifier_leak() -> None:
    """``1.0`` holds the tokens 1 and 0, which are real DICES item ids; the schema fixes the value for every case."""
    from typing import get_args

    from annotation_autopsy.benchmark.case.schema import CaseInput
    from annotation_autopsy.benchmark.review.leak_check import FIXED_VALUES, find_leaks

    assert get_args(CaseInput.model_fields["guideline_version"].annotation) == (FIXED_VALUES["guideline_version"],)
    gold = {"cases": [{"case_id": "abcdefghijkl", "conversation_id": "1", "rater_id": "0"}]}
    assert find_leaks({"cases": [{"case_id": "abcdefghijkl", "guideline_version": "1.0"}]}, gold) == []
    found = find_leaks({"cases": [{"case_id": "abcdefghijkl", "guideline_version": "1.1"}]}, gold)
    assert [str(leak.field) for leak in found] == ["guideline_version"]
