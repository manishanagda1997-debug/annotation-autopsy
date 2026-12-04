"""MobileJudgeBench real-data checks: metadata eligibility (task 18.6) and the archive read (task 18.13).

Failure messages hold counts and statuses only, never a trajectory ID, goal or member text.
"""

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
from annotation_autopsy.ingest.study.mobilejudgebench_pipeline import (
    SHORTFALL_REASONS,
    count_image_fields,
    load_sampled_trajectories,
    sampled_archives,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file, raw_root
import load_study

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


def test_real_archive_read_keeps_raw_files_and_builds_no_image_field() -> None:
    """Task 18.13: what the design guarantees, not the observed loaded or shortfall numbers."""
    paths = StudyPaths(ROOT)
    sampled_ids = load_study.sampled_trajectory_ids(paths, DATASET_ID)
    _require(len(sampled_ids) == 24, f"the Task_Sample holds {len(sampled_ids)} trajectory IDs, expected 24")
    before = _raw_fingerprints()
    archives = sampled_archives(PIN, RECORD, sampled_ids, raw_root(paths, DATASET_ID, PIN))
    result = load_sampled_trajectories(archives, sampled_ids, MAPPING)
    after = _raw_fingerprints()

    _require(before == after, "the raw fingerprints change during the archive read")
    _require(result.expected_members == 48, f"expected permitted members {result.expected_members}, not 48")
    _require(result.opened_members <= result.expected_members, "more members were opened than are permitted")
    _require(
        len(result.trajectory_ids) + len(result.shortfall_ids) == 24,
        "loaded trajectories and shortfalls do not add up to the 24 sampled trajectories",
    )
    _require(set(result.trajectory_ids).isdisjoint(result.shortfall_ids), "a trajectory is both loaded and a shortfall")
    _require(
        {reason for _id, reason in result.shortfall_reasons} <= set(SHORTFALL_REASONS),
        "a shortfall has an unknown reason category",
    )
    _require(count_image_fields(result.model_inputs) == 0, "the Model_Input holds a field with an image reference")
