"""Practice_Task_Page content and Practice_Timing (live-activity-recorder, task 9.4). Made-up data only."""

from __future__ import annotations

import html as html_lib
import json
import re
from pathlib import Path

import pytest

from tests.app.live.page_helpers import open_app, payload, seed
from tests.app.live.test_practice_wiring import APPROVED, PLANTED_ANSWER, stored_text, token_of


def timing_records(root: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root / "practice_timing").glob("*.json"))]


def test_page_shows_question_switches_modes_notice_and_scoped_timing_statement(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, _ = open_app(tmp_path, monkeypatch)
    text = html_lib.unescape(client.get("/live/practice").get_data(as_text=True))
    for key in ("live.practice.question", "live.practice.switches.heading", "live.practice.notice.intro",
                "live.practice.notice.never", "live.practice.timing_scope", "live.practice.answer_not_stored"):
        assert APPROVED.render(key) in text, key
    assert all(APPROVED.render(f"live.practice.notice.item.{n}") in text for n in (1, 2, 3, 4))
    for mode in ("focus_mode", "ai_tool_mode"):
        assert f"{APPROVED.render('live.practice.mode.' + mode)}: <strong>{APPROVED.render('live.practice.mode.off')}" in text
    assert text.count(APPROVED.render("live.practice.signal.not_recorded")) == 4  # no session, so no signal is recorded
    assert re.search(r'name="form_token" value="[^"]+"', text)


def test_page_has_no_mascot_and_no_answer_field_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, _ = open_app(tmp_path, monkeypatch)
    main = client.get("/live/practice").get_data(as_text=True).split('<main id="main"', 1)[1]
    assert "ghost" not in main and "mascot" not in main.lower()
    assert "name=" not in re.search(r"<textarea[^>]*>", main).group(0)  # type: ignore[union-attr]


def test_switches_follow_the_query_and_unrecognised_values_are_unknown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, _ = open_app(tmp_path, monkeypatch)
    text = client.get("/live/practice?ai_tools=true&copy_paste=false&outside_editor=banana").get_data(as_text=True)
    selected = re.findall(r'<select id="sw-(\w+)".*?<option value="(\w+)" selected', text, flags=re.S)
    assert selected == [("ai_tools", "true"), ("copy_paste", "false"), ("outside_editor", "unknown")]


def test_timing_is_recorded_on_open_and_on_submit_and_only_in_the_timing_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, store, token = open_app(tmp_path, monkeypatch)
    ref = seed(store, [payload("paste_event")])  # an event record next to the timing record
    page = client.get("/live/practice").get_data(as_text=True)
    task_id = re.search(r'data-live-task-id="(practice-[0-9a-f]{16})"', page).group(1)  # type: ignore[union-attr]
    open_records = timing_records(root)
    assert len(open_records) == 2 and all(r["submitted_at"] is None and r["started_at"] for r in open_records)
    done = client.post("/live/practice/submit", data={"task_id": task_id, "form_token": token, "answer": PLANTED_ANSWER})
    assert done.status_code == 200 and APPROVED.render("live.practice.submitted") in html_lib.unescape(done.get_data(as_text=True))
    submitted = [r for r in timing_records(root) if r["submitted_at"]]
    assert len(submitted) == 1 and submitted[0]["started_at"] <= submitted[0]["submitted_at"]
    event_text = "\n".join(p.read_text(encoding="utf-8") for p in (root / "events" / ref).glob("*.json"))
    assert "started_at" not in event_text and "submitted_at" not in event_text
    assert PLANTED_ANSWER not in stored_text(root)


def test_each_open_is_its_own_attempt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, _, _ = open_app(tmp_path, monkeypatch)
    client.get("/live/practice")
    assert len(timing_records(root)) == 2  # the one made by open_app and this one
    assert len({r["task_ref"] for r in timing_records(root)}) == 2


def test_submit_without_a_form_token_is_refused_and_records_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, root, _, _ = open_app(tmp_path, monkeypatch)
    page = client.get("/live/practice").get_data(as_text=True)
    task_id = re.search(r'data-live-task-id="(practice-[0-9a-f]{16})"', page).group(1)  # type: ignore[union-attr]
    assert client.post("/live/practice/submit", data={"task_id": task_id}).status_code == 400
    assert all(r["submitted_at"] is None for r in timing_records(root))
    assert token_of(page)
