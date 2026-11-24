"""GoEmotions S6 (task 14.6): the real raw files and the real load.

Needs ``data/raw/goemotions/``; skipped when that folder is missing. No network. The expected SHA-256 values and
sizes come from the approved Pin_File through the existing pin validation, not from a second copy. The expected
record counts were read once from the pinned snapshot with ``csv.DictReader`` (UTF-8, ``newline=''``), so a
quoted comment with an embedded line break counts as one record. The load writes into a temporary folder, so
``data/processed/`` is never touched by these tests.

Assertion messages carry counts and labels only. They never carry comment text, rater IDs, author names or any
other cell value, so each check is reduced to a boolean or a count before it is asserted.
"""

from __future__ import annotations

import csv
import json
import sys
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

import pytest

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.loader import load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file, raw_root
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures import study_goemotions as gx

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("goemotions")]

DATASET_ID = "goemotions"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID

PIN = read_document(FOLDER / "pin_file.json", PinFile)
SCOPE = read_document(FOLDER / "scope_decision.json", ScopeDecision)
RECORD = read_document(FOLDER / "dataset_record.json", DatasetRecord)
SNAPSHOT = raw_root(StudyPaths(ROOT), DATASET_ID, PIN)

FILES = ("goemotions_1.csv", "goemotions_2.csv", "goemotions_3.csv")
# Data records per file, counted once from the pinned snapshot (task 14.6).
EXPECTED_COUNTS = {"goemotions_1.csv": 70000, "goemotions_2.csv": 70000, "goemotions_3.csv": 71225}
EXPECTED_TOTAL = 211225

SHARED = "shared_table.csv"
COMMENT = "linked_comment.csv"
EMOTIONS = "linked_emotion_labels.csv"
UNCLEAR = "linked_unclear_flag.csv"
MODEL_INPUT = "linked_model_input.csv"
RECORD_TABLES = (COMMENT, EMOTIONS, UNCLEAR, MODEL_INPUT)

csv.field_size_limit(sys.maxsize)


def _require(condition: bool, message: str) -> None:
    """Fail with the message alone, so the failure output never shows a compared value."""
    if not condition:
        pytest.fail(message, pytrace=False)


# ---------------------------------------------------------------- raw files


def _raw_records() -> Iterator[tuple[str, dict[str, str]]]:
    """Every raw record in load order as (flat-file record ID, row). Streams; nothing is kept in memory."""
    for name in FILES:
        with (SNAPSHOT / name).open(encoding="utf-8", newline="") as handle:
            for number, row in enumerate(csv.DictReader(handle), start=1):
                yield f"{name}#{number}", row


def _cell(value: str | None) -> str | None:
    return value if value else None


# ---------------------------------------------------------------- pin validation


def test_pin_file_is_approved_and_consistent_with_the_scope_decision() -> None:
    _require(PIN.status == "approved", "the Pin_File is not approved")
    _require(PIN.revision_kind == "content_pinned", "the Pin_File revision is not content_pinned")
    _require(PIN.revision == RECORD.revision, "the Dataset_Record revision differs from the Pin_File revision")
    problems = check_pin_file(PIN, SCOPE)
    _require(problems == [], f"check_pin_file reports {len(problems)} problem(s)")
    _require([e.path for e in PIN.entries] == list(FILES), "the Pin_File entries are not the three files in order")


@pytest.mark.parametrize("relative", FILES)
def test_raw_file_matches_the_pin_file_entry(relative: str) -> None:
    (entry,) = [e for e in PIN.entries if e.path == relative]
    path = SNAPSHOT / relative
    _require(path.stat().st_size == entry.size, f"{relative}: size differs from the pin")
    _require(sha256_file(path) == entry.sha256, f"{relative}: SHA-256 differs from the pin")


def test_raw_header_is_the_documented_header_in_every_file() -> None:
    wrong = 0
    for name in FILES:
        with (SNAPSHOT / name).open(encoding="utf-8", newline="") as handle:
            wrong += next(csv.reader(handle)) != list(gx.HEADER)
    _require(wrong == 0, f"{wrong} file(s) have a header that differs from the documented 37 names")


def test_raw_record_counts_are_the_counts_recorded_at_pin_time() -> None:
    _require(sum(EXPECTED_COUNTS.values()) == EXPECTED_TOTAL, "the expected per-file counts do not add up to the total")
    counted = {name: 0 for name in FILES}
    for record_id, _ in _raw_records():
        counted[record_id.partition("#")[0]] += 1
    different = {name for name in FILES if counted[name] != EXPECTED_COUNTS[name]}
    _require(not different, f"{len(different)} file(s) differ in record count from the pin-time count")


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def research_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("real_goemotions") / f"{DATASET_ID}_attributes_research_only.csv"


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, research_path: Path) -> Path:
    out = tmp_path_factory.mktemp("real_goemotions_out") / "out"
    summary = load_dataset(
        StudyPaths(ROOT),
        DATASET_ID,
        read_study_mapping(FOLDER / "field_mapping.md"),
        RECORD,
        SCOPE,
        PIN,
        output_dir=out,
        attributes_path=research_path,
    )
    _require(summary.output_dir == out, "the load wrote to another folder")
    return out


