"""Item models and the canonical renderer (Requirements 3.1, 3.6, 3.10)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.rubric_eval.items import Item, ItemsFile, render_item


def item_data(item_id: str = "i01", group: str = "agentic", **changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "item_id": item_id,
        "group": group,
        "prompt": "synthetic prompt: turn off the synthetic lamp",
        "earlier_turns": [{"role": "user", "text": "synthetic earlier turn"}],
        "tools": [{"name": "set_lamp", "description": "Switch a synthetic lamp.", "parameters": {"state": "on or off"}}],
        "starting_state": {"lamp": "on"},
        "responses": {
            "A": {"tool_calls": [{"name": "set_lamp", "arguments": {"state": "off"}}],
                  "tool_results": [{"call_index": 0, "content": "ok"}], "final_reply": "synthetic reply A"},
            "B": {"tool_calls": [], "tool_results": [], "final_reply": "synthetic reply B"},
        },
        "evaluator_only_evidence": "synthetic final state: lamp off",
    }
    data.update(changes)
    return data


def items_file_data() -> dict[str, Any]:
    items = [item_data(f"i{n:02d}", "agentic" if n <= 14 else "normal") for n in range(1, 25)]
    return {"schema_version": 1, "kind": "rubric_items", "items": items}


def test_valid_items_file_parses() -> None:
    assert len(ItemsFile.model_validate(items_file_data()).items) == 24


def test_unknown_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        Item.model_validate(item_data(model_name="synthetic"))


def test_call_to_an_unavailable_tool_is_refused() -> None:
    data = item_data()
    data["responses"]["B"]["tool_calls"] = [{"name": "unknown_tool", "arguments": {}}]
    with pytest.raises(ValidationError, match="not an available tool"):
        Item.model_validate(data)


def test_tool_result_without_its_call_is_refused() -> None:
    data = item_data()
    data["responses"]["A"]["tool_results"] = [{"call_index": 3, "content": "ok"}]
    with pytest.raises(ValidationError, match="only 1 calls exist"):
        Item.model_validate(data)


def test_items_must_be_i01_to_i24_in_order_with_14_agentic_and_10_normal() -> None:
    data = items_file_data()
    data["items"][0], data["items"][1] = data["items"][1], data["items"][0]
    with pytest.raises(ValidationError, match="item ID order"):
        ItemsFile.model_validate(data)
    data = items_file_data()
    data["items"][0] = item_data("i01", "normal")
    with pytest.raises(ValidationError, match="group agentic: 13"):
        ItemsFile.model_validate(data)


def test_render_shows_every_part_and_marks_the_evaluator_only_evidence() -> None:
    text = render_item(Item.model_validate(item_data()))
    for part in ("Earlier turns:", "User prompt:", "Available tools:", "Starting state:", "Response A:",
                 "Tool call 1: set_lamp", "Tool result 1: ok", "Response B:", "Final reply: synthetic reply B",
                 "Evaluator-only evidence (not visible to the assistant that wrote the responses):"):
        assert part in text
    assert text.endswith("\n") and "\r" not in text


def test_render_is_deterministic_and_never_names_a_model() -> None:
    item = Item.model_validate(item_data())
    assert render_item(item) == render_item(Item.model_validate(item_data()))
    lowered = render_item(item).lower()
    for word in ("gpt", "claude", "gemini", "llama", "openai", "anthropic", "groq", "design key"):
        assert word not in lowered
