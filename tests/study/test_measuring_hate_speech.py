"""Measuring Hate Speech (task 19.1): committed documents, synthetic fixture, loader output and catalogue.

No real data, no network and no model call. The committed Field_Mapping and Dataset_Record are read as they are.
The Scope_Decision used for loading is synthetic: it keeps the group of the main file and replaces the path, the
format and the licence entries, because the real file is Parquet and the Parquet reader does not exist yet. These
tests therefore cover the mapping, the routing of every column class and the separation of research-only values, and
not the Parquet reader (task 19.6, after the library approval of task 11.1).

The Synthetic_Fixture is in ``tests/fixtures/study_measuring_hate_speech.py``: invented comments, invented annotator
IDs, and one marker value for every research-only cell. The real file is not read, downloaded or loaded here.

Shared_Table rows follow the Dataset_Record uncertainty ``row-grain``: the group ``main`` declares the generic
Key_Only_Shared_Rows opt-in, so each source record gives one Shared_Table row with ``annotator_id`` as the worker ID,
``comment_id`` as the task ID and the flat-file record ID, and no label value.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks.base import is_study_summary_value
from annotation_autopsy.ingest.study.checks.catalogue import (
    build_full_catalogue,
    duplicate_names,
    run_catalogue,
    write_working_report,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.measuring_hate_speech import (
    MISSING_FIGURE_REASON,
    NAME_GAP,
    NO_TABLE_REASON,
    UNCHECKED_REASON,
    build_catalogue,
    check_count_gap,
)
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import (
    Acknowledgement,
    DatasetRecord,
    PublishedCount,
    ScopeDecision,
    Uncertainty,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.field_mapping import SOURCE_NULL, SharedRows, StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.licence import decide_route, gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from tests.fixtures import study_measuring_hate_speech as mx
from tests.fixtures import study_synthetic as fx
from tests.support.study_demographic_vocab import vocabulary_violations
from tests.support.study_loader_env import COMMIT, Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "measuring_hate_speech"
RECORD_PATH = FOLDER / "dataset_record.json"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
ATTRIBUTES_NAME = "measuring_hate_speech_attributes_research_only.csv"
REVISION = "5468f6e118396646b02a2f691e771f6b6d9502ea"
ROOT_FILE = "measuring-hate-speech.parquet"
TRAIN_FILE = "data/train-00000-of-00001.parquet"
CANDIDATE_FILES = {ROOT_FILE, TRAIN_FILE}

SHARED = "shared_table.csv"
COMMENT_TABLE = "linked_comment.csv"
ORDINAL_TABLE = "linked_ordinal_labels.csv"
TARGET_TABLE = "linked_target_labels.csv"
DERIVED_TABLE = "linked_derived_scores.csv"
INPUT_TABLE = "linked_model_input.csv"
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    SHARED: SHARED_COLUMNS,
    COMMENT_TABLE: ("dataset_id", "original_record_id", "platform"),
    ORDINAL_TABLE: ("dataset_id", "original_record_id", *mx.ORDINAL),
    TARGET_TABLE: ("dataset_id", "original_record_id", *mx.TARGETS),
    DERIVED_TABLE: ("dataset_id", "original_record_id", *mx.DERIVED_LINKED),
    INPUT_TABLE: ("dataset_id", "original_record_id", "text"),
}
KEY_FIELDS = {"dataset_id", "dataset_version", "worker_id", "task_id", "original_record_id", "original_field_names"}
DERIVED_COLUMNS = {*mx.DERIVED_LINKED, *mx.ANNOTATOR_SCORES}
LABEL_VALUE_TARGET = "shared.label_value"

# An independent copy of the published values of the Dataset_Record (name, value). Sources: the Hugging Face card at
# commit 5468f6e, the project site, the abstract of arXiv:2009.10277v2 and the abstract of the ACL 2022 paper.
PUBLISHED: dict[str, int] = {
    "mhs_card_comments": 39565, "mhs_card_annotators": 7912, "mhs_card_rows": 135556,
    "mhs_card_dataset_info_rows": 135556, "mhs_card_target_groups": 8, "mhs_card_target_subgroups": 42,
    "mhs_card_annotator_demographics": 6, "mhs_card_annotator_subgroups": 40, "mhs_card_ordinal_labels": 10,
    "mhs_site_annotations": 50000, "mhs_site_comments": 10000, "mhs_arxiv_comments": 50070,
    "mhs_arxiv_annotators": 11143, "mhs_acl_comments": 50070, "mhs_acl_annotators": 11143,
}
ATTRIBUTION = (
    "Measuring Hate Speech dataset, curated by @ck37, @pssachdeva, et al. at D-Lab, University of California, Berkeley. "
    "Published at https://huggingface.co/datasets/ucberkeley-dlab/measuring-hate-speech. "
    "Licensed under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/. "
    "Papers: Kennedy et al. (2020), arXiv:2009.10277, and Sachdeva et al. (2022)."
)
OBSERVED = {"table_rows": 6, "distinct_comments": 4, "distinct_annotators": 3}


@pytest.fixture(scope="module")
def record() -> DatasetRecord:
    return read_document(RECORD_PATH, DatasetRecord)


@pytest.fixture(scope="module")
def scope() -> ScopeDecision:
    return read_document(SCOPE_PATH, ScopeDecision)


@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(MAPPING_PATH)


# ---------------------------------------------------------------- loading the fixture


@dataclass(frozen=True)
class Loaded:
    env: Env
    out: Path

    def table(self, name: str) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
        return read_table(self.out / name)

    def rows(self, name: str) -> list[dict[str, str | None]]:
        columns, rows = self.table(name)
        return [dict(zip(columns, row, strict=True)) for row in rows]


def synthetic_scope(committed: ScopeDecision) -> ScopeDecision:
    """The committed group name with a CSV path in place of the Parquet path (no Parquet reader exists yet)."""
    group = "main"
    return fx.scope_decision(files=[fx.scope_file_data(path=mx.FILE, group=group, format="csv", delimiter=",")])


def build(root: Path, committed: ScopeDecision, mapping: StudyMapping) -> Env:
    paths = StudyPaths(root)
    entries = []
    for path, text in mx.files().items():
        body = text.encode("utf-8")
        target = paths.raw_dir(mx.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    synthetic_record = fx.dataset_record(dataset_id=mx.DATASET_ID, timing=[])
    return Env(root, paths, mapping, synthetic_record, synthetic_scope(committed), pin, mx.DATASET_ID)


def load_into(root: Path, committed: ScopeDecision, mapping: StudyMapping) -> Loaded:
    env = build(root, committed, mapping)
    out = root / "data" / "processed" / mx.DATASET_ID
    env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    return Loaded(env, out)


def _swap_column(mapping: StudyMapping, source: str, **changes: object) -> StudyMapping:
    """The mapping with one column changed. ``replace`` keeps the group's Shared rows setting."""
    group = mapping.groups["main"]
    columns = tuple(replace(c, **changes) if c.source_column == source else c for c in group.columns)
    return StudyMapping(mapping.dataset_id, {"main": replace(group, columns=columns)}, mapping.linked_tables)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, scope: ScopeDecision, mapping: StudyMapping) -> Loaded:
    return load_into(tmp_path_factory.mktemp("mhs"), scope, mapping)


