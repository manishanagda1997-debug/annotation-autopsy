"""Tests of the shared activity-event format and capture status (Stage 5 task 5.5, Requirement 2)."""
from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.activity.events import (
    CAPTURE_FIELDS,
    EVENT_FIELDS,
    SIGNAL_EVENTS,
    SIGNALS,
    SOURCES,
    ActivityEvent,
    ActivityFormatError,
    CaptureStatus,
    check_capture_status,
    check_event_order,
    count_events,
    parse_event,
    read_capture_status,
    read_events,
    signal_available,
    write_capture_status,
    write_events,
)

TASK = ("w1", "t1")


def ev(event_type: str, seq: int, at_ms: int, value: int | None = None, source: str = "simulator", task: tuple[str, str] = TASK) -> ActivityEvent:
    return ActivityEvent(task[0], task[1], event_type, seq, at_ms, value, source, source == "simulator")


def row(**changes: str) -> dict[str, str]:
    base = {"worker_id": "w1", "task_id": "t1", "event_type": "paste", "seq": "1", "at_ms": "10", "value": "5",
            "source": "simulator", "is_simulated": "true"}
    base.update(changes)
    return base


def stream(source: str = "simulator", task: tuple[str, str] = TASK) -> list[ActivityEvent]:
    return [ev("task_start", 0, 0, source=source, task=task), ev("key_interval", 1, 120, 120, source, task),
            ev("paste", 2, 120, 14, source, task), ev("submit", 3, 900, source=source, task=task)]


def statuses(events: list[ActivityEvent], source: str = "simulator", task: tuple[str, str] = TASK) -> list[CaptureStatus]:
    present = {e.event_type for e in events if e.task == task}
    out = []
    for signal in SIGNALS:
        if signal == "application_switch" and source not in ("desktop_collector", "import"):
            state = "unsupported"
        else:
            state = "recorded" if SIGNAL_EVENTS[signal] & present else "observed_no_event"
        out.append(CaptureStatus(task[0], task[1], signal, state, source))
    return out


# ---------------------------------------------------------------- the format holds no content


@pytest.mark.parametrize("extra", ["text", "key", "key_code", "clipboard", "application_name", "window_title", "anything_else"])
def test_any_field_outside_the_format_is_refused(extra: str) -> None:
    with pytest.raises(ActivityFormatError, match="not in the activity format"):
        parse_event({**row(), extra: "x"})


def test_the_format_has_exactly_the_planned_columns() -> None:
    assert EVENT_FIELDS == ("worker_id", "task_id", "event_type", "seq", "at_ms", "value", "source", "is_simulated")
    assert CAPTURE_FIELDS == ("worker_id", "task_id", "signal", "status", "source")
    assert SOURCES == ("simulator", "browser_demo", "desktop_collector", "import")


def test_a_missing_column_is_refused() -> None:
    cells = row()
    del cells["value"]
    with pytest.raises(ActivityFormatError, match="missing columns"):
        parse_event(cells)


# ---------------------------------------------------------------- source rules


@pytest.mark.parametrize(("source", "flag"), [("simulator", "false"), ("browser_demo", "true"), ("desktop_collector", "true"), ("import", "true")])
def test_source_and_is_simulated_must_agree(source: str, flag: str) -> None:
    with pytest.raises(ActivityFormatError, match="is_simulated"):
        parse_event(row(source=source, is_simulated=flag))


@pytest.mark.parametrize("source", ["simulator", "browser_demo"])
def test_application_switch_is_refused_from_browser_level_sources(source: str) -> None:
    flag = "true" if source == "simulator" else "false"
    with pytest.raises(ActivityFormatError, match="application_switch"):
        parse_event(row(event_type="application_switch", value="", source=source, is_simulated=flag))


@pytest.mark.parametrize("source", ["desktop_collector", "import"])
def test_application_switch_is_accepted_from_desktop_level_sources(source: str) -> None:
    event = parse_event(row(event_type="application_switch", value="", source=source, is_simulated="false"))
    assert event.event_type == "application_switch" and event.value is None


