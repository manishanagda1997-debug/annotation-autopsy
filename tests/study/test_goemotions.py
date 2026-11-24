"""GoEmotions (task 14.1): committed draft documents, synthetic fixture, loader output and catalogue.

No real data, no network and no model call. The committed Scope_Decision, Field_Mapping and Dataset_Record are read
as they are. The Scope_Decision used for loading is synthetic: it keeps the path, group, format and delimiter of
every collected file of the draft and replaces only the licence entries. The Dataset_Record used by the loader is
synthetic. The checks run with the committed Dataset_Record. The Synthetic_Fixture is in
``tests/fixtures/study_goemotions.py``: invented comments, an invented author sentinel, invented rater IDs and
invented timestamps. The real files are not read, downloaded or loaded here.

Shared_Table rows (Dataset_Record uncertainty ``key-only-shared-rows``). The group ``main`` declares the
generic Key_Only_Shared_Rows opt-in, so each rating gives exactly one Shared_Table row with ``rater_id`` as the
worker ID, the comment ``id`` as the task ID and the flat-file record ID ``<file>#<1-based number>``. No emotion is
used as the label value. The 28 emotion columns, ``neutral`` included, are in the record-grain table
``emotion_labels`` and ``example_very_unclear`` in ``unclear_flag``, both joined to the Shared_Table by the record ID.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks.catalogue import (
    build_full_catalogue,
    duplicate_names,
    run_catalogue,
    write_working_report,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.goemotions import (
    NAME_AUTHOR,
    NAME_IDS,
    NAME_LABELS,
    NAME_PAIRS,
    NAME_TIME,
    build_catalogue,
    check_author_not_loaded,
    check_label_columns_separate,
    check_no_annotation_time,
    check_rater_comment_pairs_unique,
    check_record_ids,
)
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import DatasetRecord, ScopeDecision, dumps_document, read_document
from annotation_autopsy.ingest.study.field_mapping import SharedRows, StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.licence import decide_route, gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table, write_table
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from tests.fixtures import study_goemotions as gx
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import COMMIT, Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "goemotions"
RECORD_PATH = FOLDER / "dataset_record.json"
APPROVED_REVISION = "content-sha256:21bfbb2fee7d2d4a5b7796805e64964802586d2bbd24d2b3e6e49a11e4950e56"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
ATTRIBUTES_NAME = "goemotions_attributes_research_only.csv"
SHARED = "shared_table.csv"
README_SENTENCE = "Each row represents a single rater's annotation for a single example."
LABEL_VALUE_REASON = (
    "The rating is multi-label across 28 binary emotion columns. There is no single answer column, "
    "and all emotion labels are retained in the linked table."
)

COMMENT_TABLE = "linked_comment.csv"
EMOTION_TABLE = "linked_emotion_labels.csv"
UNCLEAR_TABLE = "linked_unclear_flag.csv"
INPUT_TABLE = "linked_model_input.csv"
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    SHARED: SHARED_COLUMNS,
    COMMENT_TABLE: ("dataset_id", "original_record_id", "subreddit", "link_id", "parent_id", "content_time"),
    EMOTION_TABLE: ("dataset_id", "original_record_id", *gx.LABEL_COLUMNS),
    UNCLEAR_TABLE: ("dataset_id", "original_record_id", "example_very_unclear"),
    INPUT_TABLE: ("dataset_id", "original_record_id", "text"),
}
RECORD_TABLES = (COMMENT_TABLE, EMOTION_TABLE, UNCLEAR_TABLE, INPUT_TABLE)
KEY_FIELDS = {"dataset_id", "dataset_version", "worker_id", "task_id", "original_record_id", "original_field_names"}

# Object metadata read from Google Cloud Storage on 2026-11-24 (metadata requests only). An independent copy of
# the audit values, so that the committed record is compared with a second source.
OBJECTS: dict[str, dict[str, str]] = {
    "goemotions_1.csv": {"size": "14174600", "generation": "1593104334878780", "md5": "iANWj5ErJXYwqmI6/WM80A==", "crc32c": "nAdq1w=="},
    "goemotions_2.csv": {"size": "14173154", "generation": "1593104334401872", "md5": "shblr+wi3xOYCfc38NGLZA==", "crc32c": "x1Ub/A=="},
    "goemotions_3.csv": {"size": "14395164", "generation": "1593104334999779", "md5": "t9lQh/eKVKeGCjXgJyBJ5Q==", "crc32c": "6lQ6Jg=="},
}
GOOD_IDS = [
    "goemotions_1.csv#1", "goemotions_1.csv#2", "goemotions_1.csv#3",
    "goemotions_2.csv#1", "goemotions_2.csv#2", "goemotions_3.csv#1", "goemotions_3.csv#2",
]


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

    def files(self) -> list[Path]:
        return sorted(p for p in self.out.rglob("*") if p.is_file())


def synthetic_scope(draft: ScopeDecision) -> ScopeDecision:
    files = [
        fx.scope_file_data(path=f.path, group=f.group, format=f.format, delimiter=f.delimiter)
        for f in draft.files
        if f.role == "collect"
    ]
    return fx.scope_decision(files=files)


def build(root: Path, draft_scope: ScopeDecision, mapping: StudyMapping) -> Env:
    paths = StudyPaths(root)
    entries = []
    for path, text in gx.files().items():
        body = text.encode("utf-8")
        target = paths.raw_dir(gx.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    record = fx.dataset_record(dataset_id=gx.DATASET_ID, timing=[])
    return Env(root, paths, mapping, record, synthetic_scope(draft_scope), pin, gx.DATASET_ID)


def load_into(root: Path, scope: ScopeDecision, mapping: StudyMapping) -> Loaded:
    env = build(root, scope, mapping)
    out = root / "data" / "processed" / gx.DATASET_ID
    env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    return Loaded(env, out)


def _swap_column(mapping: StudyMapping, source: str, **changes: object) -> StudyMapping:
    """The mapping with one column changed. ``replace`` keeps the group's Judgement list and Shared rows settings."""
    group = mapping.groups["main"]
    columns = tuple(replace(c, **changes) if c.source_column == source else c for c in group.columns)
    return StudyMapping(mapping.dataset_id, {"main": replace(group, columns=columns)}, mapping.linked_tables)


