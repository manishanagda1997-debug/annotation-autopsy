"""Measuring Hate Speech S6 (task 19.6): the real raw file and the real load.

Needs ``data/raw/measuring_hate_speech/``; skipped when ``data/raw/`` is missing. No network. The expected size and
SHA-256 come from the approved Pin_File. The expected counts were observed once in the pinned file (task 19.6) and are
counts of that file, not figures of the authors. The load writes into a temporary folder, so ``data/processed/`` is
never touched by these tests.

Assertion messages carry counts and labels only. They never carry a comment, an annotator ID, a research-only value
or any other cell value, so each check is reduced to a count or a boolean before it is asserted. The research-only
values are read from the raw file at run time and compared inside the test; none is written into this file.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import pytest

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.loader import load_dataset
from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file, raw_root
from annotation_autopsy.ingest.study.tables import read_table

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("measuring_hate_speech")]

DATASET_ID = "measuring_hate_speech"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
PIN = read_document(FOLDER / "pin_file.json", PinFile)
SCOPE = read_document(FOLDER / "scope_decision.json", ScopeDecision)
RECORD = read_document(FOLDER / "dataset_record.json", DatasetRecord)
SNAPSHOT = raw_root(StudyPaths(ROOT), DATASET_ID, PIN)
RAW_PATH = "data/train-00000-of-00001.parquet"
RAW_FILE = SNAPSHOT / RAW_PATH

# Observed in the pinned file (task 19.6). The rows, comments and annotators match the dataset card.
EXPECTED_COLUMNS = 143
EXPECTED_ROWS = 135556
EXPECTED_COMMENTS = 39565
EXPECTED_ANNOTATORS = 7912
EXPECTED_NULLS = {"annotator_educ": 17, "annotator_income": 103, "annotator_ideology": 27, "annotator_age": 105}

SHARED = "shared_table.csv"
RECORD_TABLES = ("linked_comment.csv", "linked_ordinal_labels.csv", "linked_target_labels.csv",
                 "linked_derived_scores.csv", "linked_model_input.csv")
TABLE_FILES = (SHARED, *RECORD_TABLES)
ATTRIBUTES_NAME = f"{DATASET_ID}_attributes_research_only.csv"
TEXT_RESEARCH = ("annotator_gender", "annotator_trans", "annotator_educ", "annotator_income", "annotator_ideology")
NULLABLE = tuple(EXPECTED_NULLS)
SCORES = ("annotator_severity", "annotator_infitms", "annotator_outfitms")

csv.field_size_limit(sys.maxsize)


def _require(condition: bool, message: str) -> None:
    """Fail with the message alone, so the failure output never shows a compared value."""
    if not condition:
        pytest.fail(message, pytrace=False)


def _mapping() -> StudyMapping:
    return read_study_mapping(FOLDER / "field_mapping.md")


def _load(out: Path, research: Path, mapping: StudyMapping | None = None) -> None:
    load_dataset(StudyPaths(ROOT), DATASET_ID, mapping or _mapping(), RECORD, SCOPE, PIN,
                 output_dir=out, attributes_path=research)


def _stream(path: Path) -> Iterator[list[str]]:
    """Data rows of a written table, streamed. A Missing_Value and the empty text both come back as an empty string."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        next(reader)
        yield from reader


def _header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as handle:
        return next(csv.reader(handle))


@dataclass(frozen=True)
class _Scan:
    """One pass over the raw file through the project Parquet reader. Only this test module sees the values."""
    rows: int
    nulls: Counter[str]
    comment_ids: list[str | None]
    annotator_ids: list[str | None]
    texts: list[str | None]
    research: dict[str, dict[str, str | None]]  # per annotator: the research-only cells of the first row of that annotator


@lru_cache(maxsize=None)
def _scan() -> _Scan:
    """The reader refuses a NaN or an infinity (``LoadError``), so a completed pass also means that no column holds one."""
    header = read_parquet_header(RAW_FILE)
    position = {name: header.index(name) for name in header}
    research_names = [*TEXT_RESEARCH, "annotator_age", *SCORES]
    nulls: Counter[str] = Counter()
    comments: list[str | None] = []
    annotators: list[str | None] = []
    texts: list[str | None] = []
    research: dict[str, dict[str, str | None]] = {}
    rows = 0
    for record in read_parquet_records(RAW_FILE, header):
        rows += 1
        for name, index in position.items():
            nulls[name] += record[index] is None
        comments.append(record[position["comment_id"]])
        annotators.append(record[position["annotator_id"]])
        texts.append(record[position["text"]])
        key = record[position["annotator_id"]]
        if key not in research:
            research[key or ""] = {name: record[position[name]] for name in research_names}
    return _Scan(rows, nulls, comments, annotators, texts, research)


