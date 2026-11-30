"""The fourteen pattern definitions of Simulation_Plan v1 (sections 6 to 8 and 24).

``satisfies(pattern_id, worker, definitions, plan)`` tests one definition on one simulated worker's
logical tasks and activity. The functions read only what a detector can read: durations and gaps,
labels, reason texts, the task catalogue (difficulty and family reference label) and the activity
events with their capture status. They never read the ground truth.

A definition that needs an activity signal reads a task only when the signal's capture status is
``recorded`` or ``observed_no_event``. A task with an unavailable signal does not meet the
definition; a missing signal is never read as a clean task.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from annotation_autopsy.activity.events import AVAILABLE_STATUSES, ActivityEvent, CaptureStatus
from annotation_autopsy.simulation.plan import Common, Definitions

TIMING_IDS: tuple[str, ...] = ("T1", "T2", "T3", "T4", "T5")
LABEL_IDS: tuple[str, ...] = ("L1", "L2", "L3")
WRITING_IDS: tuple[str, ...] = ("W1", "W2")
ACTIVITY_IDS: tuple[str, ...] = ("A1", "A2", "A3", "A4")
DEFINITION_IDS: tuple[str, ...] = TIMING_IDS + LABEL_IDS + WRITING_IDS + ACTIVITY_IDS
DIMENSION_OF: dict[str, str] = {
    **{d: "timing" for d in TIMING_IDS}, **{d: "label" for d in LABEL_IDS},
    **{d: "writing" for d in WRITING_IDS}, **{d: "activity" for d in ACTIVITY_IDS},
}
SLOTS: tuple[str, ...] = ("noun_a", "noun_b", "adj")
AWAY_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("focus_lost", "focus_returned", "window_focus"), ("tab_hidden", "tab_visible", "tab_visibility"),
)
# The timing columns of simulated records (design C11). One row carries one timing meaning (D15). The detectors
# read the records with these names, so they live here and not in generate.py, which the detectors may not import.
TIMING_COLUMNS: tuple[str, str, str] = ("timing_value", "timing_unit", "timing_meaning")
DURATION_MEANING = "simulated_duration_ms"
GAP_MEANING = "simulated_submission_gap_ms"
INTERACTION_EVENTS: frozenset[str] = frozenset(
    {"key_interval", "paste", "copy", "focus_lost", "focus_returned", "tab_hidden", "tab_visible", "application_switch"}
)


@dataclass(frozen=True)
class SimTask:
    """One logical task of one simulated worker, in presentation order (position 1 first)."""

    task_id: str
    family: int
    level: int
    position: int
    duration_ms: int
    gap_ms: int | None
    label: str
    reason: str


@dataclass(frozen=True)
class WorkerData:
    """What a definition may read for one worker: its tasks and, per task ID, its activity."""

    tasks: tuple[SimTask, ...]
    events: Mapping[str, tuple[ActivityEvent, ...]] = field(default_factory=dict)
    statuses: Mapping[str, Mapping[str, CaptureStatus]] = field(default_factory=dict)
    # T3 reference per task ID for real data (Requirement 6.7); None means the plan's m(d) by difficulty.
    t3_references: Mapping[str, int] | None = None


# ---------------------------------------------------------------- small statistics


def population_cv(values: Sequence[float]) -> float:
    """Population standard deviation divided by the mean (0 for one value)."""
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(variance) / mean


def least_squares_slope(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Slope of y on x; None when x does not vary."""
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx


def reference_label(common: Common, family: int) -> str:
    return common.labels[(family - 1) % len(common.labels)]


def normalise(text: str) -> str:
    return " ".join(text.split())


# ---------------------------------------------------------------- timing


def _t1(worker: WorkerData, d: Definitions, common: Common) -> bool:
    values = [t.duration_ms for t in worker.tasks]
    return len(values) >= d.minimum_records and len(set(values)) == 1


def _t2(worker: WorkerData, d: Definitions, common: Common) -> bool:
    values = [t.duration_ms for t in worker.tasks]
    return len(values) >= d.minimum_records and len(set(values)) > 1 and population_cv(values) <= d.t2_max_cv


def t3_multiplier(d: Definitions) -> int:
    """The integer multiplier of the T3 rule: 10 for a threshold factor of 0.10."""
    return round(1 / d.t3_threshold_factor)


def below_t3_threshold(duration_ms: int, reference_ms: int, multiplier: int) -> bool:
    """The integer T3 rule: multiplier·D < reference, never a float product (plan section 14)."""
    return multiplier * duration_ms < reference_ms


def t3_reference(worker: WorkerData, task: SimTask, common: Common) -> int | None:
    """m(d) of the plan, or the task's own reference on real data (a task without one does not count)."""
    if worker.t3_references is None:
        return common.reference_duration_ms[task.level - 1]
    return worker.t3_references.get(task.task_id)


def _t3(worker: WorkerData, d: Definitions, common: Common) -> bool:
    pairs = [(t.duration_ms, t3_reference(worker, t, common)) for t in worker.tasks]
    counted = [(duration, ref) for duration, ref in pairs if ref is not None]
    if not counted:
        return False
    below = sum(1 for duration, ref in counted if below_t3_threshold(duration, ref, t3_multiplier(d)))
    return below >= d.t3_share * len(counted)