def _without_opt_in(mapping: StudyMapping) -> StudyMapping:
    group = mapping.groups["main"]
    return StudyMapping(mapping.dataset_id, {"main": replace(group, shared_rows=None)}, mapping.linked_tables)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, scope: ScopeDecision, mapping: StudyMapping) -> Loaded:
    """The committed mapping, as drafted."""
    return load_into(tmp_path_factory.mktemp("goemotions"), scope, mapping)


def output_cells(loaded: Loaded) -> Iterator[tuple[str, str, str | None]]:
    """(table file, column, cell) of every CSV the load wrote."""
    for path in sorted(loaded.out.glob("*.csv")):
        columns, rows = read_table(path)
        for row in rows:
            for column, cell in zip(columns, row, strict=True):
                yield path.name, column, cell


def all_text(loaded: Loaded) -> dict[str, str]:
    return {p.name: p.read_bytes().decode("utf-8") for p in loaded.files()}


# ---------------------------------------------------------------- committed Scope_Decision


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    raw = SCOPE_PATH.read_bytes()
    assert raw == dumps_document(scope).encode("utf-8") and b"\r" not in raw


def test_scope_collects_the_three_csv_files_in_order(scope: ScopeDecision) -> None:
    assert [(f.path, f.role) for f in scope.files] == [(p, "collect") for p in gx.FILES_IN_ORDER]
    assert all(f.format == "csv" and f.delimiter == "," and f.group == "main" for f in scope.files)
    assert all(f.licence_entries == ["goemotions-raw-csv"] and f.model_id is None for f in scope.files)
    assert scope.allowed_redirect_hosts == []


# ---------------------------------------------------------------- committed Field_Mapping


def columns_of(mapping: StudyMapping) -> dict[str, "object"]:
    return {c.source_column: c for c in mapping.groups["main"].columns}


def test_mapping_has_the_37_header_names_in_header_order(mapping: StudyMapping, scope: ScopeDecision) -> None:
    assert set(mapping.groups) == {"main"} == {f.group for f in scope.files}
    assert [c.source_column for c in mapping.groups["main"].columns] == list(gx.HEADER) and len(gx.HEADER) == 37


def test_mapping_routes_each_documented_meaning(mapping: StudyMapping) -> None:
    by = columns_of(mapping)
    assert (by["author"].field_class, by["author"].target) == ("dropped", "dropped") and by["author"].note.strip()  # type: ignore[attr-defined]
    assert by["rater_id"].target == "shared.worker_id" and by["rater_id"].field_class == "shared"  # type: ignore[attr-defined]
    assert by["id"].target == "shared.task_id"  # type: ignore[attr-defined]
    time = by["created_utc"]
    assert (time.target, time.internal_name, time.marker, time.field_class) == (  # type: ignore[attr-defined]
        "linked.comment", "content_time", "content_time", "linked")
    assert by["text"].target == "model_input.text"  # type: ignore[attr-defined]
    assert by["example_very_unclear"].target == "linked.unclear_flag"  # type: ignore[attr-defined]
    for name in gx.LABEL_COLUMNS:
        assert by[name].target == "linked.emotion_labels" and not by[name].derived, name  # type: ignore[attr-defined]


def test_mapping_opts_in_to_key_only_shared_rows_on_the_readme_sentence(mapping: StudyMapping) -> None:
    group = mapping.groups["main"]
    assert group.judgement_list is None
    assert isinstance(group.shared_rows, SharedRows)
    assert README_SENTENCE in group.shared_rows.author_source and "goemotions/README.md" in group.shared_rows.author_source
    assert "section Data Format" in group.shared_rows.location
    assert "ee4298226f21649f45c0d0427f7c0f3f682d2a20" in group.shared_rows.location
    shared_targets = sorted(c.target for c in group.columns if target_kind(c.target) == "shared")
    assert shared_targets == ["shared.task_id", "shared.worker_id"]  # no emotion is chosen as a substitute label


def test_the_rater_column_is_the_only_worker_identity_and_nothing_else_holds_it(mapping: StudyMapping) -> None:
    columns = mapping.groups["main"].columns
    assert [c.source_column for c in columns if c.target == "shared.worker_id"] == ["rater_id"]
    (rater,) = [c for c in columns if c.source_column == "rater_id"]
    assert rater.field_class == "shared" and not rater.derived and rater.marker == "" and rater.missing_codes == ()
    assert "The unique id of the annotator" in rater.note
    assert not [c for c in columns if c.field_class == "research_only"]