def output_cells(loaded: Loaded) -> Iterator[tuple[str, str, str | None]]:
    """(table file, column, cell) of every CSV the load wrote except the research-only file."""
    for path in sorted(loaded.out.glob("*.csv")):
        if path.name == ATTRIBUTES_NAME:
            continue
        columns, rows = read_table(path)
        for row in rows:
            for column, cell in zip(columns, row, strict=True):
                yield path.name, column, cell


def texts_outside_research_file(loaded: Loaded) -> dict[str, str]:
    return {
        p.name: p.read_bytes().decode("utf-8")
        for p in sorted(loaded.out.rglob("*")) if p.is_file() and p.name != ATTRIBUTES_NAME
    }


# ---------------------------------------------------------------- committed Scope_Decision


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    raw = SCOPE_PATH.read_bytes()
    assert raw == dumps_document(scope).encode("utf-8") and b"\r" not in raw


def test_scope_collects_only_the_train_file_and_excludes_the_root_file(scope: ScopeDecision) -> None:
    (entry,) = [f for f in scope.files if f.role == "collect"]
    assert (entry.path, entry.format, entry.group) == (TRAIN_FILE, "parquet", "main")
    assert entry.licence_entries == ["mhs-hf-repository"] and entry.approval is None and not entry.approval_required_for_download
    root = next(f for f in scope.files if f.path == ROOT_FILE)
    assert root.role == "exclude" and not root.licence_entries
    assert "describe only data/train-00000-of-00001.parquet" in (root.reason or "")
    assert "same data" not in (root.reason or "") and "accurate" not in (root.reason or "")


