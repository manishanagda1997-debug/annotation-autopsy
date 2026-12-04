"""Deletion routes of the Live_Session_Page (live-activity-recorder, task 9.6). Made-up data only."""

from __future__ import annotations

import html as html_lib
from pathlib import Path

import pytest

from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.page_helpers import SESSION, files, open_app, payload, seed
from tests.app.live.test_practice_wiring import APPROVED

OTHER = "d" * 64


def text_of(response) -> str:  # noqa: ANN001
    return html_lib.unescape(response.get_data(as_text=True))


def two_sessions(store) -> None:  # noqa: ANN001
    seed(store, [payload("paste_event"), payload("focus_interval", 2)])
    seed(store, [payload("paste_event", 3)], session=OTHER)


def test_the_delete_control_is_shown_only_for_a_stopped_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, store, _ = open_app(tmp_path, monkeypatch)
    seed(store, [payload("paste_event")], stop=False)
    control = APPROVED.render("live.delete.control")
    assert control not in text_of(client.get(f"/watch/live/{SESSION}"))
    store.stop_session(SESSION, "2026-12-04T10:30:00Z")
    assert control in text_of(client.get(f"/watch/live/{SESSION}"))


def test_the_confirmation_shows_three_facts_and_deletes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    two_sessions(store)
    before = files(root)
    response = client.get(f"/watch/live/{SESSION}/delete")
    text = text_of(response)
    assert response.status_code == 200
    assert APPROVED.render("live.delete.facts", ref=SESSION, start="2026-12-04 10:00:00 UTC", count=2) in text
    assert APPROVED.render("live.delete.warning") in text and "cannot be undone" in text
    assert files(root) == before


def test_cancel_is_a_link_back_that_deletes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    two_sessions(store)
    before = files(root)
    raw = client.get(f"/watch/live/{SESSION}/delete").get_data(as_text=True)
    assert f'<a class="button" href="/watch/live/{SESSION}">' in raw  # a link, not a form post
    assert client.get(f"/watch/live/{SESSION}").status_code == 200 and files(root) == before


def test_confirm_without_the_form_token_is_refused_and_deletes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, _ = open_app(tmp_path, monkeypatch)
    two_sessions(store)
    before = files(root)
    assert client.post(f"/watch/live/{SESSION}/delete", data={}).status_code == 400
    assert client.post(f"/watch/live/{SESSION}/delete", data={"form_token": "wrong"}).status_code == 400
    assert files(root) == before


def test_confirm_deletes_only_that_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, token = open_app(tmp_path, monkeypatch)
    two_sessions(store)
    planted = root / "events" / (SESSION[:10] + "-sibling.json")
    planted.write_text("{}", encoding="utf-8")
    before = files(root)
    done = client.post(f"/watch/live/{SESSION}/delete", data={"form_token": token})
    assert done.status_code == 200 and APPROVED.render("live.delete.deleted") in text_of(done)
    after = files(root)
    removed = set(before) - set(after)
    assert removed and all(SESSION in name or "practice_timing" in name or "locks" in name for name in removed)
    assert not any(OTHER in name for name in removed) and planted.exists()
    assert {k: v for k, v in before.items() if OTHER in k} == {k: v for k, v in after.items() if OTHER in k}
    assert not (root / "sessions" / f"{SESSION}.json").exists() and (root / "sessions" / f"{OTHER}.json").exists()
    assert client.get(f"/watch/live/{SESSION}").status_code == 404


def test_a_direct_get_and_post_for_an_open_session_are_refused_and_every_file_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, token = open_app(tmp_path, monkeypatch)
    seed(store, [payload("paste_event"), payload("focus_interval", 2)], stop=False)
    before = files(root)
    got = client.get(f"/watch/live/{SESSION}/delete")
    posted = client.post(f"/watch/live/{SESSION}/delete", data={"form_token": token})
    for response in (got, posted):
        assert response.status_code == 409 and APPROVED.render("live.delete.open_refused") in text_of(response)
    assert files(root) == before


def test_the_session_the_app_holds_open_cannot_be_deleted_even_if_its_index_says_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, root, store, token = open_app(tmp_path, monkeypatch)
    page = client.post("/live/session/start", data={"form_token": token, "own_session": "yes"})
    assert page.status_code == 200
    ref = app.extensions[RUNTIME_KEY].current_session
    before = files(root)
    assert client.post(f"/watch/live/{ref}/delete", data={"form_token": token}).status_code == 409
    assert files(root) == before


def test_deleted_and_incomplete_sentences_show_no_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, token = open_app(tmp_path, monkeypatch)
    two_sessions(store)
    done = text_of(client.post(f"/watch/live/{SESSION}/delete", data={"form_token": token}))
    assert str(root) not in done and str(tmp_path) not in done

    def failing(self, session_ref):  # noqa: ANN001, ANN202
        from annotation_autopsy.app.live.store import DeleteResult
        return DeleteResult("incomplete", 1)

    monkeypatch.setattr(type(store), "delete_session", failing)
    incomplete = text_of(client.post(f"/watch/live/{OTHER}/delete", data={"form_token": token}))
    assert APPROVED.render("live.delete.incomplete") in incomplete
    assert str(root) not in incomplete and str(tmp_path) not in incomplete
    assert (root / "sessions" / f"{OTHER}.json").exists()
