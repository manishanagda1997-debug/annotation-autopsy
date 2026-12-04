"""Property 3: malformed payloads are always refused and never stored.

Feature: live-activity-recorder, Property 3. **Validates: Requirements 9.2**
Translation writes nothing, so a refusal is a ``TranslationError`` that holds no submitted value.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import TranslationError, translate_event
from tests.app.live.translate_helpers import FORMAT, SESSION_REF, VALID_PAYLOADS, refs

SECRET = "PLANTED-SECRET-VALUE"
TIME_FIELDS = {"focus_interval": ["start", "end"], "service_match": ["observed_at"], "paste_event": ["observed_at"]}
DURATION_FIELDS = {"focus_interval": "monotonic_duration_ms", "service_match": "duration_ms"}
BAD_TIMES = ["2025-02-30T10:00:00Z", "2025-03-01 10:00:00Z", "2025-03-01T10:00:00+00:00", "yesterday", "", "2025-03-01"]


def _refused(payload: dict) -> TranslationError:
    with pytest.raises(TranslationError) as caught:
        translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert SECRET not in str(caught.value) and all(SECRET not in issue for issue in caught.value.issues)
    return caught.value


@st.composite
def malformed(draw: st.DrawFn) -> dict:
    payload = dict(draw(VALID_PAYLOADS))
    kind = payload["kind"]
    options = ["unknown", "expectation", "missing", "bad_time"]
    if kind in DURATION_FIELDS:
        options.append("negative")
    if kind == "focus_interval":
        options += ["end_before_start", "duration_disagrees"]
    choice = draw(st.sampled_from(options))
    if choice == "unknown":
        payload["extra_field"] = SECRET
    elif choice == "expectation":
        payload["task_expectation"] = draw(st.sampled_from(["expected", "not_expected", SECRET]))
    elif choice == "missing":
        del payload[draw(st.sampled_from(sorted(payload)))]
    elif choice == "bad_time":
        payload[draw(st.sampled_from(TIME_FIELDS[kind]))] = draw(st.sampled_from(BAD_TIMES))
    elif choice == "negative":
        payload[DURATION_FIELDS[kind]] = -draw(st.integers(min_value=1, max_value=10_000))
    elif choice == "end_before_start":
        start = datetime.strptime(payload["start"], FORMAT)
        payload["end"] = (start - timedelta(seconds=draw(st.integers(min_value=1, max_value=3600)))).strftime(FORMAT)
    else:
        payload["monotonic_duration_ms"] += draw(st.integers(min_value=1000, max_value=100_000))
    return payload


@settings(max_examples=150, deadline=None)
@given(malformed())
def test_exactly_one_defect_is_refused(payload: dict) -> None:
    _refused(payload)


@pytest.mark.parametrize("payload", [None, [], "text", 5, {}, {"kind": "other"}, {"kind": 3}])
def test_non_objects_and_unknown_kinds_are_refused(payload: object) -> None:
    with pytest.raises(TranslationError):
        translate_event(payload, session_ref=SESSION_REF, refs=refs())


def test_task_expectation_is_named_as_an_unknown_field_without_its_value() -> None:
    payload = {"kind": "paste_event", "event_id": "e1", "task_id": "practice", "observed_at": "2025-03-01T10:00:00Z",
               "character_count_before": 1, "character_count_after": 2, "task_expectation": SECRET}
    assert "task_expectation: extra_forbidden" in _refused(payload).issues