def test_mapping_has_no_timing_event_or_research_column(mapping: StudyMapping) -> None:
    columns = mapping.groups["main"].columns
    assert not [c for c in columns if c.target.partition(".")[2] in TIMING_FIELDS and target_kind(c.target) == "shared"]
    assert [c.source_column for c in columns if c.marker] == ["created_utc"]
    assert not [c for c in columns if c.field_class == "research_only"]
    assert not [c for c in columns if c.missing_codes]
    assert {t.grain for t in mapping.linked_tables.values()} == {"record"}
    assert set(mapping.linked_tables) == {"comment", "emotion_labels", "unclear_flag"}


def test_mapping_keeps_unclear_neutral_and_emotions_in_separate_places(mapping: StudyMapping) -> None:
    by = columns_of(mapping)
    assert by["example_very_unclear"].target != by["neutral"].target  # type: ignore[attr-defined]
    tables = {n: by[n].target for n in ("example_very_unclear", "neutral", "joy")}  # type: ignore[attr-defined]
    assert tables["neutral"] == tables["joy"] != tables["example_very_unclear"]
    assert "not reconciled" in by["example_very_unclear"].note  # type: ignore[attr-defined]
    assert "never inferred" in by["neutral"].note  # type: ignore[attr-defined]


def test_mapping_documents_the_record_id_convention_and_the_shared_rows() -> None:
    text = MAPPING_PATH.read_text(encoding="utf-8")
    assert "the Canonical_Path of the source file, a hash sign and the 1-based number of the data record" in text
    assert "goemotions_2.csv#1" in text and "header record not counted" in text
    assert "not assumed to be unique and is not the row ID" in text
    assert "The pair of id and rater_id is never used as the row ID" in text
    assert "### Shared rows" in text and "Open decision" not in text


# ---------------------------------------------------------------- committed Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw


def test_record_revision_is_the_approved_content_pinned_revision(record: DatasetRecord) -> None:
    assert record.dataset_id == "goemotions"
    assert record.revision == APPROVED_REVISION
    assert "revision-pending" not in {u.id for u in record.uncertainties}
    note = record.revision_note or ""
    assert "Revision kind: content_pinned" in note
    assert "snapshot captured by this project, not an official release or a version published by the dataset authors" in note
    assert "SHA-256 of each file is computed at capture in task 14.3" in note
    assert "not SHA-256 values" in note


def test_record_holds_the_object_identifiers_of_each_file_and_no_sha256(record: DatasetRecord) -> None:
    by_id = {u.id: u.text for u in record.uncertainties}
    for number, (path, values) in enumerate(OBJECTS.items(), start=1):
        text = by_id[f"object-identifiers-{number}"]
        assert text.startswith(path)
        assert f"Size {values['size']} bytes" in text and f"Generation {values['generation']}." in text
        assert f"MD5 (base64) {values['md5']}" in text and f"CRC32C (base64) {values['crc32c']}" in text
        assert "None of them is a SHA-256" in text and "computed at capture in task 14.3" in text
        assert "without downloading" in text
    documents = "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))
    documents = documents.replace(APPROVED_REVISION, "")  # the approved Revision is the only SHA-256 value the record holds
    assert not re.search(r"\b[0-9a-f]{64}\b", documents)  # no per-file SHA-256 value is copied into the record


def test_record_licence_entry_is_confirmed_without_rights_clearance(record: DatasetRecord) -> None:
    (entry,) = record.licence_entries
    assert entry.status == "confirmed" and entry.permits_redistribution is None  # null: redistribution not established
    assert (entry.recorded_by, entry.recorded_on) == ("Manisha Nagda", "2026-11-24")
    assert is_complete_confirmed(entry)
    assert set(entry.covers) == set(gx.FILES_IN_ORDER)
    assert entry.licence_id == "CC-BY-4.0" and entry.checked_on == "2026-11-24"
    assert entry.source_url.endswith("ee4298226f21649f45c0d0427f7c0f3f682d2a20/README.md")  # type: ignore[union-attr]
    assert "Dorottya Demszky" in entry.attribution and "Sujith Ravi" in entry.attribution  # type: ignore[operator]
    assert "copyright" not in entry.attribution.lower() and "Google" not in entry.attribution  # type: ignore[union-attr]
    texts = {u.id: u.text for u in record.uncertainties}
    conflict, coverage, rights = texts["licence-conflict"], texts["licence-coverage"], texts["reddit-comment-rights"]
    assert "All datasets in this repository are released under the CC BY 4.0 International license" in conflict
    assert "All source files in this repository are released under the Apache 2.0 license" in conflict
    assert "665545a340b14a447969b433a19a72c672c3ad83" in conflict and "2020-07-02" in conflict
    assert "license apache-2.0" in conflict and "The GitHub repository which houses this dataset has an Apache License 2.0" in conflict
    assert "unmodified Apache License 2.0" in conflict
    assert "not files of the repository" in coverage and "gresearch storage bucket" in coverage
    assert "no source says so" in coverage and "Coverage is not established" in coverage
    assert "Proposed licensor: Google LLC, a proposal" in coverage and "No source read names a licensor" in coverage
    assert ("Redistribution permission for the separately hosted files is not established because coverage of the storage-bucket files "
            "and the rights in the original Reddit comments remain unresolved.") in coverage
    assert "rights of the original comment authors" in rights and "does not resolve the licence entry" in rights
    for text in (conflict, coverage, rights):
        assert "Treatment in the entry:" in text and "This confirmation is not rights clearance." in text and len(text) < 1000
        assert "unconfirmed" not in text


