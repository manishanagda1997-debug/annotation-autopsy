"""Live routes: configuration, pending states and read-only pages (live-activity-recorder, task 9.4).

Made-up data only. Wording comes from an approved-wording test catalogue built from the proposed entries; real wording
is never approved. Pending wording shows the pending state.
"""

from __future__ import annotations

import html as html_lib
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import LIVE_ENTRIES, Catalogue
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.watch.formats import LIMITATION_STATEMENT
from tests.app.live.page_helpers import SESSION, files, open_app, payload, seed
from tests.app.live.test_practice_wiring import APPROVED, make_app


def test_demo_config_leaves_live_null(tmp_path: Path) -> None:
    assert demo_config(REPO_ROOT, decisions_dir=tmp_path / "decisions").live is None


@pytest.mark.parametrize("path", ["/live/practice", "/watch/live"])
def test_live_off_shows_the_pending_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch, live=False)
    response = client.get(path)
    assert response.status_code == 200 and "not set up" in response.get_data(as_text=True)


@pytest.mark.parametrize("path", ["/live/practice", "/watch/live"])
def test_missing_salt_shows_the_pending_state_without_a_stack_trace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch, salt=False)
    response = client.get(path)
    text = response.get_data(as_text=True)
    assert response.status_code == 200 and "security value" in text and "Traceback" not in text


def test_a_receiver_route_without_live_set_up_is_refused_with_a_fixed_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _ = make_app(tmp_path, monkeypatch, live=False)
    response = client.post("/live/exchange", json={"code": "abc"})
    assert response.status_code == 503 and response.get_json()["message"] == "Live recording is not available."


def test_proposed_wording_renders_the_pending_state_on_every_live_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root = make_app(tmp_path, monkeypatch, catalogue=Catalogue([replace(e, status="blocked") for e in LIVE_ENTRIES]))
    for path in ("/live/practice", "/watch/live"):
        text = client.get(path).get_data(as_text=True)
        assert "waiting for approval" in text
        assert all(html_lib.escape(e.text) not in text for e in LIVE_ENTRIES if len(e.text) > 25)


def test_stage_6_limitation_statement_is_exact_on_the_session_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event")])
    for path in ("/watch/live", f"/watch/live/{ref}"):
        assert html_lib.escape(LIMITATION_STATEMENT) in client.get(path).get_data(as_text=True) \
            or LIMITATION_STATEMENT in html_lib.unescape(client.get(path).get_data(as_text=True))


def test_opening_the_pages_writes_no_file_and_starts_no_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event"), payload("focus_interval", 2)])
    client.get("/watch/live")  # settle anything the first open of the app creates
    before = files(root)

    def forbidden(*_a: object, **_k: object) -> None:
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    for path in ("/watch/live", f"/watch/live/{ref}", f"/watch/live/{ref}/delete"):
        assert client.get(path).status_code == 200
    assert files(root) == before


def test_a_record_that_fails_validation_shows_a_fixed_sentence_and_no_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event")])
    event_file = next((root / "events" / ref).glob("*.json"))
    event_file.write_text('{"format_id": "wrong", "secret": "planted-value"}', encoding="utf-8")
    text = html_lib.unescape(client.get(f"/watch/live/{ref}").get_data(as_text=True))
    assert APPROVED.render("live.page.error", check=APPROVED.render("live.page.check.events")) in text
    assert "planted-value" not in text and "answer length changed" not in text and "Traceback" not in text


def test_an_unreadable_session_index_shows_a_fixed_sentence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    seed(store, [])
    next((root / "sessions").glob("*.json")).write_text("not json", encoding="utf-8")
    text = html_lib.unescape(client.get("/watch/live").get_data(as_text=True))
    assert APPROVED.render("live.page.error", check=APPROVED.render("live.page.check.sessions")) in text
    assert "Traceback" not in text


def test_unknown_references_are_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, _ = open_app(tmp_path, monkeypatch)
    assert client.get(f"/watch/live/{SESSION}").status_code == 404
    assert client.get("/watch/live/short").status_code == 404