@lru_cache(maxsize=None)
def _table(path: Path) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
    columns, rows = read_table(path)
    return tuple(columns), rows


def _positions(columns: tuple[str, ...], names: tuple[str, ...]) -> list[int]:
    return [columns.index(name) for name in names]


# ---------------------------------------------------------------- Shared_Table


def test_shared_table_has_one_row_per_rating_in_file_order_with_the_source_keys(loaded: Path) -> None:
    columns, rows = _table(loaded / SHARED)
    _require(len(rows) == EXPECTED_TOTAL, f"shared rows: {len(rows)}, expected {EXPECTED_TOTAL}")
    worker, task, record_id = _positions(columns, ("worker_id", "task_id", "original_record_id"))
    wrong_id = wrong_key = 0
    for (expected_id, raw), row in zip(_raw_records(), rows, strict=True):
        wrong_id += row[record_id] != expected_id
        wrong_key += (row[worker], row[task]) != (_cell(raw["rater_id"]), _cell(raw["id"]))
    _require(wrong_id == 0, f"{wrong_id} shared row(s) are not in file order or have another record ID")
    _require(wrong_key == 0, f"{wrong_key} shared row(s) differ from their raw record in worker_id or task_id")


def test_no_emotion_is_used_as_a_label_value_and_no_timing_is_loaded(loaded: Path) -> None:
    columns, rows = _table(loaded / SHARED)
    for name in ("label_value", "label_type", "timing_value", "timing_unit", "timing_meaning", "started_at", "completed_at"):
        if name in columns:
            index = columns.index(name)
            filled = sum(1 for row in rows if row[index] is not None)
            _require(filled == 0, f"{filled} shared row(s) have a value in {name}")


# ---------------------------------------------------------------- Linked_Tables


@pytest.mark.parametrize("name", RECORD_TABLES)
def test_each_linked_table_has_one_row_per_rating_in_file_order(loaded: Path, name: str) -> None:
    columns, rows = _table(loaded / name)
    _require(len(rows) == EXPECTED_TOTAL, f"{name}: {len(rows)} rows, expected {EXPECTED_TOTAL}")
    record_id = columns.index("original_record_id")
    wrong = sum(1 for (expected, _), row in zip(_raw_records(), rows, strict=True) if row[record_id] != expected)
    _require(wrong == 0, f"{name}: {wrong} row(s) are not in file order or have another record ID")


def test_emotion_and_unclear_cells_equal_the_raw_cells(loaded: Path) -> None:
    columns, rows = _table(loaded / EMOTIONS)
    labels = _positions(columns, tuple(gx.LABEL_COLUMNS))
    _require(len(labels) == 28, f"the emotion table has {len(labels)} label columns, expected 28")
    flag_columns, flag_rows = _table(loaded / UNCLEAR)
    flag = flag_columns.index("example_very_unclear")
    wrong_labels = wrong_flags = 0
    for (_, raw), row, flag_row in zip(_raw_records(), rows, flag_rows, strict=True):
        wrong_labels += tuple(row[i] for i in labels) != tuple(_cell(raw[name]) for name in gx.LABEL_COLUMNS)
        wrong_flags += flag_row[flag] != _cell(raw["example_very_unclear"])
    _require(wrong_labels == 0, f"{wrong_labels} emotion row(s) differ from their raw record")
    _require(wrong_flags == 0, f"{wrong_flags} unclear-flag cell(s) differ from their raw record")


def test_comment_and_text_cells_equal_the_raw_cells(loaded: Path) -> None:
    columns, rows = _table(loaded / COMMENT)
    comment = _positions(columns, ("subreddit", "link_id", "parent_id", "content_time"))
    text_columns, text_rows = _table(loaded / MODEL_INPUT)
    text = text_columns.index("text")
    wrong_comment = wrong_text = 0
    for (_, raw), row, text_row in zip(_raw_records(), rows, text_rows, strict=True):
        expected = tuple(_cell(raw[name]) for name in ("subreddit", "link_id", "parent_id", "created_utc"))
        wrong_comment += tuple(row[i] for i in comment) != expected
        wrong_text += text_row[text] != _cell(raw["text"])
    _require(wrong_comment == 0, f"{wrong_comment} comment row(s) differ from their raw record")
    _require(wrong_text == 0, f"{wrong_text} model-input text cell(s) differ from their raw record")


# ---------------------------------------------------------------- what is not loaded


def test_author_is_not_loaded_anywhere(loaded: Path) -> None:
    named = [p.name for p in sorted(loaded.glob("*.csv")) if "author" in _table(p)[0]]
    _require(not named, f"{len(named)} output table(s) have a column named author")


def test_load_records_the_key_only_opt_in_and_the_research_file_stays_separate(loaded: Path, research_path: Path) -> None:
    checks = json.loads((loaded / "load_checks.json").read_text(encoding="utf-8"))
    _require(checks["key_only_shared_rows"] == ["main"], "the load did not record the key-only opt-in for group main")
    _require(research_path.parent != loaded, "the research-only file was written into the table folder")
    _require(not list(loaded.glob("*research_only*")), "a research-only file is among the table files")
    if research_path.exists():
        _require(_table(research_path)[1] == [], "the research-only file holds rows although no research column is mapped")
