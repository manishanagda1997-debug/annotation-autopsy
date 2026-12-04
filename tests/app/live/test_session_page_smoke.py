"""Live_Session_Page and deletion pages: focused checks of task 9.3. Made-up data only, no network.

The full route, page and deletion tests are tasks 9.4 to 9.6. These cover that the pages render, that start and stop
live on the Live_Session_Page, that modes stay off without release evidence, and that an open session is refused for
deletion through the confirmation page and through a direct POST.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.watch.formats import LIMITATION_STATEMENT
from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.test_practice_wiring import ORIGIN, make_app, token_of
from tests.fixtures.watch_observations import activation, evidence


def start_session(client, app, *, modes: bool = True) -> tuple[str, str, str]:  # noqa: ANN001
    """Start a session from the Live_Session_Page. Returns (form token, code, session reference)."""
    page = client.get("/live/practice").get_data(as_text=True)
    token = token_of(page)
    if modes:
        app.extensions[RUNTIME_KEY].activation_source = lambda mode: (activation(mode), evidence(mode))
    html = client.post("/live/session/start", data={"form_token": token, "own_session": "yes", "focus_mode": "yes"}).get_data(as_text=True)
    code = re.search(r"<code>([^<]+)</code>", html).group(1)  # type: ignore[union-attr]
    return token, code, app.extensions[RUNTIME_KEY].current_session


def test_index_shows_the_pending_state_and_the_start_control_when_no_session_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch)
    html = client.get("/watch/live").get_data(as_text=True)
    assert "no live session has been recorded yet" in html and "Start a session" in html
    assert LIMITATION_STATEMENT in html and "ghost.svg" in html
    assert "/results/" not in html and "feedback" not in html.lower().replace("feedback.", "")


def test_the_practice_page_no_longer_holds_the_session_controls_and_links_to_the_session_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch)
    html = client.get("/live/practice").get_data(as_text=True)
    assert "/live/session/start" not in html and "/live/session/stop" not in html and 'href="/watch/live"' in html


def test_pending_wording_shows_the_pending_page_for_the_session_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace
    from annotation_autopsy.app.messages import LIVE_ENTRIES, Catalogue
    _, client, _ = make_app(tmp_path, monkeypatch, catalogue=Catalogue([replace(e, status="blocked") for e in LIVE_ENTRIES]))
    html = client.get("/watch/live").get_data(as_text=True)
    assert "waiting for approval" in html and "Start a session" not in html


def test_without_release_evidence_no_mode_is_switched_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch)
    token, _code, ref = start_session(client, app, modes=False)
    assert app.extensions[RUNTIME_KEY].activation_source is None
    assert app.extensions[RUNTIME_KEY].sessions.modes_on(ref) == {"focus_mode": False, "ai_tool_mode": False}
    detail = client.get(f"/watch/live/{ref}").get_data(as_text=True)
    assert detail.count("Disabled: this signal was not recorded.") == 4


def test_events_are_listed_with_labels_and_an_open_session_cannot_be_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch)
    token, code, ref = start_session(client, app)
    headers = {"Origin": ORIGIN}
    bearer = client.post("/live/exchange", json={"code": code}, headers=headers).get_json()["session_token"]
    auth = {**headers, "Authorization": f"Bearer {bearer}"}
    task_id = app.extensions[RUNTIME_KEY].attempt.task_id
    paste = {"kind": "paste_event", "event_id": "e1", "task_id": task_id, "observed_at": "2026-12-04T10:00:00Z",
             "character_count_before": 9, "character_count_after": 3}
    assert client.post("/live/event", json=paste, headers=auth).status_code == 200
    focus = {"kind": "focus_interval", "event_id": "e2", "task_id": task_id, "start": "2026-12-04T10:01:00Z",
             "end": "2026-12-04T10:01:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur", "complete": False}
    assert client.post("/live/event", json=focus, headers=auth).status_code == 200
    detail = client.get(f"/watch/live/{ref}").get_data(as_text=True)
    assert "answer length changed by -6 characters" in detail.lower() and "characters pasted" not in detail.lower()
    assert "end not known, last confirmed at 2026-12-04 10:01:10 UTC" in detail
    assert "Enabled: events were recorded." in detail and "Disabled: this signal was not recorded." in detail
    assert "Delete this session" not in detail  # open
    before = sorted(p for p in store.rglob("*") if p.is_file())
    refused_get = client.get(f"/watch/live/{ref}/delete")
    refused_post = client.post(f"/watch/live/{ref}/delete", data={"form_token": token})
    for response in (refused_get, refused_post):
        assert response.status_code == 409 and "Stop the session first" in response.get_data(as_text=True)
    assert sorted(p for p in store.rglob("*") if p.is_file()) == before

    assert "was stopped" in client.post("/live/session/stop", data={"form_token": token}).get_data(as_text=True)
    stopped = client.get(f"/watch/live/{ref}").get_data(as_text=True)
    assert "Delete this session" in stopped
    confirm = client.get(f"/watch/live/{ref}/delete").get_data(as_text=True)
    assert ref in confirm and "2 recorded events" in confirm and "cannot be undone" in confirm
    assert sorted(p for p in store.rglob("*") if p.is_file()) == before  # the confirmation deletes nothing
    assert client.post(f"/watch/live/{ref}/delete", data={}).status_code == 400  # no form token
    done = client.post(f"/watch/live/{ref}/delete", data={"form_token": token})
    assert done.status_code == 200 and "The session was deleted." in done.get_data(as_text=True)
    assert not list((store / "sessions").glob("*.json")) and not list((store / "events").rglob("*.json"))
    assert str(store) not in done.get_data(as_text=True)


def test_unknown_session_and_bad_reference_are_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch)
    client.get("/live/practice")
    assert client.get("/watch/live/" + "a" * 64).status_code == 404
    assert client.get("/watch/live/not-a-reference").status_code == 404
    assert client.get("/watch/live/" + "a" * 64 + "/delete").status_code == 404
