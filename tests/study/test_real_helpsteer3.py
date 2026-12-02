"""HelpSteer3 S6 (task 17.6): the real raw files and the real load.

Needs ``data/raw/helpsteer3/``; skipped when that folder is missing. No network. The expected SHA-256 values come from
the approved Pin_File, not from a second copy. The load writes into a temporary folder, so ``data/processed/`` is never
touched by these tests. No test prints a text of the files.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.loader import derived_annotation_id, derived_task_id, load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import read_table
from annotation_autopsy.ingest.study.tabular import read_json_objects

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("helpsteer3")]

DATASET_ID = "helpsteer3"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
RAW_FOLDER = ROOT / "data" / "raw" / DATASET_ID
TRAIN, VALIDATION = "preference/train.jsonl.gz", "preference/validation.jsonl.gz"
FILES = (TRAIN, VALIDATION)

EXPECTED_SAMPLES = {TRAIN: 38459, VALIDATION: 2017}
AUTHOR_FIGURE = 40476
EXPECTED_JUDGEMENTS = 119624
EXPECTED_LIST_LENGTHS = {3: 37241 + 1942, 2: 733 + 49, 1: 485 + 26}
SAMPLE_KEYS = ("domain", "language", "context", "response1", "response2", "overall_preference", "individual_preference")
ENTRY_KEYS = ("score", "reasoning", "feedback1", "feedback2")
EXPECTED_SCORES = {"-3": 14405, "-2": 21183, "-1": 23966, "1": 25090, "2": 20315, "3": 14665}
TASK_GRAIN_TABLES = ("sample", "conversation", "authors_aggregate")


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
def samples() -> dict[str, list[dict[str, Any]]]:
    return {f: list(read_json_objects(RAW_FOLDER / f, "jsonl.gz")) for f in FILES}


@pytest.fixture(scope="module")
def judgements(samples: dict[str, list[dict[str, Any]]]) -> list[tuple[str, int, int, dict[str, Any]]]:
    return [
        (f, n, k, e)
        for f in FILES
        for n, sample in enumerate(samples[f], start=1)
        for k, e in enumerate(sample["individual_preference"])
    ]


# ---------------------------------------------------------------- raw files


@pytest.mark.parametrize("relative", FILES)
def test_raw_file_matches_the_pin_file_entry(pin: PinFile, relative: str) -> None:
    (entry,) = [e for e in pin.entries if e.path == relative]
    path = RAW_FOLDER / relative
    assert path.stat().st_size == entry.size and _sha256(path) == entry.sha256


def test_sample_counts_match_the_author_figure(samples: dict[str, list[dict[str, Any]]]) -> None:
    assert {f: len(rows) for f, rows in samples.items()} == EXPECTED_SAMPLES
    assert sum(EXPECTED_SAMPLES.values()) == AUTHOR_FIGURE


def test_every_sample_and_entry_has_the_mapped_keys(samples: dict[str, list[dict[str, Any]]]) -> None:
    rows = [s for f in FILES for s in samples[f]]
    assert {tuple(s) for s in rows} == {SAMPLE_KEYS}
    assert {tuple(e) for s in rows for e in s["individual_preference"]} == {ENTRY_KEYS}
    assert not [s for s in rows if any(v is None for v in s.values())]


def test_list_lengths_scores_and_the_judgement_count(
    samples: dict[str, list[dict[str, Any]]], judgements: list[tuple[str, int, int, dict[str, Any]]]
) -> None:
    lengths = Counter(len(s["individual_preference"]) for f in FILES for s in samples[f])
    assert dict(lengths) == EXPECTED_LIST_LENGTHS
    assert len(judgements) == sum(n * c for n, c in lengths.items()) == EXPECTED_JUDGEMENTS
    assert dict(Counter(str(e["score"]) for *_, e in judgements)) == EXPECTED_SCORES
    assert all(isinstance(e[k], str) and e[k] for *_, e in judgements for k in ("reasoning", "feedback1", "feedback2"))


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("real_helpsteer3") / "out"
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


def _table(out: Path, name: str) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
    columns, rows = read_table(out / name)
    return tuple(columns), [tuple(row) for row in rows]


def test_the_shared_table_has_one_row_per_released_judgement_in_order(
    loaded: Path, judgements: list[tuple[str, int, int, dict[str, Any]]], pin: PinFile
) -> None:
    columns, rows = _table(loaded, "shared_table.csv")
    assert len(rows) == EXPECTED_JUDGEMENTS
    col = {name: columns.index(name) for name in ("task_id", "original_record_id", "label_value", "reason",
                                                    "worker_id", "dataset_version")}
    for row, (f, n, k, e) in zip(rows, judgements, strict=True):
        task_id = derived_task_id(f, n)
        assert row[col["task_id"]] == task_id
        assert row[col["original_record_id"]] == derived_annotation_id(task_id, k)
        assert row[col["label_value"]] == str(e["score"]) and row[col["reason"]] == e["reasoning"]
    assert {row[col["worker_id"]] for row in rows} == {None}
    assert {row[col["dataset_version"]] for row in rows} == {pin.revision}
    assert len({row[col["original_record_id"]] for row in rows}) == EXPECTED_JUDGEMENTS


@pytest.mark.parametrize("table", TASK_GRAIN_TABLES)
def test_every_task_grain_table_has_one_row_per_sample(loaded: Path, table: str) -> None:
    columns, rows = _table(loaded, f"linked_{table}.csv")
    task_ids = [row[columns.index("task_id")] for row in rows]
    expected = [derived_task_id(f, n) for f in FILES for n in range(1, EXPECTED_SAMPLES[f] + 1)]
    assert task_ids == expected


def test_the_feedback_table_has_one_row_per_released_judgement(
    loaded: Path, judgements: list[tuple[str, int, int, dict[str, Any]]]
) -> None:
    columns, rows = _table(loaded, "linked_released_feedback.csv")
    assert len(rows) == EXPECTED_JUDGEMENTS
    ids = [row[columns.index("original_record_id")] for row in rows]
    assert ids == [derived_annotation_id(derived_task_id(f, n), k) for f, n, k, _ in judgements]


def test_load_checks_record_the_revision_and_both_id_bases(loaded: Path, pin: PinFile) -> None:
    import json

    checks = json.loads((loaded / "load_checks.json").read_text(encoding="utf-8"))
    assert checks["revision"] == {"kind": "commit", "value": pin.revision}
    assert checks["task_id_basis"] == {"preference": "record_position"}
    assert checks["annotation_id_basis"] == "derived_position"
    assert checks["judgement_counts"]["tasks"] == AUTHOR_FIGURE
    assert checks["judgement_counts"]["judgements"] == EXPECTED_JUDGEMENTS
    assert checks["counts"]["shared_rows"] == EXPECTED_JUDGEMENTS
