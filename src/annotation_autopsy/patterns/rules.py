"""The Rules_File (pattern-analysis design section 3; Requirement 4).

``data/pattern_analysis/rules_v1.json`` holds every threshold of the fourteen Definitions and the
minimum-data rule, with a version identifier. The Detectors read their thresholds only from it. A rule
change is a new rules version with its own tests, never a silent code edit.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from annotation_autopsy.simulation.plan import Definitions

RULES_PATH = Path("data") / "pattern_analysis" / "rules_v1.json"

Share = Annotated[float, Field(ge=0.0, le=1.0)]
PositiveInt = Annotated[int, Field(gt=0)]


class RulesError(ValueError):
    """The Rules_File is missing, unreadable or breaks the rules model."""


class _Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MinRecords(_Rule):
    min_records: PositiveInt


class T2Rule(MinRecords):
    cv_max: Annotated[float, Field(gt=0.0)]


class T3Rule(_Rule):
    share_min: Share
    duration_multiplier: PositiveInt


class T4Rule(MinRecords):
    abs_slope_max: Annotated[float, Field(gt=0.0)]
    cv_min: Annotated[float, Field(gt=0.0)]


class T5Rule(_Rule):
    long_gap_ms: PositiveInt
    long_gaps_min: PositiveInt
    short_gap_ms: PositiveInt
    short_share_min: Share


class ShareRule(MinRecords):
    share_min: Share


class L2Rule(_Rule):
    agreement_max: Share
    cycle_lengths: tuple[PositiveInt, ...]


class L3Rule(MinRecords):
    cycle_lengths: tuple[PositiveInt, ...]


class TaskShare(_Rule):
    min_tasks: PositiveInt
    share_min: Share


class A1Rule(TaskShare):
    paste_share_min: Share
    key_intervals_max: Annotated[int, Field(ge=0)]
    away_ms: PositiveInt
    lookback_ms: PositiveInt


class A2Rule(TaskShare):
    away_ms: PositiveInt
    return_window_ms: PositiveInt
    paste_share_min: Share


class A3Rule(TaskShare):
    key_intervals_min: PositiveInt
    mean_interval_min_ms: PositiveInt
    cv_max: Annotated[float, Field(gt=0.0)]


class RulesFile(_Rule):
    rules_version: Literal["rules-v1"]
    min_logical_tasks: PositiveInt
    T1: MinRecords
    T2: T2Rule
    T3: T3Rule
    T4: T4Rule
    T5: T5Rule
    L1: ShareRule
    L2: L2Rule
    L3: L3Rule
    W1: ShareRule
    W2: MinRecords
    A1: A1Rule
    A2: A2Rule
    A3: A3Rule
    A4: TaskShare


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def read_rules(path: Path) -> RulesFile:
    """Read and validate the Rules_File; it must be stored as canonical JSON."""
    try:
        text = path.read_bytes().decode("utf-8")
        raw = json.loads(text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RulesError(f"{path.name}: cannot read the rules: {type(error).__name__}") from None
    if text != canonical_json(raw):
        raise RulesError(f"{path.name}: the rules are not stored as canonical JSON")
    try:
        return RulesFile.model_validate(raw)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()[:5])
        raise RulesError(f"{path.name}: the rules break the rules model: {problems}") from None


def as_definitions(rules: RulesFile) -> Definitions:
    """The thresholds in the shape the shared Definition code reads (``simulation.patterns``).

    Every threshold comes from the Rules_File; the record minimum of each Definition equals the
    minimum-data rule. A1's "fewer than 5 key intervals" is stored as ``key_intervals_max`` 4.
    """
    away = {rules.A1.away_ms, rules.A2.away_ms}
    minimum = {rules.min_logical_tasks, rules.T1.min_records, rules.T2.min_records, rules.T4.min_records, rules.L1.min_records,
               rules.L3.min_records, rules.W1.min_records, rules.W2.min_records, rules.A1.min_tasks, rules.A2.min_tasks,
               rules.A3.min_tasks, rules.A4.min_tasks}
    if len(away) != 1 or len(minimum) != 1 or rules.L2.cycle_lengths != rules.L3.cycle_lengths:
        raise RulesError("rules-v1 needs one record minimum, one away length and one set of cycle lengths")
    return Definitions(
        minimum_records=rules.min_logical_tasks,
        t2_max_cv=rules.T2.cv_max,
        t3_share=rules.T3.share_min,
        t3_threshold_factor=1 / rules.T3.duration_multiplier,
        t4_max_abs_slope=rules.T4.abs_slope_max,
        t4_min_cv=rules.T4.cv_min,
        t5_long_gap_ms=rules.T5.long_gap_ms,
        t5_min_long_gaps=rules.T5.long_gaps_min,
        t5_short_gap_ms=rules.T5.short_gap_ms,
        t5_short_share=rules.T5.short_share_min,
        l1_share=rules.L1.share_min,
        l2_max_agreement=rules.L2.agreement_max,
        cycle_lengths=rules.L2.cycle_lengths,
        w1_share=rules.W1.share_min,
        a1_share=rules.A1.share_min,
        a1_paste_share=rules.A1.paste_share_min,
        a1_max_key_intervals=rules.A1.key_intervals_max + 1,
        a1_quiet_window_ms=rules.A1.lookback_ms,
        a2_share=rules.A2.share_min,
        a2_paste_share=rules.A2.paste_share_min,
        away_min_ms=rules.A1.away_ms,
        a2_paste_within_ms=rules.A2.return_window_ms,
        a3_share=rules.A3.share_min,
        a3_min_intervals=rules.A3.key_intervals_min,
        a3_min_mean_ms=rules.A3.mean_interval_min_ms,
        a3_max_cv=rules.A3.cv_max,
        a4_share=rules.A4.share_min,
    )
