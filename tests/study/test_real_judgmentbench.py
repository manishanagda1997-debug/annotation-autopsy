"""JudgmentBench S6 (task 16.6): the real raw files and the real load.

Needs ``data/raw/judgmentbench/``; skipped when that folder is missing. No network. The expected
SHA-256 values and sizes come from the approved Pin_File through the existing pin validation, not
from a second copy. The load writes into a temporary folder, so ``data/processed/`` is never touched
by these tests.

Assertion messages carry counts and labels only. They never carry annotator IDs, comment text or
output text, so each check is reduced to a boolean or a count before it is asserted.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pytest

from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.loader import load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file
from annotation_autopsy.ingest.study.tables import read_table

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("judgmentbench")]

DATASET_ID = "judgmentbench"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
RAW_FOLDER = ROOT / "data" / "raw" / DATASET_ID

HUMAN_RUBRIC = "human/annotations_rubric.csv"
HUMAN_COMPARATIVE = "human/annotations_comparative_judgment.csv"
HUMAN_ITEM_SCORES = "human/rubric_item_scores.csv"
ANNOTATORS = "human/annotators.csv"
OUTPUTS = "outputs/outputs.csv"
FOLDERS = ("human", "autograders/gpt_5_4", "autograders/gpt_5_4_mini")
AUTOGRADER_FOLDERS = FOLDERS[1:]
AUTOGRADER_FILES = tuple(
    f"{folder}/{name}"
    for folder in AUTOGRADER_FOLDERS
    for name in ("annotations_rubric.csv", "annotations_comparative_judgment.csv", "rubric_item_scores.csv")
)
COMMENT_COLUMNS = {"annotations_rubric.csv": ("comment",), "annotations_comparative_judgment.csv": ("comment_a", "comment_b")}
EXPECTED_RUBRIC, EXPECTED_COMPARATIVE, EXPECTED_ITEM_ANNOTATIONS = 1539, 1530, 1539
EXPECTED_SHARED = EXPECTED_RUBRIC + EXPECTED_COMPARATIVE
EXPECTED_WORKERS, EXPECTED_RESEARCH = 51, 53
EXPECTED_OUTPUTS = 2274
EXPECTED_ITEM_SCORE_ROWS = 23487
TIMING_FIELD = "time_spent_seconds"
RESPONSE_PART = {"comment": "response_output", "comment_a": "response_a", "comment_b": "response_b"}

PIN = read_document(FOLDER / "pin_file.json", PinFile)
SCOPE = read_document(FOLDER / "scope_decision.json", ScopeDecision)
RECORD = read_document(FOLDER / "dataset_record.json", DatasetRecord)
DECLARED_MODEL = {f.path: f.model_id for f in SCOPE.files if f.role == "collect" and f.path in AUTOGRADER_FILES}


def _require(condition: bool, message: str) -> None:
    """Fail with the message alone, so the failure output never shows a compared value."""
    if not condition:
        pytest.fail(message, pytrace=False)


# ---------------------------------------------------------------- raw files


@lru_cache(maxsize=None)
def _raw(relative: str) -> tuple[dict[str, str], ...]:
    """Rows of one raw CSV exactly as written: quoted cells keep their embedded line breaks."""
    with (RAW_FOLDER / relative).open(encoding="utf-8", newline="") as handle:
        return tuple(csv.DictReader(handle))


def _human_annotators() -> set[str]:
    return {row["annotator_id"] for name in (HUMAN_RUBRIC, HUMAN_COMPARATIVE) for row in _raw(name)}


# ---------------------------------------------------------------- pin validation


def test_pin_file_is_approved_and_consistent_with_the_scope_decision() -> None:
    _require(PIN.status == "approved", "the Pin_File is not approved")
    _require(PIN.revision_kind == "commit", "the Pin_File revision is not a commit")
    problems = check_pin_file(PIN, SCOPE)
    _require(problems == [], f"check_pin_file reports {len(problems)} problem(s)")
    _require(len(PIN.entries) == 12, f"the Pin_File lists {len(PIN.entries)} entries, expected 12")


@pytest.mark.parametrize("relative", [e.path for e in PIN.entries])
def test_raw_file_matches_the_pin_file_entry(relative: str) -> None:
    (entry,) = [e for e in PIN.entries if e.path == relative]
    path = RAW_FOLDER / relative
    _require(path.stat().st_size == entry.size, f"{relative}: size differs from the pin")
    _require(sha256_file(path) == entry.sha256, f"{relative}: SHA-256 differs from the pin")


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def research_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("real_judgmentbench") / f"{DATASET_ID}_attributes_research_only.csv"


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, research_path: Path) -> Path:
    out = tmp_path_factory.mktemp("real_judgmentbench_out") / "out"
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
def _read(path: Path) -> tuple[tuple[str, ...], tuple[tuple[str | None, ...], ...]]:
    columns, rows = read_table(path)
    return tuple(columns), tuple(tuple(row) for row in rows)


def _records(path: Path) -> list[dict[str, str | None]]:
    columns, rows = _read(path)
    return [dict(zip(columns, row, strict=True)) for row in rows]


@pytest.fixture(scope="module")
def shared(loaded: Path) -> list[dict[str, str | None]]:
    return _records(loaded / "shared_table.csv")


@pytest.fixture(scope="module")
def evaluation(loaded: Path) -> list[dict[str, str | None]]:
    return _records(loaded / "model_evaluation.csv")


@pytest.fixture(scope="module")
def explanation(loaded: Path) -> list[dict[str, str | None]]:
    return _records(loaded / "model_explanation.csv")


# ---------------------------------------------------------------- Shared_Table


def test_shared_table_has_the_readme_row_count_and_no_autograder_row(shared: list[dict[str, str | None]]) -> None:
    _require(len(shared) == EXPECTED_SHARED, f"shared rows: {len(shared)}, expected {EXPECTED_SHARED}")
    sources = Counter(str(r["original_record_id"]).rpartition("#")[0] for r in shared)
    _require(
        dict(sources) == {HUMAN_RUBRIC: EXPECTED_RUBRIC, HUMAN_COMPARATIVE: EXPECTED_COMPARATIVE},
        "shared rows do not come exactly from the two human rating files",
    )
    from_autograder = [r for r in shared if str(r["original_record_id"]).startswith("autograders/")]
    _require(from_autograder == [], f"{len(from_autograder)} shared row(s) come from an autograder file")


def test_shared_rows_match_their_raw_records_one_by_one(shared: list[dict[str, str | None]]) -> None:
    by_id = {str(r["original_record_id"]): r for r in shared}
    _require(len(by_id) == len(shared), "original_record_id repeats in the Shared_Table")
    label_column = {HUMAN_RUBRIC: "rubric_total_points", HUMAN_COMPARATIVE: "preferred_option"}
    wrong = 0
    for relative, label in label_column.items():
        for number, raw in enumerate(_raw(relative), start=1):
            row = by_id.get(f"{relative}#{number}")
            expected = (raw["annotator_id"], raw["task_id"], raw[label] or None, raw[TIMING_FIELD] or None)
            if row is None or (row["worker_id"], row["task_id"], row["label_value"], row["timing_value"]) != expected:
                wrong += 1
    _require(wrong == 0, f"{wrong} shared row(s) differ from their raw record")


def test_timing_meaning_is_the_elapsed_time_text(shared: list[dict[str, str | None]]) -> None:
    (timing,) = [t for t in RECORD.timing if t.field == TIMING_FIELD]
    _require(timing.meaning == "elapsed time that may include time away", "the recorded timing meaning changed")
    _require(timing.meaning.startswith("elapsed time"), "the timing meaning is not the elapsed-time text")
    _require(timing.unit == "s", "the recorded timing unit is not seconds")
    _require(
        {r["timing_meaning"] for r in shared} == {f"{DATASET_ID}:{TIMING_FIELD}"},
        "a shared row does not point to time_spent_seconds as its timing source",
    )
    _require({r["timing_unit"] for r in shared} == {"s"}, "a shared row has a timing unit other than seconds")


# ---------------------------------------------------------------- Worker_Keys and the research-only file


def test_worker_keys_are_exactly_the_annotators_of_the_two_human_rating_files(shared: list[dict[str, str | None]]) -> None:
    keys = {r["worker_id"] for r in shared}
    expected = _human_annotators()
    _require(len(expected) == EXPECTED_WORKERS, f"the human rating files name {len(expected)} annotators")
    _require(None not in keys, "a shared row has no Worker_Key")
    _require(keys == expected, f"Worker_Keys differ from the source annotator IDs: {len(keys ^ expected)} not in both")
    per_row = sum(1 for r in shared if r["worker_id"] not in expected)
    _require(per_row == 0, f"{per_row} shared row(s) carry a Worker_Key that is not the source text")


def test_no_model_identifier_or_autograder_reference_creates_a_worker_key(shared: list[dict[str, str | None]]) -> None:
    keys = {r["worker_id"] for r in shared}
    models = {m for m in DECLARED_MODEL.values()}
    _require(len(models) == 2 and None not in models, "the Scope_Decision does not declare two model identifiers")
    _require(not keys & models, "a model identifier is used as a Worker_Key")
    autograder_refs = {r["corresponding_annotator_id"] for f in AUTOGRADER_FILES if "item_scores" not in f for r in _raw(f)}
    _require(keys == _human_annotators(), "the Worker_Keys are not only the human rating annotators")
    _require(autograder_refs <= keys, "an autograder reference is not one of the Worker_Keys")


def test_research_only_file_has_the_annotator_count_and_stays_separate(
    shared: list[dict[str, str | None]], research_path: Path, loaded: Path
) -> None:
    columns, rows = _read(research_path)
    _require(len(rows) == EXPECTED_RESEARCH, f"research rows: {len(rows)}, expected {EXPECTED_RESEARCH}")
    ids = [row[columns.index("worker_id")] for row in rows]
    expected = {r["annotator_id"] for r in _raw(ANNOTATORS)}
    _require(len(set(ids)) == len(ids) and set(ids) == expected, "research rows are not one per annotator in annotators.csv")
    _require(len(expected - _human_annotators()) == 2, "the annotators without a rating are not the two the README names")
    shared_columns = set(_read(loaded / "shared_table.csv")[0])
    leaked = (set(columns) - {"dataset_id", "worker_id"}) & shared_columns
    _require(not leaked, f"{len(leaked)} research-only column(s) appear in the Shared_Table")
    _require(research_path.parent != loaded, "the research-only file was written into the table folder")
    _require(not list(loaded.glob("*research_only*")), "a research-only file is among the table files")


# ---------------------------------------------------------------- Model_Evaluation_Table


def test_model_evaluation_table_has_only_the_six_autograder_files(evaluation: list[dict[str, str | None]]) -> None:
    sources = Counter(r["source_file"] for r in evaluation)
    _require(set(sources) == set(AUTOGRADER_FILES), "source_file values are not exactly the six autograder files")
    expected = sum(len(_raw(f)) for f in AUTOGRADER_FILES)
    _require(len(evaluation) == expected, f"evaluation rows: {len(evaluation)}, expected {expected}")


@pytest.mark.parametrize("relative", AUTOGRADER_FILES)
def test_each_autograder_file_has_one_row_per_source_row_with_its_declared_model_and_path(
    evaluation: list[dict[str, str | None]], relative: str
) -> None:
    model_id = DECLARED_MODEL[relative]
    _require(bool(model_id), f"{relative}: the Scope_Decision declares no model_id")
    rows = [r for r in evaluation if r["source_file"] == relative]
    raw = _raw(relative)
    _require(len(rows) == len(raw), f"{relative}: {len(rows)} evaluation rows for {len(raw)} source rows")
    wrong = [
        number
        for number, (row, source) in enumerate(zip(rows, raw, strict=True), start=1)
        if (row["evaluation_id"], row["model_id"], row["source_file"], row["annotation_id"])
        != (f"{relative}#{number}", model_id, relative, source["annotation_id"])
    ]
    _require(not wrong, f"{relative}: {len(wrong)} row(s) differ in evaluation_id, model_id, source_file or annotation_id")


def test_item_score_rows_have_an_empty_task_id_and_no_derived_one(evaluation: list[dict[str, str | None]]) -> None:
    item_rows = [r for r in evaluation if str(r["source_file"]).endswith("rubric_item_scores.csv")]
    _require(len(item_rows) == 2 * EXPECTED_ITEM_SCORE_ROWS, f"item-score rows: {len(item_rows)}")
    filled = [r for r in item_rows if r["task_id"] is not None]
    _require(not filled, f"{len(filled)} item-score row(s) have a task_id")
    other = [r for r in evaluation if not str(r["source_file"]).endswith("rubric_item_scores.csv")]
    _require(len(other) == 2 * EXPECTED_SHARED, f"rubric and comparative evaluation rows: {len(other)}")
    _require(all(r["task_id"] is not None for r in other), "a rubric or comparative evaluation row has no task_id")


def test_corresponding_annotator_refs_are_worker_keys_and_only_on_rating_rows(
    evaluation: list[dict[str, str | None]], shared: list[dict[str, str | None]]
) -> None:
    keys = {r["worker_id"] for r in shared}
    refs = [r["corresponding_annotator_ref"] for r in evaluation if r["corresponding_annotator_ref"] is not None]
    _require(len(refs) == 2 * EXPECTED_SHARED, f"non-empty references: {len(refs)}, expected {2 * EXPECTED_SHARED}")
    outside = [ref for ref in refs if ref not in keys]
    _require(not outside, f"{len(outside)} reference value(s) are not Worker_Keys")
    on_items = [r for r in evaluation if str(r["source_file"]).endswith("rubric_item_scores.csv") and r["corresponding_annotator_ref"]]
    _require(not on_items, f"{len(on_items)} item-score row(s) have a reference")


# ---------------------------------------------------------------- Model_Explanation_Table


def _expected_explanations() -> dict[str, tuple[str, str, str]]:
    """One entry per non-blank autograder comment cell: explanation_id -> (file, source column, exact text).

    The loader names the part after the response a comment belongs to: ``response_output`` for
    ``comment`` and ``response_a`` or ``response_b`` for ``comment_a`` or ``comment_b``.
    """
    expected: dict[str, tuple[str, str, str]] = {}
    for relative in AUTOGRADER_FILES:
        columns = COMMENT_COLUMNS.get(relative.rpartition("/")[2], ())
        for number, raw in enumerate(_raw(relative), start=1):
            for column in columns:
                if raw[column].strip():
                    part = RESPONSE_PART[column]
                    expected[f"{relative}#{number}:{part}"] = (relative, column, raw[column])
    return expected


def test_explanation_table_is_exactly_the_non_blank_autograder_comments(
    explanation: list[dict[str, str | None]], evaluation: list[dict[str, str | None]]
) -> None:
    expected = _expected_explanations()
    ids = [r["explanation_id"] for r in explanation]
    _require(len(expected) == 7576, f"expected comment cells: {len(expected)}")
    _require(len(explanation) == len(expected), f"explanation rows: {len(explanation)}, expected {len(expected)}")
    _require(len(set(ids)) == len(ids), f"{len(ids) - len(set(ids))} explanation_id value(s) repeat")
    _require(set(ids) == set(expected), f"explanation ids differ: {len(set(ids) ^ set(expected))} not in both")
    empty = [r for r in explanation if r["explanation_text"] is None or not r["explanation_text"].strip()]
    _require(not empty, f"{len(empty)} explanation row(s) have empty text")
    different = 0
    for row in explanation:
        source_file, column, text = expected[str(row["explanation_id"])]
        origin = json.loads(str(row["original_field_names"]))
        if (row["source_file"], row["explanation_text"], row["model_id"], origin) != (
            source_file, text, DECLARED_MODEL[source_file], {"explanation_text": column},
        ):
            different += 1
    _require(different == 0, f"{different} explanation row(s) differ in source file, source column, text or model_id from their source comment")
    evaluation_ids = {r["evaluation_id"] for r in evaluation}
    unlinked = [i for i in ids if str(i).rpartition(":")[0] not in evaluation_ids]
    _require(not unlinked, f"{len(unlinked)} explanation row(s) have no evaluation row of the same source record")


# ---------------------------------------------------------------- item scores and the join


@pytest.mark.parametrize("folder", FOLDERS)
def test_each_folder_has_1539_item_score_annotations_that_join_to_its_own_rubric_annotations(folder: str) -> None:
    item_ids = {r["annotation_id"] for r in _raw(f"{folder}/rubric_item_scores.csv")}
    rubric_ids = {r["annotation_id"] for r in _raw(f"{folder}/annotations_rubric.csv")}
    _require(len(item_ids) == EXPECTED_ITEM_ANNOTATIONS, f"{folder}: {len(item_ids)} item-score annotation IDs")
    _require(len(rubric_ids) == EXPECTED_RUBRIC, f"{folder}: {len(rubric_ids)} rubric annotation IDs")
    _require(item_ids <= rubric_ids, f"{folder}: {len(item_ids - rubric_ids)} item-score ID(s) match no rubric ID of this folder")
    _require(item_ids == rubric_ids, f"{folder}: item-score IDs and rubric IDs of the folder are not the same set")
    # The two autograder folders reuse the same ID text, so only the human folder is separable by text:
    # its IDs share nothing with the autograder rubric IDs, and the join is always made inside one folder.
    if folder == "human":
        autograder_ids = {r["annotation_id"] for f in AUTOGRADER_FOLDERS for r in _raw(f"{f}/annotations_rubric.csv")}
        _require(not item_ids & autograder_ids, "human item-score IDs also appear as autograder rubric IDs")
    else:
        human_ids = {r["annotation_id"] for r in _raw("human/annotations_rubric.csv")}
        _require(not item_ids & human_ids, f"{folder}: item-score IDs also appear as human rubric IDs")


def test_loaded_item_scores_join_within_their_own_folder(
    loaded: Path, evaluation: list[dict[str, str | None]]
) -> None:
    human_scores = {r["annotation_id"] for r in _records(loaded / "linked_human_item_scores.csv")}
    human_rubric = {r["annotation_id"] for r in _raw(HUMAN_RUBRIC)}
    _require(len(human_scores) == EXPECTED_ITEM_ANNOTATIONS, f"human: {len(human_scores)} loaded item-score annotation IDs")
    _require(human_scores <= human_rubric, "human: a loaded item-score ID matches no human rubric ID")
    for folder in AUTOGRADER_FOLDERS:
        scores = {r["annotation_id"] for r in evaluation if r["source_file"] == f"{folder}/rubric_item_scores.csv"}
        rubric = {r["annotation_id"] for r in evaluation if r["source_file"] == f"{folder}/annotations_rubric.csv"}
        _require(len(scores) == EXPECTED_ITEM_ANNOTATIONS, f"{folder}: {len(scores)} loaded item-score annotation IDs")
        _require(scores <= rubric, f"{folder}: a loaded item-score ID matches no rubric ID of this folder")


# ---------------------------------------------------------------- output_text


def test_every_output_text_equals_the_raw_value_with_the_same_output_id(loaded: Path) -> None:
    raw = {r["output_id"]: r["output_text"] for r in _raw(OUTPUTS)}
    rows = _records(loaded / "linked_outputs.csv")
    _require(len(raw) == len(rows) == EXPECTED_OUTPUTS, f"outputs: {len(rows)} loaded, {len(raw)} raw, expected {EXPECTED_OUTPUTS}")
    _require({r["output_id"] for r in rows} == set(raw), "loaded output IDs differ from the raw output IDs")
    different = sum(1 for r in rows if r["output_text"] != raw[str(r["output_id"])])
    _require(different == 0, f"{different} output_text value(s) differ from the raw value")
    with_breaks = sum(1 for text in raw.values() if "\n" in text)
    _require(with_breaks > 0, "no raw output_text holds a line break, so this test would not cover them")
    kept = sum(1 for r in rows if "\n" in str(r["output_text"]))
    _require(kept == with_breaks, f"{kept} loaded output_text value(s) keep their line breaks, {with_breaks} expected")
