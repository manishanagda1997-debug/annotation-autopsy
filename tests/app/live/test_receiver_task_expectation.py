"""Property 16: an extension-supplied Task_Expectation is always refused.

Feature: live-activity-recorder, Property 16. **Validates: Requirements 5.10, 6.3, 9.14, 15.11**
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.receiver import REFUSE_EVENT
from tests.app.live.receiver_helpers import KINDS, SESSION_REF, SHA, make_rig

VALUES = st.one_of(
    st.sampled_from(["expected", "not_expected", "unknown", "unavailable"]),
    st.text(min_size=1, max_size=20), st.integers(), st.none(), st.booleans(),
)


@settings(max_examples=60, deadline=None)
@given(st.sampled_from(sorted(KINDS)), VALUES)
def test_task_expectation_from_the_extension_is_refused(kind: str, value: object) -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        rig.receiver.registry(SESSION_REF).register("v1", SHA)
        before = rig.files()
        response = rig.post({**KINDS[kind](), "task_expectation": value})
        assert response.status == 400
        assert response.body == {"status": "refused", "message": REFUSE_EVENT}
        if isinstance(value, str) and len(value) > 3:
            assert value not in json.dumps(response.body)
        assert rig.files() == before


def test_task_expectation_name_is_not_echoed() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        response = rig.post({**KINDS["paste_event"](), "task_expectation": "expected"})
        assert "task_expectation" not in json.dumps(response.body)


def test_valid_payload_is_stored_with_the_receiver_set_value() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory), practice_task=False)  # no Task_Switches: the receiver sets "unavailable"
        for kind in ("focus_interval", "service_match"):
            rig.receiver.registry(SESSION_REF).register("v1", SHA)
            assert rig.post(KINDS[kind](f"id-{kind}")).status == 200
        stored = rig.store.read_events(SESSION_REF)
        assert len(stored) == 2
        assert {e.observation.task_expectation for e in stored} == {"unavailable"}


def test_paste_with_all_unknown_switches_is_stored_as_unknown() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        assert rig.post(KINDS["paste_event"]("id-paste")).status == 200
        assert {e.observation.task_expectation for e in rig.store.read_events(SESSION_REF)} == {"unknown"}