def test_scope_excludes_the_card_and_the_git_settings_with_reasons(scope: ScopeDecision) -> None:
    excluded = {f.path: f for f in scope.files if f.role == "exclude"}
    assert {"README.md", ".gitattributes"} <= set(excluded)
    assert all(f.reason and not f.licence_entries for f in excluded.values())
    assert (scope.scope_version, scope.source_type) == ("scope-v2", "huggingface_dataset_repository")
    assert scope.allowed_redirect_hosts == ["us.aws.cdn.hf.co"] and scope.audio_policy is None


# ---------------------------------------------------------------- committed Field_Mapping


def by_source(mapping: StudyMapping) -> dict[str, "object"]:
    return {c.source_column: c for c in mapping.groups["main"].columns}


def test_mapping_lists_the_143_card_columns_in_card_order(mapping: StudyMapping) -> None:
    assert set(mapping.groups) == {"main"}
    assert [c.source_column for c in mapping.groups["main"].columns] == list(mx.HEADER)
    assert len(mx.HEADER) == 143 and len(set(mx.HEADER)) == 143


def test_target_columns_are_labels_in_their_own_table(mapping: StudyMapping) -> None:
    by = by_source(mapping)
    assert len(mx.TARGETS) == 65
    for name in mx.TARGETS:
        column = by[name]
        assert (column.field_class, column.target, column.derived) == ("linked", "linked.target_labels", False), name  # type: ignore[attr-defined]
    for name in mx.ORDINAL:
        column = by[name]
        assert (column.field_class, column.target, column.derived) == ("linked", "linked.ordinal_labels", False), name  # type: ignore[attr-defined]


def test_annotator_columns_are_research_only_except_the_worker_id(mapping: StudyMapping) -> None:
    columns = mapping.groups["main"].columns
    prefixed = [c for c in columns if c.source_column.startswith("annotator_")]
    assert len(prefixed) == 60
    for column in prefixed:
        if column.source_column == "annotator_id":
            assert (column.field_class, column.target, column.derived) == ("shared", "shared.worker_id", False)
        else:
            assert (column.field_class, column.target) == ("research_only", "research"), column.source_column
    research = [c.source_column for c in columns if c.field_class == "research_only"]
    assert research == list(mx.RESEARCH_COLUMNS) and len(research) == 59
    assert vocabulary_violations([(c.source_column, c.field_class) for c in columns]) == []


def test_internal_names_replace_the_characters_a_name_cannot_hold(mapping: StudyMapping) -> None:
    by = by_source(mapping)
    for source, internal in mx.INTERNAL_RENAMES.items():
        assert by[source].internal_name == internal, source  # type: ignore[attr-defined]
    names = [c.internal_name for c in mapping.groups["main"].columns if c.field_class == "research_only"]
    assert names == [mx.internal_name(c) for c in mx.RESEARCH_COLUMNS] and len(set(names)) == 59


def test_derived_columns_never_reach_the_shared_table_the_label_value_or_a_model_input(mapping: StudyMapping) -> None:
    columns = mapping.groups["main"].columns
    derived = {c.source_column for c in columns if c.derived}
    assert derived == DERIVED_COLUMNS and len(derived) == 8
    for column in columns:
        if column.derived:
            assert column.field_class != "shared" and column.target != LABEL_VALUE_TARGET
            assert target_kind(column.target) != "model_input"
    scores = [c.source_column for c in columns if c.target == "linked.derived_scores"]
    assert scores == list(mx.DERIVED_LINKED)


