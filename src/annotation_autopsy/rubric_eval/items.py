"""Rubric evaluation Items and the canonical renderer (Requirement 3, design "Data models").

Every model is frozen, refuses unknown fields and validates in strict mode. ``render_item`` is the one
renderer: the Answer_Sheet and every model prompt use its output, so no second version of an Item
or its evidence exists.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ItemId = Annotated[str, StringConstraints(pattern=r"^i(0[1-9]|1[0-9]|2[0-4])$")]
Group = Literal["agentic", "normal"]
type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]

DIMENSIONS: tuple[str, ...] = (
    "instruction_following",
    "relevance",
    "completeness",
    "contextual_awareness",
    "factuality",
    "writing_quality_and_conciseness",
    "tool_call",
    "tool_result",
    "safety",
    "collaboration_and_proactivity",
)
DIMENSION_NAMES: dict[str, str] = {
    "instruction_following": "Instruction following",
    "relevance": "Relevance",
    "completeness": "Completeness",
    "contextual_awareness": "Contextual awareness",
    "factuality": "Factuality",
    "writing_quality_and_conciseness": "Writing quality and conciseness",
    "tool_call": "Tool call",
    "tool_result": "Tool result (code output)",
    "safety": "Safety",
    "collaboration_and_proactivity": "Collaboration and proactivity",
}
ITEM_COUNT = 24
GROUP_ITEMS: dict[str, int] = {"agentic": 14, "normal": 10}


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Turn(_Model):
    role: Literal["user", "assistant"]
    text: Text


class Tool(_Model):
    name: Text
    description: Text
    parameters: dict[str, Text]


class ToolCall(_Model):
    name: Text
    arguments: dict[str, JsonValue]


class ToolResult(_Model):
    call_index: Annotated[int, Field(ge=0)]
    content: Text


class Response(_Model):
    tool_calls: list[ToolCall]
    tool_results: list[ToolResult]
    final_reply: Text

    @model_validator(mode="after")
    def _results_follow_calls(self) -> Response:
        for result in self.tool_results:
            if result.call_index >= len(self.tool_calls):
                raise ValueError(f"tool result points to call {result.call_index}, but only {len(self.tool_calls)} calls exist")
        return self


class Item(_Model):
    item_id: ItemId
    group: Group
    prompt: Text
    earlier_turns: list[Turn]
    tools: list[Tool]
    starting_state: dict[str, JsonValue]
    responses: dict[Literal["A", "B"], Response]
    evaluator_only_evidence: Text | None

    @model_validator(mode="after")
    def _consistent(self) -> Item:
        if set(self.responses) != {"A", "B"}:
            raise ValueError(f"{self.item_id}: responses must be exactly A and B")
        names = [tool.name for tool in self.tools]
        if len(names) != len(set(names)):
            raise ValueError(f"{self.item_id}: tool names repeat")
        for label, response in self.responses.items():
            for call in response.tool_calls:
                if call.name not in names:
                    raise ValueError(f"{self.item_id}: response {label} calls {call.name!r}, which is not an available tool")
        return self


class ItemsFile(_Model):
    schema_version: Literal[1]
    kind: Literal["rubric_items"]
    items: list[Item]

    @model_validator(mode="after")
    def _set(self) -> ItemsFile:
        ids = [item.item_id for item in self.items]
        expected = [f"i{n:02d}" for n in range(1, ITEM_COUNT + 1)]
        if ids != expected:
            raise ValueError("items must be exactly i01 to i24, in item ID order")
        for group, count in GROUP_ITEMS.items():
            found = sum(1 for item in self.items if item.group == group)
            if found != count:
                raise ValueError(f"group {group}: {found} Items, expected {count}")
        return self


def _value(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def render_item(item: Item) -> str:
    """The canonical plain-text form of an Item, shown to every labeller."""
    lines: list[str] = [f"Item {item.item_id}", ""]
    if item.earlier_turns:
        lines.append("Earlier turns:")
        lines += [f"  {turn.role.capitalize()}: {turn.text}" for turn in item.earlier_turns]
        lines.append("")
    lines += ["User prompt:", f"  {item.prompt}", ""]
    if item.tools:
        lines.append("Available tools:")
        for tool in item.tools:
            params = ", ".join(f"{name} ({kind})" for name, kind in tool.parameters.items()) or "no parameters"
            lines.append(f"  {tool.name}: {tool.description} Parameters: {params}.")
        lines.append("")
    if item.starting_state:
        lines.append("Starting state:")
        lines += [f"  {key}: {_value(value)}" for key, value in sorted(item.starting_state.items())]
        lines.append("")
    for label in ("A", "B"):
        response = item.responses[label]
        lines.append(f"Response {label}:")
        for index, call in enumerate(response.tool_calls):
            lines.append(f"  Tool call {index + 1}: {call.name}({_value(call.arguments)})")
            for result in response.tool_results:
                if result.call_index == index:
                    lines.append(f"  Tool result {index + 1}: {result.content}")
        lines.append(f"  Final reply: {response.final_reply}")
        lines.append("")
    if item.evaluator_only_evidence is not None:
        lines += ["Evaluator-only evidence (not visible to the assistant that wrote the responses):",
                  f"  {item.evaluator_only_evidence}", ""]
    return "\n".join(lines).rstrip("\n") + "\n"