def test_licence_gate_clears_every_file_but_redistribution_stays_unestablished(record: DatasetRecord, scope: ScopeDecision) -> None:
    assert gate_files(record, scope, list(gx.FILES_IN_ORDER)) == []
    assert record.licence_entries[0].permits_redistribution is None
    assert decide_route(record) == "hash_only"


def test_record_worker_route_timing_and_reasons(record: DatasetRecord) -> None:
    assert decide_route(record) == "hash_only"
    basis = record.worker_id_basis
    assert basis.licence_entry == "goemotions-raw-csv" and basis.id_classification == "unknown"  # type: ignore[union-attr]
    assert "The unique id of the annotator" in basis.author_source  # type: ignore[union-attr]
    assert record.timing == [] and record.human_reasons.state == "do_not_exist"
    assert {m.field for m in record.missing_reasons} == {
        "task_type", "instructions_ref", "human_response", "label_type", "label_value", "reason", *TIMING_FIELDS,
    }
    assert record.instructions.kind == "reconstructed" and record.annotators.reported_count is None
    assert "not a count of people" in record.annotators.description


def test_label_value_is_a_missing_field_with_the_owner_reason(record: DatasetRecord) -> None:
    (entry,) = [m for m in record.missing_reasons if m.field == "label_value"]
    assert entry.reason == LABEL_VALUE_REASON


def test_record_keeps_the_open_questions_and_does_not_reconcile_the_unclear_wording(record: DatasetRecord) -> None:
    ids = {u.id for u in record.uncertainties}
    assert {"no-annotation-id", "key-only-shared-rows", "rater-id-meaning", "created-utc-meaning", "unclear-wording-difference",
            "neutral-and-empty-rows", "emotion-value-meaning", "no-annotation-time", "header-schema"} <= ids
    texts = {u.id: u.text for u in record.uncertainties}
    assert "did not choose any emotion labels" in texts["unclear-wording-difference"]
    assert "could select no emotions" in texts["unclear-wording-difference"]
    assert "not reconciled" in texts["unclear-wording-difference"]
    assert "not assumed" in texts["no-annotation-id"] and "not used as the row ID" in texts["no-annotation-id"]
    assert "not read as Neutral" in texts["neutral-and-empty-rows"]
    assert "never as a duration, an annotation timestamp or a stratum" in texts["created-utc-meaning"]


def test_the_key_only_shared_rows_uncertainty_describes_the_opt_in(record: DatasetRecord) -> None:
    ids = [u.id for u in record.uncertainties]
    assert "key-only-shared-rows" in ids and "no-shared-table" not in ids
    text = {u.id: u.text for u in record.uncertainties}["key-only-shared-rows"]
    assert text.startswith("A rating has no single answer column")
    assert "The mapping uses the generic Key_Only_Shared_Rows opt-in for the group main" in text
    assert "owner" not in text.lower() and README_SENTENCE in text
    assert "rater_id as the worker ID, the comment id as the task ID and the flat-file record ID" in text
    assert "No emotion is used as the label value" in text
    assert "goemotions.rater_comment_pairs_unique" in text and "not known before tasks 14.6 and 14.7" in text
    assert "not_verifiable" not in text and "decides it before" not in text


def test_project_documents_hold_no_synthetic_value() -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))
    values = [gx.AUTHOR_SENTINEL, *gx.RATERS, *gx.CREATED.values(), gx.QUOTED_TEXT, "syn0001"]
    assert not [v for v in values if v in text]


# ---------------------------------------------------------------- the fixture itself


def test_fixture_header_is_the_verified_header_and_files_are_lf() -> None:
    texts = gx.files()
    assert list(texts) == list(gx.FILES_IN_ORDER)
    for text in texts.values():
        first = text.split("\n", 1)[0]
        assert first.split(",") == list(gx.HEADER) and "\r" not in text
    assert gx.EMBEDDED_LINE_BREAK in next(iter(gx.RATINGS[gx.FILE_2])).text  # a quoted cell holds a line break


# ---------------------------------------------------------------- loader output


def test_the_load_writes_exactly_the_expected_tables(loaded: Loaded) -> None:
    csv_names = {p.name for p in loaded.out.glob("*.csv")}
    assert set(TABLE_COLUMNS) <= csv_names
    for name, columns in TABLE_COLUMNS.items():
        assert loaded.table(name)[0] == columns, name
    extras = csv_names - set(TABLE_COLUMNS)
    assert extras <= {ATTRIBUTES_NAME}
    if ATTRIBUTES_NAME in extras:
        assert loaded.table(ATTRIBUTES_NAME)[1] == []  # no research-only column is mapped, so no attribute row
    assert json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))["key_only_shared_rows"] == ["main"]