def test_routes_of_the_key_columns_and_the_text(mapping: StudyMapping) -> None:
    by = by_source(mapping)
    assert (by["comment_id"].field_class, by["comment_id"].target) == ("shared", "shared.task_id")  # type: ignore[attr-defined]
    assert by["text"].target == "model_input.text" and by["text"].field_class == "linked"  # type: ignore[attr-defined]
    assert by["platform"].target == "linked.comment"  # type: ignore[attr-defined]
    assert not [c for c in mapping.groups["main"].columns if c.field_class == "dropped"]
    assert [c.source_column for c in mapping.groups["main"].columns if c.target == "model_input.text"] == ["text"]


def test_mapping_documents_only_the_native_null_for_four_research_columns_and_no_marker(mapping: StudyMapping) -> None:
    columns = mapping.groups["main"].columns
    with_codes = {c.source_column: c for c in columns if c.missing_codes}
    counts = {"annotator_educ": 17, "annotator_income": 103, "annotator_ideology": 27, "annotator_age": 105}
    assert set(with_codes) == set(counts)
    for name, column in with_codes.items():
        assert column.missing_codes == (SOURCE_NULL,) and column.field_class == "research_only"
        assert "documents no missing codes" in column.missing_code_source and "native Parquet null" in column.missing_code_source
        assert f"{counts[name]} nulls" in column.missing_code_source and len(column.missing_code_source) < 1000
    assert not [c for c in columns if c.marker]
    assert all(c.note.strip() for c in columns)
    assert {t.grain for t in mapping.linked_tables.values()} == {"record"}
    assert set(mapping.linked_tables) == {"comment", "ordinal_labels", "target_labels", "derived_scores"}


def test_mapping_opts_in_to_key_only_shared_rows_without_a_label_value(mapping: StudyMapping) -> None:
    group = mapping.groups["main"]
    assert group.judgement_list is None and isinstance(group.shared_rows, SharedRows)
    assert "135,556 combined rows" in group.shared_rows.author_source
    assert "commit " + REVISION in group.shared_rows.location
    shared_targets = sorted(c.target for c in group.columns if target_kind(c.target) == "shared")
    assert shared_targets == ["shared.task_id", "shared.worker_id"]


# ---------------------------------------------------------------- committed Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw


def test_record_revision_is_the_full_commit_hash_and_both_files_are_listed(record: DatasetRecord) -> None:
    assert record.dataset_id == "measuring_hate_speech" and record.revision == REVISION
    assert "Revision kind: commit" in (record.revision_note or "")
    source = record.release_date.source
    assert (record.release_date.value, "5468f6e" in source) == ("2025-12-28", True)
    assert "uploaded to the repository" in source and "titled Upload dataset" in source
    assert "No source read announces a separate release" in source and "first appeared in the repository in 2022" in source
    assert "task 19.1" not in RECORD_PATH.read_text(encoding="utf-8") and "read on 2026-11-25" in source
    texts = {u.id: u.text for u in record.uncertainties}
    assert ROOT_FILE in texts["file-choice"] and TRAIN_FILE in texts["file-choice"]
    assert "6af514edf250926f59c8ec00af96cdbffd3602a6" in texts["file-choice"]
    assert "14123673" in texts["file-identifiers-root"] and "20097387" in texts["file-identifiers-train"]
    assert "6819525ce61bc24344df9fc3f7bf48270b31038273cc27c67fc225b51433b0e1" in texts["file-identifiers-root"]
    assert "0d65ce8cfb857f5db90e74ce295067bba7473fe12115715f9dd18d2a5f87e976" in texts["file-identifiers-train"]


