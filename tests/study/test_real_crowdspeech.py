"""CrowdSpeech S6 (task 12.6): the real raw files and the real load.

Needs ``data/raw/crowdspeech/``; skipped when that folder is missing. No network and no audio. The expected SHA-256
values and sizes come from the approved Pin_File through the existing pin validation, not from a second copy. The
expected counts were read once from the captured files with ``csv.reader`` (tab delimiter, UTF-8,
``newline=''``), counts only, and are recorded in the Dataset_Record uncertainty ``captured-file-counts``. A quoted
transcription with an embedded line break counts as one record. The load writes into a temporary folder, so
``data/processed/`` is never touched by these tests.

Assertion messages carry counts and labels only. They never carry a transcription, a reference text, a worker ID or
an audio reference, so each check is reduced to a boolean or a count before it is asserted.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

import pytest

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.loader import load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file, raw_root
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures import study_crowdspeech as cx

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("crowdspeech")]

DATASET_ID = "crowdspeech"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID

PIN = read_document(FOLDER / "pin_file.json", PinFile)
SCOPE = read_document(FOLDER / "scope_decision.json", ScopeDecision)
RECORD = read_document(FOLDER / "dataset_record.json", DatasetRecord)
RAW = raw_root(StudyPaths(ROOT), DATASET_ID, PIN)

SPLITS = ("dev-clean", "dev-other", "test-clean", "test-other", "train-clean")
CROWD = {split: f"data/crowdspeech-{split}-crowd.tsv" for split in SPLITS}
GROUND_TRUTH = {split: f"data/crowdspeech-{split}-gt.txt" for split in SPLITS}
FILES = (*CROWD.values(), *GROUND_TRUTH.values())

# Counted once from the captured files (Dataset_Record uncertainty captured-file-counts).
EXPECTED_RECORDS = {"dev-clean": 18921, "dev-other": 20048, "test-clean": 18340, "test-other": 20573, "train-clean": 77000}
EXPECTED_TASKS = {"dev-clean": 2703, "dev-other": 2864, "test-clean": 2620, "test-other": 2939, "train-clean": 11000}
EXPECTED_RECORD_TOTAL = 154882
EXPECTED_TASK_TOTAL = 22126
TRANSCRIPTIONS_PER_TASK = 7
EXPECTED_WITH_LINE_BREAK = 7669
EXPECTED_EMPTY = {"train-clean": 1}
# Seven transcriptions per task are not always seven different workers (captured-file-counts).
EXPECTED_DISTINCT_PAIRS = 154862
EXPECTED_TASKS_WITH_A_REPEATED_WORKER = 20
EXPECTED_WORKERS_REPEATING_A_TASK = 6
EXPECTED_MAX_PAIR_COUNT = 2

SHARED = "shared_table.csv"
REFERENCE = "linked_reference_transcription.csv"
TIMING = ("timing_value", "timing_unit", "timing_meaning")

csv.field_size_limit(sys.maxsize)


def _require(condition: bool, message: str) -> None:
    """Fail with the message alone, so the failure output never shows a compared value."""
    if not condition:
        pytest.fail(message, pytrace=False)


# ---------------------------------------------------------------- raw files


def _rows(relative: str) -> Iterator[list[str]]:
    """Every record of one raw TSV file under CSV quote rules. Streams; nothing is kept."""
    with (RAW / relative).open(encoding="utf-8", newline="") as handle:
        yield from csv.reader(handle, delimiter="\t", strict=True)


@lru_cache(maxsize=None)
def _crowd(split: str) -> tuple[tuple[str, ...], tuple[tuple[str, str, str], ...]]:
    """Header and records of one crowd file, each record as (audio, transcription, worker)."""
    rows = _rows(CROWD[split])
    header = tuple(next(rows))
    return header, tuple((r[0], r[1], r[2]) if len(r) == 3 else ("", "", "") for r in rows)


@lru_cache(maxsize=None)
def _references(split: str) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(r) for r in _rows(GROUND_TRUTH[split]))


# ---------------------------------------------------------------- pin validation


def test_pin_file_is_approved_and_consistent_with_the_scope_decision() -> None:
    _require(PIN.status == "approved", "the Pin_File is not approved")
    _require(PIN.revision_kind == "commit", "the Pin_File revision is not a commit")
    _require(PIN.revision == RECORD.revision, "the Dataset_Record revision differs from the Pin_File revision")
    problems = check_pin_file(PIN, SCOPE)
    _require(problems == [], f"check_pin_file reports {len(problems)} problem(s)")
    _require([e.path for e in PIN.entries] == list(FILES), "the Pin_File entries are not the ten files in scope order")


@pytest.mark.parametrize("relative", FILES)
def test_raw_file_matches_the_pin_file_entry(relative: str) -> None:
    (entry,) = [e for e in PIN.entries if e.path == relative]
    path = RAW.joinpath(*relative.split("/"))
    _require(path.stat().st_size == entry.size, f"{relative}: size differs from the pin")
    _require(sha256_file(path) == entry.sha256, f"{relative}: SHA-256 differs from the pin")


@pytest.mark.parametrize("relative", FILES)
def test_no_raw_file_starts_with_a_byte_order_mark(relative: str) -> None:
    with RAW.joinpath(*relative.split("/")).open("rb") as handle:
        _require(not handle.read(3).startswith(b"\xef\xbb\xbf"), f"{relative}: starts with a byte-order mark")


# ---------------------------------------------------------------- crowd files


@pytest.mark.parametrize("split", SPLITS)
def test_crowd_header_is_the_readme_header(split: str) -> None:
    header, _ = _crowd(split)
    _require(header == cx.HEADER, f"{split}: the crowd header differs from the three README names")


@pytest.mark.parametrize("split", SPLITS)
def test_crowd_record_counts_and_field_counts(split: str) -> None:
    widths = Counter(len(r) for i, r in enumerate(_rows(CROWD[split])) if i > 0)
    _require(set(widths) == {3}, f"{split}: {sum(n for w, n in widths.items() if w != 3)} record(s) without exactly 3 fields")
    _, records = _crowd(split)
    _require(len(records) == EXPECTED_RECORDS[split], f"{split}: {len(records)} records, expected {EXPECTED_RECORDS[split]}")


@pytest.mark.parametrize("split", SPLITS)
def test_each_task_has_seven_transcriptions(split: str) -> None:
    _, records = _crowd(split)
    per_task = Counter(audio for audio, _, _ in records)
    _require(len(per_task) == EXPECTED_TASKS[split], f"{split}: {len(per_task)} tasks, expected {EXPECTED_TASKS[split]}")
    off = sum(1 for n in per_task.values() if n != TRANSCRIPTIONS_PER_TASK)
    _require(off == 0, f"{split}: {off} task(s) without exactly {TRANSCRIPTIONS_PER_TASK} transcriptions")


def test_totals_line_breaks_blank_workers_and_empty_transcriptions() -> None:
    records = [r for split in SPLITS for r in _crowd(split)[1]]
    _require(len(records) == EXPECTED_RECORD_TOTAL, f"{len(records)} crowd records, expected {EXPECTED_RECORD_TOTAL}")
    _require(sum(EXPECTED_TASKS.values()) == EXPECTED_TASK_TOTAL, "the expected task counts do not add up to the total")
    broken = sum(1 for _, text, _ in records if "\n" in text or "\r" in text)
    _require(broken == EXPECTED_WITH_LINE_BREAK, f"{broken} transcriptions hold a line break, expected {EXPECTED_WITH_LINE_BREAK}")
    blank = sum(1 for _, _, worker in records if worker.strip() == "")
    _require(blank == 0, f"{blank} blank worker ID(s)")
    empty = {split: sum(1 for _, text, _ in _crowd(split)[1] if text == "") for split in SPLITS}
    _require({s: n for s, n in empty.items() if n} == EXPECTED_EMPTY, "the empty transcriptions are not exactly one in train-clean")


def test_some_tasks_have_two_transcriptions_from_the_same_worker() -> None:
    """Counts of worker and task pairs over all five crowd files. Only counts are compared or shown."""
    pairs = Counter((audio, worker) for split in SPLITS for audio, _, worker in _crowd(split)[1])
    repeated = [pair for pair, n in pairs.items() if n > 1]
    _require(len(pairs) == EXPECTED_DISTINCT_PAIRS, f"{len(pairs)} distinct worker and task pairs, expected {EXPECTED_DISTINCT_PAIRS}")
    tasks = len({audio for audio, _ in repeated})
    _require(tasks == EXPECTED_TASKS_WITH_A_REPEATED_WORKER,
             f"{tasks} task(s) with a repeated worker, expected {EXPECTED_TASKS_WITH_A_REPEATED_WORKER}")
    workers = len({worker for _, worker in repeated})
    _require(workers == EXPECTED_WORKERS_REPEATING_A_TASK,
             f"{workers} worker(s) repeating a task, expected {EXPECTED_WORKERS_REPEATING_A_TASK}")
    largest = max(pairs.values())
    _require(largest == EXPECTED_MAX_PAIR_COUNT, f"a pair occurs {largest} time(s), expected at most {EXPECTED_MAX_PAIR_COUNT}")


# ---------------------------------------------------------------- ground-truth files


@pytest.mark.parametrize("split", SPLITS)
def test_references_join_one_to_one_with_the_tasks_of_the_same_split(split: str) -> None:
    references = _references(split)
    _require(len(references) == EXPECTED_TASKS[split], f"{split}: {len(references)} references, expected {EXPECTED_TASKS[split]}")
    _require(all(len(r) == 2 for r in references), f"{split}: a reference record without exactly 2 fields")
    keys = Counter(r[0] for r in references)
    _require(all(n == 1 for n in keys.values()), f"{split}: {sum(n - 1 for n in keys.values())} repeated reference(s)")
    tasks = {audio for audio, _, _ in _crowd(split)[1]}
    _require(set(keys) == tasks, f"{split}: {len(tasks - set(keys))} task(s) without a reference, {len(set(keys) - tasks)} unmatched reference(s)")


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(FOLDER / "field_mapping.md")


@pytest.fixture(scope="module")
def research_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("real_crowdspeech") / f"{DATASET_ID}_attributes_research_only.csv"


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, mapping: StudyMapping, research_path: Path) -> Path:
    out = tmp_path_factory.mktemp("real_crowdspeech_out") / "out"
    summary = load_dataset(StudyPaths(ROOT), DATASET_ID, mapping, RECORD, SCOPE, PIN, output_dir=out, attributes_path=research_path)
    _require(summary.output_dir == out, "the load wrote to another folder")
    return out


@lru_cache(maxsize=None)
def _table(path: Path) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
    columns, rows = read_table(path)
    return tuple(columns), rows


def test_shared_table_has_one_row_per_transcription_with_its_worker_and_task(loaded: Path) -> None:
    columns, rows = _table(loaded / SHARED)
    _require(len(rows) == EXPECTED_RECORD_TOTAL, f"shared rows: {len(rows)}, expected {EXPECTED_RECORD_TOTAL}")
    index = {name: columns.index(name) for name in ("worker_id", "task_id", "human_response", "original_record_id")}
    expected = ((CROWD[s], n, r) for s in SPLITS for n, r in enumerate(_crowd(s)[1], start=1))
    wrong_id = wrong_link = wrong_text = 0
    for (path, number, (audio, text, worker)), row in zip(expected, rows, strict=True):
        wrong_id += row[index["original_record_id"]] != f"{path}#{number}"
        # No Documented_Missing_Code is mapped, so every cell, the empty transcription included, is kept as text.
        wrong_link += (row[index["worker_id"]], row[index["task_id"]]) != (worker, audio)
        wrong_text += row[index["human_response"]] != text
    _require(wrong_id == 0, f"{wrong_id} shared row(s) are not in file order or have another record ID")
    _require(wrong_link == 0, f"{wrong_link} shared row(s) differ from their raw record in worker_id or task_id")
    _require(wrong_text == 0, f"{wrong_text} shared row(s) differ from their raw transcription")
    missing_worker = sum(1 for row in rows if row[index["worker_id"]] is None or not str(row[index["worker_id"]]).strip())
    _require(missing_worker == 0, f"{missing_worker} shared row(s) without a usable worker ID")


def test_no_reference_becomes_a_shared_row_and_no_timing_is_loaded(loaded: Path) -> None:
    columns, rows = _table(loaded / SHARED)
    record_id = columns.index("original_record_id")
    from_references = sum(1 for row in rows if str(row[record_id]).partition("#")[0] in GROUND_TRUTH.values())
    _require(from_references == 0, f"{from_references} shared row(s) come from a ground-truth file")
    for name in (*TIMING, "label_value", "reason"):
        filled = sum(1 for row in rows if row[columns.index(name)] is not None)
        _require(filled == 0, f"{filled} shared row(s) have a value in {name}")


def test_reference_table_has_one_row_per_reference_with_the_text_unchanged(loaded: Path) -> None:
    columns, rows = _table(loaded / REFERENCE)
    _require(columns == ("dataset_id", "task_id", "reference_transcription"), "the reference table has other columns")
    _require(len(rows) == EXPECTED_TASK_TOTAL, f"reference rows: {len(rows)}, expected {EXPECTED_TASK_TOTAL}")
    expected = (r for s in SPLITS for r in _references(s))
    wrong = sum(1 for raw, row in zip(expected, rows, strict=True) if (row[1], row[2]) != (raw[0], raw[1]))
    _require(wrong == 0, f"{wrong} reference row(s) differ from their raw record")


def test_load_checks_record_the_counts_and_the_records_rules(loaded: Path, research_path: Path) -> None:
    checks = json.loads((loaded / "load_checks.json").read_text(encoding="utf-8"))
    _require(checks["records"] == {
        cx.GROUP: {"header_row": "present", "required_links": ["task_id", "worker_id"]},
        cx.GT_GROUP: {"header_row": "absent", "required_links": ["task_id"]},
    }, "load_checks.json does not hold the declared Records rules of both groups")
    counts = checks["counts"]
    wrong = [s for s in SPLITS if counts.get(f"source_rows.{CROWD[s]}") != EXPECTED_RECORDS[s]
             or counts.get(f"source_rows.{GROUND_TRUTH[s]}") != EXPECTED_TASKS[s]]
    _require(not wrong, f"{len(wrong)} split(s) with a source row count other than the expected one")
    _require(counts.get("shared_rows") == EXPECTED_RECORD_TOTAL, "the shared row count in load_checks.json is not the expected one")
    _require("key_only_shared_rows" not in checks, "the load recorded a key-only opt-in")
    if research_path.exists():
        _require(_table(research_path)[1] == [], "the research-only file holds rows although no research column is mapped")


# ---------------------------------------------------------------- the catalogue on the real load


def test_the_full_catalogue_has_no_failure_on_the_real_load(loaded: Path, mapping: StudyMapping) -> None:
    ctx = StudyCheckContext(DATASET_ID, RECORD, SCOPE, PIN, mapping, RAW, loaded)
    results = run_catalogue(build_full_catalogue(DATASET_ID), ctx)
    failed = [r.name for r in results if r.status == "fail"]
    _require(not failed, f"{len(failed)} check(s) failed: {', '.join(failed)}")
    # The catalogue counts over all five splits together. Whether a task text repeats across splits was not counted,
    # so the cross-split expectations are computed from the raw files here instead of being assumed.
    per_task = Counter(audio for s in SPLITS for audio, _, _ in _crowd(s)[1])
    reference_keys = [r[0] for s in SPLITS for r in _references(s)]
    (refs,) = [r for r in results if r.name == "crowdspeech.reference_links"]
    _require(refs.details["counts"] == {  # type: ignore[index]
        "references": EXPECTED_TASK_TOTAL, "references_without_task_id": 0,
        "references_matching_a_crowd_task": sum(1 for k in reference_keys if k in per_task),
        "references_matching_no_crowd_task": sum(1 for k in reference_keys if k not in per_task),
        "repeated_reference_task_ids": len(reference_keys) - len(set(reference_keys)),
        "crowd_tasks_without_reference": len(set(per_task) - set(reference_keys)),
    }, "crowdspeech.reference_links counts differ from the counts of the raw files")
    (links,) = [r for r in results if r.name == "crowdspeech.transcription_links"]
    counts = links.details["counts"]  # type: ignore[index]
    _require(counts["empty_transcriptions"] == 1 and counts["distinct_tasks"] == len(per_task),  # type: ignore[index]
             "crowdspeech.transcription_links counts differ from the counts of the raw files")
    _require((counts["transcriptions_per_task_min"], counts["transcriptions_per_task_max"])  # type: ignore[index]
             == (min(per_task.values()), max(per_task.values())),
             "crowdspeech.transcription_links per-task counts differ from the counts of the raw files")
    _require(counts["rows_without_usable_worker_id"] == 0, "crowdspeech.transcription_links found a row without a worker ID")  # type: ignore[index]
