"""Research-only reader for study attribute files (task 6.11, R5.6, R5.9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.research.study_attributes import read_study_attributes

COLUMNS = ["age", "region"]


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "x_attributes_research_only.csv"
    path.write_bytes(text.encode("utf-8"))
    return path


def test_reads_every_cell_as_text(tmp_path: Path) -> None:
    path = write(tmp_path, 'dataset_id,worker_id,age,region\nd1,007,"0",\nd1," na ",NA,"a,b"\n')
    frame = read_study_attributes(path, "d1", COLUMNS)
    assert list(frame.columns) == ["dataset_id", "worker_id", "age", "region"]
    assert frame.values.tolist() == [["d1", "007", "0", ""], ["d1", " na ", "NA", "a,b"]]


def test_header_only_file_gives_empty_frame(tmp_path: Path) -> None:
    frame = read_study_attributes(write(tmp_path, "dataset_id,worker_id,age,region\n"), "d1", COLUMNS)
    assert len(frame) == 0
    assert list(frame.columns) == ["dataset_id", "worker_id", "age", "region"]


@pytest.mark.parametrize(
    "header",
    [
        "worker_id,dataset_id,age,region",
        "dataset_id,worker_id,region,age",
        "dataset_id,worker_id,age",
        "dataset_id,worker_id,age,region,extra",
        "dataset_id,worker_id,age,age",
        "dataset_id,worker_id,Age,region",
    ],
)
def test_wrong_header_is_refused(tmp_path: Path, header: str) -> None:
    with pytest.raises(LoadError):
        read_study_attributes(write(tmp_path, header + "\nd1,w,1,2\n"), "d1", COLUMNS)


def test_row_of_another_dataset_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, "dataset_id,worker_id,age,region\nd2,w,1,2\n")
    with pytest.raises(LoadError):
        read_study_attributes(path, "d1", COLUMNS)


def test_missing_file_and_short_row_are_refused(tmp_path: Path) -> None:
    with pytest.raises(LoadError):
        read_study_attributes(tmp_path / "none.csv", "d1", COLUMNS)
    with pytest.raises(LoadError):
        read_study_attributes(write(tmp_path, "dataset_id,worker_id,age,region\nd1,w,1\n"), "d1", COLUMNS)
