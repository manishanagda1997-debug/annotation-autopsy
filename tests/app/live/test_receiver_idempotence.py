"""Property 8: a repeated Event_Id is idempotent.

Feature: live-activity-recorder, Property 8. **Validates: Requirements 8.12**
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.receiver import PATH_EVENT
from tests.app.live.receiver_helpers import KINDS, SESSION_REF, SHA, make_rig, practice_switches
from tests.app.live.translate_helpers import EVENT_IDS


@settings(max_examples=40, deadline=None)
@given(st.sampled_from(sorted(KINDS)), EVENT_IDS, st.integers(min_value=2, max_value=4))
def test_repeated_event_id_gives_one_record_and_equal_responses(kind: str, event_id: str, repeats: int) -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        rig.receiver.registry(SESSION_REF).register("v1", SHA)
        payload = KINDS[kind](event_id)
        responses = [rig.post(payload, path=PATH_EVENT) for _ in range(repeats)]
        assert all(r.status == 200 for r in responses)
        assert all(r.body == responses[0].body for r in responses)
        assert len(rig.store.read_events(SESSION_REF)) == 1
        assert rig.store.read_session(SESSION_REF).event_count == 1


def test_repeat_after_restart_writes_no_second_record() -> None:
    from annotation_autopsy.app.live.receiver import LiveReceiver
    from tests.app.live.receiver_helpers import ORIGIN
    from tests.app.live.translate_helpers import refs

    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        first = rig.post(KINDS["paste_event"]("same"))
        fresh = LiveReceiver(sessions=rig.sessions, store=rig.store, refs=refs(), extension_origin=ORIGIN,
                             clock=rig.ticker.monotonic)
        fresh.set_switches(SESSION_REF, practice_switches())
        rig.receiver = fresh
        again = rig.post(KINDS["paste_event"]("same"))
        assert again.status == 200 and again.body == first.body
        assert len(rig.store.read_events(SESSION_REF)) == 1
