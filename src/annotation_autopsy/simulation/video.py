"""Simulated video-viewing timing test (Video_Test, Requirement 19). Numbers only.

No video file, no image or video library, no real worker data, no AI call and no network access. Every
record belongs to a simulated worker. Three fields stay separate in every record:

* ``video_length_ms``: the simulated length of the video, drawn from the plan;
* ``playback_time_ms``: the simulated time the video was played, drawn from the pattern or control;
* ``submission_time``: a simulated timestamp, drawn from its own stream.

No function derives a playback time from a submission time, or a submission time from a playback time.
The submission stream is keyed ``<prefix>|<seed>|submission|<slot key>|<task index>`` and its draws take no
playback value, so submission time carries no information about playback time and is no proof of
active viewing (R19.8).

Every random value comes from its own ``random.Random``, seeded from the first 8 bytes of SHA-256 over the
stream key text ``<prefix>|<seed>|<stream>|<slot key or ->|<index>``. The slot key is the internal roster
key of a simulated worker, not its public ``SIM-`` ID, so adding a worker never changes another worker.
Output goes only to ``data/simulated/generated/video_test/<group>/`` below the chosen root: ``records.csv``
and a separate ``ground_truth.csv`` that names the automation-like pattern or the control of each worker.
No core module imports this module.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator, model_validator

from annotation_autopsy.simulation.rng import sha256_order, stream_seed

PLAN_PATH = Path("data") / "simulated" / "plans" / "video_test_plan_v1.json"
GENERATED_ROOT = Path("data") / "simulated" / "generated" / "video_test"
GROUPS: tuple[str, ...] = ("development", "evaluation")
AUTOMATION_ID = "automation_like_short_playback"
RECORD_FIELDS: tuple[str, ...] = (
    "dataset_id",
    "worker_id",
    "is_simulated",
    "task_id",
    "video_length_ms",
    "playback_time_ms",
    "submission_time",
)
GROUND_TRUTH_FIELDS: tuple[str, ...] = ("worker_id", "group", "pattern_id", "params_json")
WORKER_PREFIX = "SIM-"
DATASET_PREFIX = "simulated_"

PositiveInt = Annotated[StrictInt, Field(gt=0)]
NonNegativeInt = Annotated[StrictInt, Field(ge=0)]
IntRange = tuple[NonNegativeInt, NonNegativeInt]
Seed = Annotated[StrictInt, Field(ge=0)]


class VideoPlanError(ValueError):
    """The Video_Test_Plan is missing, unreadable or breaks the plan models."""


class VideoRecordError(ValueError):
    """A video-test record file is not fully labelled as simulated or has the wrong columns."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Ranged(_Model):
    @field_validator("*", mode="after")
    @classmethod
    def _ranges_are_ordered(cls, value: Any) -> Any:
        if isinstance(value, tuple) and len(value) == 2 and value[0] > value[1]:
            raise ValueError("a range needs low <= high")
        return value


class Seeds(_Model):
    video_length: Seed
    development: Seed
    evaluation: Seed

    @model_validator(mode="after")
    def _groups_differ(self) -> Seeds:
        if self.development == self.evaluation:
            raise ValueError("the development and evaluation seeds must differ")
        return self


class VideoLength(_Model):
    rule: Literal["uniform_integer_multiple_of_step"]
    min_ms: PositiveInt
    max_ms: PositiveInt
    step_ms: PositiveInt

    @model_validator(mode="after")
    def _bounds_fit_the_step(self) -> VideoLength:
        if self.min_ms > self.max_ms:
            raise ValueError("min_ms must not exceed max_ms")
        if self.min_ms % self.step_ms or self.max_ms % self.step_ms:
            raise ValueError("min_ms and max_ms must be multiples of step_ms")
        return self


class TaskRequirement(_Model):
    requires_full_video: Literal[True]
    required_speed: float

    @field_validator("required_speed")
    @classmethod
    def _normal_speed(cls, value: float) -> float:
        if value != 1.0:
            raise ValueError("the required speed is normal speed, 1.0")
        return value


class SubmissionTime(_Ranged):
    unit: Literal["simulated_unix_epoch_ms"]
    base_ms: NonNegativeInt
    task_spacing_ms: PositiveInt
    start_jitter_max_ms: NonNegativeInt
    offset_range_ms: IntRange