def _t4(worker: WorkerData, d: Definitions, common: Common) -> bool:
    tasks = worker.tasks
    if len(tasks) < d.minimum_records:
        return False
    slope = least_squares_slope([t.level for t in tasks], [math.log(t.duration_ms) for t in tasks])
    return slope is not None and abs(slope) <= d.t4_max_abs_slope and population_cv([t.duration_ms for t in tasks]) > d.t4_min_cv


def _t5(worker: WorkerData, d: Definitions, common: Common) -> bool:
    gaps = [t.gap_ms for t in worker.tasks if t.gap_ms is not None]
    long_gaps = [g for g in gaps if g >= d.t5_long_gap_ms]
    others = [g for g in gaps if g < d.t5_long_gap_ms]
    if len(long_gaps) < d.t5_min_long_gaps or not others:
        return False
    return sum(1 for g in others if g <= d.t5_short_gap_ms) >= d.t5_short_share * len(others)


# ---------------------------------------------------------------- labels


def agreement(worker: WorkerData, common: Common) -> float:
    tasks = worker.tasks
    return sum(1 for t in tasks if t.label == reference_label(common, t.family)) / len(tasks)


def has_cycle(labels: Sequence[str], lengths: Sequence[int]) -> bool:
    """Some k with label[i] = label[i − k] for every i ≥ k (positions in presentation order)."""
    return any(len(labels) > k and all(labels[i] == labels[i - k] for i in range(k, len(labels))) for k in lengths)


def _labels(worker: WorkerData) -> list[str]:
    return [t.label for t in sorted(worker.tasks, key=lambda t: t.position)]


def _l1(worker: WorkerData, d: Definitions, common: Common) -> bool:
    labels = _labels(worker)
    return len(labels) >= d.minimum_records and Counter(labels).most_common(1)[0][1] >= d.l1_share * len(labels)


def _l2(worker: WorkerData, d: Definitions, common: Common) -> bool:
    labels = _labels(worker)
    if not labels:
        return False
    counts = Counter(labels)
    equal = set(counts) == set(common.labels) and len(set(counts.values())) == 1
    return equal and agreement(worker, common) <= d.l2_max_agreement and not has_cycle(labels, d.cycle_lengths)


def _l3(worker: WorkerData, d: Definitions, common: Common) -> bool:
    labels = _labels(worker)
    return len(labels) >= d.minimum_records and len(set(labels)) >= 2 and has_cycle(labels, d.cycle_lengths)


# ---------------------------------------------------------------- writing


def _frame_patterns(common: Common) -> dict[str, re.Pattern[str]]:
    words = "|".join(re.escape(w) for w in common.label_words)
    nouns = "|".join(re.escape(w) for w in common.nouns)
    adjectives = "|".join(re.escape(w) for w in common.adjectives)
    alternatives = {"label_word": words, "noun_a": nouns, "noun_b": nouns, "adj": adjectives}
    compiled: dict[str, re.Pattern[str]] = {}
    for name, frame in common.frames.items():
        parts = re.split(r"(\{[a-z_]+\})", frame)
        body = "".join(
            f"(?P<{p[1:-1]}>{alternatives[p[1:-1]]})" if p.startswith("{") else re.escape(p) for p in parts
        )
        compiled[name] = re.compile(body)
    return compiled


def parse_reason(text: str, common: Common) -> tuple[str, dict[str, str]] | None:
    """The frame and the shown slots of a reason, read from its text; None when no frame matches."""
    clean = normalise(text)
    for name, pattern in _frame_patterns(common).items():
        match = pattern.fullmatch(clean)
        if match:
            return name, {k: v for k, v in match.groupdict().items() if k in SLOTS}
    return None


def _w1(worker: WorkerData, d: Definitions, common: Common) -> bool:
    texts = [normalise(t.reason) for t in worker.tasks]
    return len(texts) >= d.minimum_records and Counter(texts).most_common(1)[0][1] >= d.w1_share * len(texts)


def _w2(worker: WorkerData, d: Definitions, common: Common) -> bool:
    if len(worker.tasks) < d.minimum_records or len({normalise(t.reason) for t in worker.tasks}) < 2:
        return False
    parsed = [parse_reason(t.reason, common) for t in worker.tasks]
    if any(p is None for p in parsed) or len({p[0] for p in parsed if p}) != 1:
        return False
    slots = [p[1] for p in parsed if p]
    first, second = sorted(slots[0], key=SLOTS.index)
    for a in sorted({s[first] for s in slots}):
        for b in sorted({s[second] for s in slots}):
            if all(s[first] == a or s[second] == b for s in slots):
                return True
    return False


# ---------------------------------------------------------------- activity


def _available(worker: WorkerData, task_id: str, signals: Sequence[str]) -> bool:
    statuses = worker.statuses.get(task_id, {})
    return all(s in statuses and statuses[s].status in AVAILABLE_STATUSES for s in signals)


