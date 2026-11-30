"""Helpers for the simulator tests: the committed plan, worker contexts and planted workers."""
from __future__ import annotations

import functools
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.activity.events import ActivityEvent, CaptureStatus
from annotation_autopsy.simulation.activity import capture_status
from annotation_autopsy.simulation.context import WorkerContext
from annotation_autopsy.simulation.generate import SimulatedGroup, generate_group
from annotation_autopsy.simulation.patterns import SimTask, WorkerData
from annotation_autopsy.simulation.plan import SimulationPlan, read_plan

ROOT = Path(__file__).resolve().parents[2]
PLAN_FILE = ROOT / "data" / "simulated" / "plans" / "simulation_plan_v1.json"


@functools.cache
def plan() -> SimulationPlan:
    return read_plan(PLAN_FILE)[0]


@functools.cache
def full_group(group: str) -> SimulatedGroup:
    return generate_group(plan(), group)


def context(block: str, slot: str | None = None, group: str = "development", the_plan: SimulationPlan | None = None) -> WorkerContext:
    p = the_plan or plan()
    return WorkerContext(p.seed(group), group, slot or f"{block}-01", block, p.common, p.groups[group])  # type: ignore[index]


def tasks(durations: Sequence[int] | None = None, labels: Sequence[str] | None = None, reasons: Sequence[str] | None = None,
          levels: Sequence[int] | None = None, gaps: Sequence[int | None] | None = None, families: Sequence[int] | None = None) -> tuple[SimTask, ...]:
    n = len(next(x for x in (durations, labels, reasons, levels, gaps, families) if x is not None))
    out = []
    for i in range(n):
        level = levels[i] if levels else i % 5 + 1
        family = families[i] if families else i % 12 + 1
        out.append(SimTask(
            f"SIMT-{family:02d}-{level}", family, level, i + 1,
            durations[i] if durations else 10_000 + 37 * i,
            (gaps[i] if gaps else (None if i == 0 else 5000)),
            labels[i] if labels else "LBL_ALPHA",
            reasons[i] if reasons else f"The amber is plain so alpha applies {i}.",
        ))
    return tuple(out)


def worker(task_list: tuple[SimTask, ...], events: dict[str, list[ActivityEvent]] | None = None,
           statuses: dict[str, list[CaptureStatus]] | None = None) -> WorkerData:
    events = events or {}
    by_task = {}
    for t in task_list:
        evs = tuple(events.get(t.task_id, ()))
        rows = statuses.get(t.task_id) if statuses else capture_status("SIM-D-9999", t.task_id, evs)
        by_task[t.task_id] = {s.signal: s for s in rows}
    return WorkerData(task_list, {t.task_id: tuple(events.get(t.task_id, ())) for t in task_list}, by_task)


def ev(task_id: str, items: Sequence[tuple[str, int, int | None]], duration: int) -> list[ActivityEvent]:
    """Events of one task from (type, at_ms, value), framed by task_start and submit."""
    rows = [("task_start", 0, None), *items, ("submit", duration, None)]
    return [ActivityEvent("SIM-D-9999", task_id, kind, seq, at, value, "simulator", True) for seq, (kind, at, value) in enumerate(rows)]