def test_each_rating_gives_exactly_one_shared_table_row(loaded: Loaded) -> None:
    columns, data = read_shared_table(loaded.out / SHARED)
    shared = [dict(zip(columns, row, strict=True)) for row in data]
    ratings = gx.all_ratings()
    assert len(shared) == len(ratings) == 7
    assert [r["original_record_id"] for r in shared] == [f"{p}#{n}" for p, n, _ in ratings] == GOOD_IDS
    assert [r["worker_id"] for r in shared] == [r.rater for _, _, r in ratings]
    assert [r["task_id"] for r in shared] == [r.comment_id for _, _, r in ratings]
    for row in shared:
        assert row["dataset_id"] == gx.DATASET_ID and row["dataset_version"]
        assert row["original_field_names"] == "{}"
        assert all(row[c] is None for c in SHARED_COLUMNS if c not in KEY_FIELDS), row  # label value included
    pairs = [(r["task_id"], r["worker_id"]) for r in shared]
    assert all(f"{t}#" not in str(i) and str(w) not in str(i) for (t, w), i in zip(pairs, GOOD_IDS, strict=True))  # not id+rater_id


def test_the_emotion_table_holds_all_28_columns_joined_by_the_row_id(loaded: Loaded) -> None:
    shared_ids = [r["original_record_id"] for r in loaded.rows(SHARED)]
    emotions = loaded.rows(EMOTION_TABLE)
    assert [r["original_record_id"] for r in emotions] == shared_ids
    assert loaded.table(EMOTION_TABLE)[0][2:] == gx.LABEL_COLUMNS and len(gx.LABEL_COLUMNS) == 28 and gx.NEUTRAL in gx.LABEL_COLUMNS
    for row, (_, _, rating) in zip(emotions, gx.all_ratings(), strict=True):
        assert {n: row[n] for n in gx.LABEL_COLUMNS} == {n: "1" if n in rating.selected else "0" for n in gx.LABEL_COLUMNS}
    flags = loaded.rows(UNCLEAR_TABLE)
    assert [r["original_record_id"] for r in flags] == shared_ids
    assert [r["example_very_unclear"] for r in flags] == [r.unclear for _, _, r in gx.all_ratings()]


def test_synthetic_author_values_appear_in_no_output_file(loaded: Loaded, tmp_path: Path) -> None:
    authors = {r.author for ratings in gx.RATINGS.values() for r in ratings}
    assert len(authors) == 5 and all(a.startswith(gx.AUTHOR_SENTINEL) for a in authors)
    for name, text in all_text(loaded).items():
        assert gx.AUTHOR_SENTINEL not in text, name
        assert not [a for a in authors if a in text], name
    results = run_catalogue(build_full_catalogue(gx.DATASET_ID), _context(loaded))
    json_path, md_path = tmp_path / "report.json", tmp_path / "report.md"
    write_working_report(results, json_path, md_path)
    for path in (json_path, md_path):
        assert gx.AUTHOR_SENTINEL not in path.read_text(encoding="utf-8")


def test_the_author_scan_is_not_vacuous_a_mapped_author_would_show_the_sentinel(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    mapped = _swap_column(mapping, "author", field_class="linked", target="linked.comment", internal_name="author")
    leaky = load_into(tmp_path / "leaky", scope, mapped)
    assert gx.AUTHOR_SENTINEL in leaky.out.joinpath(COMMENT_TABLE).read_text(encoding="utf-8")
    assert "author" in leaky.table(COMMENT_TABLE)[0]
    (result,) = check_author_not_loaded(_context(leaky))
    assert result.status == "fail"


def test_author_is_not_loaded_into_any_table_or_plan(loaded: Loaded) -> None:
    for name in TABLE_COLUMNS:
        assert "author" not in loaded.table(name)[0], name
    document = json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))
    assert "author" not in json.dumps(document)
    assert "author" not in {c for _, c, _ in output_cells(loaded)}


def test_created_utc_appears_only_as_content_time_in_the_comment_table(loaded: Loaded) -> None:
    expected = [(f"{p}#{n}", r.created) for p, n, r in gx.all_ratings()]
    comment = loaded.rows(COMMENT_TABLE)
    assert [(r["original_record_id"], r["content_time"]) for r in comment] == expected
    holders = {(name, column) for name, column, cell in output_cells(loaded) if cell in gx.CREATED.values()}
    assert holders == {(COMMENT_TABLE, "content_time")}
    for name, text in all_text(loaded).items():
        assert "created_utc" not in text, name
        if name != COMMENT_TABLE:
            assert not [v for v in gx.CREATED.values() if v in text], name
    markers = json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))["markers"]
    assert markers == {"main.content_time": "content_time"}


def test_no_annotation_time_field_is_loaded(loaded: Loaded) -> None:
    time_like = re.compile(r"(?i)(time|duration|second|submitted|started|completed|_at$|_ms$)")
    allowed = {(COMMENT_TABLE, "content_time"), *((SHARED, c) for c in TIMING_FIELDS)}
    stray = {(n, c) for n, c, _ in output_cells(loaded) if time_like.search(c) and (n, c) not in allowed}
    assert stray == set()
    shared = loaded.rows(SHARED)
    assert shared and all(r[c] is None for r in shared for c in TIMING_FIELDS)  # the columns exist and are never filled


def test_rater_id_is_kept_as_the_worker_identity(loaded: Loaded) -> None:
    shared = loaded.rows(SHARED)
    assert [r["worker_id"] for r in shared] == [r.rater for _, _, r in gx.all_ratings()]
    holders = {(n, c) for n, c, cell in output_cells(loaded) if cell in gx.RATERS}
    assert holders == {(SHARED, "worker_id")}
    comments = {r.comment_id for _, _, r in gx.all_ratings()}
    assert {(n, c) for n, c, cell in output_cells(loaded) if cell in comments} == {(SHARED, "task_id")}
    text = (loaded.out / "load_checks.json").read_text(encoding="utf-8")
    assert not [r for r in gx.RATERS if r in text]