class AutomationParams(_Ranged):
    shortfall_fraction_range: tuple[float, float]
    playback_floor_ms: PositiveInt

    @field_validator("shortfall_fraction_range")
    @classmethod
    def _inside_open_unit_interval(cls, value: tuple[float, float]) -> tuple[float, float]:
        if not 0.0 < value[0] or not value[1] < 1.0:
            raise ValueError("a shortfall fraction lies strictly between 0 and 1")
        return value


class ControlParams(_Ranged):
    overhead_fraction_max: Annotated[float, Field(ge=0.0, le=1.0)]
    pause_count_range: IntRange
    pause_ms_range: IntRange
    replay_count_range: IntRange
    replay_fraction_range: tuple[float, float]

    @field_validator("replay_fraction_range")
    @classmethod
    def _fraction_in_unit_interval(cls, value: tuple[float, float]) -> tuple[float, float]:
        if not 0.0 < value[0] or not value[1] <= 1.0:
            raise ValueError("a replay fraction lies in (0, 1]")
        return value


class VideoTestPlan(_Model):
    plan_version: str = Field(min_length=1)
    dataset_id: str
    stream_prefix: str = Field(min_length=1)
    note: str
    seeds: Seeds
    tasks_per_worker: PositiveInt
    workers_per_pattern: PositiveInt
    video_length: VideoLength
    task_requirement: TaskRequirement
    submission_time: SubmissionTime
    patterns: dict[str, AutomationParams]
    controls: dict[str, ControlParams]

    @field_validator("dataset_id")
    @classmethod
    def _dataset_is_labelled(cls, value: str) -> str:
        if not value.startswith(DATASET_PREFIX):
            raise ValueError(f"the dataset name starts with {DATASET_PREFIX}")
        return value

    @field_validator("stream_prefix")
    @classmethod
    def _prefix_has_no_separator(cls, value: str) -> str:
        if "|" in value:
            raise ValueError("the stream prefix holds no '|'")
        return value

    @model_validator(mode="after")
    def _pattern_names_and_floor(self) -> VideoTestPlan:
        if set(self.patterns) != {AUTOMATION_ID}:
            raise ValueError(f"the plan defines exactly one automation-like pattern, {AUTOMATION_ID}")
        if not self.controls or AUTOMATION_ID in self.controls or any("|" in name for name in self.controls):
            raise ValueError("the plan defines at least one control with a plain name")
        params = self.patterns[AUTOMATION_ID]
        worst = self.video_length.min_ms - _floor_mul(params.shortfall_fraction_range[1], self.video_length.min_ms)
        if worst < params.playback_floor_ms:
            raise ValueError("the shortest video with the largest shortfall must keep the playback floor")
        self._check_fraction_widths()
        return self

    def _check_fraction_widths(self) -> None:
        """Every fraction range spans at least one millisecond on the shortest video, so it holds an integer draw."""
        ranges = [self.patterns[AUTOMATION_ID].shortfall_fraction_range]
        ranges += [c.replay_fraction_range for c in self.controls.values() if c.replay_count_range[1] > 0]
        for low, high in ranges:
            if (Fraction(str(high)) - Fraction(str(low))) * self.video_length.min_ms < 1:
                raise ValueError("a fraction range must span at least one millisecond of the shortest video")


