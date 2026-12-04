"""Properties 4 and 5: paste lengths and the computed change.

Feature: live-activity-recorder, Properties 4 and 5. **Validates: Requirements 6.4, 6.6, 9.3, 15.7**
"""
from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import TranslationError, translate_event
from annotation_autopsy.watch.formats import PasteEvent
from tests.app.live.translate_helpers import COUNTS, SESSION_REF, paste_payloads, refs

BAD_LENGTHS = st.one_of(
    st.integers(max_value=-1),
    st.floats(allow_nan=True, allow_infinity=True),
    st.text(max_size=8),
    st.none(),
    st.booleans(),
    st.lists(st.integers(), max_size=2),
)


@settings(max_examples=150, deadline=None)
@given(paste_payloads(), BAD_LENGTHS, st.sampled_from(["character_count_before", "character_count_after"]))
def test_lengths_that_are_not_whole_numbers_of_zero_or_more_are_refused(payload: dict, bad: object, field: str) -> None:
    with pytest.raises(TranslationError):
        translate_event({**payload, field: bad}, session_ref=SESSION_REF, refs=refs())


@settings(max_examples=150, deadline=None)
@given(paste_payloads(), COUNTS, COUNTS)
def test_computed_change_is_after_minus_before(payload: dict, before: int, after: int) -> None:
    payload = {**payload, "character_count_before": before, "character_count_after": after}
    observation = translate_event(payload, session_ref=SESSION_REF, refs=refs()).observation
    assert isinstance(observation, PasteEvent)
    assert observation.computed_change == after - before
    assert (observation.computed_change > 0) == (after > before)
    assert (observation.computed_change < 0) == (after < before)


@pytest.mark.parametrize(("before", "after", "change"), [(10, 25, 15), (10, 10, 0), (25, 10, -15), (0, 0, 0)])
def test_example_changes(before: int, after: int, change: int) -> None:
    payload = {"kind": "paste_event", "event_id": "e1", "task_id": "practice", "observed_at": "2025-03-01T10:00:00Z",
               "character_count_before": before, "character_count_after": after}
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs())
    assert envelope.observation.computed_change == change and envelope.complete is True