def test_licence_entry_is_confirmed_without_rights_clearance(record: DatasetRecord, scope: ScopeDecision) -> None:
    (entry,) = record.licence_entries
    assert entry.status == "confirmed" and entry.entry_id == "mhs-hf-repository" and is_complete_confirmed(entry)
    assert (entry.checked_on, entry.recorded_by, entry.recorded_on) == ("2026-11-25", "Manisha Nagda", "2026-11-25")
    assert entry.permits_redistribution is None and entry.licence_id == "CC-BY-4.0"
    assert entry.attribution == ATTRIBUTION and len(entry.attribution) < 1000
    texts = {u.id: u.text for u in record.uncertainties}
    note = texts["licence-statements"]
    assert len(note) < 1000 and "social media platforms" in note and "@ck37 and @pssachdeva" in note
    assert "declares CC BY 4.0 for the released dataset" in note
    assert "does not show that the original posters or the platforms have licensed every right they may keep" in note
    assert "is not complete rights clearance" in note and "unconfirmed" not in note
    assert entry.covers == [TRAIN_FILE] and entry.source_url is not None and REVISION in entry.source_url
    collected = [f.path for f in scope.files if f.role == "collect"]
    assert collected == [TRAIN_FILE]
    assert gate_files(record, scope, collected) == []  # the confirmed entry clears the gate for the collected file
    assert decide_route(record) == "hash_only"  # redistribution is not established, so no committed route


def test_published_counts_carry_unit_version_source_and_the_unchecked_mark(record: DatasetRecord) -> None:
    counts = record.counts or []
    assert {c.figure_id: c.value for c in counts} == PUBLISHED and len(counts) == len(PUBLISHED)
    for count in counts:
        assert count.unit and count.version and count.author_source, count.figure_id
        assert count.definition_status == "definition_unchecked", count.figure_id
    (rows,) = record.author_figures
    assert (rows.figure_id, rows.value, rows.definition_status) == ("source_rows", 135556, "checked")
    assert "num_examples 135556" in rows.author_source and "5468f6e" in rows.version
    assert next(u for u in record.uncertainties if u.id == NAME_GAP).item == NAME_GAP


def test_worker_route_basis_reasons_and_instructions(record: DatasetRecord) -> None:
    assert decide_route(record) == "hash_only"
    basis = record.worker_id_basis
    assert basis.licence_entry == "mhs-hf-repository" and basis.id_classification == "unknown"  # type: ignore[union-attr]
    assert basis.owner_approval is None and "unique ID for each annotator" in basis.author_source  # type: ignore[union-attr]
    assert record.human_reasons.state == "unconfirmed" and record.human_reasons.author_source
    assert record.timing == [] and record.annotators.reported_count is None
    assert record.instructions.kind == "reconstructed" and len(record.instructions.sources) == 4
    assert all(s.source and s.parts_taken for s in record.instructions.sources)


def test_missing_reasons_cover_the_all_missing_shared_fields_with_a_source(record: DatasetRecord) -> None:
    assert {m.field for m in record.missing_reasons} == {
        "task_type", "instructions_ref", "human_response", "label_type", "label_value", "reason", *TIMING_FIELDS,
    }
    assert all(m.reason and m.author_source for m in record.missing_reasons)
    assert {c for c in SHARED_COLUMNS} >= {m.field for m in record.missing_reasons}


def test_record_lists_the_open_questions(record: DatasetRecord) -> None:
    ids = {u.id for u in record.uncertainties}
    assert {"file-choice", "licence-statements", NAME_GAP, "annotator-count-differs", "comment-count-differs",
            "paper-title-and-version", "annotator-id-meaning", "row-grain", "annotator-columns-scope",
            "derived-columns", "target-columns-meaning", "target-group-values", "subgroup-counts", "column-list-source", "platform-codes",
            "no-annotation-time", "missing-codes", "annotator-visible-context", "sources-not-read"} <= ids
    texts = {u.id: u.text for u in record.uncertainties}
    assert "not a reproduction of what the annotators saw" in texts["annotator-visible-context"]
    assert "does not call the gap an error" in texts[NAME_GAP]
    assert "how the group-level target_ values" in texts["target-group-values"] and "derived false" in texts["target-group-values"]
    assert "no mention" not in texts["file-choice"] and "same data or that either is more accurate" in texts["file-choice"]
    mapping_text = MAPPING_PATH.read_text(encoding="utf-8")
    assert "No source states how the values of target_race" in mapping_text and "Read on 2026-11-25." in mapping_text
    assert all(u.acknowledged is None for u in record.uncertainties)


