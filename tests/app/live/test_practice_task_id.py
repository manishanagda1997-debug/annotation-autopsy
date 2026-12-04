"""The task id element on both views of the practice page (live-activity-recorder, task 21, requirement 11.12)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.app.live.page_helpers import open_app
from tests.app.live.test_practice_wiring import PLANTED_ANSWER, token_of

CONTENT_SCRIPT = Path(__file__).resolve().parents[3] / "extension" / "live-recorder" / "content" / "practice_page.js"
HOLDER = re.compile(r'<div id="live-practice" data-live-task-id="(practice-[0-9a-f]{16})"')


def test_open_and_submitted_views_render_the_element_with_the_task_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, client, _, _, token = open_app(tmp_path, monkeypatch)
    page = client.get("/live/practice").get_data(as_text=True)
    open_match = HOLDER.search(page)
    assert open_match is not None
    task_id = open_match.group(1)
    assert token_of(page)
    done = client.post("/live/practice/submit", data={"task_id": task_id, "form_token": token, "answer": PLANTED_ANSWER})
    assert done.status_code == 200
    text = done.get_data(as_text=True)
    submitted_match = HOLDER.search(text)
    assert submitted_match is not None and submitted_match.group(1) == task_id
    assert "<textarea" not in text  # the answer box is absent on the submitted view


def test_content_script_reads_the_task_id_from_that_element() -> None:
    source = CONTENT_SCRIPT.read_text(encoding="utf-8")
    assert 'const HOLDER_ID = "live-practice";' in source
    assert 'const TASK_ATTRIBUTE = "data-live-task-id";' in source
    assert "document.getElementById(HOLDER_ID)" in source
    assert "holder.getAttribute(TASK_ATTRIBUTE)" in source
    assert "box.getAttribute" not in source
