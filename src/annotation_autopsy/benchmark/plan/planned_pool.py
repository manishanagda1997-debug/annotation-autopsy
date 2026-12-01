"""The Planned_Pool: the deciding entries protocol section 5 allows per outcome (Req 2.15 to 2.17).

Data lives in ``benchmark/config/planned_pool.json``. Every ``insufficient_evidence`` entry carries a basis,
``rests_on_rule`` or ``no_rule_or_record_missing``; an entry without a valid basis is reported by
``pool_problems`` and makes the family validator fail.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.redaction import safe_errors
from annotation_autopsy.benchmark.vocab import CheckName, FieldPath, FileLabel, MsgId, Outcome

POOL_PATH = Path("benchmark") / "config" / "planned_pool.json"
Condition = Literal["P6_misdescribed", "P7_off_guideline", "P8_incomplete", "style_or_length", "no_rule_matches", "record_missing"]
BASES = ("rests_on_rule", "no_rule_or_record_missing")


class PoolEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    outcome: Outcome
    deciding_options: tuple[tuple[str, ...], ...]
    condition: Condition | None
    basis: str | None
    readings: dict[str, Literal["clear", "borderline"]] | None


class PlannedPool(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["planned_pool"]
    entries: tuple[PoolEntry, ...]

    def options(self, outcome: Outcome) -> set[tuple[str, ...]]:
        return {tuple(sorted(o)) for e in self.entries if e.outcome == outcome for o in e.deciding_options}

    def conditions(self, outcome: Outcome) -> set[str]:
        return {e.condition for e in self.entries if e.outcome == outcome and e.condition}

    def reading_rules(self) -> set[str]:
        """Every rule that needs a declared reading somewhere in the pool."""
        return {rule for e in self.entries if e.readings for rule in e.readings}

    def reading_for(self, outcome: Outcome, rule: str) -> str | None:
        """The reading the pool requires for ``rule`` under ``outcome``, or None when the outcome has none for it."""
        for e in self.entries:
            if e.outcome == outcome and e.readings and rule in e.readings:
                return e.readings[rule]
        return None

    def basis_for(self, outcome: Outcome, entry: tuple[str, ...]) -> str | None:
        """The basis of the pool entry that holds ``entry`` (a sorted rule set, or a one-item condition tuple)."""
        for e in self.entries:
            if e.outcome != outcome:
                continue
            if (len(entry) == 1 and e.condition == entry[0]) or entry in {tuple(sorted(o)) for o in e.deciding_options}:
                return e.basis
        return None

    def deciding_entries(self, outcome: Outcome) -> set[tuple[str, ...]]:
        """Every allowed deciding entry of an outcome: each rule set, and each condition as a one-item tuple."""
        return self.options(outcome) | {(c,) for c in self.conditions(outcome)}


@dataclass(frozen=True)
class PoolProblem:
    entry: int
    check: CheckName


def load_pool(path: Path) -> PlannedPool:
    try:
        return PlannedPool.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None
    except ValidationError as error:
        location, kind = safe_errors(error)[0]
        raise BenchmarkError(MsgId.FILE_FIELD_INVALID, file=FileLabel(path.name),
                             location=FieldPath(".".join(str(p) for p in location) or "root"), reason=CheckName(kind.split(".")[0])) from None


def pool_problems(pool: PlannedPool) -> list[PoolProblem]:
    problems = []
    for index, entry in enumerate(pool.entries):
        if entry.outcome == Outcome.INSUFFICIENT_EVIDENCE:
            if entry.basis not in BASES:
                problems.append(PoolProblem(index, CheckName("basis_missing_or_invalid")))
        elif entry.basis is not None:
            problems.append(PoolProblem(index, CheckName("basis_outside_insufficient_evidence")))
        if bool(entry.deciding_options) == bool(entry.condition):
            problems.append(PoolProblem(index, CheckName("options_or_condition")))
    return problems
