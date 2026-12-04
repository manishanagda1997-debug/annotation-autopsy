"""Property 12 (focus merge) and translation edge cases.

Feature: live-activity-recorder, Property 12. **Validates: Requirements 4.3, 4.4, 4.8, 4.9, 9.6, 15.16**
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import (
    FocusPayload,
    TranslationError,
    merge_focus,
    references_from_environment,
    translate_event,
)
from annotation_autopsy.watch.formats import FocusInterval, ServiceMatch
from tests.app.live.translate_helpers import FORMAT, MOMENTS, SALT, SESSION_REF, SHA, refs, stamp


def _notice(reason: str, event_id: str, start: datetime, span: int, task: str = "practice") -> FocusPayload:
    return FocusPayload(kind="focus_interval", event_id=event_id, task_id=task, start=stamp(start),
                        end=stamp(start + timedelta(seconds=span)), monotonic_duration_ms=span * 1000, reason=reason,
                        complete=True)


@settings(max_examples=150, deadline=None)
@given(MOMENTS, st.integers(0, 600), st.integers(0, 600), st.integers(0, 600), st.booleans())
def test_overlapping_hidden_and_blur_merge_to_both(start: datetime, span_a: int, offset: int, span_b: int,
                                                   hidden_first: bool) -> None:
    offset = min(offset, span_a)  # the second interval starts inside the first
    first, second = ("document_hidden", "window_blur") if hidden_first else ("window_blur", "document_hidden")
    a = _notice(first, "ev-a", start, span_a)
    b = _notice(second, "ev-b", start + timedelta(seconds=offset), span_b)
    (merged,) = merge_focus([b, a])
    assert merged.reason == "both"
    assert merged.start == min(a.start, b.start) and merged.end == max(a.end, b.end)


@settings(max_examples=150, deadline=None)
@given(MOMENTS, st.integers(0, 600), st.integers(1, 600), st.integers(0, 600))
def test_non_overlapping_notifications_stay_separate(start: datetime, span_a: int, gap: int, span_b: int) -> None:
    a = _notice("document_hidden", "ev-a", start, span_a)
    b = _notice("window_blur", "ev-b", start + timedelta(seconds=span_a + gap), span_b)
    result = merge_focus([a, b])
    assert [n.reason for n in result] == ["document_hidden", "window_blur"]


def test_same_reason_and_different_task_do_not_merge() -> None:
    start = datetime(2025, 3, 1, 10, 0, 0)
    same = [_notice("window_blur", "a", start, 10), _notice("window_blur", "b", start, 10)]
    other = [_notice("document_hidden", "a", start, 10), _notice("window_blur", "b", start, 10, task="elsewhere")]
    assert len(merge_focus(same)) == 2 and len(merge_focus(other)) == 2


def test_merged_interval_is_incomplete_when_either_part_is() -> None:
    start = datetime(2025, 3, 1, 10, 0, 0)
    a = _notice("document_hidden", "a", start, 10).model_copy(update={"complete": False})
    (merged,) = merge_focus([a, _notice("window_blur", "b", start, 5)])
    assert merged.complete is False


# ---------------------------------------------------------------- salt
def test_no_salt_refuses_to_start() -> None:
    with pytest.raises(TranslationError):
        references_from_environment({})


def test_short_salt_refuses_without_echoing_it() -> None:
    with pytest.raises(TranslationError) as caught:
        references_from_environment({"WATCH_REPORT_SALT": "short-secret"})
    assert "short-secret" not in str(caught.value)


def test_salt_of_enough_characters_from_environment_is_accepted() -> None:
    assert references_from_environment({"WATCH_REPORT_SALT": SALT}).salt_version == "live1"


def test_salt_file_inside_the_repository_is_refused() -> None:
    inside = Path(__file__)
    with pytest.raises(TranslationError):
        references_from_environment({}, salt_file=inside)


def test_salt_file_outside_the_repository_is_read(tmp_path: Path) -> None:
    if tmp_path.resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        pytest.skip("the temporary folder is inside the repository")
    file = tmp_path / "salt.txt"
    file.write_text(SALT + "\n", encoding="utf-8")
    assert references_from_environment({}, salt_file=file).ref("task", "x") == refs().ref("task", "x")


# ---------------------------------------------------------------- incomplete intervals
def test_incomplete_focus_interval_ends_at_last_confirmed_time() -> None:
    payload = {"kind": "focus_interval", "event_id": "ev1", "task_id": "practice", "start": "2025-03-01T10:00:00Z",
               "end": "2025-03-01T10:00:30Z", "monotonic_duration_ms": 30_000, "reason": "document_hidden",
               "complete": False}
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert envelope.complete is False and envelope.last_confirmed_at == "2025-03-01T10:00:30Z"
    assert isinstance(envelope.observation, FocusInterval)
    assert envelope.observation.complete is False and envelope.observation.end == envelope.last_confirmed_at


def test_incomplete_service_visit_ends_at_last_confirmed_time() -> None:
    payload = {"kind": "service_match", "event_id": "ev2", "task_id": None, "service_id": "svc", "complete": False,
               "observed_at": "2025-03-01T10:00:00Z", "duration_ms": 45_500, "list_version": "v1", "list_sha256": SHA}
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert isinstance(envelope.observation, ServiceMatch) and envelope.complete is False
    assert envelope.last_confirmed_at == "2025-03-01T10:00:45Z"
    assert envelope.observation.task_ref is None


def test_complete_interval_has_no_last_confirmed_time() -> None:
    payload = {"kind": "focus_interval", "event_id": "ev3", "task_id": None, "start": "2025-03-01T10:00:00Z",
               "end": "2025-03-01T10:00:00Z", "monotonic_duration_ms": 0, "reason": "both", "complete": True}
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert envelope.complete is True and envelope.last_confirmed_at is None and FORMAT
