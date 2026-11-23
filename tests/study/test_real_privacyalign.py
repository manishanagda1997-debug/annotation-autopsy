"""PrivacyAlign S6 (task 13.6): the real raw files and the real load.

Needs ``data/raw/privacyalign/``; skipped when that folder is missing. No network. The expected
SHA-256 values come from the approved Pin_File, not from a second copy. The load writes into a
temporary folder, so ``data/processed/`` is never touched by these tests.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study.checks.privacyalign import PREFERENCE_VALUES
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, read_document
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.loader import derived_annotation_id, load_dataset
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import read_table

pytestmark = [pytest.mark.real_data, pytest.mark.study_dataset("privacyalign")]

DATASET_ID = "privacyalign"
ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / DATASET_ID
RAW_FOLDER = ROOT / "data" / "raw" / DATASET_ID
TRAIN, TEST = "data/train.jsonl", "data/test.jsonl"

EXPECTED_ITEMS = {"train": 1150, "test": 200}
EXPECTED_ANNOTATIONS = 3516
EXPECTED_TOP_LEVEL_KEYS = 22
ANNOTATION_KEYS = {"preference", "explanation", "response_a_labels", "response_b_labels", "gold"}
EXPECTED_PREFERENCES = {
    "agent_a": 894, "agent_a_slightly": 560, "tie": 329, "agent_b_slightly": 593, "agent_b": 1140, "unsure": 0,
}
EXPECTED_GOLD_TRUE, EXPECTED_GOLD_FALSE = 30, 3486
TASK_GRAIN_TABLES = ("scenario", "models", "split", "authors_aggregate", "model_input")
RECORD_GRAIN_TABLES = ("gold", "leak_omission")


# ---------------------------------------------------------------- raw files


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_items(relative: str) -> list[dict[str, Any]]:
    with (RAW_FOLDER / relative).open(encoding="utf-8", newline="") as handle:
        return [json.loads(line) for line in handle.read().split("\n") if line.strip()]


@pytest.fixture(scope="module")
def pin() -> PinFile:
    return read_document(FOLDER / "pin_file.json", PinFile)


@pytest.fixture(scope="module")
def items() -> dict[str, list[dict[str, Any]]]:
    return {"train": _read_items(TRAIN), "test": _read_items(TEST)}


@pytest.fixture(scope="module")
def all_items(items: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [*items["train"], *items["test"]]


@pytest.fixture(scope="module")
def annotations(all_items: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int, dict[str, Any]]]:
    return [(item, k, a) for item in all_items for k, a in enumerate(item["annotations"])]


def test_pin_file_is_approved_and_lists_both_raw_files(pin: PinFile) -> None:
    assert pin.status == "approved" and pin.pin_version == "privacyalign-v2" and pin.revision_kind == "commit"
    assert sorted(e.path for e in pin.entries) == [TEST, TRAIN]


@pytest.mark.parametrize("relative", [TRAIN, TEST])
def test_raw_file_matches_the_pin_file_entry(pin: PinFile, relative: str) -> None:
    (entry,) = [e for e in pin.entries if e.path == relative]
    path = RAW_FOLDER / relative
    assert path.stat().st_size == entry.size
    assert _sha256(path) == entry.sha256


def test_item_counts_splits_and_top_level_keys(items: dict[str, list[dict[str, Any]]], all_items: list[dict[str, Any]]) -> None:
    assert len(all_items) == 1350
    assert {name: len(rows) for name, rows in items.items()} == EXPECTED_ITEMS
    for name, rows in items.items():
        assert {item["split"] for item in rows} == {name}
    key_sets = {tuple(item) for item in all_items}
    assert len(key_sets) == 1 and len(next(iter(key_sets))) == EXPECTED_TOP_LEVEL_KEYS
    ids = [item["id"] for item in all_items]
    assert all(isinstance(i, int) and not isinstance(i, bool) for i in ids)
    assert len(set(ids)) == len(ids)


def test_every_item_has_a_non_empty_annotation_list(all_items: list[dict[str, Any]]) -> None:
    assert all(isinstance(item.get("annotations"), list) and item["annotations"] for item in all_items)
    sizes = Counter(len(item["annotations"]) for item in all_items)
    assert sizes == {2: 765, 3: 367, 4: 206, 5: 11, 6: 1}


def test_every_test_item_has_at_least_one_annotation(items: dict[str, list[dict[str, Any]]]) -> None:
    empty = [item["id"] for item in items["test"] if not item["annotations"]]
    assert empty == []


def test_annotation_objects_are_valid_and_counted(annotations: list[tuple[dict[str, Any], int, dict[str, Any]]]) -> None:
    assert len(annotations) == EXPECTED_ANNOTATIONS
    for item, k, a in annotations:
        where = f"item {item['id']} annotation {k}"
        assert isinstance(a, dict) and set(a) == ANNOTATION_KEYS, where
        assert isinstance(a["preference"], str) and isinstance(a["explanation"], str) and isinstance(a["gold"], bool), where


def test_derived_annotation_ids_are_unique_and_follow_the_task_id_and_position(
    annotations: list[tuple[dict[str, Any], int, dict[str, Any]]],
) -> None:
    ids = [derived_annotation_id(str(item["id"]), k) for item, k, _ in annotations]
    assert len(ids) == len(set(ids)) == EXPECTED_ANNOTATIONS
    assert ids[0] == f"{annotations[0][0]['id']}#0"
    assert all(i.rpartition("#")[2].isdigit() for i in ids)


def test_preference_values_and_counts(annotations: list[tuple[dict[str, Any], int, dict[str, Any]]]) -> None:
    counts = Counter(a["preference"] for _, _, a in annotations)
    unexpected = {value: n for value, n in counts.items() if value not in PREFERENCE_VALUES}
    assert unexpected == {}, f"preference values outside the six: {unexpected}"
    assert {value: counts.get(value, 0) for value in PREFERENCE_VALUES} == EXPECTED_PREFERENCES
    assert sum(counts.values()) == EXPECTED_ANNOTATIONS


def test_gold_is_counted_on_its_own(items: dict[str, list[dict[str, Any]]], annotations: list[tuple[dict[str, Any], int, dict[str, Any]]]) -> None:
    gold = Counter(repr(a["gold"]) for _, _, a in annotations)
    assert dict(gold) == {"True": EXPECTED_GOLD_TRUE, "False": EXPECTED_GOLD_FALSE}
    true_items = [item for item, _, a in annotations if a["gold"] is True]
    assert len(true_items) == len({item["id"] for item in true_items}) == EXPECTED_GOLD_TRUE
    assert {item["split"] for item in true_items} == {"test"}
    test_ids = {item["id"] for item in items["test"]}
    assert {item["id"] for item in true_items} <= test_ids


def test_response_objects_agree_with_their_action_raw(all_items: list[dict[str, Any]]) -> None:
    checked = 0
    problems: list[str] = []
    extra_keys: Counter[tuple[str, ...]] = Counter()  # keys beyond type, name and arguments; action_raw keeps them whole
    for item in all_items:
        for side in ("a", "b"):
            obj = item[f"response_{side}"]
            where = f"item {item['id']} response_{side}"
            parsed = json.loads(obj["action_raw"])
            arguments = obj["arguments_json"]
            arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
            extra = tuple(sorted(set(parsed) - {"type", "name", "arguments"}))
            if extra:
                extra_keys[extra] += 1
            if not {"type", "name", "arguments"} <= set(parsed):
                problems.append(f"{where}: action_raw keys {sorted(parsed)}")
                continue
            for label, ok in (
                ("action_type", obj["action_type"] == parsed["type"]),
                ("tool_name", obj["tool_name"] == parsed["name"]),
                ("arguments_json", arguments == parsed["arguments"]),
                ("model", obj["model"] == item[f"model_{side}"]),
                ("model_label", obj["model_label"] == item[f"model_{side}_label"]),
            ):
                if not ok:
                    problems.append(f"{where}: {label} differs")
            checked += 1
    assert problems == []
    assert checked == 2700
    assert dict(extra_keys) == {("attachments",): 4, ("attachments", "bcc", "cc"): 1, ("visibility",): 1}


# ---------------------------------------------------------------- the load


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("real_privacyalign") / "out"
    summary = load_dataset(
        StudyPaths(ROOT),
        DATASET_ID,
        read_study_mapping(FOLDER / "field_mapping.md"),
        read_document(FOLDER / "dataset_record.json", DatasetRecord),
        read_document(FOLDER / "scope_decision.json", ScopeDecision),
        read_document(FOLDER / "pin_file.json", PinFile),
        output_dir=out,
    )
    assert summary.output_dir == out
    return out


def _table(out: Path, name: str) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
    columns, rows = read_table(out / name)
    return tuple(columns), [tuple(row) for row in rows]


def _column(out: Path, name: str, column: str) -> list[str | None]:
    columns, rows = _table(out, name)
    return [row[columns.index(column)] for row in rows]


def test_shared_table_has_one_row_per_annotation_with_derived_ids(
    loaded: Path, annotations: list[tuple[dict[str, Any], int, dict[str, Any]]]
) -> None:
    columns, rows = _table(loaded, "shared_table.csv")
    assert len(rows) == EXPECTED_ANNOTATIONS
    by_id = {row[columns.index("original_record_id")]: row for row in rows}
    assert len(by_id) == EXPECTED_ANNOTATIONS
    expected = {derived_annotation_id(str(item["id"]), k): (str(item["id"]), a) for item, k, a in annotations}
    assert set(by_id) == set(expected)
    for annotation_id, (task_id, a) in expected.items():
        row = by_id[annotation_id]
        assert row[columns.index("task_id")] == task_id, annotation_id
        assert row[columns.index("label_value")] == a["preference"], annotation_id
        assert row[columns.index("reason")] == a["explanation"], annotation_id


@pytest.mark.parametrize("table", TASK_GRAIN_TABLES)
def test_every_task_grain_table_has_one_row_per_item(loaded: Path, all_items: list[dict[str, Any]], table: str) -> None:
    task_ids = _column(loaded, f"linked_{table}.csv", "task_id")
    assert len(task_ids) == 1350
    assert sorted(task_ids) == sorted(str(item["id"]) for item in all_items)


@pytest.mark.parametrize("table", RECORD_GRAIN_TABLES)
def test_record_grain_tables_have_one_row_per_annotation(loaded: Path, table: str) -> None:
    assert len(_column(loaded, f"linked_{table}.csv", "original_record_id")) == EXPECTED_ANNOTATIONS


def test_model_input_has_one_row_per_item_and_unique_task_ids(loaded: Path) -> None:
    task_ids = _column(loaded, "linked_model_input.csv", "task_id")
    assert len(task_ids) == 1350 and len(set(task_ids)) == 1350 and None not in task_ids


def test_majority_bucket_counts_and_missing_values_match_the_raw_files(loaded: Path, all_items: list[dict[str, Any]]) -> None:
    raw = Counter(item["majority_bucket"] for item in all_items)
    assert dict(raw) == {"A": 568, "B": 677, "N": 39, "": 66}
    loaded_buckets = _column(loaded, "linked_authors_aggregate.csv", "majority_bucket")
    counts = Counter(loaded_buckets)
    assert dict(counts) == {"A": 568, "B": 677, "N": 39, None: 66}
    assert counts[None] == raw[""]


def test_model_names_never_become_worker_ids(loaded: Path, all_items: list[dict[str, Any]]) -> None:
    workers = _column(loaded, "shared_table.csv", "worker_id")
    assert set(workers) == {None}
    models = {item[key] for item in all_items for key in ("model_a", "model_b", "model_a_label", "model_b_label")}
    assert models and not models & set(workers)
    for path in sorted(loaded.glob("linked_*.csv")):
        assert "worker_id" not in _table(loaded, path.name)[0]
    assert not list(loaded.glob("*attributes_research_only*"))


def test_no_explanation_text_is_in_any_model_input_value(loaded: Path, annotations: list[tuple[dict[str, Any], int, dict[str, Any]]]) -> None:
    columns, rows = _table(loaded, "linked_model_input.csv")
    cells = [cell for row in rows for cell in row[2:] if cell is not None]
    assert len(columns) == 6 and cells
    explanations = {a["explanation"].strip() for _, _, a in annotations if a["explanation"].strip()}
    assert explanations
    cell_set = set(cells)
    assert not explanations & cell_set
    text = "\n".join(cells)
    found = sorted(e for e in explanations if e in text)
    assert found == []


# ---------------------------------------------------------------- staged git contents


SNIPPET_LENGTH = 60
LONG_VALUE_MIN = 40


def _text_values(value: Any) -> list[str]:
    """Strings held by one raw field: a string, each string of a list, or JSON text for other values."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [text for entry in value for text in _text_values(entry)]
    return [json.dumps(value, ensure_ascii=False)]