# ---------------------------------------------------------------- the pin and the raw file


def test_pin_file_is_approved_and_consistent_with_the_scope_decision() -> None:
    _require(PIN.status == "approved", "the Pin_File is not approved")
    problems = check_pin_file(PIN, SCOPE)
    _require(problems == [], f"check_pin_file reports {len(problems)} problem(s)")
    _require([e.path for e in PIN.entries] == [RAW_PATH], "the Pin_File entries are not the one collected file")


def test_raw_file_matches_the_pin_file_entry() -> None:
    (entry,) = PIN.entries
    _require(RAW_FILE.stat().st_size == entry.size, "the raw file size differs from the pin")
    _require(sha256_file(RAW_FILE) == entry.sha256, "the raw file SHA-256 differs from the pin")


# ---------------------------------------------------------------- the schema is checked before any table


def test_parquet_schema_is_the_mapping_in_names_and_order() -> None:
    expected = [c.source_column for c in _mapping().groups["main"].columns]
    found = read_parquet_header(RAW_FILE)
    _require(len(found) == EXPECTED_COLUMNS, f"the file has {len(found)} columns, expected {EXPECTED_COLUMNS}")
    _require(len(expected) == EXPECTED_COLUMNS, f"the mapping has {len(expected)} columns, expected {EXPECTED_COLUMNS}")
    _require(found == expected, f"{sum(a != b for a, b in zip(found, expected))} column position(s) differ from the mapping")


@pytest.mark.parametrize("change", ["remove", "rename"])
def test_a_schema_that_differs_from_the_mapping_stops_the_load_before_any_table(tmp_path: Path, change: str) -> None:
    mapping = _mapping()
    group = mapping.groups["main"]
    columns = list(group.columns)
    if change == "remove":
        columns = [c for c in columns if c.source_column != "platform"]
    else:
        columns = [replace(c, source_column="renamed_column") if c.source_column == "platform" else c for c in columns]
    changed = StudyMapping(mapping.dataset_id, {"main": replace(group, columns=tuple(columns))}, mapping.linked_tables)
    out, research = tmp_path / "out", tmp_path / "research" / ATTRIBUTES_NAME
    with pytest.raises(LoadError) as caught:
        _load(out, research, changed)
    _require("header check failed" in str(caught.value), "the load did not stop at the header check")
    written = list(out.iterdir()) if out.exists() else []
    _require(not written and not research.exists(), f"{len(written)} output file(s) exist after a refused schema")


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    base = tmp_path_factory.mktemp("real_mhs")
    out, research = base / "out", base / "research" / ATTRIBUTES_NAME
    _load(out, research)
    return out, research


def test_raw_file_is_unchanged_after_the_load(loaded: tuple[Path, Path]) -> None:
    (entry,) = PIN.entries
    _require(RAW_FILE.stat().st_size == entry.size and sha256_file(RAW_FILE) == entry.sha256,
             "the raw file differs from the pin after the load")


def test_load_writes_the_six_tables_and_the_checks_and_keeps_the_research_file_apart(loaded: tuple[Path, Path]) -> None:
    out, research = loaded
    names = sorted(p.name for p in out.iterdir())
    _require(names == sorted([*TABLE_FILES, "load_checks.json"]), f"the output folder holds {len(names)} file(s), expected 7")
    _require(research.is_file() and research.parent != out, "the research-only file is missing or inside the table folder")
    checks = json.loads((out / "load_checks.json").read_text(encoding="utf-8"))
    _require(all(c["status"] == "pass" for c in checks["checks"]), "a load check did not pass")
    _require(checks["counts"]["inconsistent_workers"] == 0, "the load found inconsistent research-only values")


# ---------------------------------------------------------------- row count and profile


def test_row_count_of_the_file_and_of_every_table() -> None:
    _require(_scan().rows == EXPECTED_ROWS, f"the file has {_scan().rows} rows, expected {EXPECTED_ROWS}")