def test_documents_use_plain_wording_and_hold_no_synthetic_value() -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))
    assert "draft" not in text.lower() and "owner" not in text.replace("owner_approval", "").lower()
    values = [mx.ANNOTATOR_SENTINEL, *mx.ANNOTATORS, "syncomment01", mx.QUOTED_TEXT, "synscore_01"]
    assert not [v for v in values if v in text]


# ---------------------------------------------------------------- the fixture itself


def test_fixture_header_is_the_card_column_list() -> None:
    text = mx.files()[mx.FILE]
    first = text.split("\n", 1)[0]
    assert next(csv.reader([first])) == list(mx.HEADER) and "\r" not in text
    assert mx.HEADER[:2] == ("comment_id", "annotator_id") and len(mx.RESEARCH_COLUMNS) == 59
    assert all(len(r.cells()) == 143 for r in mx.RATINGS)


def test_fixture_research_cells_are_consistent_per_annotator_and_unique() -> None:
    by_annotator: dict[str, set[tuple[str, str]]] = {}
    for rating in mx.RATINGS:
        by_annotator.setdefault(rating.annotator, set()).update((c, rating.cell(c)) for c in mx.RESEARCH_COLUMNS)
    assert all(len(cells) == 59 for cells in by_annotator.values())
    values = [value for cells in by_annotator.values() for _, value in cells]
    assert len(set(values)) == len(values) == 3 * 59 and all(v.startswith(mx.ANNOTATOR_SENTINEL) for v in values)


# ---------------------------------------------------------------- loader output


def test_the_load_writes_exactly_the_expected_tables(loaded: Loaded) -> None:
    csv_names = {p.name for p in loaded.out.glob("*.csv")}
    assert set(TABLE_COLUMNS) <= csv_names and csv_names - set(TABLE_COLUMNS) == {ATTRIBUTES_NAME}
    for name, columns in TABLE_COLUMNS.items():
        assert loaded.table(name)[0] == columns, name
    assert json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))["key_only_shared_rows"] == ["main"]


def test_each_rating_gives_one_shared_table_row_with_keys_only(loaded: Loaded) -> None:
    shared = loaded.rows(SHARED)
    ratings = mx.all_ratings()
    assert [r["original_record_id"] for r in shared] == [f"{mx.FILE}#{n}" for n, _ in ratings]
    assert [r["worker_id"] for r in shared] == [r.annotator for _, r in ratings]
    assert [r["task_id"] for r in shared] == [r.comment for _, r in ratings]
    for row in shared:
        assert all(row[c] is None for c in SHARED_COLUMNS if c not in KEY_FIELDS), row  # label value included


def test_target_and_ordinal_labels_are_kept_apart_from_the_shared_table(loaded: Loaded) -> None:
    targets, ordinals = loaded.rows(TARGET_TABLE), loaded.rows(ORDINAL_TABLE)
    for target_row, ordinal_row, (_, rating) in zip(targets, ordinals, mx.all_ratings(), strict=True):
        assert {c: target_row[c] for c in mx.TARGETS} == {c: rating.cell(c) for c in mx.TARGETS}
        assert {c: ordinal_row[c] for c in mx.ORDINAL} == {c: rating.ordinal for c in mx.ORDINAL}
    assert not set(mx.TARGETS) & set(loaded.table(SHARED)[0]) and not set(mx.ORDINAL) & set(loaded.table(SHARED)[0])
    assert loaded.rows(TARGET_TABLE)[0]["target_race_asian"] == "True" and loaded.rows(TARGET_TABLE)[1]["target_race_asian"] == "False"


def test_derived_values_appear_only_in_the_derived_scores_table(loaded: Loaded) -> None:
    values = {r.cell(c) for r in mx.RATINGS for c in mx.DERIVED_LINKED}
    holders = {(name, column) for name, column, cell in output_cells(loaded) if cell in values}
    assert holders == {(DERIVED_TABLE, c) for c in mx.DERIVED_LINKED}
    assert all(r["label_value"] is None for r in loaded.rows(SHARED))


