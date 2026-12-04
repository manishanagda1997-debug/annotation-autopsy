"""End-to-end journeys of the live recorder (live-activity-recorder, task 16.1). Made-up data only.

Every journey runs through the Flask test client with connections refused. Wording comes from an approved-wording test
catalogue and the release evidence from an injected activation source; real wording is never approved.
"""

from __future__ import annotations

import html as html_lib
import re
import socket
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import LIVE_ENTRIES, Catalogue
from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.page_helpers import SESSION, files, open_app, payload, seed
from tests.app.live.test_practice_wiring import APPROVED, ORIGIN, make_app, token_of
from tests.fixtures.watch_observations import activation, evidence

OTHER = "d" * 64
HEADERS = {"Origin": ORIGIN}


@pytest.fixture(autouse=True)
def no_sockets(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def refuse(*_a: object, **_k: object) -> None:
        raise AssertionError("real network use in a journey test")

    for owner, name in ((socket.socket, "connect"), (socket.socket, "connect_ex"), (socket, "create_connection"),
                        (socket, "getaddrinfo"), (socket, "gethostbyname")):
        monkeypatch.setattr(owner, name, refuse)
    yield


def text_of(response) -> str:  # noqa: ANN001
    return html_lib.unescape(response.get_data(as_text=True))


def outside(root: Path, base: Path) -> set[str]:
    return {str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and root not in p.parents}


def test_a_whole_session_from_start_to_a_refused_later_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, root = make_app(tmp_path, monkeypatch)
    page = client.get("/live/practice").get_data(as_text=True)
    runtime = app.extensions[RUNTIME_KEY]
    runtime.activation_source = lambda mode: (activation(mode), evidence(mode))
    form_token = token_of(page)
    elsewhere = outside(root, tmp_path)

    started = client.post("/live/session/start", data={"form_token": form_token, "own_session": "yes", "focus_mode": "yes"})
    code = re.search(r"<code>([^<]+)</code>", started.get_data(as_text=True)).group(1)  # type: ignore[union-attr]
    ref = runtime.current_session
    assert ref and APPROVED.render("live.session.code_heading") in text_of(started)

    exchanged = client.post("/live/exchange", json={"code": code}, headers=HEADERS)
    assert exchanged.status_code == 200
    auth = {**HEADERS, "Authorization": f"Bearer {exchanged.get_json()['session_token']}"}
    task = runtime.attempt.task_id
    events = [
        {"kind": "paste_event", "event_id": "e1", "task_id": task, "observed_at": "2026-12-04T10:00:00Z",
         "character_count_before": 3, "character_count_after": 9},
        {"kind": "focus_interval", "event_id": "e2", "task_id": task, "start": "2026-12-04T10:01:00Z",
         "end": "2026-12-04T10:01:10Z", "monotonic_duration_ms": 10_000, "reason": "window_blur", "complete": True},
    ]
    for event in events:
        assert client.post("/live/event", json=event, headers=auth).get_json()["status"] == "stored"

    viewed = text_of(client.get(f"/watch/live/{ref}"))
    assert APPROVED.render("live.page.events_heading") in viewed
    assert APPROVED.render("live.event.window_blur") in viewed and APPROVED.render("live.page.no_events") not in viewed
    assert viewed.count("2026-12-04 10:00:00") >= 1 and "2026-12-04 10:01:00" in viewed

    stopped = client.post("/live/session/stop", data={"form_token": form_token})
    assert APPROVED.render("live.session.stopped") in text_of(stopped)
    later = {**events[0], "event_id": "e3"}
    assert client.post("/live/event", json=later, headers=auth).status_code == 401
    assert "2026-12-04 10:00:00" in text_of(client.get(f"/watch/live/{ref}"))
    assert len(list((root / "events" / ref).glob("*.json"))) == 2
    assert outside(root, tmp_path) == elsewhere  # every write stayed inside the Live_Store


@pytest.mark.parametrize("case", ["wording", "live_off", "no_salt"])
def test_each_new_page_in_its_pending_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    kwargs = {"wording": {"catalogue": Catalogue([replace(e, status="blocked") for e in LIVE_ENTRIES])}, "live_off": {"live": False}, "no_salt": {"salt": False}}[case]
    _, client, root = make_app(tmp_path, monkeypatch, **kwargs)  # type: ignore[arg-type]
    expected = {"wording": "waiting for approval", "live_off": "not set up", "no_salt": "security value"}[case]
    for path in ("/live/practice", "/watch/live"):
        response = client.get(path)
        text = response.get_data(as_text=True)
        assert response.status_code == 200 and expected in text and "Traceback" not in text
    assert not list(root.glob("sessions/*.json")) and not list(root.glob("events/**/*.json"))


def test_each_new_page_in_its_loaded_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event"), payload("focus_interval", 2)])
    listing = text_of(client.get("/watch/live"))
    assert APPROVED.render("live.page.sessions_heading") in listing and f"/watch/live/{ref}" in listing
    session_page = text_of(client.get(f"/watch/live/{ref}"))
    assert APPROVED.render("live.page.events_heading") in session_page
    confirm = client.get(f"/watch/live/{ref}/delete")
    assert confirm.status_code == 200 and APPROVED.render("live.delete.warning") in text_of(confirm)
    assert client.get("/live/practice").status_code == 200


def test_each_new_page_in_its_error_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event")])
    next((root / "events" / ref).glob("*.json")).write_text('{"format_id": "wrong"}', encoding="utf-8")
    events_error = APPROVED.render("live.page.error", check=APPROVED.render("live.page.check.events"))
    assert events_error in text_of(client.get(f"/watch/live/{ref}"))
    next((root / "sessions").glob("*.json")).write_text("not json", encoding="utf-8")
    sessions_error = APPROVED.render("live.page.error", check=APPROVED.render("live.page.check.sessions"))
    listing = text_of(client.get("/watch/live"))
    assert sessions_error in listing and "Traceback" not in listing


def test_deleting_one_of_two_sessions_leaves_the_other(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, token = open_app(tmp_path, monkeypatch)
    seed(store, [payload("paste_event"), payload("focus_interval", 2)])
    seed(store, [payload("paste_event", 3)], session=OTHER)
    elsewhere = outside(root, tmp_path)
    before = files(root)
    assert APPROVED.render("live.delete.facts", ref=SESSION, start="2026-12-04 10:00:00 UTC", count=2) in text_of(
        client.get(f"/watch/live/{SESSION}/delete"))
    assert files(root) == before  # the confirmation page deletes nothing
    done = client.post(f"/watch/live/{SESSION}/delete", data={"form_token": token})
    assert done.status_code == 200 and APPROVED.render("live.delete.deleted") in text_of(done)
    assert client.get(f"/watch/live/{SESSION}").status_code == 404
    kept = text_of(client.get(f"/watch/live/{OTHER}"))
    assert client.get(f"/watch/live/{OTHER}").status_code == 200 and APPROVED.render("live.page.events_heading") in kept
    listing = text_of(client.get("/watch/live"))
    assert f"/watch/live/{OTHER}" in listing and f"/watch/live/{SESSION}" not in listing
    assert {k: v for k, v in files(root).items() if OTHER in k} == {k: v for k, v in before.items() if OTHER in k}
    assert outside(root, tmp_path) == elsewhere


def test_deleting_an_open_session_is_refused_and_nothing_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, root, store, token = open_app(tmp_path, monkeypatch)
    runtime = app.extensions[RUNTIME_KEY]
    runtime.activation_source = lambda mode: (activation(mode), evidence(mode))
    assert client.post("/live/session/start", data={"form_token": token, "own_session": "yes"}).status_code == 200
    ref = runtime.current_session
    before = files(root)
    for response in (client.get(f"/watch/live/{ref}/delete"), client.post(f"/watch/live/{ref}/delete", data={"form_token": token})):
        assert response.status_code == 409 and APPROVED.render("live.delete.open_refused") in text_of(response)
    assert files(root) == before and runtime.current_session == ref
