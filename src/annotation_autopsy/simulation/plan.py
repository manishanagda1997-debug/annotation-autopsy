"""Simulation_Plan v1 file models (task 24.2; R13.1 to R13.3, R13.9, R13.15, R13.17, R14.2).

``data/simulated/plans/simulation_plan_v1.json`` holds every fixed parameter of the plan: the two
integer seeds, the common frame (roster, task catalogue, label set, reason vocabulary, the numbers of
the fourteen pattern definitions) and two parameter blocks, ``development`` and ``evaluation``, with
identical keys. The evaluation block carries the pre-declared shifts E1 to E18. No value is tuned after
records exist; a change needs a new plan version.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator, model_validator

PLAN_PATH = Path("data") / "simulated" / "plans" / "simulation_plan_v1.json"
GROUPS: tuple[str, ...] = ("development", "evaluation")
Group = Literal["development", "evaluation"]

Share = Annotated[float, Field(ge=0.0, le=1.0)]
Positive = Annotated[float, Field(gt=0.0)]
PositiveInt = Annotated[int, Field(gt=0)]


class PlanError(ValueError):
    """The plan file is missing, unreadable or breaks the plan models."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _ordered(values: tuple[float, float]) -> tuple[float, float]:
    if values[0] > values[1]:
        raise ValueError("a range needs low <= high")
    return values


class _Ranged(_Model):
    @field_validator("*", mode="after")
    @classmethod
    def _ranges_are_ordered(cls, value: Any) -> Any:
        if isinstance(value, tuple) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value):
            _ordered(value)
        return value


class TimingB0(_Ranged):
    speed: tuple[Positive, Positive]
    sigma: Positive
    pause_median_ms: PositiveInt
    pause_sigma: Positive
    pause_cap_ms: PositiveInt
    break_probability: Share
    break_median_ms: PositiveInt
    break_sigma: Positive
    break_cap_ms: PositiveInt


class ConstantTiming(_Ranged):
    constant_ms: tuple[PositiveInt, PositiveInt]


class T2Params(ConstantTiming):
    variation: Share


class T3Params(_Ranged):
    factor: tuple[Share, Share]
    minimum_ms: PositiveInt


class LogTiming(_Model):
    median_ms: PositiveInt
    sigma: Positive


class BatchParams(_Ranged):
    batch_sizes: tuple[PositiveInt, ...]
    within_gap_ms: tuple[PositiveInt, PositiveInt]
    between_gap_ms: tuple[PositiveInt, PositiveInt]


class FixedBatchParams(_Ranged):
    batch_size: PositiveInt
    within_gap_ms: tuple[PositiveInt, PositiveInt]
    between_gap_ms: tuple[PositiveInt, PositiveInt]


class L2Params(_Model):
    max_salts: PositiveInt


class L3Params(_Model):
    cycle_lengths: tuple[PositiveInt, ...]


class SpeedTiming(_Ranged):
    speed: tuple[Positive, Positive]
    sigma: Positive


class C1Params(SpeedTiming):
    floor_factor: Share


class C4Params(_Model):
    pool_size: PositiveInt
    reuse_probability: Share


class C5Params(_Model):
    frame: str
    noun_count: PositiveInt


class C6Params(_Model):
    agreement: Share


class C7Params(_Ranged):
    copy_probability: Share
    paste_share: tuple[Share, Share]


class KeyTiming(_Model):
    key_median_ms: PositiveInt
    key_sigma: Positive


class C9Params(_Ranged):
    tab_probability: Share
    start_share: tuple[Share, Share]
    away_share: tuple[Share, Share]
    minimum_duration_ms: PositiveInt


class C10Params(_Ranged):
    pause_probability: Share
    pause_ms: tuple[PositiveInt, PositiveInt]
    typing_start_share: tuple[Share, Share]
    minimum_duration_ms: PositiveInt


class H1Params(_Model):
    median_factor: Share
    sigma: Positive
    cap_factor: Share


class H3Params(_Model):
    tasks: PositiveInt


class H5Params(_Model):
    frame: str
    noun_set_size: PositiveInt


class H8Params(_Model):
    limits_ms: tuple[PositiveInt, ...]


class H9Params(_Model):
    boxes_ms: tuple[PositiveInt, ...]
    sigma: Positive


class ActivityB0(_Ranged):
    reading_share: tuple[Share, Share]
    focus_loss_probability: Share
    focus_minimum_reading_ms: PositiveInt
    away_share: tuple[Share, Share]
    away_cap_share: Share
    paste_probability: Share
    paste_share: tuple[Share, Share]
    key_median_ms: PositiveInt
    key_sigma: Positive
    pause_probability: Share
    pause_ms: tuple[PositiveInt, PositiveInt]


class A1Params(_Ranged):
    paste_at_share: tuple[Share, Share]


class A2Params(_Ranged):
    start_share: tuple[Share, Share]
    delay_ms: tuple[PositiveInt, PositiveInt]
    away_share: tuple[Share, Share]
    minimum_away_ms: PositiveInt


class ParameterBlock(_Model):
    """One group's parameters. Both groups have exactly these keys."""

    label_deviation: tuple[Share, Share, Share, Share, Share]
    timing_b0: TimingB0
    t1: ConstantTiming
    t2: T2Params
    t3: T3Params
    t4: LogTiming
    t5: BatchParams
    l2: L2Params
    l3: L3Params
    c1: C1Params
    c3: SpeedTiming
    c4: C4Params
    c5: C5Params
    c6: C6Params
    c7: C7Params
    c8: KeyTiming
    c9: C9Params
    c10: C10Params
    h1: H1Params
    h2: T2Params
    h3: H3Params
    h5: H5Params
    h7: FixedBatchParams
    h8: H8Params
    h9: H9Params
    h12: KeyTiming
    activity_b0: ActivityB0
    a1: A1Params
    a2: A2Params
    a3: KeyTiming


