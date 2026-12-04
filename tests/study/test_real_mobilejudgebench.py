"""MobileJudgeBench metadata eligibility checks (task 18.6; metadata only)."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.mobilejudgebench import (
    DATASET_ID,
    build_eligibility,
    read_eligibility,
    verify_eligibility_sources,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("mobilejudgebench")]

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
PIN = read_document(FOLDER / "pin_file.json", PinFile)
SCOPE = read_document(FOLDER / "scope_decision.json", ScopeDecision)
RECORD = read_document(FOLDER / "dataset_record.json", DatasetRecord)
MAPPING = read_study_mapping(FOLDER / "field_mapping.md")


def _require(condition: bool, message: str) -> None:
    """Fail with a count or status only, without displaying source identifiers."""
    if not condition:
        pytest.fail(message, pytrace=False)


def _raw_fingerprints() -> tuple[tuple[str, int, str], ...]:
    paths = StudyPaths(ROOT)
    entries = []
    for entry in sorted(PIN.entries, key=lambda item: item.path):
        path = paths.raw_dir(DATASET_ID).joinpath(*entry.path.split("/"))
        entries.append((entry.path, path.stat().st_size, sha256_file(path)))
    return tuple(entries)


def test_pin_is_approved_and_real_eligibility_matches_the_record() -> None:
    _require(PIN.status == "approved", "the MobileJudgeBench Pin_File is not approved")
    expected_collect = {file.path for file in SCOPE.files if file.role == "collect"}
    _require(len(PIN.entries) == 12, f"the Pin_File contains {len(PIN.entries)} entries, expected 12")
    _require(
        {entry.path for entry in PIN.entries} == expected_collect,
        "the Pin_File entries differ from the 12 Scope_Decision collect files",
    )
    _require(PIN.revision == RECORD.revision, "the Dataset_Record revision differs from the Pin_File")
    _require(check_pin_file(PIN, SCOPE) == [], "the approved Pin_File differs from the Scope_Decision")
    before = _raw_fingerprints()
    paths = StudyPaths(ROOT)
    result = build_eligibility(paths, PIN, RECORD, MAPPING)
    stored = read_eligibility(paths.data / "processed" / DATASET_ID / "eligibility.json")
    verify_eligibility_sources(paths, PIN, stored)
    after = _raw_fingerprints()

    _require(before == after, "the raw metadata fingerprints change during eligibility")
    _require(stored == result, "eligibility.json differs from the verified metadata result")
    _require(RECORD.excluded_items == result.excluded_items, "Dataset_Record exclusions differ from eligibility.json")
    _require(result.counts.annotation_rows > 0, "annotations.csv contains no rows")
    _require(result.counts.checksum_file_lines > 0, "CHECKSUMS_files.sha256 contains no lines")
    _require(result.metadata_archive_member_count == 7, "Metadata_Archive member count differs from the recorded seven")
