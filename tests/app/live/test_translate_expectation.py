"""Property 17: the receiver side sets Task_Expectation from the Task_Switches.

Feature: live-activity-recorder, Property 17. **Validates: Requirements 5.10, 9.7, 9.8, 15.11**
"""
from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import translate_event
from annotation_autopsy.watch.formats import TaskSwitches
from tests.app.live.translate_helpers import SESSION_REF, SHA, refs

SWITCH = st.sampled_from(["true", "false", "unknown"])
COVERING = {"service_match": ["ai_tools_part_of_task"], "paste_event": ["copy_paste_expected", "outside_editor_allowed"],
            "focus_interval": ["outside_editor_allowed"]}
TASK = "practice"


def payload_for(kind: str, task_id: str | None = TASK) -> dict:
    if kind == "focus_interval":
        return {"kind": kind, "event_id": "e1", "task_id": task_id, "start": "2025-03-01T10:00:00Z",
                "end": "2025-03-01T10:00:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur",
                "complete": True}
    if kind == "service_match":
        return {"kind": kind, "event_id": "e1", "task_id": task_id, "service_id": "svc", "complete": True,
                "observed_at": "2025-03-01T10:00:00Z", "duration_ms": 1000, "list_version": "v1", "list_sha256": SHA}
    return {"kind": kind, "event_id": "e1", "task_id": task_id or "practice", "observed_at": "2025-03-01T10:00:00Z",
            "character_count_before": 1, "character_count_after": 5}


def switches(ai: str, paste: str, outside: str, task_id: str = TASK) -> TaskSwitches:
    return TaskSwitches(format_id="annotation-autopsy-watch-task-switches", format_version="1.0",
                        task_ref=refs().ref("task", task_id), ai_tools_part_of_task=ai, copy_paste_expected=paste,
                        outside_editor_allowed=outside)


def expected_label(kind: str, values: dict[str, str]) -> str:
    covered = [values[name] for name in COVERING[kind]]
    if "true" in covered:
        return "expected"
    return "not_expected" if all(v == "false" for v in covered) else "unknown"


@settings(max_examples=150, deadline=None)
@given(st.sampled_from(sorted(COVERING)), SWITCH, SWITCH, SWITCH)
def test_expectation_follows_the_stage_6_mapping(kind: str, ai: str, paste: str, outside: str) -> None:
    envelope = translate_event(payload_for(kind), session_ref=SESSION_REF, refs=refs(),
                               switches=switches(ai, paste, outside))
    values = {"ai_tools_part_of_task": ai, "copy_paste_expected": paste, "outside_editor_allowed": outside}
    assert envelope.observation.task_expectation == expected_label(kind, values)


@pytest.mark.parametrize("kind", sorted(COVERING))
def test_no_switches_gives_unavailable(kind: str) -> None:
    envelope = translate_event(payload_for(kind), session_ref=SESSION_REF, refs=refs())
    assert envelope.observation.task_expectation == "unavailable"


@pytest.mark.parametrize("kind", sorted(COVERING))
def test_switches_of_another_task_give_unavailable(kind: str) -> None:
    other = switches("true", "true", "true", task_id="other-task")
    envelope = translate_event(payload_for(kind), session_ref=SESSION_REF, refs=refs(), switches=other)
    assert envelope.observation.task_expectation == "unavailable"


@pytest.mark.parametrize("kind", ["focus_interval", "service_match"])
def test_missing_task_identifier_gives_unavailable(kind: str) -> None:
    envelope = translate_event(payload_for(kind, task_id=None), session_ref=SESSION_REF, refs=refs(),
                               switches=switches("true", "true", "true"))
    assert envelope.observation.task_expectation == "unavailable"


@pytest.mark.parametrize(("kind", "ai", "paste", "outside", "label"), [
    ("service_match", "true", "false", "false", "expected"),
    ("service_match", "false", "true", "true", "not_expected"),
    ("paste_event", "false", "true", "false", "expected"),
    ("paste_event", "true", "false", "false", "not_expected"),
    ("paste_event", "true", "unknown", "false", "unknown"),
    ("focus_interval", "false", "false", "true", "expected"),
    ("focus_interval", "true", "true", "false", "not_expected"),
    ("focus_interval", "false", "false", "unknown", "unknown"),
])
def test_example_combinations(kind: str, ai: str, paste: str, outside: str, label: str) -> None:
    envelope = translate_event(payload_for(kind), session_ref=SESSION_REF, refs=refs(),
                               switches=switches(ai, paste, outside))
    assert envelope.observation.task_expectation == label