@pytest.mark.parametrize("name", TABLE_FILES)
def test_each_table_has_one_row_per_source_record(loaded: tuple[Path, Path], name: str) -> None:
    rows = sum(1 for _ in _stream(loaded[0] / name))
    _require(rows == EXPECTED_ROWS, f"{name}: {rows} rows, expected {EXPECTED_ROWS}")
    counts = json.loads((loaded[0] / "load_checks.json").read_text(encoding="utf-8"))["counts"]
    _require(counts[f"source_rows.{RAW_PATH}"] == EXPECTED_ROWS, "the recorded source row count differs from the expected count")


def test_nulls_are_in_exactly_the_four_research_columns_and_no_column_holds_nan() -> None:
    """A NaN or an infinity makes the reader raise, so the completed pass of ``_scan`` also shows that there is none."""
    found = {name: count for name, count in _scan().nulls.items() if count}
    _require(found == EXPECTED_NULLS, f"the null counts differ: {len(found)} column(s) hold nulls, expected {len(EXPECTED_NULLS)}")
    _require(len(_scan().nulls) == EXPECTED_COLUMNS, f"the pass counted {len(_scan().nulls)} columns, expected {EXPECTED_COLUMNS}")

def test_distinct_comments_annotators_and_pairs(loaded: tuple[Path, Path]) -> None:
    comments: set[str] = set()
    annotators: set[str] = set()
    pairs: set[tuple[str, str]] = set()
    columns = _header(loaded[0] / SHARED)
    worker, task = columns.index("worker_id"), columns.index("task_id")
    for row in _stream(loaded[0] / SHARED):
        comments.add(row[task])
        annotators.add(row[worker])
        pairs.add((row[task], row[worker]))
    _require(len(comments) == EXPECTED_COMMENTS, f"{len(comments)} distinct comments, expected {EXPECTED_COMMENTS}")
    _require(len(annotators) == EXPECTED_ANNOTATORS, f"{len(annotators)} distinct annotators, expected {EXPECTED_ANNOTATORS}")
    _require(len(pairs) == EXPECTED_ROWS, f"{EXPECTED_ROWS - len(pairs)} row(s) repeat a comment and annotator pair")


# ---------------------------------------------------------------- Shared_Table and linked tables


def test_shared_table_keys_follow_the_file_and_no_label_value_is_chosen(loaded: tuple[Path, Path]) -> None:
    scan = _scan()
    columns = _header(loaded[0] / SHARED)
    position = {name: columns.index(name) for name in ("worker_id", "task_id", "original_record_id")}
    wrong_key = wrong_id = 0
    filled = {name: 0 for name in ("human_response", "label_type", "label_value", "reason", "timing_value")}
    for number, (row, task, worker) in enumerate(zip(_stream(loaded[0] / SHARED), scan.comment_ids, scan.annotator_ids), start=1):
        wrong_key += (row[position["task_id"]], row[position["worker_id"]]) != (task, worker)
        wrong_id += row[position["original_record_id"]] != f"{RAW_PATH}#{number}"
        for name in filled:
            filled[name] += row[columns.index(name)] != ""
    _require(wrong_key == 0, f"{wrong_key} shared row(s) differ from their raw record in task_id or worker_id")
    _require(wrong_id == 0, f"{wrong_id} shared row(s) are not in file order or have another record ID")
    _require(not any(filled.values()), f"{sum(filled.values())} shared cell(s) hold a value that should be missing")


@pytest.mark.parametrize("name", RECORD_TABLES)
def test_linked_tables_are_in_file_order(loaded: tuple[Path, Path], name: str) -> None:
    index = _header(loaded[0] / name).index("original_record_id")
    wrong = sum(1 for n, row in enumerate(_stream(loaded[0] / name), start=1) if row[index] != f"{RAW_PATH}#{n}")
    _require(wrong == 0, f"{name}: {wrong} row(s) are not in file order or have another record ID")


def test_model_input_text_equals_the_raw_text(loaded: tuple[Path, Path]) -> None:
    raw = _scan().texts
    index = _header(loaded[0] / "linked_model_input.csv").index("text")
    wrong = sum(1 for row, expected in zip(_stream(loaded[0] / "linked_model_input.csv"), raw, strict=True) if row[index] != (expected or ""))
    _require(wrong == 0, f"{wrong} model-input text cell(s) differ from the raw text")


# ---------------------------------------------------------------- research-only values


