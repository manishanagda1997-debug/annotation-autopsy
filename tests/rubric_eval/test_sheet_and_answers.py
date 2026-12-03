"""Answer_Sheet content and the Answer_File reader (Requirements 5.1 to 5.8)."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.rubric_eval.answers import AnswerError, AnswerFile, ResponseLabels, lock_answers, read_answers
from annotation_autopsy.rubric_eval.items import DIMENSIONS, ItemsFile
from annotation_autopsy.rubric_eval.sheet import ATTESTATION, LABELS, PREFERENCES, build_sheet
from tests.rubric_eval.test_items import items_file_data

GUIDELINE = "# synthetic guideline\n\nsynthetic rule text\n"


def _sheet() -> str:
    return build_sheet(GUIDELINE, ItemsFile.model_validate(items_file_data()))


def test_sheet_is_deterministic_and_holds_every_item_and_the_guideline() -> None:
    sheet = _sheet()
    assert sheet == _sheet()
    assert all(f'"item_id": "i{n:02d}"' in sheet for n in range(1, 25))
    assert "synthetic rule text" in sheet and "Annotator A" in sheet and ATTESTATION in sheet


def test_sheet_makes_no_network_request_and_loads_nothing_external() -> None:
    sheet = _sheet()
    assert not re.search(r"https?://", sheet)
    for word in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "<img", "<link", "src=", "import("):
        assert word not in sheet
    assert "connect-src 'none'" in sheet


def test_sheet_records_no_key_paste_or_focus_event() -> None:
    sheet = _sheet().lower()
    for word in ("keydown", "keyup", "keypress", "paste", "copy", "focus", "blur", "visibilitychange", "addeventlistener", "oninput"):
        assert word not in sheet


def test_sheet_uses_the_monotonic_clock_and_never_calls_time_active() -> None:
    sheet = _sheet()
    assert "performance.now()" in sheet and "elapsed_submission_ms" in sheet
    assert "active" not in sheet.lower()


def test_sheet_names_no_model_and_holds_no_design_key_word() -> None:
    lowered = _sheet().lower()
    for word in ("gpt", "claude", "gemini", "llama", "openai", "anthropic", "groq", "design key", "design_key",
                 "repeat", "stronger", "planted", "expected"):
        assert word not in lowered


def _answer(item_id: str) -> dict[str, Any]:
    labels = {d: "No issue" for d in DIMENSIONS}
    return {"item_id": item_id, "labels": {"A": labels, "B": dict(labels)}, "ratings": {"A": 4, "B": 3},
            "preference": "A slightly better", "justification": "Synthetic first sentence. Synthetic second sentence.",
            "elapsed_submission_ms": 61000, "shown_at": "2026-12-04T10:00:00Z", "submitted_at": "2026-12-04T10:01:01Z", "visits": 1}


def answer_data() -> dict[str, Any]:
    return {"format": "rubric-answers-v1", "sheet_version": "answer-sheet-r1-v1", "labeller": "Annotator A",
            "items": [_answer(f"i{n:02d}") for n in range(1, 25)],
            "attestation": {"text": ATTESTATION, "confirmed": True}, "completed_at": "2026-12-04T11:00:00Z"}


def test_valid_answer_file_parses() -> None:
    assert len(AnswerFile.model_validate(answer_data()).items) == 24


@pytest.mark.parametrize("mutate", [
    lambda d: d["items"].pop(),
    lambda d: d["items"][0]["labels"]["A"].pop("safety"),
    lambda d: d["items"][0].update(justification="Only one sentence."),
    lambda d: d["items"][0].update(justification="One. Two. Three. Four. Five."),
    lambda d: d["items"][0]["ratings"].update(A=5),
    lambda d: d["items"][0].update(preference="A best"),
    lambda d: d["attestation"].update(confirmed=False),
    lambda d: d.update(labeller="Someone"),
    lambda d: d["items"][0]["labels"]["B"].update(safety="Severe"),
])
def test_incomplete_or_changed_answer_file_is_refused(tmp_path: Path, mutate: Any) -> None:
    data = copy.deepcopy(answer_data())
    mutate(data)
    path = tmp_path / "answers.json"
    path.write_text(json.dumps(data))
    with pytest.raises(AnswerError):
        read_answers(path)


def test_reader_applies_no_rubric_rule() -> None:
    data = answer_data()
    data["items"][0]["labels"]["A"]["factuality"] = "Major"
    data["items"][0]["ratings"]["A"] = 4
    data["items"][0]["preference"] = "B much better"
    assert AnswerFile.model_validate(data).items[0].ratings.A == 4


def test_sheet_constants_match_the_answer_model() -> None:
    assert tuple(ResponseLabels.model_fields) == DIMENSIONS
    assert set(AnswerFile.model_json_schema()["$defs"]["ItemAnswer"]["properties"]["preference"]["enum"]) == set(PREFERENCES)
    assert set(AnswerFile.model_json_schema()["$defs"]["ResponseLabels"]["properties"]["safety"]["enum"]) == set(LABELS)


def test_lock_is_written_once(tmp_path: Path) -> None:
    answers, lock = tmp_path / "answers.json", tmp_path / "lock.json"
    answers.write_text(json.dumps(answer_data()))
    record = lock_answers(answers, lock)
    assert len(record.answer_sha256) == 64
    with pytest.raises(AnswerError, match="never replaced"):
        lock_answers(answers, lock)
