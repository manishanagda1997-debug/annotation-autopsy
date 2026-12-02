"""Summarize from Feedback S6 (task 15.6): the real raw files and the real load.

Needs the snapshot folder of the approved Pin_File under ``data/raw/summarize_from_feedback/``; skipped when it is
missing. No network. The expected SHA-256 values come from the approved Pin_File. The load writes into a temporary
folder, so ``data/processed/`` is never touched by these tests. No test prints a text or a worker ID of the files.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.loader import content_task_id, load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root
from annotation_autopsy.ingest.study.tables import read_table

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("summarize_from_feedback")]

DATASET_ID = "summarize_from_feedback"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
EXPECTED_RECORDS = 176655
EXPECTED_TASKS = 140804
EXPECTED_REPEATED_TASKS, EXPECTED_ROWS_IN_REPEATED = 6000, 41851
EXPECTED_SPLITS = {"train": 92858, "valid1": 33082, "valid2": 50715}
EXPECTED_CHOICES = {0: 87514, 1: 89141}
EXPECTED_NULL_NOTES = 50432
EXPECTED_EXTRA = {("confidence",): 128506, (): 48149}
RECORD_KEYS = ("batch", "choice", "extra", "info", "split", "summaries", "worker")
INFO_KEYS = ("id", "post", "subreddit", "title")
SUMMARY_KEYS = ("note", "policy", "text")
LINKED_TABLES = ("post", "summary_pair", "comparison")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@pytest.fixture(scope="module")
def pin() -> PinFile:
    return read_document(FOLDER / "pin_file.json", PinFile)


@pytest.fixture(scope="module")
def raw(pin: PinFile) -> Path:
    folder = raw_root(StudyPaths(ROOT), DATASET_ID, pin)
    if not folder.is_dir():
        pytest.skip("the snapshot folder of the approved Pin_File is missing")
    return folder


@pytest.fixture(scope="module")
def records(pin: PinFile, raw: Path) -> list[tuple[str, int, dict[str, Any]]]:
    out: list[tuple[str, int, dict[str, Any]]] = []
    for entry in pin.entries:
        lines = (raw / entry.path).read_text(encoding="utf-8").split("\n")
        assert lines[-1] == "", entry.path  # every file ends with a line feed
        out.extend((entry.path, n, json.loads(line)) for n, line in enumerate(lines[:-1], start=1))
    return out


def test_every_raw_file_matches_the_pin_file(pin: PinFile, raw: Path) -> None:
    for entry in pin.entries:
        path = raw / entry.path
        assert path.stat().st_size == entry.size and _sha256(path) == entry.sha256, entry.path


def test_counts_keys_choices_and_notes(records: list[tuple[str, int, dict[str, Any]]]) -> None:
    rows = [r for *_, r in records]
    assert len(rows) == EXPECTED_RECORDS
    assert {tuple(sorted(r)) for r in rows} == {RECORD_KEYS}
    assert {tuple(sorted(r["info"])) for r in rows} == {INFO_KEYS}
    assert {tuple(sorted(s)) for r in rows for s in r["summaries"]} == {SUMMARY_KEYS}
    assert {len(r["summaries"]) for r in rows} == {2}
    assert dict(Counter(r["split"] for r in rows)) == EXPECTED_SPLITS
    assert dict(Counter(r["choice"] for r in rows)) == EXPECTED_CHOICES
    assert sum(s["note"] is None for r in rows for s in r["summaries"]) == EXPECTED_NULL_NOTES
    assert dict(Counter(tuple(sorted(r["extra"] or {})) for r in rows)) == EXPECTED_EXTRA


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("real_summarize") / "out"
    load_dataset(
        StudyPaths(ROOT),
        DATASET_ID,
        read_study_mapping(FOLDER / "field_mapping.md"),
        read_document(FOLDER / "dataset_record.json", DatasetRecord),
        read_document(FOLDER / "scope_decision.json", ScopeDecision),
        read_document(FOLDER / "pin_file.json", PinFile),
        output_dir=out,
    )
    return out


def test_the_shared_table_has_one_row_per_comparison_in_order(
    loaded: Path, records: list[tuple[str, int, dict[str, Any]]], pin: PinFile
) -> None:
    columns, rows = read_table(loaded / "shared_table.csv")
    col = {n: columns.index(n) for n in ("original_record_id", "label_value", "worker_id", "task_id", "dataset_version")}
    assert len(rows) == EXPECTED_RECORDS
    for row, (path, n, record) in zip(rows, records, strict=True):
        assert row[col["original_record_id"]] == f"{path}#{n}"
        assert row[col["label_value"]] == str(record["choice"])
        assert row[col["worker_id"]] == record["worker"]
        assert row[col["task_id"]] == content_task_id(
            [record["info"]["id"], record["info"]["post"], record["summaries"][0]["text"], record["summaries"][1]["text"]])
    tasks = Counter(row[col["task_id"]] for row in rows)
    assert len(tasks) == EXPECTED_TASKS
    repeated = [n for n in tasks.values() if n > 1]
    assert (len(repeated), sum(repeated)) == (EXPECTED_REPEATED_TASKS, EXPECTED_ROWS_IN_REPEATED)
    splits = {}
    for row, (_, _, record) in zip(rows, records, strict=True):
        splits.setdefault(row[col["task_id"]], set()).add(record["split"])
    assert not [t for t, names in splits.items() if len(names) > 1]  # no item crosses the author splits
    assert {row[col["dataset_version"]] for row in rows} == {pin.revision}


@pytest.mark.parametrize("table", LINKED_TABLES)
def test_every_linked_table_has_one_row_per_comparison(loaded: Path, table: str) -> None:
    columns, rows = read_table(loaded / f"linked_{table}.csv")
    ids = [row[columns.index("original_record_id")] for row in rows]
    assert len(ids) == len(set(ids)) == EXPECTED_RECORDS


def test_load_checks_record_the_snapshot_revision(loaded: Path, pin: PinFile) -> None:
    checks = json.loads((loaded / "load_checks.json").read_text(encoding="utf-8"))
    assert checks["revision"] == {"kind": "content_pinned", "value": pin.revision}
    assert checks["task_id_basis"] == {"comparisons": "content_hash"}
    assert checks["counts"]["shared_rows"] == EXPECTED_RECORDS
    assert {c["id"]: c["status"] for c in checks["checks"]}["raw_files_match_pin"] == "pass"