@pytest.mark.parametrize(("changes", "message"), [
    ({"event_type": "keystroke"}, "unknown event_type"),
    ({"source": "camera"}, "unknown source"),
    ({"is_simulated": "yes"}, "true or false"),
    ({"seq": "-1"}, "whole number"),
    ({"at_ms": "1.5"}, "whole number"),
    ({"worker_id": ""}, "worker_id"),
    ({"task_id": " t1"}, "task_id"),
])
def test_malformed_cells_are_refused(changes: dict[str, str], message: str) -> None:
    with pytest.raises(ActivityFormatError, match=message):
        parse_event(row(**changes))


@pytest.mark.parametrize(("event_type", "value", "ok"), [
    ("key_interval", "1", True), ("key_interval", "0", False), ("key_interval", "", False),
    ("paste", "0", True), ("copy", "66", True), ("copy", "", False),
    ("tab_hidden", "", True), ("tab_hidden", "3", False), ("submit", "", True),
])
def test_value_rules(event_type: str, value: str, ok: bool) -> None:
    if ok:
        parse_event(row(event_type=event_type, value=value))
    else:
        with pytest.raises(ActivityFormatError):
            parse_event(row(event_type=event_type, value=value))


# ---------------------------------------------------------------- seq and at_ms order


def test_a_well_formed_stream_passes_in_any_row_order() -> None:
    events = stream()
    check_event_order(list(reversed(events)))


@pytest.mark.parametrize(("events", "message"), [
    ([ev("key_interval", 0, 0, 5), ev("submit", 1, 9)], "first event must be task_start"),
    ([ev("task_start", 0, 4), ev("submit", 1, 9)], "first event must be task_start at 0"),
    ([ev("task_start", 0, 0), ev("paste", 2, 5, 1)], "count up by 1"),
    ([ev("task_start", 0, 0), ev("paste", 1, 50, 1), ev("copy", 2, 49, 1)], "at_ms decreases"),
    ([ev("task_start", 0, 0), ev("task_start", 1, 0)], "more than once"),
    ([ev("task_start", 0, 0), ev("submit", 1, 9), ev("paste", 2, 9, 1)], "last event"),
    ([ev("task_start", 0, 0), ev("submit", 1, 9), ev("submit", 2, 9)], "once at most"),
])
def test_order_problems_are_refused(events: list[ActivityEvent], message: str) -> None:
    with pytest.raises(ActivityFormatError, match=message):
        check_event_order(events)


@given(st.lists(st.integers(min_value=0, max_value=50), min_size=1, max_size=30), st.data())
def test_property_at_ms_never_decreasing_is_accepted_and_any_decrease_is_refused(steps: list[int], data: st.DataObject) -> None:
    times, now = [0], 0
    for step in steps:
        now += step
        times.append(now)
    events = [ev("task_start", 0, 0)] + [ev("key_interval", i, t, 1) for i, t in enumerate(times[1:], start=1)]
    check_event_order(events)
    if times[-1] > 0:
        position = data.draw(st.integers(min_value=1, max_value=len(times) - 1))
        if events[position].at_ms > 0 and position + 1 < len(events):
            broken = list(events)
            later = broken[position + 1]
            broken[position + 1] = ActivityEvent(later.worker_id, later.task_id, later.event_type, later.seq,
                                                 broken[position].at_ms - 1, later.value, later.source, later.is_simulated)
            with pytest.raises(ActivityFormatError, match="decreases"):
                check_event_order(broken)


def test_streams_of_different_sources_on_one_task_are_ordered_separately() -> None:
    check_event_order(stream("simulator") + stream("import"))


# ---------------------------------------------------------------- counts never mix sources


def test_counts_name_one_source_and_never_mix_sources() -> None:
    events = stream("browser_demo") + stream("import")
    assert count_events(events, TASK, "browser_demo", "paste") == 1
    assert count_events(events, TASK, "import", "paste") == 1
    with pytest.raises(ActivityFormatError):
        count_events(events, TASK, "all", "paste")


