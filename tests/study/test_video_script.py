"""The ``simulate_video_test.py`` script (study task 26.3; R19.1, R19.9, R19.10)."""
from __future__ import annotations

from pathlib import Path

import pytest
import simulate_video_test

from annotation_autopsy.ingest.study.tables import SimulatedRecordError, read_shared_table
from annotation_autopsy.simulation.video import read_video_records
from tests.support.study_video import files_under, plan_dict, plan_root

GENERATED = "data/simulated/generated/video_test/"


def test_byte_identical_output_in_two_separate_folders_and_only_the_simulated_folder_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outputs = []
    for name in ("one", "two"):
        root = plan_root(tmp_path, name)
        before = files_under(root)
        assert simulate_video_test.main(["--root", str(root)]) == 0
        after = files_under(root)
        assert {k: v for k, v in after.items() if k in before} == before
        new = set(after) - set(before)
        assert new and all(k.startswith(GENERATED) for k in new)
        outputs.append({k: v for k, v in after.items() if k in new})
    assert outputs[0] == outputs[1]
    assert sorted(outputs[0]) == [
        GENERATED + "development/ground_truth.csv",
        GENERATED + "development/records.csv",
        GENERATED + "evaluation/ground_truth.csv",
        GENERATED + "evaluation/records.csv",
    ]
    out = capsys.readouterr().out
    assert out.count("OK development: 16 simulated workers") == 2 and out.count("OK evaluation: 16 simulated workers") == 2


def test_one_group_can_be_requested(tmp_path: Path) -> None:
    root = plan_root(tmp_path, "one_group")
    assert simulate_video_test.main(["--group", "evaluation", "--root", str(root)]) == 0
    assert (root / GENERATED / "evaluation" / "records.csv").is_file()
    assert not (root / GENERATED / "development").exists()


def test_exit_code_2_for_a_missing_plan_an_invalid_plan_and_an_unknown_group(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert simulate_video_test.main(["--root", str(empty)]) == 2
    data = plan_dict()
    data["seeds"]["development"] = "318407"
    bad = plan_root(tmp_path, "bad", data)
    assert simulate_video_test.main(["--root", str(bad)]) == 2
    assert not (bad / "data" / "simulated" / "generated").exists()
    assert simulate_video_test.main(["--group", "other", "--root", str(empty)]) == 2
    assert "ERROR" in capsys.readouterr().err


def test_real_data_readers_reject_every_video_test_record_and_the_simulated_reader_accepts_them(tmp_path: Path) -> None:
    root = plan_root(tmp_path, "readers")
    assert simulate_video_test.main(["--root", str(root)]) == 0
    for group in ("development", "evaluation"):
        path = root / GENERATED / group / "records.csv"
        assert len(read_video_records(path)) == 192
        with pytest.raises(SimulatedRecordError):
            read_shared_table(path, expected_columns=None)
