"""Licence check tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.licence_check import (
    DATASET_RECORD_PATH,
    DICES350_LICENCE,
    STUDY_DATASET_IDS,
    LicenceNotConfirmed,
    check_dataset_licence,
)


@pytest.mark.parametrize("dataset_id", STUDY_DATASET_IDS)
def test_committed_study_records_are_confirmed(dataset_id: str) -> None:
    assert check_dataset_licence(dataset_id)


def test_dices_licence_constant_matches_notice() -> None:
    assert check_dataset_licence("dices350") == DICES350_LICENCE
    notice = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert DICES350_LICENCE in notice


def _copy_record(tmp_path: Path, dataset_id: str, edit: object) -> None:
    source = REPO_ROOT / DATASET_RECORD_PATH.format(dataset_id=dataset_id)
    data = json.loads(source.read_text(encoding="utf-8"))
    edit(data)  # type: ignore[operator]
    target = tmp_path / DATASET_RECORD_PATH.format(dataset_id=dataset_id)
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(data), encoding="utf-8")


def test_unconfirmed_entry_is_refused(tmp_path: Path) -> None:
    _copy_record(tmp_path, "goemotions", lambda d: d["licence_entries"][0].update(status="unconfirmed"))
    with pytest.raises(LicenceNotConfirmed, match="goemotions-raw-csv"):
        check_dataset_licence("goemotions", tmp_path)


def test_confirmed_entry_with_a_missing_field_is_refused(tmp_path: Path) -> None:
    _copy_record(tmp_path, "privacyalign", lambda d: d["licence_entries"][0].update(source_url=None))
    with pytest.raises(LicenceNotConfirmed):
        check_dataset_licence("privacyalign", tmp_path)


def test_one_unconfirmed_entry_among_several_is_refused(tmp_path: Path) -> None:
    def add(data: dict[str, object]) -> None:
        entries = data["licence_entries"]
        assert isinstance(entries, list)
        entries.append({**entries[0], "entry_id": "second", "status": "blocked"})

    _copy_record(tmp_path, "measuring_hate_speech", add)
    with pytest.raises(LicenceNotConfirmed, match="second"):
        check_dataset_licence("measuring_hate_speech", tmp_path)


def test_missing_record_and_unknown_dataset_are_refused(tmp_path: Path) -> None:
    with pytest.raises(LicenceNotConfirmed):
        check_dataset_licence("goemotions", tmp_path)
    for name in ("crowdspeech", "judgmentbench", "other"):
        with pytest.raises(LicenceNotConfirmed):
            check_dataset_licence(name)
