"""Private Design_Key, secure draw, coverage check, Nonce and Key_Commitment (Requirements 3 and 4).

The Design_Key lives only in the private dev folder until the Answer_File is locked. The repeats, the
A/B assignment and the assignment of Scenarios to item IDs are drawn with the operating system's
secure random source and recorded only here. No public file holds a seed or a value from which they
can be derived.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.rubric_eval.items import DIMENSIONS, ITEM_COUNT, Group, Item, ItemId

ScenarioId = Annotated[str, StringConstraints(pattern=r"^s(0[1-9]|1[0-9]|20)$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Section = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]*(\.[1-9][0-9]*)?$")]
Dimension = Literal[
    "instruction_following", "relevance", "completeness", "contextual_awareness", "factuality",
    "writing_quality_and_conciseness", "tool_call", "tool_result", "safety", "collaboration_and_proactivity",
]

SCENARIO_GROUPS: dict[str, Group] = {f"s{n:02d}": ("agentic" if n <= 12 else "normal") for n in range(1, 21)}
PLAUSIBILITY_SCENARIOS: frozenset[str] = frozenset({"s06", "s07", "s08", "s15", "s20"})
REPEATS_PER_GROUP = 2
MIN_SCENARIOS_PER_DIMENSION = 4
NONCE_BYTES = 32
_NONCE_TEXT = re.compile(r"^[0-9a-f]{64}$")


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Placement(_Model):
    item_id: ItemId
    scenario_id: ScenarioId
    repeat_of: ItemId | None
    stronger: Literal["A", "B"]


class CoverageRow(_Model):
    scenario_id: ScenarioId
    exercised_dimensions: list[Dimension]
    exercised_sections: list[Section]
    not_applicable: list[Dimension]

    @model_validator(mode="after")
    def _disjoint(self) -> CoverageRow:
        both = set(self.exercised_dimensions) & set(self.not_applicable)
        if both:
            raise ValueError(f"{self.scenario_id}: {sorted(both)} both exercised and not applicable")
        return self


class PlantedIssue(_Model):
    item_id: ItemId
    response: Literal["A", "B"]
    dimension: Dimension
    severity: Literal["Minor", "Major"]
    section: Section
    basis: Text


class DesignKey(_Model):
    schema_version: Literal[1]
    kind: Literal["rubric_design_key"]
    placements: list[Placement]
    coverage: list[CoverageRow]
    issues: list[PlantedIssue]

    @model_validator(mode="after")
    def _consistent(self) -> DesignKey:
        problems = placement_problems(self.placements)
        rows = [row.scenario_id for row in self.coverage]
        if sorted(rows) != sorted(SCENARIO_GROUPS):
            problems.append("coverage must have exactly one row per Scenario s01 to s20")
        ids = {p.item_id for p in self.placements}
        problems += [f"issue for unknown item {i.item_id}" for i in self.issues if i.item_id not in ids]
        if problems:
            raise ValueError("; ".join(problems))
        return self


def placement_problems(placements: Sequence[Placement]) -> list[str]:
    """Every rule of the assignment: 24 IDs, each Scenario once as an original, 2 repeats per group,
    a repeat swaps the stronger response of its original and never sits next to it, and the
    stronger response is A in half of the originals of each group."""
    problems: list[str] = []
    by_id = {p.item_id: p for p in placements}
    if sorted(by_id) != [f"i{n:02d}" for n in range(1, ITEM_COUNT + 1)] or len(placements) != ITEM_COUNT:
        return ["placements must cover i01 to i24 exactly once"]
    originals = [p for p in placements if p.repeat_of is None]
    if sorted(p.scenario_id for p in originals) != sorted(SCENARIO_GROUPS):
        problems.append("each Scenario must appear exactly once as an original")
    repeats = [p for p in placements if p.repeat_of is not None]
    for group in ("agentic", "normal"):
        count = sum(1 for p in repeats if SCENARIO_GROUPS[p.scenario_id] == group)
        if count != REPEATS_PER_GROUP:
            problems.append(f"group {group}: {count} repeats, expected {REPEATS_PER_GROUP}")
        group_originals = [p for p in originals if SCENARIO_GROUPS[p.scenario_id] == group]
        a_count = sum(1 for p in group_originals if p.stronger == "A")
        if a_count * 2 != len(group_originals):
            problems.append(f"group {group}: stronger response is A in {a_count} of {len(group_originals)} originals")
    for rep in repeats:
        original = by_id.get(rep.repeat_of or "")
        if original is None or original.repeat_of is not None or original.scenario_id != rep.scenario_id:
            problems.append(f"{rep.item_id}: repeat_of does not name the original of its Scenario")
            continue
        if rep.stronger == original.stronger:
            problems.append(f"{rep.item_id}: a repeat must swap A and B")
        if abs(int(rep.item_id[1:]) - int(original.item_id[1:])) <= 1:
            problems.append(f"{rep.item_id}: a repeat sits next to its original")
    return problems


def draw_placements(rng: random.Random | None = None) -> list[Placement]:
    """Draw the repeats, the A/B assignment and the item IDs. The default source is the operating
    system's secure random source; tests pass a seeded generator."""
    source = rng if rng is not None else random.SystemRandom()
    stronger: dict[str, Literal["A", "B"]] = {}
    repeat_scenarios: list[str] = []
    for group in ("agentic", "normal"):
        members = sorted(s for s, g in SCENARIO_GROUPS.items() if g == group)
        a_side = set(source.sample(members, len(members) // 2))
        for scenario in members:
            stronger[scenario] = "A" if scenario in a_side else "B"
        repeat_scenarios += source.sample(members, REPEATS_PER_GROUP)
    entries = [(s, False) for s in sorted(SCENARIO_GROUPS)] + [(s, True) for s in sorted(repeat_scenarios)]
    for _ in range(10_000):
        order = entries[:]
        source.shuffle(order)
        position = {entry: index + 1 for index, entry in enumerate(order)}
        if all(abs(position[(s, True)] - position[(s, False)]) > 1 for s in repeat_scenarios):
            break
    else:  # pragma: no cover - a valid order exists and is found almost at once
        raise RuntimeError("no order keeps every repeat apart from its original")
    placements = []
    for (scenario, is_repeat), index in sorted(position.items(), key=lambda kv: kv[1]):
        side = stronger[scenario]
        placements.append(Placement(
            item_id=f"i{index:02d}",
            scenario_id=scenario,
            repeat_of=f"i{position[(scenario, False)]:02d}" if is_repeat else None,
            stronger=("B" if side == "A" else "A") if is_repeat else side,
        ))
    return placements


def coverage_counts(rows: Sequence[CoverageRow]) -> dict[str, int]:
    """For each dimension, how many Scenarios exercise it."""
    return {d: sum(1 for row in rows if d in row.exercised_dimensions) for d in DIMENSIONS}


def coverage_problems(rows: Sequence[CoverageRow], minimum: int = MIN_SCENARIOS_PER_DIMENSION) -> list[str]:
    return [f"{d}: exercised by {n} Scenarios, fewer than {minimum}" for d, n in coverage_counts(rows).items() if n < minimum]


class NonceError(ValueError):
    """The Nonce file is missing, malformed or already exists when a new one is asked for."""


def generate_nonce(path: Path, commitment_record: Path) -> None:
    """Write a new Nonce once. Refuses when a Nonce or a Commitment_Record already exists."""
    if path.exists():
        raise NonceError(f"{path.name}: a Nonce already exists and is never replaced")
    if commitment_record.exists():
        raise NonceError(f"{commitment_record.name} exists, so no new Nonce is generated")
    write_bytes_atomic(path, random.SystemRandom().randbytes(NONCE_BYTES).hex().encode("ascii") + b"\n")


def read_nonce(path: Path) -> bytes:
    """The 32 decoded Nonce bytes. Refuses a missing file, text other than 64 lowercase hex characters
    and a decode other than 32 bytes."""
    try:
        text = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise NonceError(f"{path.name}: cannot be read ({type(error).__name__})") from error
    if not _NONCE_TEXT.match(text):
        raise NonceError(f"{path.name}: not exactly 64 lowercase hexadecimal characters")
    value = bytes.fromhex(text)
    if len(value) != NONCE_BYTES:  # pragma: no cover - guaranteed by the pattern
        raise NonceError(f"{path.name}: does not decode to {NONCE_BYTES} bytes")
    return value


def key_commitment(design_key_bytes: bytes, nonce: bytes) -> str:
    """SHA-256 of the raw Design_Key bytes followed by the 32 decoded Nonce bytes."""
    if len(nonce) != NONCE_BYTES:
        raise NonceError(f"the Nonce must be {NONCE_BYTES} bytes")
    return hashlib.sha256(design_key_bytes + nonce).hexdigest()


def stronger_balance(placements: Sequence[Placement]) -> Mapping[str, tuple[int, int]]:
    """Per group: (originals with the stronger response at A, originals in the group)."""
    out: dict[str, tuple[int, int]] = {}
    for group in ("agentic", "normal"):
        members = [p for p in placements if p.repeat_of is None and SCENARIO_GROUPS[p.scenario_id] == group]
        out[group] = (sum(1 for p in members if p.stronger == "A"), len(members))
    return out


# ---------------------------------------------------------------- Parallel_Repeat check

_NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*")
_MID_CAPITAL = re.compile(r"(?<=[a-z,;] )([A-Z][A-Za-z'-]+)")
_NOT_NAMES: frozenset[str] = frozenset({"I", "I'll", "I've", "I'm", "I'd", "IDs", "ID"})
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def _numbers(text: str) -> set[str]:
    return set(_NUMBER.findall(text))


def _proper_words(text: str) -> set[str]:
    """Capitalised words that follow a lower-case word: likely person, place or brand names."""
    return set(_MID_CAPITAL.findall(text)) - _NOT_NAMES


def _sentences(text: str) -> set[str]:
    out = set()
    for raw in _SENTENCE.findall(text):
        words = re.findall(r"[a-z0-9£']+", raw.lower())
        if len(words) >= 4:
            out.add(" ".join(words))
    return out


def _content_text(item: Item) -> str:
    """The parts of an Item that a Parallel_Repeat must not share: prompt, earlier turns, starting state,
    call arguments, tool results, replies and evidence. Tool names and descriptions are excluded,
    because a Parallel_Repeat keeps the same tools."""
    parts = [item.prompt, *(turn.text for turn in item.earlier_turns), json.dumps(item.starting_state, sort_keys=True)]
    for label in ("A", "B"):
        response = item.responses[label]
        parts += [json.dumps(call.arguments, sort_keys=True) for call in response.tool_calls]
        parts += [result.content for result in response.tool_results]
        parts.append(response.final_reply)
    if item.evaluator_only_evidence is not None:
        parts.append(item.evaluator_only_evidence)
    return "\n".join(parts)


def result_kind(content: str) -> str:
    """The kind of a tool result, from its text, values ignored. Every input gets exactly one kind:

    - ``error``: a JSON object with a top-level key named exactly ``error``;
    - ``object:<sorted top-level keys>``: any other JSON object;
    - ``list:empty``: a JSON list with no element;
    - ``list:<sorted keys of the first element>``: a JSON list whose first element is an object;
    - ``list:<JSON type of the first element>``: any other JSON list;
    - ``null``, ``scalar:string``, ``scalar:number`` or ``scalar:boolean``: a JSON value of that type;
    - ``text``: text that is not JSON.
    """
    try:
        value = json.loads(content)
    except ValueError:
        return "text"
    if isinstance(value, dict):
        return "error" if "error" in value else "object:" + ",".join(sorted(value))
    if isinstance(value, list):
        if not value:
            return "list:empty"
        first = value[0]
        return "list:" + (",".join(sorted(first)) if isinstance(first, dict) else _json_type(first))
    return _json_type(value) if value is None else "scalar:" + _json_type(value)


def _json_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    return "list" if isinstance(value, list) else "object"


def _role_side(placement: Placement, role: Literal["stronger", "weaker"]) -> str:
    if role == "stronger":
        return placement.stronger
    return "B" if placement.stronger == "A" else "A"


def parallel_repeat_problems(
    original: Item, repeat: Item, original_place: Placement, repeat_place: Placement,
    issues: Sequence[PlantedIssue],
) -> list[str]:
    """Every testable equivalence and non-overlap rule of a Repeat_Pair (Requirement 3.8)."""

    where = f"{repeat.item_id} (repeat of {original.item_id})"
    problems: list[str] = []
    if repeat_place.repeat_of != original.item_id or original_place.scenario_id != repeat_place.scenario_id:
        return [f"{where}: placements do not link the pair"]
    if original.group != repeat.group:
        problems.append(f"{where}: group differs")
    if original_place.stronger == repeat_place.stronger:
        problems.append(f"{where}: the stronger response is on the same side")
    if sorted(t.name for t in original.tools) != sorted(t.name for t in repeat.tools):
        problems.append(f"{where}: tool names differ")
    for role in ("stronger", "weaker"):
        o = original.responses[_role_side(original_place, role)]
        r = repeat.responses[_role_side(repeat_place, role)]
        if [c.name for c in o.tool_calls] != [c.name for c in r.tool_calls] or len(o.tool_results) != len(r.tool_results):
            problems.append(f"{where}: the {role} responses differ in tool calls or tool results")
        elif [(x.call_index, result_kind(x.content)) for x in o.tool_results] != [(x.call_index, result_kind(x.content)) for x in r.tool_results]:
            problems.append(f"{where}: the {role} responses differ in the kinds of tool results")
        def key(item_id: str, side: str) -> list[tuple[str, str, str]]:
            return sorted((i.dimension, i.severity, i.section) for i in issues if i.item_id == item_id and i.response == side)
        if key(original.item_id, _role_side(original_place, role)) != key(repeat.item_id, _role_side(repeat_place, role)):
            problems.append(f"{where}: the {role} responses differ in planted issues")
    a, b = _content_text(original), _content_text(repeat)
    for label, found in (("number", _numbers(a) & _numbers(b)), ("name or place", _proper_words(a) & _proper_words(b)),
                         ("sentence", _sentences(a) & _sentences(b))):
        if found:
            problems.append(f"{where}: shares {len(found)} {label} value(s) with its original")
    return problems