def test_the_comment_text_is_the_only_model_input_and_the_line_break_survives(loaded: Loaded) -> None:
    rows = loaded.rows(INPUT_TABLE)
    assert [r["text"] for r in rows] == [r.text for _, _, r in gx.all_ratings()]
    assert gx.EMBEDDED_LINE_BREAK in [r["text"] for r in rows]
    assert gx.QUOTED_TEXT in [r["text"] for r in rows]
    assert "text" not in loaded.table(EMOTION_TABLE)[0] and "text" not in loaded.table(COMMENT_TABLE)[0]


def test_emotion_labels_and_the_unclear_flag_stay_separate(loaded: Loaded) -> None:
    assert "example_very_unclear" not in loaded.table(EMOTION_TABLE)[0]
    assert not set(gx.LABEL_COLUMNS) & set(loaded.table(UNCLEAR_TABLE)[0])
    assert not set(gx.LABEL_COLUMNS) & set(loaded.table(SHARED)[0])
    assert all(r["label_value"] is None and r["human_response"] is None for r in loaded.rows(SHARED))


def test_unclear_is_never_neutral_and_an_empty_emotion_row_is_not_neutral(loaded: Loaded) -> None:
    emotions = {r["original_record_id"]: r for r in loaded.rows(EMOTION_TABLE)}
    flags = {r["original_record_id"]: r for r in loaded.rows(UNCLEAR_TABLE)}
    flagged = emotions[f"{gx.FILE_1}#3"]  # the rater marked the example very unclear and chose no emotion
    assert flags[f"{gx.FILE_1}#3"]["example_very_unclear"] == "1"
    assert all(flagged[n] == "0" for n in gx.LABEL_COLUMNS) and flagged["neutral"] == "0"
    neutral = emotions[f"{gx.FILE_2}#1"]  # the rater chose Neutral and did not mark the flag
    assert neutral["neutral"] == "1" and flags[f"{gx.FILE_2}#1"]["example_very_unclear"] == "0"
    empty = emotions[f"{gx.FILE_3}#2"]  # no emotion, no Neutral and no flag
    assert all(empty[n] == "0" for n in gx.LABEL_COLUMNS) and flags[f"{gx.FILE_3}#2"]["example_very_unclear"] == "0"


