"""CrowdSpeech (task 12.1): committed draft documents, synthetic fixture, loader output and catalogue.

No real data, no network and no audio. The committed Scope_Decision, Field_Mapping and Dataset_Record are read as
they are. The Scope_Decision used for loading is synthetic: it keeps the path, group, format and delimiter of every
collected file of the draft and its audio policy, and replaces only the licence entries with synthetic ones, so the
loader tests do not depend on the committed licence state.
The Dataset_Record used by the loader is synthetic; the checks run with the committed Dataset_Record. The
Synthetic_Fixture is ``tests/fixtures/study_crowdspeech.py``.

R8.4 and R8.5: every transcription becomes one Shared_Table row linked to its worker and its task, and the number
of Shared_Table rows equals the number of source transcriptions. A crowd record without a worker or task link, and
a reference without a task link, stops the load itself. The headerless ground-truth references are read through
the declared ``### Records`` layout into a task-grain table and never become Shared_Table rows.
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

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, duplicate_names, run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.crowdspeech import (
    NAME_AUDIO,
    NAME_COUNT,
    NAME_LINKS,
    NAME_REFS,
    NAME_TIME,
    NAME_WORKERS,
    build_catalogue,
    check_distinct_workers,
    check_no_annotation_time,
    check_no_audio,
    check_reference_links,
    check_row_count,
    check_transcription_links,
)
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, dumps_document, read_document
from annotation_autopsy.ingest.study.field_mapping import MappedColumn, StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.licence import decide_route, gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import check_pin_file
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table, write_table
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from tests.fixtures import study_crowdspeech as cx
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import COMMIT, Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "crowdspeech"
RECORD_PATH = FOLDER / "dataset_record.json"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
PIN_PATH = FOLDER / "pin_file.json"
ATTRIBUTES_NAME = "crowdspeech_attributes_research_only.csv"
SHARED = "shared_table.csv"
REFERENCE = "linked_reference_transcription.csv"
PROPOSED_COMMIT = "7a43b79ef02bd91790b9d499136e3b9697e1123d"
AUTHORS_WORDS = (
    "The Toloka crowdsourcing platform associates workers with unique identifiers and returns these identifiers to "
    "the requester. To further protect the data, we additionally encode each identifier with an integer that is "
    "eventually reported in our released datasets."
)
REPOSITORY_FILE_COUNT = 41  # blobs in the GitHub tree of the proposed commit (recursive listing, not truncated)
KEY_FIELDS = {"dataset_id", "dataset_version", "worker_id", "task_id", "human_response", "original_record_id",
              "original_field_names"}


@pytest.fixture(scope="module")
def record() -> DatasetRecord:
    return read_document(RECORD_PATH, DatasetRecord)


@pytest.fixture(scope="module")
def scope() -> ScopeDecision:
    return read_document(SCOPE_PATH, ScopeDecision)


@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(MAPPING_PATH)


def documents_text() -> str:
    return "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))


# ---------------------------------------------------------------- loading the fixture


@dataclass(frozen=True)
class Loaded:
    env: Env
    out: Path

    def rows(self, name: str = SHARED) -> list[dict[str, str | None]]:
        columns, rows = read_table(self.out / name)
        return [dict(zip(columns, row, strict=True)) for row in rows]

    def files(self) -> list[Path]:
        return sorted(p for p in self.out.rglob("*") if p.is_file())


CROWD_ONLY: frozenset[str] = frozenset({cx.GROUP})
ALL_GROUPS: frozenset[str] = frozenset({cx.GROUP, cx.GT_GROUP})


def synthetic_scope(draft: ScopeDecision, groups: frozenset[str] = ALL_GROUPS) -> ScopeDecision:
    files = [
        fx.scope_file_data(path=f.path, group=f.group, format=f.format, delimiter=f.delimiter)
        for f in draft.files
        if f.role == "collect" and f.group in groups
    ]
    return fx.scope_decision(files=files, audio_policy=draft.audio_policy)


def only_groups(mapping: StudyMapping, groups: frozenset[str]) -> StudyMapping:
    return StudyMapping(mapping.dataset_id, {g: m for g, m in mapping.groups.items() if g in groups}, mapping.linked_tables)


def build(root: Path, draft_scope: ScopeDecision, mapping: StudyMapping, texts: dict[str, str] | None = None,
          groups: frozenset[str] = ALL_GROUPS) -> Env:
    """Both groups by default. ``texts`` replaces single files of the fixture; every other file keeps its text."""
    paths = StudyPaths(root)
    mapping = only_groups(mapping, groups)
    entries = []
    default = {**cx.files(), **(cx.gt_files() if cx.GT_GROUP in groups else {})}
    for path, text in {**default, **(texts or {})}.items():
        body = text.encode("utf-8")
        target = paths.raw_dir(cx.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    record = fx.dataset_record(dataset_id=cx.DATASET_ID, timing=[])
    return Env(root, paths, mapping, record, synthetic_scope(draft_scope, groups), pin, cx.DATASET_ID)


def load_into(root: Path, scope: ScopeDecision, mapping: StudyMapping, texts: dict[str, str] | None = None,
              groups: frozenset[str] = ALL_GROUPS) -> Loaded:
    env = build(root, scope, mapping, texts, groups)
    out = root / "data" / "processed" / cx.DATASET_ID
    env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    return Loaded(env, out)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, scope: ScopeDecision, mapping: StudyMapping) -> Loaded:
    return load_into(tmp_path_factory.mktemp("crowdspeech"), scope, mapping)


def output_cells(loaded: Loaded) -> Iterator[tuple[str, str, str | None]]:
    for path in sorted(loaded.out.glob("*.csv")):
        columns, rows = read_table(path)
        for row in rows:
            for column, cell in zip(columns, row, strict=True):
                yield path.name, column, cell


def _swap_column(mapping: StudyMapping, source: str, **changes: object) -> StudyMapping:
    group = mapping.groups[cx.GROUP]
    columns = tuple(replace(c, **changes) if c.source_column == source else c for c in group.columns)
    return StudyMapping(mapping.dataset_id, {**mapping.groups, cx.GROUP: replace(group, columns=columns)}, mapping.linked_tables)


# ---------------------------------------------------------------- committed Scope_Decision


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    raw = SCOPE_PATH.read_bytes()
    assert raw == dumps_document(scope).encode("utf-8") and b"\r" not in raw


def test_scope_collects_the_five_crowd_files_and_the_five_ground_truth_files(scope: ScopeDecision) -> None:
    collected = [f for f in scope.files if f.role == "collect"]
    assert [f.path for f in collected] == [*cx.FILES_IN_ORDER, *cx.GT_FILES_IN_ORDER]
    assert all(f.format == "tsv" and f.delimiter is None and f.model_id is None for f in collected)
    crowd = [f for f in collected if f.group == cx.GROUP]
    reference = [f for f in collected if f.group == cx.GT_GROUP]
    assert [f.path for f in crowd] == list(cx.FILES_IN_ORDER) and [f.path for f in reference] == list(cx.GT_FILES_IN_ORDER)
    assert all(f.licence_entries == ["crowdspeech-crowd-tsv"] for f in crowd)
    assert all(f.licence_entries == ["crowdspeech-ground-truth"] for f in reference)
    assert scope.source_type == "github_repository" and scope.allowed_redirect_hosts == []


def test_scope_lists_every_repository_file_once_and_excludes_voxdiy(scope: ScopeDecision) -> None:
    paths = [f.path for f in scope.files]
    assert len(paths) == len(set(paths)) == REPOSITORY_FILE_COUNT
    excluded = [f for f in scope.files if f.role == "exclude"]
    assert all(f.reason and not f.licence_entries for f in excluded)
    assert {f.path for f in excluded if f.group == "excluded_voxdiy"} == {"data/vox-diy-ru-crowd.tsv", "data/vox-diy-ru-gt.txt"}
    assert not [f for f in excluded if f.path.endswith("-gt.txt") and f.path.startswith("data/crowdspeech-")]


def test_scope_states_that_audio_is_not_collected(scope: ScopeDecision) -> None:
    policy = scope.audio_policy or ""
    assert policy.startswith("Audio files are not collected")
    assert "never fetched, opened, decoded or sent" in policy and "A17" in policy
    assert not [f for f in scope.files if re.search(r"(?i)\.(mp3|wav|flac|ogg|opus|m4a)$", f.path)]


# ---------------------------------------------------------------- committed Field_Mapping


def columns_of(mapping: StudyMapping) -> dict[str, MappedColumn]:
    return {c.source_column: c for c in mapping.groups[cx.GROUP].columns}


def test_mapping_has_the_three_readme_columns_and_the_two_reference_positions(mapping: StudyMapping, scope: ScopeDecision) -> None:
    assert set(mapping.groups) == set(ALL_GROUPS) == {f.group for f in scope.files if f.role == "collect"}
    assert [c.source_column for c in mapping.groups[cx.GROUP].columns] == list(cx.HEADER)
    assert [c.source_column for c in mapping.groups[cx.GT_GROUP].columns] == list(cx.GT_COLUMNS)
    assert {n: t.grain for n, t in mapping.linked_tables.items()} == {"reference_transcription": "task"}


def test_the_reference_group_has_a_task_link_only_and_no_worker(mapping: StudyMapping) -> None:
    by = {c.source_column: c for c in mapping.groups[cx.GT_GROUP].columns}
    assert (by[cx.GT_AUDIO].field_class, by[cx.GT_AUDIO].target) == ("shared", "shared.task_id")
    assert (by[cx.GT_TEXT].field_class, by[cx.GT_TEXT].target) == ("linked", "linked.reference_transcription")
    assert not [c for c in by.values() if c.derived or c.missing_codes or c.marker]
    assert not [c for c in by.values() if c.target in ("shared.worker_id", "shared.human_response", "shared.label_value")]
    assert "Not an expert review, not a judgement about a worker" in by[cx.GT_TEXT].note
    assert "No normalised form replaces it" in by[cx.GT_TEXT].note


def test_mapping_routes_each_column_to_its_shared_field(mapping: StudyMapping) -> None:
    by = columns_of(mapping)
    assert {name: (c.field_class, c.target, c.derived) for name, c in by.items()} == {
        cx.AUDIO: ("shared", "shared.task_id", False),
        cx.TRANSCRIPTION: ("shared", "shared.human_response", False),
        cx.WORKER: ("shared", "shared.worker_id", False),
    }
    assert all(c.missing_codes == () and c.missing_code_source == "none documented" and c.marker == "" for c in by.values())
    assert not [c for c in by.values() if target_kind(c.target) in ("model_input", "research", "linked")]
    assert mapping.groups[cx.GROUP].shared_rows is None and mapping.groups[cx.GROUP].judgement_list is None


def test_mapping_records_the_checked_header_and_the_authors_words() -> None:
    text = MAPPING_PATH.read_text(encoding="utf-8")
    assert "Header checked." in text and "Order is not compared." in text and "Header not read." not in text
    assert AUTHORS_WORDS in text and "pseudonymous and not anonymous" in text
    assert "never fetched, opened, decoded or sent" in text
    assert "two tab-separated columns without header" in text and "Pending shared change." not in text
    assert text.count("### Records") == 2


def test_mapping_declares_the_records_rules_of_both_groups(mapping: StudyMapping) -> None:
    crowd, reference = mapping.groups[cx.GROUP].records, mapping.groups[cx.GT_GROUP].records
    assert crowd is not None and reference is not None
    assert (crowd.positions, crowd.required_links, crowd.header_source) == ((), ("task_id", "worker_id"), None)
    assert (reference.positions, reference.required_links) == (cx.GT_COLUMNS, ("task_id",))
    assert reference.header_source is not None and "without header" in reference.header_source.author_source
    assert all(r.links_source is not None and "Requirement 8.4" in r.links_source.author_source for r in (crowd, reference))


# ---------------------------------------------------------------- committed Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw


def test_record_revision_is_the_revision_of_the_approved_pin_file(record: DatasetRecord, scope: ScopeDecision) -> None:
    assert record.dataset_id == "crowdspeech" and record.revision == PROPOSED_COMMIT
    note = record.revision_note or ""
    assert note.startswith("Source revision: commit") and "not yet pinned" not in note
    assert "approved project Pin_File crowdspeech-v1, approved by the owner on 2026-11-25" in note
    assert "is not a dataset revision" in note and "computed_by_download" in note
    assert "2026-11-24" in note and "cross-checks only" in note
    assert record.release_date.value == "2021-06-08" and "publication_date" in record.release_date.source
    assert "Zenodo record 10.5281/zenodo.5574585" in record.release_date.source
    assert not re.search(r"\b[0-9a-f]{64}\b", documents_text())  # the SHA-256 values live in the Pin_File only
    pin = read_document(PIN_PATH, PinFile)
    assert (pin.status, pin.revision_kind, pin.revision, pin.pin_version) == ("approved", "commit", record.revision, "crowdspeech-v1")
    assert (pin.approval.by, pin.approval.date, pin.approval.approved_revision) == ("Manisha Nagda", "2026-11-25", record.revision)
    assert pin.approval.confirmed_query_urls == [] and pin.allowed_redirect_hosts == []
    assert [e.path for e in pin.entries] == [*cx.FILES_IN_ORDER, *cx.GT_FILES_IN_ORDER]
    assert all(e.sha256_label == "computed_by_download" and e.url_check == "no_query" for e in pin.entries)
    assert all(e.url.startswith(f"https://raw.githubusercontent.com/Toloka/CrowdSpeech/{record.revision}/") for e in pin.entries)
    assert check_pin_file(pin, scope) == []  # includes the Pin_Digest check (approved_pin_sha256)


def test_identifier_uncertainties_record_the_check_against_the_captured_bytes(record: DatasetRecord) -> None:
    texts = {u.id: u.text for u in record.uncertainties}
    for name in ("github-identifiers-crowd", "github-identifiers-ground-truth"):
        assert "Confirmed against the captured bytes on 2026-11-25" in texts[name]
        assert "recomputed in git's blob format equals the value above" in texts[name]
    for name in ("zenodo-identifiers-crowd", "zenodo-identifiers-ground-truth"):
        assert "the MD5 of each of the five captured files equals the value above" in texts[name]
    assert "raw.githubusercontent.com only, with 0 redirects" in texts["revision-route"]
    assert all(len(u.text) < 1000 for u in record.uncertainties)


def test_licence_entries_are_confirmed_and_the_gate_clears_every_file(record: DatasetRecord, scope: ScopeDecision) -> None:
    entries = {e.entry_id: e for e in record.licence_entries}
    assert set(entries) == {"crowdspeech-crowd-tsv", "crowdspeech-ground-truth"}
    assert entries["crowdspeech-crowd-tsv"].covers == list(cx.FILES_IN_ORDER)
    assert entries["crowdspeech-ground-truth"].covers == list(cx.GT_FILES_IN_ORDER)
    for entry in entries.values():
        assert entry.status == "confirmed" and is_complete_confirmed(entry)
        assert entry.permits_redistribution is None  # null: redistribution not established (licence-worker-transcriptions)
        assert (entry.recorded_by, entry.recorded_on, entry.checked_on) == ("Manisha Nagda", "2026-11-25", "2026-11-25")
        assert entry.licence_id == "CC-BY-4.0" and entry.source_url.endswith(f"{PROPOSED_COMMIT}/README.md")  # type: ignore[union-attr]
        attribution = entry.attribution or ""
        assert "Nikita Pavlichenko, Ivan Stelmakh and Dmitry Ustalov" in attribution and "arXiv:2107.01091" in attribution
        assert "according to the repository README" in attribution
        assert "copyright" not in attribution.lower() and "©" not in attribution and "YANDEX" not in attribution
    gt = entries["crowdspeech-ground-truth"].attribution or ""
    assert "LibriSpeech, created by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur" in gt
    assert "which the CrowdSpeech README states is used under the Creative Commons Attribution 4.0 license" in gt
    assert "LibriSpeech" not in (entries["crowdspeech-crowd-tsv"].attribution or "")
    texts = {u.id: u.text for u in record.uncertainties}
    assert {"licence-statements", "licence-data-file", "licence-code-and-citation", "licence-ground-truth-librispeech",
            "licence-worker-transcriptions", "title-variants"} <= set(texts)
    assert all("2026-11-25" in texts[name] for name in ("licence-statements", "licence-data-file"))
    assert "permits_redistribution stays null in both entries" in texts["licence-worker-transcriptions"]
    librispeech = texts["licence-ground-truth-librispeech"]
    assert "https://www.openslr.org/12/" in librispeech and "read on 2026-11-25" in librispeech
    assert "License: CC BY 4.0" in librispeech and "no source read says who holds the rights in the reference texts" in librispeech
    assert "https://www.openslr.org/12/" in texts["sources-not-read"] and "LibriSpeech's own licence page" not in texts["sources-not-read"]
    for name in ("licence-statements", "licence-ground-truth-librispeech"):
        assert texts[name].endswith("This confirmation is not rights clearance."), name
    assert all(len(u.text) < 1000 for u in record.uncertainties)
    assert gate_files(record, scope, [*cx.FILES_IN_ORDER, *cx.GT_FILES_IN_ORDER]) == []  # all ten files cleared
    assert decide_route(record) == "hash_only"


def test_gold_definition_describes_a_dataset_provided_librispeech_reference(record: DatasetRecord) -> None:
    gold = record.gold_definition
    assert gold is not None
    assert "dataset-provided reference transcriptions" in gold.text and "LibriSpeech" in gold.text
    assert "not an expert review" in gold.text and "not anyone's judgement about a worker" in gold.text
    assert "kept exactly as stored" in gold.text and "separate derived value and never replaces it" in gold.text
    assert "golden set questions" in gold.text  # a stated limit: the references were used to block workers
    assert "README.md" in gold.author_source and "Section 3" in gold.author_source
    assert len(gold.text) < 1000


def test_worker_id_basis_quotes_the_authors_and_keeps_the_hash_only_route(record: DatasetRecord) -> None:
    basis = record.worker_id_basis
    assert decide_route(record) == "hash_only"
    assert basis.route == "hash_only" and basis.owner_approval is None  # type: ignore[union-attr]
    assert AUTHORS_WORDS in basis.author_source and "Section 4.3" in basis.location  # type: ignore[union-attr]
    assert basis.licence_entry == "crowdspeech-crowd-tsv"  # type: ignore[union-attr]


def test_documents_never_call_the_ids_anonymous_or_unlinkable() -> None:
    text = documents_text().lower()
    assert all(text[max(0, m.start() - 4):m.start()] == "not " for m in re.finditer("anonymous", text))
    assert not re.search(r"cannot be linked|impossible to link|unlinkable|de-identified", text)


def test_exam_is_recorded_as_selection_context_only(record: DatasetRecord) -> None:
    texts = {u.id: u.text for u in record.uncertainties}
    exam = texts["exam-is-selection-context"]
    assert "40% or less" in exam and "not evidence that any released transcription is accurate" in exam
    assert "included in the final datasets" in exam
    assert any("not evidence that a released transcription is accurate" in label for label in record.required_output_labels)


def test_record_states_reasons_timing_instructions_and_missing_fields(record: DatasetRecord) -> None:
    assert record.human_reasons.state == "do_not_exist" and record.timing == []
    assert {m.field for m in record.missing_reasons} == {
        "task_type", "instructions_ref", "label_type", "label_value", "reason", *TIMING_FIELDS}
    (timing,) = [m for m in record.missing_reasons if m.field == "timing_value"]
    assert timing.reason.startswith("no annotation timing recorded")
    assert record.instructions.kind == "original" and "annotation/instructions.html" in (record.instructions.location or "")
    assert record.annotators.reported_count == 3994
    (figure,) = record.author_figures
    assert (figure.figure_id, figure.value, figure.definition_status) == ("crowdspeech_worker_count", 3994, "definition_unchecked")


def test_record_keeps_the_open_questions(record: DatasetRecord) -> None:
    ids = {u.id for u in record.uncertainties}
    assert {"revision-route", "header-not-read", "tsv-quoting", "transcription-post-processing", "worker-id-encoding",
            "technical-difficulty-submissions", "annotator-visible-context", "voxdiy-excluded", "ground-truth-files",
            "reference-join", "licence-statements", "row-counts", "github-identifiers-ground-truth",
            "zenodo-identifiers-ground-truth"} <= ids
    items = {u.item for u in record.uncertainties}
    assert "annotator_visible_context" in items
    assert all(len(u.text) < 1000 for u in record.uncertainties)


def test_project_documents_hold_no_synthetic_value() -> None:
    text = documents_text()
    values = [*(w.strip() for w in cx.WORKERS), *cx.AUDIO_REFS, cx.APOSTROPHE_TEXT, cx.QUOTE_INSIDE_TEXT, "synaudio/",
              "SYNTHETIC REFERENCE"]
    assert not [v for v in values if v in text]


# ---------------------------------------------------------------- the fixture itself


def test_fixture_files_use_the_readme_header_and_lf_line_ends() -> None:
    texts = cx.files()
    assert list(texts) == list(cx.FILES_IN_ORDER)
    for text in texts.values():
        assert text.split("\n", 1)[0].split("\t") == list(cx.HEADER) and "\r" not in text
    assert all(w.startswith("synworker") for w in cx.WORKERS)
    assert all(a.startswith("synaudio/") for a in cx.AUDIO_REFS)


def test_fixture_ground_truth_files_are_headerless_with_two_columns() -> None:
    texts = cx.gt_files()
    assert list(texts) == list(cx.GT_FILES_IN_ORDER)
    for path, text in texts.items():
        lines = text.split("\n")[:-1]
        assert lines and all(len(line.split("\t")) == 2 for line in lines) and "\r" not in text
        assert lines[0].split("\t")[0].startswith("synaudio/")  # the first line is data, not a header
        assert [line.split("\t")[0] for line in lines] == sorted({t.audio for t in cx.TRANSCRIPTIONS[path.replace("-gt.txt", "-crowd.tsv")]})


# ---------------------------------------------------------------- loader output


def test_the_load_writes_the_shared_table_and_the_reference_table(loaded: Loaded) -> None:
    csv_names = {p.name for p in loaded.out.glob("*.csv")}
    assert {SHARED, REFERENCE} <= csv_names and csv_names - {SHARED, REFERENCE} <= {ATTRIBUTES_NAME}
    if ATTRIBUTES_NAME in csv_names:
        assert read_table(loaded.out / ATTRIBUTES_NAME)[1] == []
    document = json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))
    assert "key_only_shared_rows" not in document
    assert document["records"] == {
        cx.GROUP: {"header_row": "present", "required_links": ["task_id", "worker_id"]},
        cx.GT_GROUP: {"header_row": "absent", "required_links": ["task_id"]},
    }
    counts = document["counts"]
    assert all(counts[f"source_rows.{p}"] == len(cx.REFERENCES[p]) for p in cx.GT_FILES_IN_ORDER)


def test_references_are_loaded_unchanged_as_task_rows_with_no_worker(loaded: Loaded) -> None:
    columns, data = read_table(loaded.out / REFERENCE)
    assert columns == ("dataset_id", "task_id", "reference_transcription")
    expected = [(r.audio, r.text) for p in cx.GT_FILES_IN_ORDER for r in cx.REFERENCES[p]]
    assert [(row[1], row[2]) for row in data] == expected  # upper case and comma kept: no normalisation
    assert all(row[0] == cx.DATASET_ID for row in data)
    shared_ids = [r["original_record_id"] for r in loaded.rows()]
    assert not [i for i in shared_ids if "-gt.txt" in str(i)]  # a reference is never a Shared_Table row


def test_the_shared_table_holds_crowd_transcriptions_only(loaded: Loaded) -> None:
    texts = {r["human_response"] for r in loaded.rows()}
    assert not [t for t in texts if t and t.startswith("SYNTHETIC REFERENCE")]


def _link_error(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, path: str, body: str) -> str:
    with pytest.raises(LoadError) as caught:
        load_into(tmp_path, scope, mapping, {path: body})
    assert not (tmp_path / "data" / "processed").exists()
    return str(caught.value)


@pytest.mark.parametrize(("label", "line", "message"), [
    ("empty worker", "synaudio/test-clean/0002.mp3\tsynthetic secret text one\t", "record 2: missing worker_id link"),
    ("blank worker", "synaudio/test-clean/0002.mp3\tsynthetic secret text two\t  ", "record 2: missing worker_id link"),
    ("empty task", "\tsynthetic secret text three\tsynworker01", "record 2: missing task_id link"),
    ("blank task", " \tsynthetic secret text four\tsynworker01", "record 2: missing task_id link"),
])
def test_a_crowd_record_without_a_worker_or_task_link_stops_the_load(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, label: str, line: str, message: str
) -> None:
    body = cx.files()[cx.TEST_CLEAN] + line + "\n"
    error = _link_error(tmp_path, scope, mapping, cx.TEST_CLEAN, body)
    assert error.startswith(f"{cx.TEST_CLEAN}: {message}"), label
    assert "synthetic secret" not in error and "synworker01" not in error  # no cell value in the message


def test_a_worker_id_na_counts_as_present(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    body = cx.files()[cx.TEST_CLEAN] + "synaudio/test-clean/0001.mp3\tsynthetic na worker\tNA\n"
    loaded = load_into(tmp_path, scope, mapping, {cx.TEST_CLEAN: body})
    assert [r["worker_id"] for r in loaded.rows() if r["original_record_id"] == f"{cx.TEST_CLEAN}#2"] == ["NA"]


def test_a_reference_without_a_task_link_stops_the_load(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    path = cx.GT_FILES_IN_ORDER[0]
    body = "\tSYNTHETIC REFERENCE SECRET\n" + cx.gt_files()[path]
    error = _link_error(tmp_path, scope, mapping, path, body)
    assert error.startswith(f"{path}: record 1: missing task_id link") and "SECRET" not in error


@pytest.mark.parametrize(("label", "body", "message"), [
    ("three fields", "synaudio/dev-clean/0001.mp3\tSYNTHETIC REFERENCE\textra\n", "has 3 fields, expected 2"),
    ("byte-order mark", "\ufeffsynaudio/dev-clean/0001.mp3\tSYNTHETIC REFERENCE\n", "starts with a byte-order mark"),
    ("empty file", "", "the file is empty"),
])
def test_a_malformed_reference_file_stops_the_load(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, label: str, body: str, message: str
) -> None:
    error = _link_error(tmp_path, scope, mapping, cx.GT_FILES_IN_ORDER[0], body)
    assert message in error, label


def test_the_crowd_group_alone_loads_without_a_reference_table(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    crowd = load_into(tmp_path, scope, mapping, groups=CROWD_ONLY)
    assert not (crowd.out / REFERENCE).exists()
    document = json.loads((crowd.out / "load_checks.json").read_text(encoding="utf-8"))
    assert list(document["records"]) == [cx.GROUP]


def test_shared_rows_equal_the_source_transcriptions_and_each_has_a_worker_key(loaded: Loaded) -> None:
    columns, data = read_shared_table(loaded.out / SHARED)
    rows = [dict(zip(columns, row, strict=True)) for row in data]
    source = cx.all_transcriptions()
    assert len(rows) == len(source) == 11  # R8.5
    assert all(r["worker_id"] is not None and r["worker_id"] != "" for r in rows)  # R8.5: non-missing Worker_Key
    assert [r["worker_id"] for r in rows] == [t.worker for _, _, t in source]  # R8.4: linked to the worker
    assert [r["task_id"] for r in rows] == [t.audio for _, _, t in source]  # R8.4: linked to the task
    assert [r["human_response"] for r in rows] == [t.text for _, _, t in source]
    assert [r["original_record_id"] for r in rows] == [f"{p}#{n}" for p, n, _ in source]
    for row in rows:
        assert row["dataset_id"] == cx.DATASET_ID and row["dataset_version"]
        assert json.loads(str(row["original_field_names"])) == {"human_response": cx.TRANSCRIPTION}
        assert all(row[c] is None for c in SHARED_COLUMNS if c not in KEY_FIELDS), row


def test_cells_are_kept_exactly(loaded: Loaded) -> None:
    by_text = {r["original_record_id"]: r for r in loaded.rows()}
    assert by_text[f"{cx.DEV_CLEAN}#5"]["human_response"] == ""  # an empty cell is an empty text, not a Missing_Value
    assert by_text[f"{cx.DEV_OTHER}#1"]["human_response"] == cx.QUOTE_INSIDE_TEXT
    assert by_text[f"{cx.DEV_OTHER}#2"]["worker_id"] == cx.W_SPACE  # trailing space kept
    assert by_text[f"{cx.DEV_CLEAN}#4"]["human_response"] == cx.APOSTROPHE_TEXT
    assert by_text[f"{cx.TEST_OTHER}#1"]["human_response"] == cx.UPPER_COMMA_TEXT


def test_worker_ids_and_audio_refs_appear_only_in_their_shared_columns(loaded: Loaded) -> None:
    assert {(n, c) for n, c, cell in output_cells(loaded) if cell in cx.WORKERS} == {(SHARED, "worker_id")}
    assert {(n, c) for n, c, cell in output_cells(loaded) if cell in cx.AUDIO_REFS} == {(SHARED, "task_id"), (REFERENCE, "task_id")}
    text = (loaded.out / "load_checks.json").read_text(encoding="utf-8")
    assert not [w for w in cx.WORKERS if w.strip() in text] and "synaudio/" not in text


def test_a_header_difference_stops_the_load_before_any_output(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    for label, header in (("missing worker column", cx.HEADER[:2]), ("renamed", (cx.AUDIO, cx.TRANSCRIPTION, "worker_id")),
                          ("byte-order mark", ("\ufeff" + cx.AUDIO, *cx.HEADER[1:]))):
        texts = {**cx.files(), cx.DEV_OTHER: cx.tsv_text(cx.TRANSCRIPTIONS[cx.DEV_OTHER], header)}
        root = tmp_path / label.replace(" ", "_")
        with pytest.raises(LoadError, match="header"):
            load_into(root, scope, mapping, texts)
        assert not (root / "data" / "processed").exists(), label


def test_a_file_without_a_header_row_stops_the_load(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    body = "".join(t.line() + "\n" for t in cx.TRANSCRIPTIONS[cx.DEV_CLEAN])
    with pytest.raises(LoadError, match="header"):
        load_into(tmp_path, scope, mapping, {**cx.files(), cx.DEV_CLEAN: body})
    assert not (tmp_path / "data" / "processed").exists()


def test_a_record_without_its_worker_field_stops_the_load(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    broken = cx.files()[cx.TEST_CLEAN] + "synaudio/test-clean/0002.mp3\tsynthetic no worker field\n"
    with pytest.raises(LoadError, match="has 2 fields, expected 3"):  # R8.4: the link cannot be established
        load_into(tmp_path, scope, mapping, {**cx.files(), cx.TEST_CLEAN: broken})
    assert not (tmp_path / "data" / "processed").exists()


def test_no_timing_value_is_loaded(loaded: Loaded) -> None:
    rows = loaded.rows()
    assert rows and all(r[c] is None for r in rows for c in TIMING_FIELDS)


# ---------------------------------------------------------------- catalogue


def _context(loaded: Loaded, processed: Path | None = None, mapping: StudyMapping | None = None,
             scope: ScopeDecision | None = None) -> StudyCheckContext:
    env = loaded.env
    committed = read_document(RECORD_PATH, DatasetRecord)
    return StudyCheckContext(env.dataset_id, committed, scope or env.scope, env.pin, mapping or env.mapping,
                             env.paths.raw_dir(env.dataset_id), processed or loaded.out)


def _planted(loaded: Loaded, tmp_path: Path, name: str, edit) -> Path:  # type: ignore[no-untyped-def]
    planted = tmp_path / name
    shutil.copytree(loaded.out, planted)
    columns, rows = read_table(planted / SHARED)
    write_table(planted / SHARED, columns, edit(list(rows)))
    return planted


def _set(row: tuple[str | None, ...], column: str, value: str | None) -> tuple[str | None, ...]:
    index = SHARED_COLUMNS.index(column)
    return (*row[:index], value, *row[index + 1:])


def _problems(result) -> list[str]:  # type: ignore[no-untyped-def]
    return list(result.details["problems"])


def test_catalogue_names_are_unique_and_registered() -> None:
    expected = [NAME_LINKS, NAME_COUNT, NAME_AUDIO, NAME_TIME, NAME_WORKERS, NAME_REFS]
    assert [n for spec in build_catalogue() for n in spec.names] == expected
    assert duplicate_names(build_full_catalogue(cx.DATASET_ID)) == []
    assert [n for spec in build_full_catalogue(cx.DATASET_ID) for n in spec.names][-6:] == expected


@pytest.mark.parametrize("check", [check_transcription_links, check_row_count, check_no_audio, check_no_annotation_time,
                                   check_reference_links])
def test_each_crowdspeech_check_passes_on_the_fixture(loaded: Loaded, check) -> None:  # type: ignore[no-untyped-def]
    (result,) = check(_context(loaded))
    assert result.status == "pass" and _problems(result) == [], result.details


def test_the_link_check_counts_tasks_and_empty_transcriptions(loaded: Loaded) -> None:
    (result,) = check_transcription_links(_context(loaded))
    assert result.details["counts"] == {  # type: ignore[index]
        "rows": 11, "empty_transcriptions": 1, "distinct_tasks": 6, "transcriptions_per_task_min": 1,
        "transcriptions_per_task_max": 3, "rows_repeating_a_task_worker_pair": 0,
        "rows_without_usable_worker_id": 0, "rows_without_task_id": 0, "rows_without_transcription": 0}


def test_the_reference_check_counts_matches_without_assuming_a_join(loaded: Loaded, tmp_path: Path) -> None:
    (result,) = check_reference_links(_context(loaded))
    assert result.status == "pass" and result.details["counts"] == {  # type: ignore[index]
        "references": 6, "references_without_task_id": 0, "references_matching_a_crowd_task": 6,
        "references_matching_no_crowd_task": 0, "repeated_reference_task_ids": 0, "crowd_tasks_without_reference": 0}
    planted = tmp_path / "unmatched"
    shutil.copytree(loaded.out, planted)
    columns, rows = read_table(planted / REFERENCE)
    edited = [(rows[0][0], "synaudio/other/0001.mp3", rows[0][2]), rows[1], *rows[1:]]
    write_table(planted / REFERENCE, columns, edited)
    (result,) = check_reference_links(_context(loaded, planted))
    counts = result.details["counts"]  # type: ignore[index]
    assert result.status == "pass"  # counted, not failed: no join is documented
    assert (counts["references_matching_no_crowd_task"], counts["repeated_reference_task_ids"],  # type: ignore[index]
            counts["crowd_tasks_without_reference"]) == (1, 1, 1)  # type: ignore[index]


def test_the_reference_check_fails_for_a_reference_without_a_task_id_or_with_a_worker(loaded: Loaded, tmp_path: Path) -> None:
    blank = tmp_path / "blank"
    shutil.copytree(loaded.out, blank)
    columns, rows = read_table(blank / REFERENCE)
    write_table(blank / REFERENCE, columns, [(rows[0][0], None, rows[0][2]), *rows[1:]])
    (result,) = check_reference_links(_context(loaded, blank))
    assert result.status == "fail" and _problems(result) == ["1 references have no task ID"]
    worker = tmp_path / "worker"
    shutil.copytree(loaded.out, worker)
    write_table(worker / REFERENCE, (*columns, "worker_id"), [(*row, "x") for row in rows])
    (result,) = check_reference_links(_context(loaded, worker))
    assert result.status == "fail" and any("worker_id column" in p for p in _problems(result))


def test_the_full_catalogue_has_no_failure_on_the_fixture(loaded: Loaded) -> None:
    results = run_catalogue(build_full_catalogue(cx.DATASET_ID), _context(loaded))
    assert {r.name: r.details for r in results if r.status == "fail"} == {}
    assert next(r for r in results if r.name == "missing.reason_recorded").status == "pass"


def test_the_link_check_fails_for_a_row_without_worker_task_or_transcription(loaded: Loaded, tmp_path: Path) -> None:
    cases = {"blank_worker": ("worker_id", " ", "no usable worker ID"), "missing_worker": ("worker_id", None, "no usable worker ID"),
             "missing_task": ("task_id", None, "no task ID"), "missing_text": ("human_response", None, "no transcription")}
    for name, (column, value, expected) in cases.items():
        folder = _planted(loaded, tmp_path, name, lambda rows, c=column, v=value: [_set(rows[0], c, v), *rows[1:]])
        (result,) = check_transcription_links(_context(loaded, folder))
        assert result.status == "fail" and _problems(result) == [f"{cx.DEV_CLEAN}#1: {expected}"], name


def test_the_link_check_fails_when_the_mapping_loses_a_link(loaded: Loaded, mapping: StudyMapping) -> None:
    unlinked = _swap_column(mapping, cx.WORKER, field_class="dropped", target="dropped", note="synthetic reason")
    (result,) = check_transcription_links(_context(loaded, mapping=unlinked))
    assert result.status == "fail" and any("group crowd: 0 columns with target shared.worker_id" in p for p in _problems(result))


def test_the_link_check_keeps_the_reference_path_separate(loaded: Loaded, mapping: StudyMapping) -> None:
    (result,) = check_transcription_links(_context(loaded, mapping=mapping))  # the committed mapping, both groups
    assert result.status == "pass", result.details
    group = mapping.groups[cx.GT_GROUP]
    worker = replace(group.columns[0], source_column="gt_worker", internal_name="gt_worker", target="shared.worker_id")
    with_worker = StudyMapping(mapping.dataset_id, {**mapping.groups, cx.GT_GROUP: replace(group, columns=(*group.columns, worker))},
                               mapping.linked_tables)
    (result,) = check_transcription_links(_context(loaded, mapping=with_worker))
    assert result.status == "fail" and any("group ground_truth: a reference group must map" in p for p in _problems(result))


def test_the_row_count_check_fails_when_a_transcription_is_lost(loaded: Loaded, tmp_path: Path) -> None:
    folder = _planted(loaded, tmp_path, "lost", lambda rows: rows[:-1])
    (result,) = check_row_count(_context(loaded, folder))
    assert result.status == "fail"
    assert f"{cx.TRAIN_CLEAN}: 1 Shared_Table rows for 2 source transcriptions" in _problems(result)
    assert "10 Shared_Table rows for 11 source transcriptions" in _problems(result)


def test_the_audio_check_fails_for_a_collected_audio_file_a_model_input_or_no_policy(
    loaded: Loaded, mapping: StudyMapping, scope: ScopeDecision
) -> None:
    audio_file = fx.scope_file_data(path="data/synthetic.mp3", group="audio", format="audio", delimiter=None)
    with_audio = fx.scope_decision(files=[*[f.model_dump() for f in scope.files], audio_file],
                                   audio_policy=scope.audio_policy)
    (result,) = check_no_audio(_context(loaded, scope=with_audio))
    assert result.status == "fail" and any("an audio file is collected" in p for p in _problems(result))
    as_input = _swap_column(mapping, cx.AUDIO, field_class="linked", target="model_input.audio")
    (result,) = check_no_audio(_context(loaded, mapping=as_input, scope=scope))
    assert result.status == "fail" and any("Model_Input" in p for p in _problems(result))
    (result,) = check_no_audio(_context(loaded, scope=scope.model_copy(update={"audio_policy": None})))
    assert result.status == "fail" and any("does not state" in p for p in _problems(result))


def test_the_time_check_fails_for_a_timing_entry_a_duration_target_or_a_filled_cell(
    loaded: Loaded, mapping: StudyMapping, tmp_path: Path
) -> None:
    (result,) = check_no_annotation_time(replace(_context(loaded), record=fx.dataset_record(dataset_id=cx.DATASET_ID)))
    assert result.status == "fail" and any("documents a timing field" in p for p in _problems(result))
    as_duration = _swap_column(mapping, cx.TRANSCRIPTION, target="shared.timing_value")
    (result,) = check_no_annotation_time(_context(loaded, mapping=as_duration))
    assert result.status == "fail" and any("duration field" in p for p in _problems(result))
    folder = _planted(loaded, tmp_path, "filled", lambda rows: [_set(r, "timing_value", "5") for r in rows])
    (result,) = check_no_annotation_time(_context(loaded, folder))
    assert result.status == "fail" and any("timing cells are filled" in p for p in _problems(result))


def test_the_worker_count_is_not_verifiable_while_the_figure_definition_is_unchecked(loaded: Loaded) -> None:
    (result,) = check_distinct_workers(_context(loaded))
    assert result.status == "not_verifiable" and result.observed == 6 and result.expected == 3994
    assert result.details == {"distinct_workers": 6}
    without = replace(_context(loaded), record=fx.dataset_record(dataset_id=cx.DATASET_ID))
    (result,) = check_distinct_workers(without)
    assert result.status == "not_verifiable" and result.expected is None and "No author-reported worker count" in (result.reason or "")


def test_check_details_hold_no_worker_id_transcription_or_audio_ref(loaded: Loaded) -> None:
    results = run_catalogue(build_catalogue(), _context(loaded))
    text = json.dumps([r.to_json() for r in results])
    assert not [w for w in cx.WORKERS if w.strip() in text]
    assert "synaudio/" not in text and "synthetic" not in text