def test_the_comment_text_is_the_only_model_input(loaded: Loaded) -> None:
    rows = loaded.rows(INPUT_TABLE)
    assert [r["text"] for r in rows] == [r.text for _, r in mx.all_ratings()] and mx.QUOTED_TEXT in [r["text"] for r in rows]
    assert "text" not in loaded.table(COMMENT_TABLE)[0] and "text" not in loaded.table(DERIVED_TABLE)[0]


def test_no_research_only_value_or_column_reaches_any_output(loaded: Loaded) -> None:
    for name, text in texts_outside_research_file(loaded).items():
        assert mx.ANNOTATOR_SENTINEL not in text, name
    internal = {mx.internal_name(c) for c in mx.RESEARCH_COLUMNS}
    for name in TABLE_COLUMNS:
        assert not internal & set(loaded.table(name)[0]), name
    assert not {c for _, c, _ in output_cells(loaded)} & internal


def test_research_only_values_are_written_to_the_research_file_only(loaded: Loaded) -> None:
    text = (loaded.out / ATTRIBUTES_NAME).read_text(encoding="utf-8")
    for annotator in mx.ANNOTATORS:
        assert mx.research_marker("annotator_gender", annotator) in text
        assert mx.research_marker("annotator_severity", annotator) in text
    columns, rows = loaded.table(ATTRIBUTES_NAME)
    assert columns[:2] == ("dataset_id", "worker_id") and len(rows) == 3
    assert set(columns[2:]) == {mx.internal_name(c) for c in mx.RESEARCH_COLUMNS}


def test_the_annotator_id_is_the_worker_identity_in_the_shared_table_only(loaded: Loaded) -> None:
    holders = {(n, c) for n, c, cell in output_cells(loaded) if cell in mx.ANNOTATORS}
    assert holders == {(SHARED, "worker_id")}
    text = (loaded.out / "load_checks.json").read_text(encoding="utf-8")
    assert not [a for a in mx.ANNOTATORS if a in text]