def test_without_the_opt_in_the_same_mapping_writes_no_shared_table(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    plain = load_into(tmp_path / "plain", scope, _without_opt_in(mapping))
    assert not (plain.out / SHARED).exists()
    assert "key_only_shared_rows" not in json.loads((plain.out / "load_checks.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- record IDs


def test_record_ids_are_file_hash_and_one_based_record_number(loaded: Loaded) -> None:
    assert [f"{path}#{number}" for path, number, _ in gx.all_ratings()] == GOOD_IDS
    for table in (SHARED, *RECORD_TABLES):
        assert [r["original_record_id"] for r in loaded.rows(table)] == GOOD_IDS, table


def test_record_ids_are_unique_and_carry_the_source_file(loaded: Loaded) -> None:
    ids = [str(r["original_record_id"]) for r in loaded.rows(SHARED)]
    assert len(set(ids)) == len(ids)
    assert [i.rpartition("#")[0] for i in ids] == [p for p, _, _ in gx.all_ratings()]
    assert {i.rpartition("#")[0] for i in ids} == set(gx.FILES_IN_ORDER)
    assert [int(i.rpartition("#")[2]) for i in ids] == [n for _, n, _ in gx.all_ratings()]
    task_ids = [r["task_id"] for r in loaded.rows(SHARED)]
    assert len(set(task_ids)) < len(task_ids)  # a comment has several ratings, so its id repeats while the row ID does not


def test_a_quoted_line_break_is_one_record_so_the_next_number_follows(loaded: Loaded) -> None:
    rows = {r["original_record_id"]: r for r in loaded.rows(INPUT_TABLE)}
    assert rows[f"{gx.FILE_2}#1"]["text"] == gx.EMBEDDED_LINE_BREAK
    assert rows[f"{gx.FILE_2}#2"]["text"] == "Synthetic comment four"
    assert f"{gx.FILE_2}#3" not in rows


def test_record_ids_are_deterministic(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, loaded: Loaded) -> None:
    again = load_into(tmp_path / "again", scope, mapping)
    for name in TABLE_COLUMNS:
        assert (again.out / name).read_bytes() == (loaded.out / name).read_bytes(), name
    assert (again.out / "load_checks.json").read_bytes() == (loaded.out / "load_checks.json").read_bytes()


# ---------------------------------------------------------------- catalogue


def _context(loaded: Loaded, processed: Path | None = None, mapping: StudyMapping | None = None) -> StudyCheckContext:
    env = loaded.env
    committed = read_document(RECORD_PATH, DatasetRecord)
    return StudyCheckContext(env.dataset_id, committed, env.scope, env.pin, mapping or env.mapping,
                             env.paths.raw_dir(env.dataset_id), processed or loaded.out)


def _planted(loaded: Loaded, tmp_path: Path, name: str = "processed") -> Path:
    planted = tmp_path / name
    shutil.copytree(loaded.out, planted)
    return planted


def _rewrite(path: Path, edit) -> None:  # type: ignore[no-untyped-def]
    columns, rows = read_table(path)
    new_columns, new_rows = edit(columns, rows)
    write_table(path, new_columns, new_rows)


def _problems(result) -> list[str]:  # type: ignore[no-untyped-def]
    return list(result.details["problems"])


def test_catalogue_names_are_unique_and_registered() -> None:
    expected = [NAME_AUTHOR, NAME_TIME, NAME_LABELS, NAME_IDS, NAME_PAIRS]
    assert [n for spec in build_catalogue() for n in spec.names] == expected
    assert duplicate_names(build_full_catalogue("goemotions")) == []
    assert [n for spec in build_full_catalogue("goemotions") for n in spec.names][-5:] == expected
    assert all(n.startswith("goemotions.") for n in expected)


@pytest.mark.parametrize("check", [check_author_not_loaded, check_no_annotation_time, check_label_columns_separate,
                                   check_record_ids, check_rater_comment_pairs_unique])
def test_each_goemotions_check_passes_on_the_fixture(loaded: Loaded, check) -> None:  # type: ignore[no-untyped-def]
    (result,) = check(_context(loaded))
    assert result.status == "pass" and result.observed == 0 and _problems(result) == [], result.details


def test_the_pair_check_counts_through_the_shared_table(loaded: Loaded) -> None:
    (result,) = check_rater_comment_pairs_unique(_context(loaded))
    assert result.status == "pass" and result.details["counts"] == {  # type: ignore[index]
        "rows": 7, "rows_with_usable_pair": 7, "rows_repeating_a_pair": 0, "distinct_comments": 5, "distinct_workers": 3}


def test_the_pair_check_fails_without_the_opt_in_or_without_a_shared_table(
    loaded: Loaded, mapping: StudyMapping, tmp_path: Path, scope: ScopeDecision
) -> None:
    (result,) = check_rater_comment_pairs_unique(_context(loaded, mapping=_without_opt_in(mapping)))
    assert result.status == "fail" and any("Shared rows opt-in" in p for p in _problems(result))
    plain = load_into(tmp_path / "plain", scope, _without_opt_in(mapping))
    (result,) = check_rater_comment_pairs_unique(_context(plain))
    assert result.status == "fail" and any("wrote no Shared_Table" in p for p in _problems(result))


def test_the_full_catalogue_has_no_failure_on_the_fixture(loaded: Loaded) -> None:
    results = run_catalogue(build_full_catalogue(gx.DATASET_ID), _context(loaded))
    assert {r.name: r.details for r in results if r.status == "fail"} == {}
    assert next(r for r in results if r.name == NAME_PAIRS).status == "pass"
    assert next(r for r in results if r.name == "missing.reason_recorded").status == "pass"


def test_author_check_fails_when_author_is_mapped_or_present_in_a_table(loaded: Loaded, mapping: StudyMapping, tmp_path: Path) -> None:
    mapped = _swap_column(mapping, "author", field_class="linked", target="linked.comment")
    (result,) = check_author_not_loaded(_context(loaded, mapping=mapped))
    assert result.status == "fail" and any("not dropped" in p for p in _problems(result))
    unexplained = _swap_column(mapping, "author", note=" ")
    (result,) = check_author_not_loaded(_context(loaded, mapping=unexplained))
    assert result.status == "fail" and any("without a reason" in p for p in _problems(result))
    planted = _planted(loaded, tmp_path)
    _rewrite(planted / COMMENT_TABLE, lambda c, r: ((*c, "author"), [(*row, "x") for row in r]))
    (result,) = check_author_not_loaded(_context(loaded, planted))
    assert result.status == "fail" and any("named 'author'" in p for p in _problems(result))


def test_time_check_fails_for_a_duration_target_a_stray_column_and_a_filled_cell(
    loaded: Loaded, mapping: StudyMapping, tmp_path: Path
) -> None:
    as_duration = _swap_column(mapping, "created_utc", field_class="shared", target=f"shared.{TIMING_FIELDS[0]}", marker="")
    (result,) = check_no_annotation_time(_context(loaded, mapping=as_duration))
    assert result.status == "fail" and any("duration field" in p for p in _problems(result))
    as_event = _swap_column(mapping, "created_utc", marker="event:submitted")
    (result,) = check_no_annotation_time(_context(loaded, mapping=as_event))
    assert result.status == "fail" and any("event marker" in p for p in _problems(result))
    stray = _planted(loaded, tmp_path, "stray")
    _rewrite(stray / UNCLEAR_TABLE, lambda c, r: ((*c, "created_utc"), [(*row, "1") for row in r]))
    (result,) = check_no_annotation_time(_context(loaded, stray))
    assert result.status == "fail" and any("named 'created_utc'" in p for p in _problems(result))
    filled = _planted(loaded, tmp_path, "filled")
    index = SHARED_COLUMNS.index(TIMING_FIELDS[0])
    _rewrite(filled / SHARED, lambda c, r: (c, [(*row[:index], "5", *row[index + 1:]) for row in r]))
    (result,) = check_no_annotation_time(_context(loaded, filled))
    assert result.status == "fail" and any("timing cells are filled" in p for p in _problems(result))


def test_time_check_fails_when_the_record_documents_a_timing_field(loaded: Loaded) -> None:
    context = _context(loaded)
    timing = fx.dataset_record(dataset_id=gx.DATASET_ID)  # the synthetic record has one timing entry
    (result,) = check_no_annotation_time(replace(context, record=timing))
    assert result.status == "fail" and any("documents a timing field" in p for p in _problems(result))


def test_label_check_fails_when_the_columns_are_merged_or_the_values_are_not_binary(
    loaded: Loaded, mapping: StudyMapping, tmp_path: Path
) -> None:
    merged = _swap_column(mapping, "example_very_unclear", target="linked.emotion_labels")
    (result,) = check_label_columns_separate(_context(loaded, mapping=merged))
    assert result.status == "fail" and any("mapped into the emotion table" in p for p in _problems(result))
    neutral_moved = _swap_column(mapping, "neutral", target="linked.unclear_flag")
    (result,) = check_label_columns_separate(_context(loaded, mapping=neutral_moved))
    assert result.status == "fail"
    bad = _planted(loaded, tmp_path, "bad")
    _rewrite(bad / EMOTION_TABLE, lambda c, r: (c, [(*row[:2], "2", *row[3:]) for row in r]))
    (result,) = check_label_columns_separate(_context(loaded, bad))
    assert result.status == "fail" and any("not 0 or 1" in p for p in _problems(result))
    wide = _planted(loaded, tmp_path, "wide")
    _rewrite(wide / UNCLEAR_TABLE, lambda c, r: (c, [(*row[:2], str(i)) for i, row in enumerate(r)]))
    (result,) = check_label_columns_separate(_context(loaded, wide))
    assert result.status == "fail" and any("distinct values" in p for p in _problems(result))
    collapsed = _planted(loaded, tmp_path, "collapsed")
    index = SHARED_COLUMNS.index("label_value")
    _rewrite(collapsed / SHARED, lambda c, r: (c, [(*row[:index], "joy", *row[index + 1:]) for row in r]))
    (result,) = check_label_columns_separate(_context(loaded, collapsed))
    assert result.status == "fail" and any("collapse" in p for p in _problems(result))


def test_label_check_counts_empty_emotion_rows_without_calling_them_neutral(loaded: Loaded) -> None:
    (result,) = check_label_columns_separate(_context(loaded))
    counts = result.details["counts"]  # type: ignore[index]
    assert counts["rows_with_all_emotion_cells_zero"] == 2  # type: ignore[index]  # the flagged rating and the empty rating
    assert counts["emotion_columns"] == 28 and counts["unclear_distinct_values"] == 2  # type: ignore[index]


def test_record_id_check_fails_for_a_repeat_a_gap_a_wrong_file_and_a_table_mismatch(loaded: Loaded, tmp_path: Path) -> None:
    index = SHARED_COLUMNS.index("original_record_id")

    def set_ids(values: list[str]):  # type: ignore[no-untyped-def]
        return lambda c, r: (c, [(*row[:index], v, *row[index + 1:]) for row, v in zip(r, values, strict=True)])
    cases = {
        "repeat": ([*GOOD_IDS[:-1], GOOD_IDS[0]], "more than once"),
        "gap": ([*GOOD_IDS[:4], f"{gx.FILE_2}#3", *GOOD_IDS[5:]], "does not follow"),
        "wrong file": ([*GOOD_IDS[:-1], "other.csv#2"], "does not collect"),
        "zero based": ([f"{gx.FILE_1}#0", *GOOD_IDS[1:]], "'<canonical path>#<number>'"),
        "file order": ([*GOOD_IDS[3:5], *GOOD_IDS[:3], *GOOD_IDS[5:]], "different order"),
    }
    for label, (values, expected) in cases.items():
        folder = _planted(loaded, tmp_path, label.replace(" ", "_"))
        _rewrite(folder / SHARED, set_ids(values))
        (result,) = check_record_ids(_context(loaded, folder))
        assert result.status == "fail" and any(expected in p for p in _problems(result)), label
    for table, name in ((COMMENT_TABLE, "mismatch_comment"), (EMOTION_TABLE, "mismatch_emotions")):
        folder = _planted(loaded, tmp_path, name)
        _rewrite(folder / table, lambda c, r: (c, list(reversed(r))))
        (result,) = check_record_ids(_context(loaded, folder))
        assert result.status == "fail" and any("same order" in p for p in _problems(result)), name


def test_pair_check_fails_when_a_comment_and_rater_pair_repeats(loaded: Loaded, tmp_path: Path) -> None:
    planted = _planted(loaded, tmp_path)
    task, worker = SHARED_COLUMNS.index("task_id"), SHARED_COLUMNS.index("worker_id")

    def repeat_first(columns, rows):  # type: ignore[no-untyped-def]
        first = rows[0]
        edited = [*rows]
        edited[1] = (*rows[1][:worker], first[worker], *rows[1][worker + 1:])
        edited[1] = (*edited[1][:task], first[task], *edited[1][task + 1:])
        return columns, edited
    _rewrite(planted / SHARED, repeat_first)
    (result,) = check_rater_comment_pairs_unique(_context(loaded, planted))
    assert result.status == "fail" and result.details["counts"]["rows_repeating_a_pair"] == 1  # type: ignore[index]