def _raw_research() -> dict[str, dict[str, str | None]]:
    """Per annotator, the research-only cells of the first row of that annotator, as reader text or None."""
    return _scan().research

def test_no_research_only_column_name_is_in_any_table_or_in_the_checks(loaded: tuple[Path, Path]) -> None:
    out, _ = loaded
    leaking = [name for table in TABLE_FILES for name in _header(out / table) if name.startswith("annotator_")]
    _require(not leaking, f"{len(leaking)} output column(s) have a name that starts with annotator_")
    checks = (out / "load_checks.json").read_text(encoding="utf-8")
    _require("annotator_" not in checks.replace("annotator_id", ""), "the load checks name an annotator_ column")


def test_every_table_has_exactly_the_mapped_non_research_columns(loaded: tuple[Path, Path]) -> None:
    """The numeric research-only scores are low-precision numbers that equal ordinal labels and fit statistics by
    chance, so a cell comparison cannot test them. The header of every table is checked instead."""
    mapped = _mapping().groups["main"].columns
    wrong = 0
    for table in RECORD_TABLES:
        name = table.removeprefix("linked_").removesuffix(".csv")
        targets = (f"linked.{name}", f"{name}.text")
        expected = ["dataset_id", "original_record_id", *(c.internal_name for c in mapped if c.target in targets)]
        wrong += _header(loaded[0] / table) != expected
    _require(wrong == 0, f"{wrong} linked table(s) have columns other than the mapped non-research columns")
    research_named = [c.internal_name for c in mapped if c.field_class == "research_only"]
    _require(len(research_named) == 59, f"{len(research_named)} research-only columns are mapped, expected 59")
    in_tables = {n for table in TABLE_FILES for n in _header(loaded[0] / table)} & set(research_named)
    _require(not in_tables, f"{len(in_tables)} research-only column name(s) are in an output table")


def test_no_text_research_only_value_of_an_annotator_is_in_any_row_of_any_output_table(loaded: tuple[Path, Path]) -> None:
    out, _ = loaded
    values_of = {
        worker: frozenset(v for name, v in values.items() if name in TEXT_RESEARCH and v)  # the empty text would match every empty cell
        for worker, values in _raw_research().items()
    }
    compared = sum(len(v) for v in values_of.values())
    _require(compared >= EXPECTED_ANNOTATORS, f"only {compared} research-only text value(s) to compare, the check would be empty")
    worker_index = _header(out / SHARED).index("worker_id")
    workers = [row[worker_index] for row in _stream(out / SHARED)]
    leaks = 0
    for table in TABLE_FILES:
        for worker, row in zip(workers, _stream(out / table), strict=True):
            values = values_of[worker]
            leaks += sum(1 for cell in row if cell in values)
    _require(leaks == 0, f"{leaks} cell(s) of the output tables equal a text research-only value of their own annotator")


def test_the_research_file_holds_one_row_per_annotator_with_typed_nulls(loaded: tuple[Path, Path]) -> None:
    columns, rows = read_table(loaded[1])
    worker = columns.index("worker_id")
    _require(len(rows) == EXPECTED_ANNOTATORS, f"the research file has {len(rows)} rows, expected {EXPECTED_ANNOTATORS}")
    per_annotator = _raw_research()
    wrong_null = wrong_text = 0
    for row in rows:
        expected = per_annotator[row[worker]]
        for name in NULLABLE:
            cell = row[columns.index(f"{name}")]
            wrong_null += (cell is None) != (expected[name] is None)
            if expected[name] is not None:
                wrong_text += cell != expected[name]
    _require(wrong_null == 0, f"{wrong_null} research cell(s) differ from the raw file in being a Missing_Value")
    _require(wrong_text == 0, f"{wrong_text} research text cell(s) differ from the raw text")
    nulls_in_file = {name: sum(1 for row in rows if row[columns.index(name)] is None) for name in NULLABLE}
    nulls_in_raw = {name: sum(1 for v in per_annotator.values() if v[name] is None) for name in NULLABLE}
    _require(nulls_in_file == nulls_in_raw, "the number of Missing_Value cells per research column differs from the raw file")
    as_text = sum(1 for row in rows for name in NULLABLE if row[columns.index(name)] == "null")
    raw_as_text = sum(1 for v in per_annotator.values() for name in NULLABLE if v[name] == "null")
    _require(as_text == raw_as_text, f"{as_text} research cell(s) hold the text null, the raw file holds {raw_as_text}")
