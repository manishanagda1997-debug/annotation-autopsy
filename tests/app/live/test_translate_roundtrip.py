"""Property 1: Watch_Formats round trip inside the envelope.

Feature: live-activity-recorder, Property 1. **Validates: Requirements 9.11, 15.3**
"""
from __future__ import annotations

import json

from hypothesis import given, settings

from annotation_autopsy.app.live.translate import translate_event
from annotation_autopsy.watch.formats import FocusInterval, LiveEventEnvelope, validate_record
from tests.app.live.translate_helpers import SESSION_REF, VALID_PAYLOADS, refs


@settings(max_examples=100, deadline=None)
@given(VALID_PAYLOADS)
def test_envelope_round_trips_through_json(payload: dict) -> None:
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    again = validate_record(json.loads(json.dumps(envelope.model_dump(mode="json"))))
    assert again == envelope
    assert type(envelope.observation).model_validate(envelope.observation.model_dump()) == envelope.observation


def test_example_complete_focus_interval() -> None:
    payload = {"kind": "focus_interval", "event_id": "ev1", "task_id": "practice", "start": "2025-03-01T10:00:00Z",
               "end": "2025-03-01T10:00:05Z", "monotonic_duration_ms": 5200, "reason": "window_blur", "complete": True}
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert isinstance(envelope, LiveEventEnvelope) and isinstance(envelope.observation, FocusInterval)
    assert envelope.provenance == "own_live_session" and envelope.last_confirmed_at is None
