"""Requirement 6.7: a paste event is accepted only when its task reference names the Practice_Task_Page of the session.

Made-up data only. Feature: live-activity-recorder, task 9.3 (gap fix). **Validates: Requirements 6.7**
"""
from __future__ import annotations

from pathlib import Path

from annotation_autopsy.app.live.receiver import REFUSE_EVENT
from tests.app.live.receiver_helpers import SESSION_REF, focus, make_rig, paste, practice_switches


def test_paste_for_another_task_is_refused_and_nothing_is_stored(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    before = rig.files()
    response = rig.post(paste("e1", task_id="some-other-task"))
    assert (response.status, response.body) == (400, {"status": "refused", "message": REFUSE_EVENT})
    assert "some-other-task" not in str(response.body)
    assert rig.files() == before


def test_paste_without_a_task_reference_is_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    payload = paste("e1")
    payload.pop("task_id")
    assert rig.post(payload).status == 400
    assert rig.store.read_events(SESSION_REF) == []


def test_paste_is_refused_when_the_session_holds_no_practice_task(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, practice_task=False)
    assert rig.post(paste("e1")).status == 400
    assert rig.store.read_events(SESSION_REF) == []


def test_paste_for_the_practice_task_is_stored(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    assert rig.post(paste("e1")).status == 200
    assert len(rig.store.read_events(SESSION_REF)) == 1


def test_paste_follows_the_current_practice_task_only(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.receiver.set_switches(SESSION_REF, practice_switches("second-attempt"))
    assert rig.post(paste("e1")).status == 400  # the earlier attempt is no longer the current page
    assert rig.post(paste("e2", task_id="second-attempt")).status == 200


def test_focus_events_are_not_tied_to_the_practice_task(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, practice_task=False)
    assert rig.post(focus("e1")).status == 200
