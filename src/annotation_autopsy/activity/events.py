"""Shared activity-event format and activity capture status (Stage 5, Requirement 2).

One event row is one observation of work activity on one logical task. The same format serves the
simulator, the work-activity evidence card and the browser demonstration (Simulation_Plan v1,
sections 22 and 23).

The format holds timing and counts only. It has no field for text, key identity, clipboard
contents, application name or window title, and a reader refuses any column it does not define.

Rules the readers enforce:

* ``is_simulated`` is ``true`` exactly when ``source`` is ``simulator``.
* ``application_switch`` comes only from ``desktop_collector`` or ``import``. It is never inferred
  from a lost window focus, which has other causes.
* Each task and source has its own sequence space: ``seq`` starts at 0 on ``task_start`` (at 0 ms), counts up by 1,
  and ``at_ms`` never decreases as ``seq`` increases. ``submit`` occurs at most once and is the
  last event of its stream.
* ``value`` is the interval in ms (at least 1) for ``key_interval``, the character count for
  ``copy`` and ``paste``, and empty otherwise.
* Events of different sources are never counted together: every count names one source.

The capture-status file has one row per logical task and signal. A signal whose status is not
``recorded`` or ``observed_no_event`` is unavailable for that task, and a missing signal is never
read as a clean task.
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

EVENT_FIELDS: tuple[str, ...] = ("worker_id", "task_id", "event_type", "seq", "at_ms", "value", "source", "is_simulated")
CAPTURE_FIELDS: tuple[str, ...] = ("worker_id", "task_id", "signal", "status", "source")

SOURCES: tuple[str, ...] = ("simulator", "browser_demo", "desktop_collector", "import")
SIMULATED_SOURCE = "simulator"
APPLICATION_SWITCH_SOURCES: frozenset[str] = frozenset({"desktop_collector", "import"})

EVENT_TYPES: tuple[str, ...] = (
    "task_start", "submit", "tab_hidden", "tab_visible", "focus_lost", "focus_returned",
    "application_switch", "copy", "paste", "key_interval",
)
INTERVAL_EVENTS: frozenset[str] = frozenset({"key_interval"})
COUNT_EVENTS: frozenset[str] = frozenset({"copy", "paste"})

SIGNAL_EVENTS: dict[str, frozenset[str]] = {
    "tab_visibility": frozenset({"tab_hidden", "tab_visible"}),
    "window_focus": frozenset({"focus_lost", "focus_returned"}),
    "application_switch": frozenset({"application_switch"}),
    "copy": frozenset({"copy"}),
    "paste": frozenset({"paste"}),
    "typing": frozenset({"key_interval"}),
    "submission": frozenset({"submit"}),
}
SIGNALS: tuple[str, ...] = tuple(SIGNAL_EVENTS)
STATUSES: tuple[str, ...] = ("recorded", "observed_no_event", "disabled", "unsupported", "collection_failed")
AVAILABLE_STATUSES: frozenset[str] = frozenset({"recorded", "observed_no_event"})
NO_EVENT_STATUSES: frozenset[str] = frozenset({"observed_no_event", "disabled", "unsupported"})

TaskKey = tuple[str, str]


class ActivityFormatError(ValueError):
    """A row, a file or a set of rows breaks the shared activity format."""


@dataclass(frozen=True)
class ActivityEvent:
    worker_id: str
    task_id: str
    event_type: str
    seq: int
    at_ms: int
    value: int | None
    source: str
    is_simulated: bool

    @property
    def task(self) -> TaskKey:
        return (self.worker_id, self.task_id)


@dataclass(frozen=True)
class CaptureStatus:
    worker_id: str
    task_id: str
    signal: str
    status: str
    source: str

    @property
    def task(self) -> TaskKey:
        return (self.worker_id, self.task_id)


def _int(text: str, field: str, where: str, minimum: int) -> int:
    if not text.isascii() or not text.isdigit():
        raise ActivityFormatError(f"{where}: {field} must be a whole number of at least {minimum}")
    number = int(text)
    if number < minimum:
        raise ActivityFormatError(f"{where}: {field} must be at least {minimum}")
    return number


def _value(event_type: str, text: str, where: str) -> int | None:
    if event_type in INTERVAL_EVENTS:
        return _int(text, "value", where, 1)
    if event_type in COUNT_EVENTS:
        return _int(text, "value", where, 0)
    if text != "":
        raise ActivityFormatError(f"{where}: value must be empty for {event_type}")
    return None


def _simulated(text: str, source: str, where: str) -> bool:
    if text not in ("true", "false"):
        raise ActivityFormatError(f"{where}: is_simulated must be true or false")
    simulated = text == "true"
    if simulated != (source == SIMULATED_SOURCE):
        raise ActivityFormatError(f"{where}: is_simulated is {text} but source is {source}")
    return simulated


def _identifier(row: Mapping[str, str], field: str, where: str) -> str:
    text = row[field]
    if text == "" or text != text.strip():
        raise ActivityFormatError(f"{where}: {field} must be non-empty with no surrounding spaces")
    return text


def parse_event(row: Mapping[str, str], where: str = "row") -> ActivityEvent:
    """One event row as read from CSV (all cells text). Raises ActivityFormatError."""
    _check_fields(tuple(row), EVENT_FIELDS, where)
    event_type, source = row["event_type"], row["source"]
    if event_type not in EVENT_TYPES:
        raise ActivityFormatError(f"{where}: unknown event_type {event_type!r}")
    if source not in SOURCES:
        raise ActivityFormatError(f"{where}: unknown source {source!r}")
    if event_type == "application_switch" and source not in APPLICATION_SWITCH_SOURCES:
        raise ActivityFormatError(f"{where}: application_switch cannot come from {source}")
    return ActivityEvent(
        worker_id=_identifier(row, "worker_id", where),
        task_id=_identifier(row, "task_id", where),
        event_type=event_type,
        seq=_int(row["seq"], "seq", where, 0),
        at_ms=_int(row["at_ms"], "at_ms", where, 0),
        value=_value(event_type, row["value"], where),
        source=source,
        is_simulated=_simulated(row["is_simulated"], source, where),
    )


def parse_capture_status(row: Mapping[str, str], where: str = "row") -> CaptureStatus:
    _check_fields(tuple(row), CAPTURE_FIELDS, where)
    for field, allowed in (("signal", SIGNALS), ("status", STATUSES), ("source", SOURCES)):
        if row[field] not in allowed:
            raise ActivityFormatError(f"{where}: unknown {field} {row[field]!r}")
    return CaptureStatus(
        _identifier(row, "worker_id", where), _identifier(row, "task_id", where), row["signal"], row["status"], row["source"]
    )


def _check_fields(found: Sequence[str], expected: Sequence[str], where: str) -> None:
    extra = [name for name in found if name not in expected]
    if extra:
        raise ActivityFormatError(f"{where}: columns not in the activity format: {extra}")
    missing = [name for name in expected if name not in found]
    if missing:
        raise ActivityFormatError(f"{where}: missing columns: {missing}")
    if len(found) != len(set(found)):
        raise ActivityFormatError(f"{where}: a column appears twice")


def _check_stream(stream: Sequence[ActivityEvent]) -> None:
    worker, task, source = stream[0].worker_id, stream[0].task_id, stream[0].source
    where = f"task ({worker}, {task}) from {source}"
    first = stream[0]
    if first.event_type != "task_start" or first.at_ms != 0:
        raise ActivityFormatError(f"{where}: the first event must be task_start at 0 ms")
    for position, event in enumerate(stream):
        if event.seq != position:
            raise ActivityFormatError(f"{where}: seq must start at 0 and count up by 1")
        if position and event.event_type == "task_start":
            raise ActivityFormatError(f"{where}: task_start occurs more than once")
        if position and event.at_ms < stream[position - 1].at_ms:
            raise ActivityFormatError(f"{where}: at_ms decreases as seq increases")
    submits = [i for i, event in enumerate(stream) if event.event_type == "submit"]
    if len(submits) > 1 or (submits and submits[0] != len(stream) - 1):
        raise ActivityFormatError(f"{where}: submit occurs once at most and must be the last event")


def check_event_order(events: Iterable[ActivityEvent]) -> None:
    """Check every (task, source) stream; rows may arrive in any order."""
    streams: dict[tuple[str, str, str], list[ActivityEvent]] = {}
    for event in events:
        streams.setdefault((event.worker_id, event.task_id, event.source), []).append(event)
    for stream in streams.values():
        stream.sort(key=lambda e: e.seq)
        _check_stream(stream)


def _read_rows(path: Path, expected: Sequence[str]) -> list[tuple[str, dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            raise ActivityFormatError(f"{path.name}: the file is empty")
        _check_fields(header, expected, f"{path.name} header")
        rows = []
        for number, cells in enumerate(reader, start=2):
            if len(cells) != len(header):
                raise ActivityFormatError(f"{path.name} line {number}: expected {len(header)} cells, found {len(cells)}")
            rows.append((f"{path.name} line {number}", dict(zip(header, cells))))
    return rows


def read_events(path: Path) -> list[ActivityEvent]:
    """Read and check an activity-event CSV. Raises ActivityFormatError on the first problem."""
    events = [parse_event(row, where) for where, row in _read_rows(path, EVENT_FIELDS)]
    check_event_order(events)
    return events


def read_capture_status(path: Path) -> list[CaptureStatus]:
    rows = [parse_capture_status(row, where) for where, row in _read_rows(path, CAPTURE_FIELDS)]
    seen: Counter[tuple[str, str, str]] = Counter((r.worker_id, r.task_id, r.signal) for r in rows)
    repeated = sorted(key for key, count in seen.items() if count > 1)
    if repeated:
        raise ActivityFormatError(f"{path.name}: more than one row for task and signal {repeated[0]}")
    return rows


def count_events(events: Iterable[ActivityEvent], task: TaskKey, source: str, event_type: str) -> int:
    """Events of one type on one task from ONE source. There is no way to count across sources."""
    if source not in SOURCES:
        raise ActivityFormatError(f"unknown source {source!r}")
    return sum(1 for e in events if e.task == task and e.source == source and e.event_type == event_type)


def signal_available(status: CaptureStatus) -> bool:
    """True only for ``recorded`` and ``observed_no_event``; anything else is unavailable, never clean."""
    return status.status in AVAILABLE_STATUSES


def _status_problem(status: CaptureStatus, found: int) -> str | None:
    where = f"task ({status.worker_id}, {status.task_id}) signal {status.signal}"
    if status.status == "recorded" and found == 0:
        return f"{where}: status recorded but no event from {status.source}"
    if status.status in NO_EVENT_STATUSES and found:
        return f"{where}: status {status.status} but {found} events from {status.source}"
    if status.signal == "application_switch" and status.source not in APPLICATION_SWITCH_SOURCES and status.status in AVAILABLE_STATUSES:
        return f"{where}: {status.source} cannot observe application switching"
    return None


def check_capture_status(statuses: Sequence[CaptureStatus], events: Sequence[ActivityEvent]) -> list[str]:
    """Problems between capture status and events; an empty list means they agree.

    Every task (from either file) has exactly one row per signal, all from one source; every event's
    task and source has status rows; a task with status rows has a ``task_start`` event from that
    source, so no status is accepted without evidence that the observation stream started;
    ``recorded`` matches at least one event and ``observed_no_event``, ``disabled`` and ``unsupported``
    match none. ``collection_failed`` allows partial events.
    """
    problems: list[str] = []
    by_task: dict[TaskKey, list[CaptureStatus]] = {}
    for status in statuses:
        by_task.setdefault(status.task, []).append(status)
    events_by_task: dict[TaskKey, list[ActivityEvent]] = {}
    for event in events:
        events_by_task.setdefault(event.task, []).append(event)
    for task in sorted(set(events_by_task) | set(by_task)):
        rows = by_task.get(task, [])
        task_events = events_by_task.get(task, [])
        if sorted(r.signal for r in rows) != sorted(SIGNALS):
            problems.append(f"task {task}: needs exactly one capture-status row per signal")
            continue
        sources = {r.source for r in rows}
        event_sources = {e.source for e in task_events}
        if len(sources) != 1 or not event_sources <= sources:
            problems.append(f"task {task}: capture-status source {sorted(sources)} does not match event sources {sorted(event_sources)}")
            continue
        (source,) = sources
        if not any(e.source == source and e.event_type == "task_start" for e in task_events):
            problems.append(f"task {task}: capture-status rows but no task_start event from {source}")
            continue
        counts = Counter(e.event_type for e in task_events if e.source == source)
        for row in rows:
            problem = _status_problem(row, sum(counts[t] for t in sorted(SIGNAL_EVENTS[row.signal])))
            if problem:
                problems.append(problem)
    return problems


def write_events(path: Path, events: Iterable[ActivityEvent]) -> None:
    """Write events in the shared format (LF line endings, UTF-8)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(EVENT_FIELDS)
        for e in events:
            value = "" if e.value is None else str(e.value)
            writer.writerow([e.worker_id, e.task_id, e.event_type, e.seq, e.at_ms, value, e.source, "true" if e.is_simulated else "false"])


def write_capture_status(path: Path, statuses: Iterable[CaptureStatus]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CAPTURE_FIELDS)
        for s in statuses:
            writer.writerow([s.worker_id, s.task_id, s.signal, s.status, s.source])
