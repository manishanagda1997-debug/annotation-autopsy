"""Property 11: an incomplete interval's stored end is always its Last_Confirmed_Time, never invented.

Feature: live-activity-recorder, Property 11.
**Validates: Requirements 4.8, 4.9, 7.5, 7.6, 9.10**
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.receiver import PATH_EVENT
from tests.app.live.receiver_helpers import SESSION_REF, SHA, focus, make_rig, service
from tests.app.live.translate_helpers import EVENT_IDS
from tests.fixtures.watch_observations import evidence

evidence("focus_mode")  # first call imports a module that defines a @given test; do it outside any generated test

_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_BASE = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)


def _stamp(seconds: int) -> str:
    return (_BASE + timedelta(seconds=seconds)).strftime(_FORMAT)


@settings(max_examples=40, deadline=None)
@given(EVENT_IDS, st.integers(min_value=0, max_value=3600), st.integers(min_value=0, max_value=3600))
def test_incomplete_focus_interval_stores_end_as_last_confirmed(event_id: str, offset: int, length: int) -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        start, end = _stamp(offset), _stamp(offset + length)
        payload = focus(event_id, start=start, end=end, monotonic_duration_ms=length * 1000, complete=False)
        response = rig.post(payload, path=PATH_EVENT)
        assert response.status == 200
        assert response.body["confirmed"] is True and response.body["complete"] is False
        assert response.body["last_confirmed_at"] == end
        (stored,) = rig.store.read_events(SESSION_REF)
        assert stored.complete is False
        assert stored.last_confirmed_at == end == stored.observation.end


@settings(max_examples=30, deadline=None)
@given(EVENT_IDS, st.integers(min_value=0, max_value=3600), st.integers(min_value=1, max_value=600))
def test_incomplete_service_visit_stores_end_as_last_confirmed(event_id: str, offset: int, seconds: int) -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        rig.receiver.registry(SESSION_REF).register("v1", SHA)
        payload = service(event_id, observed_at=_stamp(offset), duration_ms=seconds * 1000, complete=False)
        response = rig.post(payload, path=PATH_EVENT)
        assert response.status == 200 and response.body["confirmed"] is True
        assert response.body["last_confirmed_at"] == _stamp(offset + seconds)
        (stored,) = rig.store.read_events(SESSION_REF)
        assert stored.complete is False and stored.last_confirmed_at == _stamp(offset + seconds)


def test_incomplete_interval_whose_end_disagrees_with_duration_is_refused() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        payload = focus("e1", start=_stamp(0), end=_stamp(10), monotonic_duration_ms=3000, complete=False)
        response = rig.post(payload)
        assert response.status == 400
        assert rig.store.read_events(SESSION_REF) == []


def test_retry_with_same_event_id_returns_earlier_confirmation_and_one_record() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        payload = focus("retry", end=_stamp(10), complete=False)
        first = rig.post(payload)
        second = rig.post(payload)
        assert first.status == second.status == 200
        assert first.body == second.body and second.body["confirmed"] is True
        assert len(rig.store.read_events(SESSION_REF)) == 1
        assert rig.store.read_session(SESSION_REF).event_count == 1


def test_complete_event_confirms_with_no_last_confirmed_time() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        response = rig.post(focus("done"))
        assert response.body["confirmed"] is True and response.body["last_confirmed_at"] is None


def test_refused_event_is_never_confirmed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        response = rig.post(focus("bad", end="not a time", complete=False))
        assert response.status == 400 and "confirmed" not in response.body
