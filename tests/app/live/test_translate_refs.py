"""Property 2: reference derivation is deterministic and payload-sensitive.

Feature: live-activity-recorder, Property 2. **Validates: Requirements 9.4, 9.9**
"""
from __future__ import annotations

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.translate import translate_event
from tests.app.live.translate_helpers import EVENT_IDS, OTHER_SALT, SESSION_REF, VALID_PAYLOADS, refs


def _refs_of(payload: dict, salt: str | None = None) -> tuple[str, str, str]:
    envelope = translate_event(payload, session_ref=SESSION_REF, refs=refs() if salt is None else refs(salt))
    return envelope.observation.observation_ref, envelope.observation.evidence_ref, envelope.envelope_ref


@settings(max_examples=100, deadline=None)
@given(VALID_PAYLOADS)
def test_same_payload_same_salt_gives_same_references(payload: dict) -> None:
    assert _refs_of(payload) == _refs_of(dict(payload))


@settings(max_examples=100, deadline=None)
@given(VALID_PAYLOADS, EVENT_IDS)
def test_changed_event_id_changes_every_reference(payload: dict, other_id: str) -> None:
    assume(other_id != payload["event_id"])
    first = _refs_of(payload)
    second = _refs_of({**payload, "event_id": other_id})
    assert all(a != b for a, b in zip(first, second, strict=True))


@settings(max_examples=50, deadline=None)
@given(VALID_PAYLOADS)
def test_different_salt_gives_different_references(payload: dict) -> None:
    first, second = _refs_of(payload), _refs_of(payload, OTHER_SALT)
    assert all(a != b for a, b in zip(first, second, strict=True))


@settings(max_examples=50, deadline=None)
@given(VALID_PAYLOADS, st.from_regex(r"^[a-z]{3,10}$", fullmatch=True))
def test_changed_task_identifier_changes_observation_references(payload: dict, task_id: str) -> None:
    assume(task_id != payload.get("task_id"))
    first, second = _refs_of(payload), _refs_of({**payload, "task_id": task_id})
    assert first[0] != second[0] and first[1] != second[1]
