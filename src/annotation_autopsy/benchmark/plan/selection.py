"""Selection_File checks and the Skip_Log (Req 10, 12.4; design "Selection checker").

The Selection_File is author-written and gold-bearing: it pairs conversations with families, and a family fixes the
outcome. Its model never prints its values. The checks never choose, rank or suggest a selection; they only accept
or reject what the author wrote. Each problem names a family and a candidate-list position, never a conversation
text or an outcome. A conversation that is used twice in the run, or is in the Used_IDs_File, is named by its id.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, ValidationError

from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.redaction import RedactedModel, safe_errors
from annotation_autopsy.benchmark.vocab import CheckName, FieldPath, FileLabel, MsgId, Split

KIND = "selection_file"


class SelectionEntry(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    position: int = Field(ge=1)
    conversation_id: str = Field(min_length=1)
    action: Literal["use", "skip"]
    skip_reason: str | None = None


class FamilySelection(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    family_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    entries: tuple[SelectionEntry, ...]


class SelectionFile(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["selection_file"]
    split: Split
    families: tuple[FamilySelection, ...]


@dataclass(frozen=True)
class SelectionProblem:
    family_id: str
    position: int
    check: CheckName


@dataclass(frozen=True)
class Shortfall:
    family_id: str
    selected: int
    planned: int


@dataclass(frozen=True)
class SelectionResult:
    problems: tuple[SelectionProblem, ...]
    shortfalls: tuple[Shortfall, ...]
    reused: tuple[str, ...]  # conversation ids used twice in the run or listed in the Used_IDs_File

    @property
    def passed(self) -> bool:
        return not (self.problems or self.shortfalls or self.reused)


def load_selection_file(path: Path) -> SelectionFile:
    try:
        return SelectionFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None
    except ValidationError as error:
        location, kind = safe_errors(error)[0]
        raise BenchmarkError(MsgId.FILE_FIELD_INVALID, file=FileLabel(path.name),
                             location=FieldPath(".".join(str(p) for p in location) or "root"), reason=CheckName(kind.split(".")[0])) from None


def _single_line(text: str | None) -> bool:
    return bool(text and text.strip()) and "\n" not in text and "\r" not in text  # type: ignore[operator]


def check_selection(selection: SelectionFile, candidate_lists: Mapping[str, Sequence[str]], planned: Mapping[str, int],
                    used_ids: frozenset[str]) -> SelectionResult:
    """``candidate_lists``: family id -> conversation ids in list order (position 1 first)."""
    problems: list[SelectionProblem] = []
    shortfalls: list[Shortfall] = []
    used_in_run: list[str] = []

    def problem(family: str, position: int, check: str) -> None:
        problems.append(SelectionProblem(family, position, CheckName(check)))

    seen_families = Counter(f.family_id for f in selection.families)
    for family in selection.families:
        name = family.family_id
        if seen_families[name] > 1:
            problem(name, 0, "family_listed_twice")
        if name not in candidate_lists or name not in planned:
            problem(name, 0, "family_not_in_the_candidate_file")
            continue
        listed = candidate_lists[name]
        positions = Counter(e.position for e in family.entries)
        accounted: set[int] = set()
        for entry in family.entries:
            if positions[entry.position] > 1:
                problem(name, entry.position, "position_repeated")
            if entry.position > len(listed) or listed[entry.position - 1] != entry.conversation_id:
                problem(name, entry.position, "position_does_not_match_the_list")
            if entry.action == "skip" and not _single_line(entry.skip_reason):
                problem(name, entry.position, "skip_reason_empty_or_not_one_line")
            if entry.action == "use" and entry.skip_reason is not None:
                problem(name, entry.position, "skip_reason_on_a_used_entry")
            if entry.action == "skip" and _single_line(entry.skip_reason) or entry.action == "use":
                accounted.add(entry.position)
        used = sorted(e.position for e in family.entries if e.action == "use")
        if used:
            for earlier in range(1, used[-1]):
                if earlier not in accounted:
                    problem(name, earlier, "earlier_position_unaccounted")
        if len(used) != planned[name]:
            shortfalls.append(Shortfall(name, len(used), planned[name]))
        used_in_run += [e.conversation_id for e in family.entries if e.action == "use"]
    counts = Counter(used_in_run)
    reused = sorted({c for c, n in counts.items() if n > 1} | (set(used_in_run) & used_ids))
    return SelectionResult(tuple(problems), tuple(shortfalls), tuple(reused))


def skip_log(selection: SelectionFile) -> list[dict[str, object]]:
    """The Skip_Log: every skip entry with its reason, and nothing else."""
    return [{"family_id": f.family_id, "conversation_id": e.conversation_id, "position": e.position, "reason": e.skip_reason}
            for f in selection.families for e in sorted(f.entries, key=lambda e: e.position) if e.action == "skip"]
