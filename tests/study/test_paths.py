"""Pure tests for the study-dataset path helpers and the study_dataset skip."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study import paths as sp
from annotation_autopsy.ingest.study.paths import StudyPaths
from tests.support.study_skip import item_skip_reason, study_dataset_skip_reason

ROOT = Path("/r")


def test_version_folders() -> None:
    p = StudyPaths(ROOT)
    assert p.samples_version_folder("ds", "sampling-v1") == ROOT / "data/samples/ds/sampling-v1"
    assert p.cohorts_version_folder("ds", "split-v2") == ROOT / "data/cohorts/ds/split-v2"
    assert p.processed_version_folder("ds", "split-v1") == ROOT / "data/processed/ds/split-v1"
    assert p.plan_version_folder("ds", "sampling-v1") == (
        ROOT / "data/study_datasets/ds/plans/sampling-v1"
    )


def test_record_names_and_paths() -> None:
    assert sp.RECORD_FILE_NAMES == (
        "hash_record.json",
        "split_generation_record.json",
        "sample_generation_record.json",
    )
    p = StudyPaths(ROOT)
    got = p.generation_record_path("ds", "split-v1", sp.HASH_RECORD_NAME)
    assert got == ROOT / "data/study_datasets/ds/plans/split-v1/hash_record.json"
    with pytest.raises(ValueError):
        p.generation_record_path("ds", "split-v1", "other.json")


@pytest.mark.parametrize("bad", ["v1", "plan-v1", "sampling", "sampling-", "split-../x", "sampling-a/b", ""])
def test_bad_plan_version_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        StudyPaths(ROOT).samples_version_folder("ds", bad)


def test_bad_dataset_id_rejected() -> None:
    with pytest.raises(ValueError):
        StudyPaths(ROOT).raw_dir("../x")


def test_dices_paths_are_not_versioned() -> None:
    assert StudyPaths(ROOT).dices_cohorts_dir == ROOT / "data" / "cohorts"


def test_paths_module_imports_no_pandas() -> None:
    code = (
        "import sys, annotation_autopsy.ingest.study.paths, annotation_autopsy.ingest.study;"
        "sys.exit('pandas' in sys.modules)"
    )
    src = Path(__file__).resolve().parents[2] / "src"
    result = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(src)}, check=False)
    assert result.returncode == 0


def test_skip_reason_with_temporary_root(tmp_path: Path) -> None:
    reason = study_dataset_skip_reason(tmp_path, "abc")
    assert reason == "raw data is missing: data/raw/abc/ does not exist"
    (tmp_path / "abc").mkdir()
    assert study_dataset_skip_reason(tmp_path, "abc") is None


class _FakeItem:
    def __init__(self, marker: pytest.Mark | None) -> None:
        self._marker = marker

    def get_closest_marker(self, name: str) -> pytest.Mark | None:
        return self._marker if name == "study_dataset" else None


def test_item_skip_reason_uses_marker_id(tmp_path: Path) -> None:
    marked = _FakeItem(pytest.mark.study_dataset("abc").mark)
    assert item_skip_reason(marked, tmp_path) == "raw data is missing: data/raw/abc/ does not exist"
    assert item_skip_reason(_FakeItem(None), tmp_path) is None
    (tmp_path / "abc").mkdir()
    assert item_skip_reason(marked, tmp_path) is None


@pytest.mark.study_dataset("no-such-dataset-xyz")
def test_conftest_skips_missing_raw_data() -> None:
    pytest.fail("must be skipped by tests/study/conftest.py")