def test_the_leak_scan_is_not_vacuous_a_mapped_annotator_score_would_show_the_marker(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    mapped = _swap_column(mapping, "annotator_severity", field_class="linked", target="linked.comment", internal_name="annotator_severity")
    leaky = load_into(tmp_path / "leaky", scope, mapped)
    assert mx.research_marker("annotator_severity", mx.ANNOT_1) in leaky.out.joinpath(COMMENT_TABLE).read_text(encoding="utf-8")


def test_the_load_is_deterministic(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, loaded: Loaded) -> None:
    again = load_into(tmp_path / "again", scope, mapping)
    for name in (*TABLE_COLUMNS, ATTRIBUTES_NAME, "load_checks.json"):
        assert (again.out / name).read_bytes() == (loaded.out / name).read_bytes(), name


# ---------------------------------------------------------------- catalogue


def _context(loaded: Loaded, processed: Path | None = None, record: DatasetRecord | None = None) -> StudyCheckContext:
    env = loaded.env
    committed = record or read_document(RECORD_PATH, DatasetRecord)
    return StudyCheckContext(env.dataset_id, committed, env.scope, env.pin, env.mapping,
                             env.paths.raw_dir(env.dataset_id), processed or loaded.out)


def _checked(record: DatasetRecord, rows: int) -> DatasetRecord:
    """The record with every published count marked checked and both table row counts set to ``rows``."""
    counts = [
        PublishedCount(**{**c.model_dump(), "definition_status": "checked",
                          "value": rows if c.figure_id in ("mhs_card_rows", "mhs_card_dataset_info_rows") else c.value})
        for c in record.counts or []
    ]
    return record.model_copy(update={"counts": counts})


def _acknowledged(record: DatasetRecord) -> DatasetRecord:
    others = [u for u in record.uncertainties if u.id != NAME_GAP]
    gap = Uncertainty(id=NAME_GAP, item=NAME_GAP, text="Synthetic acknowledged difference.",
                      acknowledged=Acknowledgement(on="2026-01-02", by="Synthetic Reviewer"))
    return record.model_copy(update={"uncertainties": [*others, gap]})


def test_catalogue_name_is_registered_once() -> None:
    assert [n for spec in build_catalogue() for n in spec.names] == [NAME_GAP] == ["mhs.count_gap"]
    assert duplicate_names(build_full_catalogue(mx.DATASET_ID)) == []
    assert NAME_GAP in [n for spec in build_full_catalogue(mx.DATASET_ID) for n in spec.names]


def test_count_gap_lists_every_published_value_and_is_not_verifiable_while_unchecked(loaded: Loaded) -> None:
    (result,) = check_count_gap(_context(loaded))
    assert result.status == "not_verifiable" and result.reason == UNCHECKED_REASON
    assert result.expected == PUBLISHED and result.observed == OBSERVED
    assert "error" not in (result.reason or "").lower()
    committed = read_document(RECORD_PATH, DatasetRecord)
    for count in committed.counts or []:
        assert any(count.figure_id in s and count.unit in s and count.version in s and count.author_source in s
                   for s in result.author_sources), count.figure_id
    assert len(result.author_sources) == len(PUBLISHED)


def test_count_gap_values_are_summary_values_for_the_evidence_summary(loaded: Loaded) -> None:
    (result,) = check_count_gap(_context(loaded))
    assert is_study_summary_value(result.expected, NAME_GAP, {}) and is_study_summary_value(result.observed, NAME_GAP, {})
    assert "published_counts" in result.details and len(result.details["published_counts"]) == len(PUBLISHED)  # type: ignore[index,arg-type]


def test_count_gap_compares_the_row_count_only_when_every_definition_is_checked(loaded: Loaded) -> None:
    committed = read_document(RECORD_PATH, DatasetRecord)
    (differs,) = check_count_gap(_context(loaded, record=_checked(committed, 135556)))
    assert differs.status == "fail" and differs.reason is None and differs.observed == OBSERVED
    (equal,) = check_count_gap(_context(loaded, record=_checked(committed, 6)))
    assert equal.status == "pass"
    (known,) = check_count_gap(_context(loaded, record=_acknowledged(_checked(committed, 135556))))
    assert known.status == "reported_difference"
    assert differs.expected["mhs_site_annotations"] == 50000  # type: ignore[index]  # listed, never compared


def test_count_gap_is_not_verifiable_when_a_required_value_or_the_table_is_missing(loaded: Loaded, tmp_path: Path) -> None:
    committed = read_document(RECORD_PATH, DatasetRecord)
    without_site = committed.model_copy(update={"counts": [c for c in committed.counts or [] if c.figure_id != "mhs_site_annotations"]})
    (missing,) = check_count_gap(_context(loaded, record=without_site))
    assert missing.status == "not_verifiable" and missing.reason == MISSING_FIGURE_REASON
    (none_recorded,) = check_count_gap(_context(loaded, record=committed.model_copy(update={"counts": None})))
    assert none_recorded.status == "not_verifiable" and none_recorded.expected == {}
    planted = tmp_path / "no_shared"
    shutil.copytree(loaded.out, planted)
    (planted / SHARED).unlink()
    path = planted / "load_checks.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["tables"] = [t for t in document["tables"] if t != SHARED]
    path.write_text(json.dumps(document), encoding="utf-8")
    (no_table,) = check_count_gap(_context(loaded, planted))
    assert no_table.status == "not_verifiable" and no_table.reason == NO_TABLE_REASON and no_table.observed is None


def test_the_full_catalogue_has_no_failure_on_the_fixture(loaded: Loaded, tmp_path: Path) -> None:
    # The committed source_rows figure (135,556) describes the real file, so the fixture run uses the fixture's own row count.
    committed = read_document(RECORD_PATH, DatasetRecord)
    fixture_rows = [f.model_copy(update={"value": 6}) for f in committed.author_figures]
    record = committed.model_copy(update={"author_figures": fixture_rows})
    results = run_catalogue(build_full_catalogue(mx.DATASET_ID), _context(loaded, record=record))
    assert {r.name: r.details for r in results if r.status == "fail"} == {}
    assert next(r for r in results if r.name == NAME_GAP).status == "not_verifiable"
    json_path, md_path = tmp_path / "report.json", tmp_path / "report.md"
    write_working_report(results, json_path, md_path)
    for path in (json_path, md_path):
        assert mx.ANNOTATOR_SENTINEL not in path.read_text(encoding="utf-8")