# ---------------------------------------------------------------- capture status


def test_consistent_capture_status_passes() -> None:
    events = stream()
    assert check_capture_status(statuses(events), events) == []


def test_unavailable_statuses_are_never_read_as_clean() -> None:
    for state in ("disabled", "unsupported", "collection_failed"):
        assert not signal_available(CaptureStatus("w", "t", "paste", state, "simulator"))
    for state in ("recorded", "observed_no_event"):
        assert signal_available(CaptureStatus("w", "t", "paste", state, "simulator"))


def _with(rows: list[CaptureStatus], signal: str, state: str) -> list[CaptureStatus]:
    return [CaptureStatus(r.worker_id, r.task_id, r.signal, state if r.signal == signal else r.status, r.source) for r in rows]


@pytest.mark.parametrize(("signal", "state", "message"), [
    ("paste", "observed_no_event", "observed_no_event but 1 events"),
    ("paste", "disabled", "disabled but 1 events"),
    ("copy", "recorded", "recorded but no event"),
    ("application_switch", "observed_no_event", "cannot observe application switching"),
])
def test_status_that_disagrees_with_the_events_is_reported(signal: str, state: str, message: str) -> None:
    events = stream()
    problems = check_capture_status(_with(statuses(events), signal, state), events)
    assert any(message in p for p in problems), problems


def test_collection_failed_allows_partial_events() -> None:
    events = stream()
    assert check_capture_status(_with(statuses(events), "paste", "collection_failed"), events) == []


def test_every_task_needs_exactly_one_row_per_signal() -> None:
    events = stream()
    rows = statuses(events)
    assert check_capture_status(rows[:-1], events)
    assert check_capture_status(rows + rows[:1], events)
    other = ("w2", "t9")
    assert any("w2" in p for p in check_capture_status(rows + statuses([], task=other)[:3], events))


def test_status_rows_without_a_task_start_from_their_source_are_reported() -> None:
    events = stream()
    assert check_capture_status(statuses(events), events) == []
    no_events: list[ActivityEvent] = []
    only_status = statuses(no_events)
    assert all(r.status in ("observed_no_event", "unsupported") for r in only_status)
    assert any("no task_start event" in p for p in check_capture_status(only_status, no_events))


def test_status_source_must_match_the_event_source() -> None:
    events = stream("browser_demo")
    assert any("does not match" in p for p in check_capture_status(statuses(events, source="import"), events))


# ---------------------------------------------------------------- files


def test_round_trip_through_files(tmp_path: Path) -> None:
    events = stream() + stream("desktop_collector", ("w2", "t2"))
    rows = statuses(events) + statuses(events, "desktop_collector", ("w2", "t2"))
    write_events(tmp_path / "events.csv", events)
    write_capture_status(tmp_path / "status.csv", rows)
    assert read_events(tmp_path / "events.csv") == events
    assert read_capture_status(tmp_path / "status.csv") == rows
    assert (tmp_path / "events.csv").read_bytes().count(b"\r") == 0


def test_a_file_with_an_extra_column_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "events.csv"
    path.write_text(",".join(EVENT_FIELDS) + ",window_title\n", encoding="utf-8")
    with pytest.raises(ActivityFormatError, match="window_title"):
        read_events(path)


def test_a_status_file_with_a_repeated_task_and_signal_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "status.csv"
    one = statuses(stream())[0]
    write_capture_status(path, [one, one])
    with pytest.raises(ActivityFormatError, match="more than one row"):
        read_capture_status(path)


def test_a_short_row_and_an_empty_file_are_refused(tmp_path: Path) -> None:
    (tmp_path / "empty.csv").write_text("", encoding="utf-8")
    with pytest.raises(ActivityFormatError, match="empty"):
        read_events(tmp_path / "empty.csv")
    (tmp_path / "short.csv").write_text(",".join(EVENT_FIELDS) + "\nw1,t1,task_start\n", encoding="utf-8")
    with pytest.raises(ActivityFormatError, match="expected 8 cells"):
        read_events(tmp_path / "short.csv")
