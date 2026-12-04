"""Practice page, receiver routes and pending wording (live-activity-recorder, task 9.2). Made-up data only.

The full route and page tests are task 9.4. These cover what task 9.2 adds: the receiver routes carry no form token and
no cross-origin header, the practice page opens and submits a PracticeDemoTiming, wording stays pending until approved,
and no answer text reaches the Live_Store.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.copy_lint import scan_many
from annotation_autopsy.app.live.config import LiveConfig
from annotation_autopsy.app.messages import CATALOGUE, LIVE_ENTRIES, Catalogue
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.translate_helpers import SALT
from tests.fixtures.watch_observations import activation, evidence

ORIGIN = "chrome-extension://" + "a" * 32
APPROVED = Catalogue(tuple(replace(e, status="approved") for e in LIVE_ENTRIES))
PLANTED_ANSWER = "planted-answer-text-for-the-test"


def make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, salt: bool = True, live: bool = True,
             catalogue: Catalogue = APPROVED):  # noqa: ANN201
    if salt:
        monkeypatch.setenv("WATCH_REPORT_SALT", SALT)
    else:
        monkeypatch.delenv("WATCH_REPORT_SALT", raising=False)
    store = tmp_path / "live_store"
    store.mkdir()
    config = replace(demo_config(REPO_ROOT, decisions_dir=tmp_path / "decisions"), live_catalogue=catalogue,
                     live=LiveConfig(extension_origin=ORIGIN, store_path=store, repo_root=REPO_ROOT) if live else None)
    app = create_app(config)
    return app, app.test_client(), store


def token_of(html: str) -> str:
    return re.search(r'name="form_token" value="([^"]+)"', html).group(1)  # type: ignore[union-attr]


def stored_text(store: Path) -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(store.rglob("*")) if p.is_file())


def test_every_live_entry_is_proposed_outside_the_release_catalogue_and_free_of_banned_words() -> None:
    assert LIVE_ENTRIES and all(e.status in ("blocked", "approved") and e.key.startswith("live.") for e in LIVE_ENTRIES)
    assert not set(CATALOGUE.keys()) & {e.key for e in LIVE_ENTRIES}
    assert CATALOGUE.blocked_keys() == ()
    # Requirements 7.9, 12.18 and 15.16 fix the phrase "end not known, last confirmed at". The word describes a recorded
    # time, not a system verdict, so that one entry is the only accepted hit; the owner decides when approving wording.
    hits = [h for h in scan_many((e.key, e.text) for e in LIVE_ENTRIES)
            if (h.source, h.term) != ("live.event.end_unknown", "confirmed")]
    assert hits == []
    assert len({e.key for e in LIVE_ENTRIES}) == len(LIVE_ENTRIES)


def test_pending_wording_renders_the_pending_state_not_the_proposed_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch, catalogue=Catalogue([replace(e, status="blocked") for e in LIVE_ENTRIES]))
    html = client.get("/live/practice").get_data(as_text=True)
    assert "waiting for approval" in html
    assert all(entry.text not in html for entry in LIVE_ENTRIES if len(entry.text) > 20)


def test_live_off_and_missing_salt_show_the_pending_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch, live=False)
    off = client.get("/live/practice")
    assert off.status_code == 200 and "not set up" in off.get_data(as_text=True)
    other = tmp_path / "second"
    other.mkdir()
    _, client, _ = make_app(other, monkeypatch, salt=False)
    missing = client.get("/live/practice")
    assert missing.status_code == 200 and "security value" in missing.get_data(as_text=True) and "Traceback" not in missing.get_data(as_text=True)


def test_practice_page_opens_and_submits_with_timing_and_no_answer_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, store = make_app(tmp_path, monkeypatch)
    html = client.get("/live/practice").get_data(as_text=True)
    assert "ghost.svg" not in html.split('<main id="main"', 1)[1]  # a working state shows no mascot
    task_id = re.search(r'data-live-task-id="(practice-[0-9a-f]{16})"', html).group(1)  # type: ignore[union-attr]
    textarea = re.search(r"<textarea[^>]*>", html).group(0)  # type: ignore[union-attr]
    assert "name=" not in textarea
    assert html.count("selected") == 3  # every Task_Switch defaults to unknown
    timing = [json.loads(p.read_text(encoding="utf-8")) for p in (store / "practice_timing").glob("*.json")]
    assert len(timing) == 1 and timing[0]["started_at"] and timing[0]["submitted_at"] is None
    assert client.post("/live/practice/submit", data={"task_id": task_id}).status_code == 400  # no form token
    done = client.post("/live/practice/submit", data={"task_id": task_id, "form_token": token_of(html), "answer": PLANTED_ANSWER})
    assert done.status_code == 200 and "submit time" in done.get_data(as_text=True)
    timing = [json.loads(p.read_text(encoding="utf-8")) for p in (store / "practice_timing").glob("*.json")]
    assert timing[0]["submitted_at"] is not None and PLANTED_ANSWER not in stored_text(store)
    assert client.post("/live/practice/submit", data={"task_id": task_id, "form_token": token_of(html)}).status_code == 409
    assert client.post("/live/practice/submit", data={"task_id": "x", "form_token": token_of(html)}).status_code == 400


def test_session_start_needs_the_own_session_declaration_and_the_release_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch)
    token = token_of(client.get("/live/practice").get_data(as_text=True))
    refused = client.post("/live/session/start", data={"form_token": token, "focus_mode": "yes"}).get_data(as_text=True)
    assert "Confirm that this is your own session" in refused and not list((store / "sessions").glob("*.json"))
    started = client.post("/live/session/start", data={"form_token": token, "own_session": "yes", "focus_mode": "yes"})
    html = started.get_data(as_text=True)
    assert "Session code (shown once)" in html and "Focus mode stays off" in html  # no release evidence, so the mode stays off
    assert json.loads(next((store / "sessions").glob("*.json")).read_text(encoding="utf-8"))["modes_on"] == []
    assert "Session code" not in client.get("/live/practice").get_data(as_text=True)
    stopped = client.post("/live/session/stop", data={"form_token": token}).get_data(as_text=True)
    assert "was stopped" in stopped
    assert app.extensions[RUNTIME_KEY].current_session is None


def test_receiver_routes_exchange_a_code_and_store_an_event_without_a_form_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch)
    page = client.get("/live/practice").get_data(as_text=True)
    runtime = app.extensions[RUNTIME_KEY]
    runtime.activation_source = lambda mode: (activation(mode), evidence(mode))
    html = client.post("/live/session/start", data={"form_token": token_of(page), "own_session": "yes", "focus_mode": "yes"}).get_data(as_text=True)
    code = re.search(r"<code>([^<]+)</code>", html).group(1)  # type: ignore[union-attr]
    headers = {"Origin": ORIGIN}
    assert client.post("/live/exchange", json={"code": code}).status_code == 403  # no Origin
    exchanged = client.post("/live/exchange", json={"code": code}, headers=headers)
    assert exchanged.status_code == 200 and not any(n.lower().startswith("access-control") for n in exchanged.headers.keys())
    assert client.post("/live/exchange", json={"code": code}, headers=headers).status_code == 403  # one exchange only
    token = exchanged.get_json()["session_token"]
    event = {"kind": "paste_event", "event_id": "e1", "task_id": runtime.attempt.task_id, "observed_at": "2026-12-04T10:00:00Z",
             "character_count_before": 3, "character_count_after": 9}
    auth = {**headers, "Authorization": f"Bearer {token}"}
    assert client.post("/live/event", json=event, headers=headers).status_code == 401
    stored = client.post("/live/event", json=event, headers=auth)
    assert stored.status_code == 200 and stored.get_json()["status"] == "stored"
    assert client.post("/live/event", json=event, headers=auth).get_json() == stored.get_json()  # repeated Event_Id
    assert len(list((store / "events").rglob("*.json"))) == 1
    assert client.post("/live/event", json={**event, "event_id": "e3", "task_expectation": "expected"}, headers=auth).status_code == 400
    assert client.get("/live/event", headers=auth).status_code == 405
    assert PLANTED_ANSWER not in stored_text(store) and code not in stored_text(store) and token not in stored_text(store)
    stop = client.post("/live/session/stop", data={"form_token": token_of(client.get("/live/practice").get_data(as_text=True))})
    assert stop.status_code == 200
    assert client.post("/live/event", json={**event, "event_id": "e2"}, headers=auth).status_code == 401  # token stopped