def read_plan(path: Path) -> tuple[VideoTestPlan, str]:
    """Read and validate the plan; returns it with the SHA-256 of the file bytes."""
    try:
        raw = path.read_bytes()
        plan = VideoTestPlan.model_validate(json.loads(raw.decode("utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValidationError) as error:
        raise VideoPlanError(f"{path.name}: {error}") from error
    return plan, hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------- exact arithmetic and streams
def _ceil_mul(fraction: float, whole: int) -> int:
    return math.ceil(Fraction(str(fraction)) * whole)


def _floor_mul(fraction: float, whole: int) -> int:
    return math.floor(Fraction(str(fraction)) * whole)


def _pick(u: float, low: int, high: int) -> int:
    """An integer in [low, high] from one uniform variate."""
    return low + min(int(u * (high - low + 1)), high - low)


def _stream(plan: VideoTestPlan, seed: int, stream: str, slot_key: str, index: int) -> random.Random:
    key = f"{plan.stream_prefix}|{seed}|{stream}|{slot_key}|{index}"
    return random.Random(stream_seed(key))


def group_seed(plan: VideoTestPlan, group: str) -> int:
    """The integer seed of a group."""
    if group not in GROUPS:
        raise ValueError(f"unknown group {group!r}")
    return plan.seeds.development if group == "development" else plan.seeds.evaluation


# ---------------------------------------------------------------- the three separate numbers
def video_lengths(plan: VideoTestPlan) -> list[int]:
    """The simulated Video_Length of every task, the same for every worker and group."""
    spec = plan.video_length
    low, high = spec.min_ms // spec.step_ms, spec.max_ms // spec.step_ms
    draws = (_stream(plan, plan.seeds.video_length, "length", "-", i).random() for i in range(plan.tasks_per_worker))
    return [_pick(u, low, high) * spec.step_ms for u in draws]


def automation_playback(length_ms: int, params: AutomationParams, rng: random.Random) -> int:
    """Playback time below the video length by a shortfall inside the plan range."""
    low = _ceil_mul(params.shortfall_fraction_range[0], length_ms)
    high = _floor_mul(params.shortfall_fraction_range[1], length_ms)
    return length_ms - _pick(rng.random(), low, high)


def control_playback(length_ms: int, params: ControlParams, rng: random.Random) -> int:
    """Playback time of at least the video length: overhead, natural pauses and replays are added."""
    extra = _pick(rng.random(), 0, _floor_mul(params.overhead_fraction_max, length_ms))
    for _ in range(_pick(rng.random(), *params.pause_count_range)):
        extra += _pick(rng.random(), *params.pause_ms_range)
    low = _ceil_mul(params.replay_fraction_range[0], length_ms)
    high = _floor_mul(params.replay_fraction_range[1], length_ms)
    for _ in range(_pick(rng.random(), *params.replay_count_range)):
        extra += _pick(rng.random(), low, high)
    return length_ms + extra


def submission_time(plan: VideoTestPlan, seed: int, slot_key: str, task_index: int) -> int:
    """A simulated task start timestamp plus an independent offset. No other timing value enters."""
    spec = plan.submission_time
    rng = _stream(plan, seed, "submission", slot_key, task_index)
    jitter = _pick(rng.random(), 0, spec.start_jitter_max_ms)
    offset = _pick(rng.random(), *spec.offset_range_ms)
    return spec.base_ms + task_index * spec.task_spacing_ms + jitter + offset


# ---------------------------------------------------------------- workers and groups
@dataclass(frozen=True)
class VideoRecord:
    worker_id: str
    task_id: str
    video_length_ms: int
    playback_time_ms: int
    submission_time: int


@dataclass(frozen=True)
class VideoWorker:
    worker_id: str
    slot_key: str
    pattern_id: str
    records: tuple[VideoRecord, ...]


@dataclass(frozen=True)
class VideoGroup:
    group: str
    workers: tuple[VideoWorker, ...]


def roster(plan: VideoTestPlan) -> list[tuple[str, str]]:
    """``(slot key, pattern id)`` for every simulated worker, in plan order."""
    names = [AUTOMATION_ID, *sorted(plan.controls)]
    return [(f"{name}-{n:02d}", name) for name in names for n in range(1, plan.workers_per_pattern + 1)]


def public_ids(plan: VideoTestPlan, group: str) -> dict[str, str]:
    """Slot key to public ``SIM-`` ID. The order is a SHA-256 order, so an ID does not reveal the pattern."""
    seed = group_seed(plan, group)
    ordered = sha256_order(f"{plan.stream_prefix}|{seed}|roster_order|-|0", [slot for slot, _ in roster(plan)])
    return {slot: f"{WORKER_PREFIX}VT-{group[0].upper()}{rank:03d}" for rank, slot in enumerate(ordered, start=1)}


def _task_id(index: int) -> str:
    return f"VT-{index + 1:02d}"


def _playback(plan: VideoTestPlan, seed: int, slot_key: str, pattern_id: str, index: int, length_ms: int) -> int:
    rng = _stream(plan, seed, "playback", slot_key, index)
    if pattern_id == AUTOMATION_ID:
        return automation_playback(length_ms, plan.patterns[AUTOMATION_ID], rng)
    return control_playback(length_ms, plan.controls[pattern_id], rng)


def generate_worker(plan: VideoTestPlan, group: str, slot_key: str, pattern_id: str, worker_id: str) -> VideoWorker:
    """One simulated worker. Playback and submission come from separate streams and separate functions."""
    seed = group_seed(plan, group)
    records = tuple(
        VideoRecord(
            worker_id=worker_id,
            task_id=_task_id(i),
            video_length_ms=length,
            playback_time_ms=_playback(plan, seed, slot_key, pattern_id, i, length),
            submission_time=submission_time(plan, seed, slot_key, i),
        )
        for i, length in enumerate(video_lengths(plan))
    )
    return VideoWorker(worker_id, slot_key, pattern_id, records)


def generate_group(plan: VideoTestPlan, group: str) -> VideoGroup:
    """Every simulated worker of a group, ordered by public ID."""
    ids = public_ids(plan, group)
    workers = [generate_worker(plan, group, slot, pattern, ids[slot]) for slot, pattern in roster(plan)]
    return VideoGroup(group, tuple(sorted(workers, key=lambda w: w.worker_id)))


# ---------------------------------------------------------------- numeric definitions
def max_extra_ms(params: ControlParams, length_ms: int) -> int:
    """The largest playback time above the video length that a control can produce."""
    overhead = _floor_mul(params.overhead_fraction_max, length_ms)
    pauses = params.pause_count_range[1] * params.pause_ms_range[1]
    replays = params.replay_count_range[1] * _floor_mul(params.replay_fraction_range[1], length_ms)
    return overhead + pauses + replays


def satisfies(pattern_id: str, records: Sequence[VideoRecord], plan: VideoTestPlan) -> bool:
    """True when every record meets the numeric definition of the pattern or control."""
    if pattern_id == AUTOMATION_ID:
        spec = plan.patterns[AUTOMATION_ID]
        return all(_short_enough(r, spec) for r in records)
    spec_control = plan.controls[pattern_id]
    return all(0 <= r.playback_time_ms - r.video_length_ms <= max_extra_ms(spec_control, r.video_length_ms) for r in records)


def _short_enough(record: VideoRecord, params: AutomationParams) -> bool:
    shortfall = record.video_length_ms - record.playback_time_ms
    low = _ceil_mul(params.shortfall_fraction_range[0], record.video_length_ms)
    high = _floor_mul(params.shortfall_fraction_range[1], record.video_length_ms)
    return record.playback_time_ms < record.video_length_ms and low <= shortfall <= high


# ---------------------------------------------------------------- files
def _record_rows(plan: VideoTestPlan, group: VideoGroup) -> list[list[str]]:
    return [
        [plan.dataset_id, r.worker_id, "true", r.task_id, str(r.video_length_ms), str(r.playback_time_ms), str(r.submission_time)]
        for worker in group.workers
        for r in worker.records
    ]


def _ground_truth_rows(plan: VideoTestPlan, group: VideoGroup) -> list[list[str]]:
    rows = []
    for worker in group.workers:
        spec = plan.patterns[AUTOMATION_ID] if worker.pattern_id == AUTOMATION_ID else plan.controls[worker.pattern_id]
        params = {"slot_key": worker.slot_key, "parameters": spec.model_dump(mode="json")}
        rows.append([worker.worker_id, group.group, worker.pattern_id, json.dumps(params, sort_keys=True, separators=(",", ":"))])
    return rows


def _csv_bytes(header: Sequence[str], rows: Sequence[Sequence[str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def group_bytes(plan: VideoTestPlan, group: VideoGroup) -> dict[str, bytes]:
    """The exact bytes of ``records.csv`` and ``ground_truth.csv`` for a group."""
    return {
        "records.csv": _csv_bytes(RECORD_FIELDS, _record_rows(plan, group)),
        "ground_truth.csv": _csv_bytes(GROUND_TRUTH_FIELDS, _ground_truth_rows(plan, group)),
    }


def write_group(plan: VideoTestPlan, group: VideoGroup, root: Path) -> Path:
    """Write the two files under ``<root>/data/simulated/generated/video_test/<group>/`` and nowhere else."""
    folder = root / GENERATED_ROOT / group.group
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in group_bytes(plan, group).items():
        (folder / name).write_bytes(content)
    return folder


def read_video_records(path: Path) -> list[dict[str, str]]:
    """Read ``records.csv``; refuse a file with other columns or any row that is not fully labelled as simulated."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RECORD_FIELDS:
            raise VideoRecordError(f"{path.name}: the columns are not the video-test record columns")
        rows = list(reader)
    for number, row in enumerate(rows, start=2):
        labelled = row["is_simulated"] == "true" and row["worker_id"].startswith(WORKER_PREFIX)
        if not (labelled and row["dataset_id"].startswith(DATASET_PREFIX)):
            raise VideoRecordError(f"{path.name} line {number}: a record lacks the simulated labels")
    return rows


def playback_times(rows: Sequence[dict[str, str]]) -> list[int | None]:
    """The recorded playback time of each row, or None when the row has none. Nothing is computed.

    A row that holds only a submission time yields None: a submission time is not a playback time (R19.8).
    """
    return [int(row["playback_time_ms"]) if row.get("playback_time_ms") else None for row in rows]