class RosterBlock(_Model):
    block: str
    workers: PositiveInt
    kind: Literal["pattern", "control", "hard_case", "combination"]


class Definitions(_Model):
    """The numbers of the fourteen pattern definitions that ``satisfies`` tests (sections 6 to 8 and 24)."""

    minimum_records: PositiveInt
    t2_max_cv: Positive
    t3_share: Share
    t3_threshold_factor: Share
    t4_max_abs_slope: Positive
    t4_min_cv: Positive
    t5_long_gap_ms: PositiveInt
    t5_min_long_gaps: PositiveInt
    t5_short_gap_ms: PositiveInt
    t5_short_share: Share
    l1_share: Share
    l2_max_agreement: Share
    cycle_lengths: tuple[PositiveInt, ...]
    w1_share: Share
    a1_share: Share
    a1_paste_share: Share
    a1_max_key_intervals: PositiveInt
    a1_quiet_window_ms: PositiveInt
    a2_share: Share
    a2_paste_share: Share
    away_min_ms: PositiveInt
    a2_paste_within_ms: PositiveInt
    a3_share: Share
    a3_min_intervals: PositiveInt
    a3_min_mean_ms: PositiveInt
    a3_max_cv: Positive
    a4_share: Share


class Common(_Model):
    worker_id_prefix: dict[Group, str]
    original_slots: PositiveInt
    tasks_per_worker: PositiveInt
    families: PositiveInt
    levels: PositiveInt
    families_per_level: PositiveInt
    reference_duration_ms: tuple[PositiveInt, ...]
    labels: tuple[str, ...]
    label_words: tuple[str, ...]
    frames: dict[str, str]
    nouns: tuple[str, ...]
    adjectives: tuple[str, ...]
    roster: tuple[RosterBlock, ...]
    signals: dict[str, tuple[str, ...]]
    activity_draws_per_task: PositiveInt
    activity_auxiliary_draws: PositiveInt
    max_retries_per_worker: PositiveInt
    end_margin_ms: PositiveInt
    end_margin_share: Share
    definitions: Definitions

    @model_validator(mode="after")
    def _consistent(self) -> Common:
        blocks = [r.block for r in self.roster]
        if len(blocks) != len(set(blocks)):
            raise ValueError("a roster block appears twice")
        if set(blocks) != set(self.signals):
            raise ValueError("every roster block needs a signals entry, and no other block may have one")
        if len(self.reference_duration_ms) != self.levels or len(self.labels) != len(self.label_words):
            raise ValueError("the level and label lists do not match their counts")
        if len(set(self.nouns)) != len(self.nouns) or len(set(self.adjectives)) != len(self.adjectives):
            raise ValueError("word banks hold repeated words")
        return self


class Seeds(_Model):
    development: StrictInt
    evaluation: StrictInt

    @model_validator(mode="after")
    def _different(self) -> Seeds:
        if self.development == self.evaluation:
            raise ValueError("the two seeds must differ")
        return self


class SimulationPlan(_Model):
    plan_version: Literal["v1"]
    dataset_name: Literal["simulated_pattern_test"]
    stream_prefix: Literal["sim-v1"]
    seeds: Seeds
    common: Common
    groups: dict[Group, ParameterBlock]

    @model_validator(mode="after")
    def _both_groups(self) -> SimulationPlan:
        if set(self.groups) != set(GROUPS):
            raise ValueError("the plan needs exactly the development and evaluation blocks")
        return self

    def seed(self, group: str) -> int:
        return getattr(self.seeds, group)


def canonical_json(value: Any) -> str:
    """Sorted keys, 2-space indent, LF, trailing newline: the stored form of the plan and its blocks."""
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def block_sha256(raw_plan: dict[str, Any], group: str) -> str:
    """SHA-256 of the canonical JSON of one parameter block, as stored in the plan file."""
    return hashlib.sha256(canonical_json(raw_plan["groups"][group]).encode("utf-8")).hexdigest()


def parse_plan(raw: Any) -> SimulationPlan:
    """Validate a decoded plan. Raises PlanError naming the first problems."""
    if not isinstance(raw, dict):
        raise PlanError("the plan must be a JSON object")
    groups = raw.get("groups")
    if isinstance(groups, dict) and len(groups) == 2 and all(isinstance(g, dict) for g in groups.values()):
        keys = [sorted(g) for g in groups.values()]
        if keys[0] != keys[1]:
            raise PlanError("the development and evaluation blocks must have identical keys")
    try:
        return SimulationPlan.model_validate(raw)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()[:5])
        raise PlanError(f"the plan breaks the plan models: {problems}") from None


def read_plan(path: Path) -> tuple[SimulationPlan, dict[str, Any]]:
    """Read and validate the plan file; returns the model and the raw decoded JSON."""
    try:
        text = path.read_bytes().decode("utf-8")
        raw = json.loads(text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PlanError(f"{path.name}: cannot read the plan: {type(error).__name__}") from None
    if text != canonical_json(raw):
        raise PlanError(f"{path.name}: the plan is not stored as canonical JSON")
    return parse_plan(raw), raw
