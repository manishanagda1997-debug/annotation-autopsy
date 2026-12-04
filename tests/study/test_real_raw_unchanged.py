"""Raw files stay unchanged across the load and validate scripts (study task 22.1; R4.12, R14.1, R14.5).

For every dataset whose ``data/raw/<id>/`` is present, the scripts run against a temporary root
that holds copies of the dataset's committed documents and raw files, so ``data/processed/`` is
never touched. The SHA-256 of every raw file is compared before and after the run, both for the
copies the scripts read and for the real files. No network. A dataset without raw files is
skipped with a visible reason.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import load_study
import validate_study
from annotation_autopsy.ingest.fileio import sha256_file

ROOT = Path(__file__).resolve().parents[2]
DATASETS = sorted(p.parent.name for p in (ROOT / "data" / "study_datasets").glob("*/pin_file.json"))


def _fingerprints(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): sha256_file(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def _temporary_root(tmp: Path, dataset_id: str) -> Path:
    shutil.copytree(ROOT / "data" / "study_datasets" / dataset_id, tmp / "data" / "study_datasets" / dataset_id)
    shutil.copytree(ROOT / "data" / "raw" / dataset_id, tmp / "data" / "raw" / dataset_id)
    samples = ROOT / "data" / "samples" / dataset_id
    if samples.is_dir():
        shutil.copytree(samples, tmp / "data" / "samples" / dataset_id)
    return tmp


@pytest.mark.parametrize(
    "dataset_id",
    [pytest.param(d, marks=[pytest.mark.real_data, pytest.mark.study_dataset(d)], id=d) for d in DATASETS],
)
def test_raw_files_are_unchanged_by_load_and_validate(tmp_path: Path, dataset_id: str) -> None:
    real = ROOT / "data" / "raw" / dataset_id
    real_before = _fingerprints(real)
    root = _temporary_root(tmp_path, dataset_id)
    copies = root / "data" / "raw" / dataset_id
    copies_before = _fingerprints(copies)
    assert copies_before == real_before
    assert load_study.main(["--dataset-id", dataset_id, "--root", str(root)]) == 0
    validated = validate_study.main(["--dataset-id", dataset_id, "--root", str(root), "--fixture-run"])
    assert validated in (1, 3), "validation stopped before its checks ran"
    assert (root / "data" / "processed" / dataset_id / "load_checks.json").is_file()
    assert _fingerprints(copies) == copies_before
    assert _fingerprints(real) == real_before


def test_every_collected_dataset_is_covered() -> None:
    assert set(DATASETS) >= {"crowdspeech", "goemotions", "judgmentbench", "measuring_hate_speech", "privacyalign"}