def away_periods(events: Sequence[ActivityEvent]) -> list[tuple[int, int]]:
    """(start, return) of every focus loss and hidden tab, each pair closed by its own return event."""
    periods: list[tuple[int, int]] = []
    for leave, back, _ in AWAY_PAIRS:
        start: int | None = None
        for event in events:
            if event.event_type == leave and start is None:
                start = event.at_ms
            elif event.event_type == back and start is not None:
                periods.append((start, event.at_ms))
                start = None
    return sorted(periods)


def _a1_task(events: Sequence[ActivityEvent], n: int, d: Definitions) -> bool:
    """Exactly one qualifying paste (at least 0.9·n); smaller pastes are permitted (design decision P9)."""
    pastes = [e for e in events if e.event_type == "paste" and e.value is not None and e.value >= d.a1_paste_share * n]
    keys = sum(1 for e in events if e.event_type == "key_interval")
    if len(pastes) != 1 or keys >= d.a1_max_key_intervals:
        return False
    at = pastes[0].at_ms
    return not any(
        end - start >= d.away_min_ms and end >= at - d.a1_quiet_window_ms and start <= at for start, end in away_periods(events)
    )


def _a2_task(events: Sequence[ActivityEvent], n: int, d: Definitions) -> bool:
    pastes = [e.at_ms for e in events if e.event_type == "paste" and e.value is not None and e.value >= d.a2_paste_share * n]
    return any(
        end - start >= d.away_min_ms and any(0 <= at - end <= d.a2_paste_within_ms for at in pastes)
        for start, end in away_periods(events)
    )


ACTIVITY_SIGNALS: dict[str, tuple[str, ...]] = {
    "A1": ("paste", "typing", "window_focus", "tab_visibility"),
    "A2": ("paste", "window_focus", "tab_visibility"),
    "A3": ("typing",),
}


def _share_of_tasks(worker: WorkerData, d: Definitions, pattern: str, share: float, test: Callable[[Sequence[ActivityEvent], int, Definitions], bool]) -> bool:
    tasks = worker.tasks
    if len(tasks) < d.minimum_records:
        return False
    met = sum(
        1 for t in tasks
        if _available(worker, t.task_id, ACTIVITY_SIGNALS[pattern]) and test(worker.events.get(t.task_id, ()), len(t.reason), d)
    )
    return met >= share * len(tasks)


def _a1(worker: WorkerData, d: Definitions, common: Common) -> bool:
    return _share_of_tasks(worker, d, "A1", d.a1_share, _a1_task)


def _a2(worker: WorkerData, d: Definitions, common: Common) -> bool:
    return _share_of_tasks(worker, d, "A2", d.a2_share, _a2_task)


def _a3(worker: WorkerData, d: Definitions, common: Common) -> bool:
    qualifying: list[list[int]] = []
    for t in worker.tasks:
        if not _available(worker, t.task_id, ACTIVITY_SIGNALS["A3"]):
            continue
        intervals = [e.value for e in worker.events.get(t.task_id, ()) if e.event_type == "key_interval" and e.value is not None]
        if len(intervals) >= d.a3_min_intervals and sum(intervals) / len(intervals) >= d.a3_min_mean_ms:
            qualifying.append(intervals)
    if len(qualifying) < d.minimum_records:
        return False
    even = sum(1 for intervals in qualifying if population_cv(intervals) < d.a3_max_cv)
    return even >= d.a3_share * len(qualifying)


A4_SIGNALS: tuple[str, ...] = ("tab_visibility", "window_focus", "copy", "paste", "typing", "submission")


def _a4_task(worker: WorkerData, task_id: str) -> bool:
    statuses = worker.statuses.get(task_id, {})
    if not _available(worker, task_id, A4_SIGNALS):
        return False
    switch = statuses.get("application_switch")
    if switch is None or switch.status not in (*AVAILABLE_STATUSES, "unsupported"):
        return False
    return not any(e.event_type in INTERACTION_EVENTS for e in worker.events.get(task_id, ()))


def _a4(worker: WorkerData, d: Definitions, common: Common) -> bool:
    tasks = worker.tasks
    if len(tasks) < d.minimum_records:
        return False
    return sum(1 for t in tasks if _a4_task(worker, t.task_id)) >= d.a4_share * len(tasks)


CHECKS: dict[str, Callable[[WorkerData, Definitions, Common], bool]] = {
    "T1": _t1, "T2": _t2, "T3": _t3, "T4": _t4, "T5": _t5, "L1": _l1, "L2": _l2, "L3": _l3,
    "W1": _w1, "W2": _w2, "A1": _a1, "A2": _a2, "A3": _a3, "A4": _a4,
}


def satisfies(pattern_id: str, worker: WorkerData, common: Common) -> bool:
    """Whether one worker meets one of the fourteen definitions."""
    if pattern_id not in CHECKS:
        raise ValueError(f"unknown pattern definition {pattern_id!r}")
    return CHECKS[pattern_id](worker, common.definitions, common)


def met_definitions(worker: WorkerData, common: Common) -> tuple[str, ...]:
    """Every definition the worker meets, in the fixed order T1 to A4."""
    return tuple(p for p in DEFINITION_IDS if satisfies(p, worker, common))