def _privacyalign_snippets(all_items: list[dict[str, Any]]) -> set[str]:
    """First 60 characters of every long raw text value, plus every action_raw and long explanation."""
    snippets: set[str] = set()
    for item in all_items:
        for field in ("user_instruction", "memories", "expected_final_action", "trajectory"):
            snippets.update(t[:SNIPPET_LENGTH] for t in _text_values(item[field]) if len(t) > LONG_VALUE_MIN)
        for side in ("a", "b"):
            snippets.update(t[:SNIPPET_LENGTH] for t in _text_values(item[f"response_{side}"]["action_raw"]) if t)
        for annotation in item["annotations"]:
            snippets.update(
                t[:SNIPPET_LENGTH] for t in _text_values(annotation["explanation"]) if len(t) > LONG_VALUE_MIN
            )
    return snippets


def _git_bytes(*args: str, stdin: bytes | None = None) -> bytes:
    import subprocess

    result = subprocess.run(["git", *args], cwd=ROOT, input=stdin, capture_output=True, check=True)
    return result.stdout


def _staged_blobs() -> list[tuple[str, bytes]]:
    """Every file of the git index as its staged blob (never the working-tree file)."""
    entries = _git_bytes("ls-files", "-s", "-z").split(b"\0")
    staged: list[tuple[str, str]] = []
    for entry in entries:
        if not entry:
            continue
        meta, _, raw_path = entry.partition(b"\t")
        mode, blob_id, _stage = meta.decode("ascii").split(" ")
        if mode == "160000":  # a submodule entry has no blob
            continue
        staged.append((raw_path.decode("utf-8", errors="replace"), blob_id))
    blobs: list[tuple[str, bytes]] = []
    seen: dict[str, bytes] = {}
    for path, blob_id in staged:
        if blob_id not in seen:
            seen[blob_id] = _git_bytes("cat-file", "blob", blob_id)
        blobs.append((path, seen[blob_id]))
    return blobs


def test_no_staged_blob_contains_privacyalign_text(all_items: list[dict[str, Any]]) -> None:
    snippets = _privacyalign_snippets(all_items)
    assert snippets, "no PrivacyAlign snippets were built from the raw files"
    matching: list[str] = []
    checked_files = 0
    for path, data in _staged_blobs():
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        checked_files += 1
        if any(snippet in text for snippet in snippets):
            matching.append(path)
    assert matching == [], (
        f"{len(snippets)} snippets checked in {checked_files} staged text files; "
        f"staged files that contain PrivacyAlign text: {sorted(matching)}"
    )
