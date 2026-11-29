"""The local daily token ceiling (Requirement 10, criterion 14). No network; times are Run_Record times."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.daily_ceiling import (
    RESERVATIONS_FILE,
    DailyCeiling,
    DailyCeilingReached,
    parse_utc,
    provider_usage,
    reported_tokens,
)

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
STAMP = NOW.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
RUN = "groq-dices350-safety_rating-001"


def _folder(root: Path, run_id: str = RUN, base: str = "data/processed/model_runs") -> Path:
    folder = root / base / run_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _append(path: Path, row: dict[str, object]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")


def _reservation(case: str, attempt: int, estimate: int, run_id: str = RUN, provider: str = "groq") -> dict[str, object]:
    return {"provider": provider, "run_id": run_id, "case_key": case, "attempt": attempt, "reserved_at_utc": STAMP, "estimated_tokens": estimate}


def _record(case: str, attempt: int, tokens_in: object, tokens_out: object, run_id: str = RUN, provider: str = "groq") -> dict[str, object]:
    return {"provider": provider, "run_id": run_id, "case_key": case, "attempt": attempt, "requested_at_utc": STAMP, "input_tokens": tokens_in, "output_tokens": tokens_out}


def test_the_record_time_is_read_as_utc() -> None:
    assert parse_utc("2026-11-29T06:29:38.813545Z") == datetime(2026, 11, 29, 6, 29, 38, 813545, tzinfo=UTC)


def test_reported_tokens_need_both_counts() -> None:
    assert reported_tokens({"input_tokens": 10, "output_tokens": 5}) == 15
    assert reported_tokens({"input_tokens": 10, "output_tokens": None}) is None
    assert reported_tokens({"input_tokens": True, "output_tokens": 5}) is None


def test_reported_usage_replaces_its_reservation_and_is_never_counted_twice(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _append(folder / RESERVATIONS_FILE, _reservation("c1", 1, 6400))
    _append(folder / "run_records.jsonl", _record("c1", 1, 1300, 700))
    assert [t for _, t in provider_usage(tmp_path, "groq").values()] == [2000]


def test_a_timeout_after_sending_keeps_the_reservation(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _append(folder / RESERVATIONS_FILE, _reservation("c1", 1, 6400))
    _append(folder / "run_records.jsonl", _record("c1", 1, None, None))  # the record of a timeout: no usage
    assert [t for _, t in provider_usage(tmp_path, "groq").values()] == [6400]


def test_a_body_without_one_usage_field_keeps_the_reservation(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _append(folder / RESERVATIONS_FILE, _reservation("c1", 1, 6400))
    _append(folder / "run_records.jsonl", _record("c1", 1, 1300, None))
    assert [t for _, t in provider_usage(tmp_path, "groq").values()] == [6400]


def test_a_crash_before_the_run_record_keeps_the_reservation(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    _append(folder / RESERVATIONS_FILE, _reservation("c1", 1, 6400))  # the process ends before the Run_Record
    assert [t for _, t in provider_usage(tmp_path, "groq").values()] == [6400]


def test_usage_is_read_from_dataset_and_capability_runs_of_the_provider_only(tmp_path: Path) -> None:
    _append(_folder(tmp_path) / "run_records.jsonl", _record("c1", 1, 100, 50))
    capability = _folder(tmp_path, "groq-capability-x-001", "data/processed/model_capability_runs")
    _append(capability / "run_records.jsonl", _record("i1", 1, 10, 5, run_id="groq-capability-x-001"))
    other = _folder(tmp_path, "openai-dices350-safety_rating-001")
    _append(other / "run_records.jsonl", _record("c1", 1, 999, 999, run_id="openai-dices350-safety_rating-001", provider="openai"))
    assert sorted(t for _, t in provider_usage(tmp_path, "groq").values()) == [15, 150]


def test_only_the_last_24_hours_count() -> None:
    daily = DailyCeiling(1000, {("r", "a", 1): (NOW - timedelta(hours=25), 900), ("r", "b", 1): (NOW - timedelta(hours=23), 300)})
    assert daily.used(NOW) == 300
    daily.check(NOW, 700)
    with pytest.raises(DailyCeilingReached, match="nothing was sent"):
        daily.check(NOW, 701)


def test_setting_an_attempt_again_replaces_it() -> None:
    daily = DailyCeiling(10_000)
    daily.set(("r", "c", 1), NOW, 6400)
    daily.set(("r", "c", 1), NOW, 2000)
    assert daily.used(NOW) == 2000


@pytest.mark.parametrize(
    "line",
    ['{"provider": "groq", "run_id": "r"', '{"provider": "groq", "run_id": "r", "case_key": "c", "attempt": 1, "reserved_at_utc": "x", "estimated_tokens": 5}',
     '{"provider": "groq", "run_id": "r", "case_key": "c", "attempt": 1, "reserved_at_utc": "' + STAMP + '", "estimated_tokens": -1}', '[1, 2]'],
)
def test_a_damaged_reservation_fails_closed_and_is_never_skipped(tmp_path: Path, line: str) -> None:
    from annotation_autopsy.model_answers.daily_ceiling import DamagedUsage

    (_folder(tmp_path) / RESERVATIONS_FILE).write_text(line + "\n", encoding="utf-8")
    with pytest.raises(DamagedUsage):
        provider_usage(tmp_path, "groq")
