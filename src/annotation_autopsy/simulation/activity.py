"""Activity dimension: work-activity events of one task (Simulation_Plan v1 sections 22 to 24).

All times are integer milliseconds. ``task_start`` is at 0 and ``submit`` at D; every other event lies
in [0, D − G] with G = ceil(min(100, 0.05·D)). Each task has its own ``act_events`` stream (index =
task ID): 24 auxiliary draws, then four draws per key interval, and the stream always advances by
exactly 512 draws, so a task's reason length never shifts another task's values.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from annotation_autopsy.activity.events import SIGNAL_EVENTS, SIGNALS, ActivityEvent, CaptureStatus
from annotation_autopsy.simulation.context import WorkerContext
from annotation_autopsy.simulation.rng import Stream, choice_index, integer_range, standard_normal, uniform_range

ACTIVITY_KINDS: tuple[str, ...] = ("A1", "A2", "A3", "A4", "C7", "C8", "C9", "C10", "H10", "H11", "H12")
DIM = "activity"
SOURCE = "simulator"
AUX = {
    "reading": 0, "focus": 1, "away": 2, "focus_start": 3, "paste": 4, "paste_share": 5, "paste_index": 6,
    "copy": 7, "copy_share": 8, "copy_index": 9, "tab": 10, "tab_start": 11, "tab_away": 12, "late_start": 13,
    "a1_at": 14, "a2_start": 15, "a2_delay": 16, "a2_away": 17,
}


def activity_kind(ctx: WorkerContext) -> str:
    if ctx.block in ACTIVITY_KINDS:
        return ctx.block
    for signal in ctx.signals:
        if signal.startswith("A"):
            return signal
    return "B0"


def end_margin(ctx: WorkerContext, duration: int) -> int:
    """G = ceil(min(100 ms, 0.05·D))."""
    return math.ceil(min(ctx.common.end_margin_ms, ctx.common.end_margin_share * duration))


def fit_intervals(raw: Sequence[int], window: int) -> list[int]:
    """The fitting rule: keep the intervals when they fit, else 1 + ⌊r·(W − k)/Σr⌋ each (integer arithmetic)."""
    k = len(raw)
    if k == 0:
        return []
    total = sum(raw)
    if total <= window:
        return list(raw)
    return [1 + (r * (window - k)) // total for r in raw]


@dataclass
class TaskActivity:
    """Events of one task under construction: (at_ms, order, type, value)."""

    duration: int
    items: list[tuple[int, int, str, int | None]] = field(default_factory=list)

    def add(self, at_ms: int, event_type: str, value: int | None = None) -> None:
        self.items.append((at_ms, len(self.items), event_type, value))

    def events(self, worker_id: str, task_id: str) -> list[ActivityEvent]:
        ordered = [(0, -1, "task_start", None), *sorted(self.items), (self.duration, 10**9, "submit", None)]
        return [
            ActivityEvent(worker_id, task_id, event_type, seq, at_ms, value, SOURCE, True)
            for seq, (at_ms, _, event_type, value) in enumerate(ordered)
        ]


@dataclass(frozen=True)
class Typing:
    median_ms: int
    sigma: float
    pause_probability: float
    pause_ms: tuple[int, int]


def _typing_model(ctx: WorkerContext, kind: str) -> Typing:
    p = ctx.params
    b0 = p.activity_b0
    if kind == "A3":
        return Typing(p.a3.key_median_ms, p.a3.key_sigma, 0.0, b0.pause_ms)
    if kind == "H12":
        return Typing(p.h12.key_median_ms, p.h12.key_sigma, 0.0, b0.pause_ms)
    if kind == "C8":
        return Typing(p.c8.key_median_ms, p.c8.key_sigma, b0.pause_probability, b0.pause_ms)
    if kind == "C10":
        return Typing(b0.key_median_ms, b0.key_sigma, p.c10.pause_probability, p.c10.pause_ms)
    return Typing(b0.key_median_ms, b0.key_sigma, b0.pause_probability, b0.pause_ms)


def _raw_intervals(draws: Stream, count: int, model: Typing) -> list[int]:
    """Four draws per interval: two for the log-normal interval, one pause indicator, one pause length."""
    out: list[int] = []
    for _ in range(count):
        z = standard_normal(draws.uniform(), draws.uniform())
        r = max(1, math.floor(model.median_ms * math.exp(model.sigma * z)))
        indicator, length = draws.uniform(), draws.uniform()
        if indicator < model.pause_probability:
            r += integer_range(length, *model.pause_ms) or 0
        out.append(r)
    return out


def _type(task: TaskActivity, draws: Stream, start: int, end: int, typed: int, model: Typing, paste: tuple[int, int] | None) -> None:
    """Type ``typed`` characters in [start, end]; ``paste`` = (index among the intervals, characters) or None."""
    count = typed - 1 if typed >= 2 else 0
    intervals = fit_intervals(_raw_intervals(draws, count, model), end - start)
    at = start
    for position, interval in enumerate(intervals):
        if paste is not None and paste[0] == position:
            task.add(at, "paste", paste[1])
        at += interval
        task.add(at, "key_interval", interval)
    if paste is not None and paste[0] >= len(intervals):
        task.add(at, "paste", paste[1])


def _reading_end(aux: list[float], duration: int, ctx: WorkerContext) -> int:
    return math.floor(uniform_range(aux[AUX["reading"]], *ctx.params.activity_b0.reading_share) * duration)


def _focus_loss(task: TaskActivity, aux: list[float], ctx: WorkerContext, reading_end: int, margin: int) -> None:
    b0 = ctx.params.activity_b0
    if reading_end < b0.focus_minimum_reading_ms or aux[AUX["focus"]] >= b0.focus_loss_probability:
        return
    away = math.floor(uniform_range(aux[AUX["away"]], *b0.away_share) * task.duration)
    away = min(away, math.floor(b0.away_cap_share * reading_end) - margin)
    start = integer_range(aux[AUX["focus_start"]], 0, reading_end - away - margin)
    if away < 1 or start is None:
        return
    task.add(start, "focus_lost")
    task.add(start + away, "focus_returned")


def _b0_paste(aux: list[float], ctx: WorkerContext, n: int) -> int:
    b0 = ctx.params.activity_b0
    if aux[AUX["paste"]] >= b0.paste_probability:
        return 0
    return max(1, math.floor(uniform_range(aux[AUX["paste_share"]], *b0.paste_share) * n))


def _typed_task(ctx: WorkerContext, kind: str, task: TaskActivity, aux: list[float], draws: Stream, n: int) -> None:
    """Activity B0 and the typed controls and patterns (A3, C7 to C10, H12)."""
    duration, margin = task.duration, end_margin(ctx, task.duration)
    reading = _reading_end(aux, duration, ctx)
    focus_allowed = True
    p = ctx.params
    if kind == "C9" and duration >= p.c9.minimum_duration_ms and aux[AUX["tab"]] < p.c9.tab_probability:
        start = integer_range(aux[AUX["tab_start"]], 0, p.c9.start_share[1] * duration) or 0
        away = math.floor(uniform_range(aux[AUX["tab_away"]], *p.c9.away_share) * duration)
        task.add(start, "tab_hidden")
        task.add(start + away, "tab_visible")
        reading = max(reading, start + away + margin)
        focus_allowed = False
    if kind == "C10" and duration >= p.c10.minimum_duration_ms:
        reading = math.floor(uniform_range(aux[AUX["late_start"]], *p.c10.typing_start_share) * duration)
    if focus_allowed and kind not in ("A3", "H12"):
        _focus_loss(task, aux, ctx, reading, margin)
    pasted = 0 if kind in ("A3", "H12") else _b0_paste(aux, ctx, n)
    if kind == "C7" and aux[AUX["copy"]] < p.c7.copy_probability:
        pasted = max(1, math.floor(uniform_range(aux[AUX["copy_share"]], *p.c7.paste_share) * n))
        task.add(reading, "copy", pasted)
        index_draw = aux[AUX["copy_index"]]
    else:
        index_draw = aux[AUX["paste_index"]]
    typed = n - pasted
    count = typed - 1 if typed >= 2 else 0
    paste = (choice_index(index_draw, count + 1), pasted) if pasted else None
    _type(task, draws, reading, duration - margin, typed, _typing_model(ctx, kind), paste)


def _away_then_paste(ctx: WorkerContext, task: TaskActivity, aux: list[float], n: int) -> bool:
    """A2 and H10. Returns False when the cap leaves less than the minimum away (B0 behaviour instead)."""
    p, duration = ctx.params.a2, task.duration
    margin = end_margin(ctx, duration)
    start = integer_range(aux[AUX["a2_start"]], 0, p.start_share[1] * duration) or 0
    delay = integer_range(aux[AUX["a2_delay"]], *p.delay_ms) or p.delay_ms[0]
    away = integer_range(aux[AUX["a2_away"]], p.away_share[0] * duration, p.away_share[1] * duration) or 0
    away = min(away, duration - start - delay - margin)
    if away < p.minimum_away_ms:
        return False
    task.add(start, "focus_lost")
    task.add(start + away, "focus_returned")
    task.add(start + away + delay, "paste", n)
    return True


def task_events(ctx: WorkerContext, worker_id: str, task_id: str, duration: int, reason: str) -> list[ActivityEvent]:
    """The events of one task. The ``act_events`` stream advances by exactly the reserved budget."""
    kind = activity_kind(ctx)
    draws = ctx.stream("act_events", task_id, DIM)
    aux = [draws.uniform() for _ in range(ctx.common.activity_auxiliary_draws)]
    task, n = TaskActivity(duration), len(reason)
    if kind == "A1":
        task.add(math.floor(uniform_range(aux[AUX["a1_at"]], *ctx.params.a1.paste_at_share) * duration), "paste", n)
    elif kind in ("A2", "H10"):
        if not _away_then_paste(ctx, task, aux, n):
            _typed_task(ctx, "B0", task, aux, draws, n)
    elif kind not in ("A4", "H11"):
        _typed_task(ctx, kind, task, aux, draws, n)
    draws.skip_to(ctx.common.activity_draws_per_task)
    return task.events(worker_id, task_id)


def capture_status(worker_id: str, task_id: str, events: Sequence[ActivityEvent]) -> list[CaptureStatus]:
    """A browser-level collector: ``unsupported`` for application switching, else recorded or no event."""
    present = {e.event_type for e in events}
    out = []
    for signal in SIGNALS:
        if signal == "application_switch":
            status = "unsupported"
        else:
            status = "recorded" if SIGNAL_EVENTS[signal] & present else "observed_no_event"
        out.append(CaptureStatus(worker_id, task_id, signal, status, SOURCE))
    return out
