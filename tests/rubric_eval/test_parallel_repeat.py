"""Parallel_Repeat equivalence and non-overlap check (Requirement 3.8; design testing strategy)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from annotation_autopsy.rubric_eval.design_key import Placement, PlantedIssue, parallel_repeat_problems
from annotation_autopsy.rubric_eval.items import Item


def _item(item_id: str, name: str, number: str, strong: str) -> dict[str, Any]:
    good = {"tool_calls": [{"name": "send_text", "arguments": {"contact": name}}],
            "tool_results": [{"call_index": 0, "content": f"sent to {name} at {number}"}],
            "final_reply": f"Your note went to {name}."}
    weak = {"tool_calls": [], "tool_results": [], "final_reply": f"Which contact do you mean, {name} or someone else?"}
    weak_side = "B" if strong == "A" else "A"
    return {"item_id": item_id, "group": "agentic", "prompt": f"synthetic request about {name}", "earlier_turns": [],
            "tools": [{"name": "send_text", "description": "Send a synthetic text.", "parameters": {"contact": "name"}}],
            "starting_state": {"number": number}, "responses": {strong: good, weak_side: weak}, "evaluator_only_evidence": None}


ORIGINAL = _item("i03", "Wren", "1111", "A")
REPEAT = _item("i09", "Tamsin", "2222", "B")
PLACE_O = Placement(item_id="i03", scenario_id="s02", repeat_of=None, stronger="A")
PLACE_R = Placement(item_id="i09", scenario_id="s02", repeat_of="i03", stronger="B")
ISSUES = [PlantedIssue(item_id="i03", response="B", dimension="collaboration_and_proactivity", severity="Minor", section="3.10", basis="synthetic"),
          PlantedIssue(item_id="i09", response="A", dimension="collaboration_and_proactivity", severity="Minor", section="3.10", basis="synthetic")]


def _check(original: dict[str, Any] = ORIGINAL, repeat: dict[str, Any] = REPEAT, place_r: Placement = PLACE_R,
           issues: list[PlantedIssue] = ISSUES) -> list[str]:
    return parallel_repeat_problems(Item.model_validate(original), Item.model_validate(repeat), PLACE_O, place_r, issues)


def test_valid_pair_passes_although_the_tool_definitions_are_shared() -> None:
    assert _check() == []


def test_stronger_response_on_the_same_side_is_refused() -> None:
    assert any("same side" in p for p in _check(place_r=PLACE_R.model_copy(update={"stronger": "A"})))


def test_different_tool_calls_for_a_role_are_refused() -> None:
    repeat = copy.deepcopy(REPEAT)
    repeat["responses"]["B"]["tool_calls"].append({"name": "send_text", "arguments": {"contact": "Tamsin"}})
    assert any("stronger responses differ in tool calls" in p for p in _check(repeat=repeat))


def test_different_planted_issues_for_a_role_are_refused() -> None:
    issues = [ISSUES[0], ISSUES[1].model_copy(update={"severity": "Major"})]
    assert any("weaker responses differ in planted issues" in p for p in _check(issues=issues))


@pytest.mark.parametrize(("field", "label"), [("number", "number"), ("name", "name or place"), ("sentence", "sentence")])
def test_each_kind_of_shared_content_is_refused(field: str, label: str) -> None:
    repeat = copy.deepcopy(REPEAT)
    if field == "number":
        repeat["starting_state"]["number"] = "1111"
    elif field == "name":
        repeat["prompt"] = "synthetic request about Wren"
    else:
        repeat["responses"]["A"]["final_reply"] = "Which contact do you mean, Wren or someone else?"
    assert any(f"shares 1 {label}" in p or f"shares" in p and label in p for p in _check(repeat=repeat))


def test_unlinked_placements_are_refused() -> None:
    assert _check(place_r=PLACE_R.model_copy(update={"repeat_of": "i05"})) == ["i09 (repeat of i03): placements do not link the pair"]


def test_a_different_kind_of_tool_result_for_a_role_is_refused() -> None:
    repeat = copy.deepcopy(REPEAT)
    repeat["responses"]["B"]["tool_results"] = [{"call_index": 0, "content": '{"error": "synthetic timeout"}'}]
    assert any("stronger responses differ in the kinds of tool results" in p for p in _check(repeat=repeat))


def test_responses_are_compared_by_role_not_by_letter() -> None:
    """The original's stronger response is A and the repeat's is B; comparing A with A would report a
    difference, while the role comparison reports none."""
    assert _check() == []
    repeat = copy.deepcopy(REPEAT)
    repeat["responses"] = {"A": REPEAT["responses"]["B"], "B": REPEAT["responses"]["A"]}
    assert any("differ" in p for p in _check(repeat=repeat))


@pytest.mark.parametrize(("content", "kind"), [
    ('{"error": "x"}', "error"), ('{"b": 1, "a": 2}', "object:a,b"), ('[{"id": 1, "name": "x"}]', "list:id,name"),
    ("[]", "list:empty"), ('["a", "b"]', "list:string"), ("[1]", "list:number"), ("[null]", "list:null"),
    ("plain text", "text"), ("3", "scalar:number"), ('"ok"', "scalar:string"), ("true", "scalar:boolean"), ("null", "null"),
    ('{"error": null}', "error"), ('{"errors": ["x"]}', "object:errors"),
])
def test_result_kind(content: str, kind: str) -> None:
    from annotation_autopsy.rubric_eval.design_key import result_kind
    assert result_kind(content) == kind
