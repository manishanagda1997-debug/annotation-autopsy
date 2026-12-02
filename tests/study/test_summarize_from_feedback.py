"""Summarize from Feedback (task 15.1): committed draft documents, synthetic fixture, loader output and catalogue.

No real data, no network and no model call. The dataset is recorded but not collected: its 19 in-scope source
files are listed in the Scope_Decision and none is downloaded. The committed Scope_Decision, Field_Mapping and
Dataset_Record are read as they are. The Scope_Decision used for loading is synthetic: it keeps the path, group,
format, delimiter and licence entries of two in-scope source files and points them at fixture text. The Dataset_Record
used by the loader is synthetic; the checks run with the committed Dataset_Record. The Synthetic_Fixture is in
``tests/fixtures/study_summarize_from_feedback.py``: invented posts, summaries, notes, policy names and worker IDs.

What these tests pin (Dataset_Record uncertainties): the Shared_Table task ID is a Missing_Value and is not derived
from the nested post ID (``task-id-is-nested``), no column is mapped to ``shared.reason`` and ``human_reasons`` is
unconfirmed (``notes-are-interpretations``), no column is a Model_Input, no missing code is recorded, both licence
entries are confirmed with the checked date 2026-12-02, and four comparison files are excluded
(``excluded-comparison-files``).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, duplicate_names, run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.summarize_from_feedback import (
    NAME_LICENCES,
    build_catalogue,
    check_two_licences_recorded,
    names_both_licences,
)
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, dumps_document, read_document
from annotation_autopsy.ingest.study.pinning import pin_digest
from annotation_autopsy.ingest.study.loader import content_task_id
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, TaskIdRule, read_study_mapping
from annotation_autopsy.ingest.study.licence import decide_route, gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from tests.fixtures import study_summarize_from_feedback as sx
from tests.fixtures import study_synthetic as fx
from tests.study.test_dataset_records import check_record_file
from tests.support.study_loader_env import COMMIT, Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "summarize_from_feedback"
RECORD_PATH = FOLDER / "dataset_record.json"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
ATTRIBUTES_NAME = "summarize_from_feedback_attributes_research_only.csv"
COMPARISON_ENTRY = "summarize-comparison-files"
CODE_ENTRY = "summarize-code-repository"
LICENCE_URL = "https://raw.githubusercontent.com/openai/summarize-from-feedback/700967448d10004279f138666442bf1497d0e705/LICENSE"
TLDR_URL = "https://zenodo.org/record/1168855"
IN_SCOPE = tuple(f"comparisons/batch{n}.json" for n in (*range(3, 21), 22))
EXCLUDED = ("comparisons/batch0_cnndm.json", "comparisons/cnndm0.json", "comparisons/cnndm2.json",
            "comparisons/edit_b2_eval_test.json", "README.md", "axis_evals")

SHARED = "shared_table.csv"
POST_TABLE = "linked_post.csv"
PAIR_TABLE = "linked_summary_pair.csv"
COMPARISON_TABLE = "linked_comparison.csv"
TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    SHARED: SHARED_COLUMNS,
    POST_TABLE: ("dataset_id", "original_record_id", "info"),
    PAIR_TABLE: ("dataset_id", "original_record_id", "summaries"),
    COMPARISON_TABLE: ("dataset_id", "original_record_id", "batch", "author_split", "extra"),
}
FILLED = {"dataset_id", "dataset_version", "worker_id", "task_id", "label_value", "original_record_id",
          "original_field_names"}
ALL_MISSING = {"task_type", "instructions_ref", "human_response", "label_type", "reason", *TIMING_FIELDS}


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

    def texts(self) -> dict[str, str]:
        return {p.name: p.read_bytes().decode("utf-8") for p in sorted(self.out.rglob("*")) if p.is_file()}


def synthetic_scope(draft: ScopeDecision) -> ScopeDecision:
    """The fixture files only, with the draft's group, format, delimiter and licence entries."""
    by_path = {f.path: f for f in draft.files}
    files = [
        fx.scope_file_data(path=p, group=by_path[p].group, format=by_path[p].format, delimiter=by_path[p].delimiter,
                           licence_entries=list(by_path[p].licence_entries))
        for p in sx.FILES_IN_ORDER
    ]
    return fx.scope_decision(files=files)


def build(root: Path, draft_scope: ScopeDecision, mapping: StudyMapping, texts: dict[str, str] | None = None) -> Env:
    paths = StudyPaths(root)
    entries = []
    for path, text in (texts or sx.files()).items():
        body = text.encode("utf-8")
        target = paths.raw_dir(sx.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    record = fx.dataset_record(dataset_id=sx.DATASET_ID, timing=[])
    return Env(root, paths, mapping, record, synthetic_scope(draft_scope), pin, sx.DATASET_ID)


def load_into(root: Path, scope: ScopeDecision, mapping: StudyMapping, texts: dict[str, str] | None = None) -> Loaded:
    env = build(root, scope, mapping, texts)
    out = root / "data" / "processed" / sx.DATASET_ID
    env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    return Loaded(env, out)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, scope: ScopeDecision, mapping: StudyMapping) -> Loaded:
    return load_into(tmp_path_factory.mktemp("summarize"), scope, mapping)


def _context(loaded: Loaded, record: DatasetRecord | None = None, scope: ScopeDecision | None = None) -> StudyCheckContext:
    env = loaded.env
    committed = record or read_document(RECORD_PATH, DatasetRecord)
    return StudyCheckContext(env.dataset_id, committed, scope or env.scope, env.pin, env.mapping,
                             env.paths.raw_dir(env.dataset_id), loaded.out)


def _problems(result) -> list[str]:  # type: ignore[no-untyped-def]
    return list(result.details["problems"])


# ---------------------------------------------------------------- committed Scope_Decision


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    raw = SCOPE_PATH.read_bytes()
    assert raw == dumps_document(scope).encode("utf-8") and b"\r" not in raw


def test_scope_lists_the_19_in_scope_source_files_as_jsonl(scope: ScopeDecision) -> None:
    assert scope.source_type == "openai_blob" and scope.allowed_redirect_hosts == []
    in_scope = [f for f in scope.files if f.role == "collect"]
    assert tuple(f.path for f in in_scope) == IN_SCOPE and len(IN_SCOPE) == 19
    assert all(f.format == "jsonl" and f.delimiter is None and f.group == "comparisons" for f in in_scope)
    assert all(f.licence_entries == [COMPARISON_ENTRY] and f.model_id is None for f in in_scope)
    assert set(sx.FILES_IN_ORDER) <= set(IN_SCOPE)


def test_the_pin_file_is_approved_as_a_content_snapshot(record: DatasetRecord, scope: ScopeDecision) -> None:
    pin = read_document(FOLDER / "pin_file.json", PinFile)
    assert pin.status == "approved" and pin.revision_kind == "content_pinned" and pin.revision == record.revision
    assert pin.pin_version == "summarize-v1" and pin.scope_version == scope.scope_version
    assert tuple(e.path for e in pin.entries) == IN_SCOPE
    assert pin.approval.approved_revision == pin.revision and pin.approval.by == "Manisha Nagda"
    assert pin.approval.approved_pin_sha256 == pin_digest(pin)


def test_scope_excludes_the_other_files_with_a_reason(scope: ScopeDecision) -> None:
    excluded = [f for f in scope.files if f.role == "exclude"]
    assert tuple(f.path for f in excluded) == EXCLUDED
    assert all(f.reason and f.licence_entries == [] for f in excluded)
    assert all("No source read describes" in (f.reason or "") for f in excluded[:4])


# ---------------------------------------------------------------- committed Field_Mapping


def test_mapping_has_the_seven_readme_keys_in_order(mapping: StudyMapping) -> None:
    assert set(mapping.groups) == {"comparisons"}
    assert tuple(c.source_column for c in mapping.groups["comparisons"].columns) == sx.KEYS


def test_mapping_routes_worker_and_choice_and_keeps_the_rest_linked(mapping: StudyMapping) -> None:
    by = {c.source_column: c for c in mapping.groups["comparisons"].columns}
    assert (by["worker"].target, by["worker"].field_class) == ("shared.worker_id", "shared")
    assert (by["choice"].target, by["choice"].field_class) == ("shared.label_value", "shared")
    assert {n: by[n].target for n in ("info", "summaries", "batch", "split", "extra")} == {
        "info": "linked.post", "summaries": "linked.summary_pair", "batch": "linked.comparison",
        "split": "linked.comparison", "extra": "linked.comparison"}
    assert by["split"].internal_name == "author_split"


def test_mapping_has_no_reason_model_input_timing_or_research_column(mapping: StudyMapping) -> None:
    columns = mapping.groups["comparisons"].columns
    targets = [c.target for c in columns]
    assert "shared.reason" not in targets and "shared.task_id" not in targets
    assert not [t for t in targets if target_kind(t) == "model_input"]
    assert not [t for t in targets if t.partition(".")[2] in TIMING_FIELDS]
    assert not [c for c in columns if c.field_class in ("research_only", "dropped") or c.derived or c.marker]
    assert all(c.missing_codes == () and c.missing_code_source == "none documented" for c in columns)
    group = mapping.groups["comparisons"]
    assert group.judgement_list is None and group.shared_rows is None and group.records is None
    assert group.task_id_rule == TaskIdRule("content_hash", ("info.id", "info.post", "summaries[0].text", "summaries[1].text"))
    assert {name: t.grain for name, t in mapping.linked_tables.items()} == {
        "post": "record", "summary_pair": "record", "comparison": "record"}


def test_mapping_says_the_notes_are_not_reasons(mapping: StudyMapping) -> None:
    by = {c.source_column: c for c in mapping.groups["comparisons"].columns}
    assert "naive interpretation" in by["summaries"].note and "not a reason" in by["summaries"].note
    assert "Whether the notes are Human_Reasons is unconfirmed" in MAPPING_PATH.read_text(encoding="utf-8")


def test_mapping_states_the_status_and_the_task_id_rule() -> None:
    text = MAPPING_PATH.read_text(encoding="utf-8")
    assert "pinned in the Pin_File summarize-v1 and downloaded. Tasks 15.6 to 15.12 are open." in text
    assert "The task ID is the Content_Task_ID" in text and "Repeated judgements of the same item share one task ID" in text
    assert "The same two summaries shown in the other order are another item" in text
    lowered = text.lower()
    assert "collected files" not in lowered and "downloaded files" not in lowered
    assert "draft" not in lowered and "owner" not in lowered and "open decision" not in lowered


# ---------------------------------------------------------------- committed Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw


def test_record_passes_the_dataset_record_harness() -> None:
    assert check_record_file(RECORD_PATH) == []


def test_record_revision_is_the_approved_content_snapshot(record: DatasetRecord) -> None:
    assert record.dataset_id == "summarize_from_feedback"
    assert re.fullmatch(r"content-sha256:[0-9a-f]{64}", record.revision)
    assert "revision-set" in {u.id for u in record.uncertainties}
    note = record.revision_note or ""
    assert "Revision kind: content_pinned" in note
    assert "snapshot captured by this project, not an official release or a version published by the dataset authors" in note
    assert "no commit hash, Hugging Face revision or Zenodo DOI identifies these files" in note
    assert "as approved in the Pin_File summarize-v1" in note


def test_record_holds_two_separate_confirmed_licence_entries(record: DatasetRecord, scope: ScopeDecision) -> None:
    by_id = {e.entry_id: e for e in record.licence_entries}
    assert set(by_id) == {CODE_ENTRY, COMPARISON_ENTRY}
    assert all(e.status == "confirmed" and is_complete_confirmed(e) for e in by_id.values())
    assert all(e.permits_redistribution is None for e in by_id.values())
    code, comparisons = by_id[CODE_ENTRY], by_id[COMPARISON_ENTRY]
    assert all(str(e.checked_on) == "2026-12-02" and e.recorded_by == "Manisha Nagda" for e in by_id.values())
    assert not set(code.covers) & set(IN_SCOPE) and code.source_url == LICENCE_URL
    assert tuple(comparisons.covers) == IN_SCOPE
    assert "Modified-MIT" in comparisons.licence_id and "TL;DR" in comparisons.licence_id
    assert comparisons.source_url == LICENCE_URL and TLDR_URL in (comparisons.attribution or "")
    assert names_both_licences(comparisons) and not names_both_licences(code)


def test_licence_gate_clears_every_in_scope_source_file(record: DatasetRecord, scope: ScopeDecision) -> None:
    assert gate_files(record, scope, list(IN_SCOPE)) == []


def test_record_worker_route_reasons_and_missing_fields(record: DatasetRecord) -> None:
    assert decide_route(record) == "hash_only"
    basis = record.worker_id_basis
    assert basis.route == "hash_only" and basis.id_classification == "unknown"  # type: ignore[union-attr]
    assert basis.licence_entry == COMPARISON_ENTRY and basis.owner_approval is None  # type: ignore[union-attr]
    assert record.human_reasons.state == "unconfirmed"
    assert "written by the worker" in record.human_reasons.author_source
    assert {m.field for m in record.missing_reasons} == ALL_MISSING
    assert all(m.author_source.strip() for m in record.missing_reasons)
    assert record.timing == []
    timing = next(m for m in record.missing_reasons if m.field == TIMING_FIELDS[0])
    assert "no annotation timing recorded" in timing.reason.lower()
    basis = next(u for u in record.uncertainties if u.id == "task-id-basis").text
    for part in ("140,804 items", "6,000 items are judged more than once", "41,851 comparisons", "27 of the 20,985 post IDs",
                 "No item appears in more than one author split",
                 "5,992 of them by two or more workers", "3,091", "145 summary pairs appear in both orders"):
        assert part in basis, part


def test_record_states_the_status_in_plain_terms(record: DatasetRecord) -> None:
    status = next(u for u in record.uncertainties if u.id == "collection-status")
    assert "19 in-scope source files are captured, pinned in the Pin_File summarize-v1 and downloaded" in status.text
    assert "The licence entries are confirmed. Tasks 15.7 to 15.12 are open." in status.text
    raw = RECORD_PATH.read_text(encoding="utf-8").lower()
    assert "collected files" not in raw and "downloaded files" not in raw
    assert "draft" not in raw and "open decision" not in raw and "the owner" not in raw
    reddit = next(u for u in record.uncertainties if u.id == "reddit-content-rights").text
    assert "stays an open question" in reddit  # the licence entries do not settle the rights of the Reddit authors


def test_record_instructions_are_reconstructed_with_sources(record: DatasetRecord) -> None:
    assert record.instructions.kind == "reconstructed" and len(record.instructions.sources) == 2
    assert all(s.parts_taken.strip() for s in record.instructions.sources)
    assert "arXiv:2009.01325" in record.instructions.sources[0].source


def test_record_lists_the_open_questions_and_the_visible_context(record: DatasetRecord) -> None:
    ids = {u.id for u in record.uncertainties}
    assert {"task-id-basis", "notes-are-interpretations", "note-may-be-null", "excluded-comparison-files",
            "record-keys", "worker-id-meaning", "licence-split", "tldr-content-in-comparisons",
            "reddit-content-rights", "annotator_visible_context"} <= ids
    context = next(u for u in record.uncertainties if u.id == "annotator_visible_context")
    assert context.item == "annotator_visible_context" and "released fields only" in context.text
    (figure,) = record.author_figures
    assert (figure.figure_id, figure.value, figure.definition_status) == ("tldr_comparisons", 64832, "definition_unchecked")


def test_documents_hold_no_synthetic_value() -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))
    values = [sx.NOTE_SENTINEL, sx.POLICY_SENTINEL, *sx.WORKERS, "synpost01"]
    assert not [v for v in values if v in text]


# ---------------------------------------------------------------- the fixture itself


def test_fixture_lines_have_the_readme_keys_and_lf_ends() -> None:
    for text in sx.files().values():
        assert "\r" not in text and text.endswith("\n")
        for line in text.splitlines():
            assert tuple(json.loads(line)) == sx.KEYS


# ---------------------------------------------------------------- loader output


def test_the_load_writes_exactly_the_expected_tables(loaded: Loaded) -> None:
    names = {p.name for p in loaded.out.glob("*.csv")}
    assert set(TABLE_COLUMNS) <= names and names - set(TABLE_COLUMNS) <= {ATTRIBUTES_NAME}
    for name, columns in TABLE_COLUMNS.items():
        assert loaded.table(name)[0] == columns, name
    if ATTRIBUTES_NAME in names:
        assert loaded.table(ATTRIBUTES_NAME)[1] == []


def test_each_comparison_gives_one_shared_row_with_worker_and_choice(loaded: Loaded) -> None:
    columns, data = read_shared_table(loaded.out / SHARED)
    shared = [dict(zip(columns, row, strict=True)) for row in data]
    expected = sx.all_comparisons()
    assert len(shared) == len(expected) == 5
    assert [r["original_record_id"] for r in shared] == [f"{p}#{n}" for p, n, _ in expected]
    assert [r["worker_id"] for r in shared] == [c.worker for _, _, c in expected]
    assert [r["label_value"] for r in shared] == [str(c.choice) for _, _, c in expected]
    assert [r["task_id"] for r in shared] == [content_task_id([c.post_id, c.post, *c.texts]) for _, _, c in expected]
    for row in shared:
        assert row["original_field_names"] == '{"label_value": "choice"}'
        assert all(row[c] is None for c in SHARED_COLUMNS if c not in FILLED), row


def _texts_with(*extra: tuple[str, sx.Comparison]) -> dict[str, str]:
    rows = {path: list(sx.COMPARISONS[path]) for path in sx.FILES_IN_ORDER}
    for path, comparison in extra:
        rows[path].append(comparison)
    return {path: sx.jsonl_text(tuple(items)) for path, items in rows.items()}


def test_a_repeated_item_shares_one_task_id_and_keeps_one_row_per_judgement(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    first = sx.COMPARISONS[sx.FILES_IN_ORDER[0]][0]
    again = replace(first, worker="synworker09", choice=1 - first.choice)
    result = load_into(tmp_path, scope, mapping, _texts_with((sx.FILES_IN_ORDER[1], again)))
    rows = result.rows(SHARED)
    item = content_task_id([first.post_id, first.post, *first.texts])
    same = [r for r in rows if r["task_id"] == item]
    assert len(rows) == 6 and len(same) == 2
    assert {r["worker_id"] for r in same} == {first.worker, "synworker09"}
    assert len({r["original_record_id"] for r in rows}) == 6
    checks = json.loads((result.out / "load_checks.json").read_text(encoding="utf-8"))
    assert checks["task_id_basis"] == {"comparisons": "content_hash"}


def test_identical_comparisons_at_two_positions_share_the_task_and_keep_two_record_ids(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    first = sx.COMPARISONS[sx.FILES_IN_ORDER[0]][0]  # the same record again: same worker, same choice
    rows = load_into(tmp_path, scope, mapping, _texts_with((sx.FILES_IN_ORDER[0], first))).rows(SHARED)
    item = content_task_id([first.post_id, first.post, *first.texts])
    same = [r for r in rows if r["task_id"] == item]
    assert len(same) == 2 and len({r["original_record_id"] for r in same}) == 2
    assert {r["worker_id"] for r in same} == {first.worker} and {r["label_value"] for r in same} == {str(first.choice)}


def test_the_same_post_id_with_another_post_text_is_another_task(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    first = sx.COMPARISONS[sx.FILES_IN_ORDER[0]][0]
    edited = replace(first, post="Synthetic post one, edited")
    rows = load_into(tmp_path, scope, mapping, _texts_with((sx.FILES_IN_ORDER[1], edited))).rows(SHARED)
    assert len({r["task_id"] for r in rows}) == 6


def test_an_empty_summary_text_is_kept_and_gives_its_own_task(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    first = sx.COMPARISONS[sx.FILES_IN_ORDER[0]][0]
    empty = replace(first, texts=("", first.texts[1]))
    rows = load_into(tmp_path, scope, mapping, _texts_with((sx.FILES_IN_ORDER[1], empty))).rows(SHARED)
    assert content_task_id([first.post_id, first.post, "", first.texts[1]]) in {r["task_id"] for r in rows}
    assert len(rows) == 6


def test_the_same_summaries_in_the_other_order_are_another_task(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    first = sx.COMPARISONS[sx.FILES_IN_ORDER[0]][0]
    swapped = replace(first, texts=(first.texts[1], first.texts[0]), notes=(first.notes[1], first.notes[0]))
    rows = load_into(tmp_path, scope, mapping, _texts_with((sx.FILES_IN_ORDER[0], swapped))).rows(SHARED)
    ids = {r["task_id"] for r in rows}
    assert content_task_id([first.post_id, first.post, *first.texts]) in ids
    assert content_task_id([first.post_id, first.post, *swapped.texts]) in ids and len(ids) == 6


def test_linked_tables_keep_the_nested_fields_as_compact_json(loaded: Loaded) -> None:
    expected = sx.all_comparisons()
    records = [c.record() for _, _, c in expected]
    assert [r["info"] for r in loaded.rows(POST_TABLE)] == [sx.compact(r["info"]) for r in records]
    assert [r["summaries"] for r in loaded.rows(PAIR_TABLE)] == [sx.compact(r["summaries"]) for r in records]
    comparison = loaded.rows(COMPARISON_TABLE)
    assert [(r["batch"], r["author_split"], r["extra"]) for r in comparison] == [
        (c.batch, c.split, sx.compact({"confidence": c.confidence})) for _, _, c in expected]
    assert {r["author_split"] for r in comparison} == {"train", "valid1", "valid2"}
    assert sx.NON_ASCII_TITLE in str(loaded.rows(POST_TABLE)[2]["info"])


def test_record_ids_are_the_same_in_every_table(loaded: Loaded) -> None:
    ids = [r["original_record_id"] for r in loaded.rows(SHARED)]
    assert len(set(ids)) == len(ids)
    for table in (POST_TABLE, PAIR_TABLE, COMPARISON_TABLE):
        assert [r["original_record_id"] for r in loaded.rows(table)] == ids, table


def test_notes_and_policies_appear_only_in_the_summary_pair_table(loaded: Loaded) -> None:
    for name, text in loaded.texts().items():
        if name == PAIR_TABLE:
            assert sx.NOTE_SENTINEL in text and sx.POLICY_SENTINEL in text
        else:
            assert sx.NOTE_SENTINEL not in text and sx.POLICY_SENTINEL not in text, name
    assert all(r["reason"] is None for r in loaded.rows(SHARED))


def test_a_null_note_stays_json_text_inside_the_summaries_field(loaded: Loaded) -> None:
    pairs = loaded.rows(PAIR_TABLE)
    assert '"note":null' in str(pairs[1]["summaries"])
    assert all(r["summaries"] is not None for r in pairs)


def test_worker_ids_appear_only_in_the_shared_worker_column(loaded: Loaded) -> None:
    for path in sorted(loaded.out.glob("*.csv")):
        columns, rows = read_table(path)
        for row in rows:
            for column, cell in zip(columns, row, strict=True):
                if cell in sx.WORKERS:
                    assert (path.name, column) == (SHARED, "worker_id")
    assert not [w for w in sx.WORKERS if w in (loaded.out / "load_checks.json").read_text(encoding="utf-8")]


def test_a_record_with_a_different_key_set_stops_the_load(tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping) -> None:
    first = sx.COMPARISONS[sx.FILE_A][0].record()
    del first["extra"]
    texts = {**sx.files(), sx.FILE_A: json.dumps(first) + "\n"}
    with pytest.raises(LoadError, match="keys differ from the mapping"):
        load_into(tmp_path, scope, mapping, texts)
    assert not (tmp_path / "data" / "processed" / sx.DATASET_ID / SHARED).exists()


# ---------------------------------------------------------------- catalogue


def test_catalogue_names_are_unique_and_registered() -> None:
    assert [n for spec in build_catalogue() for n in spec.names] == [NAME_LICENCES]
    full = build_full_catalogue(sx.DATASET_ID)
    assert duplicate_names(full) == [] and [n for spec in full for n in spec.names][-1] == NAME_LICENCES


def test_two_licences_check_passes_on_the_committed_documents(loaded: Loaded, scope: ScopeDecision) -> None:
    (result,) = check_two_licences_recorded(_context(loaded, scope=scope))
    assert result.status == "pass" and _problems(result) == [], result.details
    assert result.details["counts"] == {  # type: ignore[index]
        "licence_entries": 2, "repository_entries": 1, "entries_naming_both_licences": 1, "in_scope_files": 19}


def test_the_full_catalogue_has_no_failure_on_the_fixture(loaded: Loaded) -> None:
    results = run_catalogue(build_full_catalogue(sx.DATASET_ID), _context(loaded))
    assert {r.name: r.details for r in results if r.status == "fail"} == {}
    assert next(r for r in results if r.name == "missing.reason_recorded").status == "pass"
    assert next(r for r in results if r.name == NAME_LICENCES).status == "pass"


def _with_entries(record: DatasetRecord, **changes: dict[str, object]) -> DatasetRecord:
    entries = [e.model_copy(update=changes.get(e.entry_id, {})) for e in record.licence_entries]
    return record.model_copy(update={"licence_entries": entries})


@pytest.mark.parametrize(
    ("label", "edit", "expected"),
    [
        ("single entry", lambda r: r.model_copy(update={"licence_entries": [r.licence_entries[1]]}), "fewer than two"),
        ("one licence named", lambda r: _with_entries(r, **{COMPARISON_ENTRY: {"licence_id": "LicenseRef-OpenAI-Modified-MIT"}}),
         "names both"),
        ("no zenodo url", lambda r: _with_entries(r, **{COMPARISON_ENTRY: {"attribution": "synthetic-attribution"}}),
         "names both"),
        ("file uncovered", lambda r: _with_entries(r, **{COMPARISON_ENTRY: {"covers": ["comparisons/batch3.json"]}}),
         "comparisons/batch4.json: not covered"),
        ("no code entry", lambda r: _with_entries(r, **{CODE_ENTRY: {"covers": ["comparisons/batch3.json"]}}),
         "code repository"),
    ],
)
def test_two_licences_check_fails_on_each_planted_defect(loaded: Loaded, record: DatasetRecord, scope: ScopeDecision,
                                                         label: str, edit, expected: str) -> None:  # type: ignore[no-untyped-def]
    (result,) = check_two_licences_recorded(_context(loaded, record=edit(record), scope=scope))
    assert result.status == "fail" and any(expected in p for p in _problems(result)), (label, _problems(result))


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('"id": "synpost01"', '"id": 7', "is not a JSON string"),
        ('"id": "synpost01"', '"id": " "', "is empty or whitespace-only"),
        ('"id": "synpost01", ', '', "is missing"),
    ],
)
def test_a_record_without_a_usable_task_id_value_stops_the_load(
    tmp_path: Path, scope: ScopeDecision, mapping: StudyMapping, old: str, new: str, problem: str
) -> None:
    texts = sx.files()
    first = sx.FILES_IN_ORDER[0]
    assert old in texts[first]
    texts[first] = texts[first].replace(old, new, 1)
    out = tmp_path / "data" / "processed" / sx.DATASET_ID
    with pytest.raises(LoadError, match=problem):
        build(tmp_path, scope, mapping, texts).load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    assert not out.exists()


def test_plans_are_development_samples_balanced_by_volume(record: DatasetRecord) -> None:
    from annotation_autopsy.ingest.study.docs import SamplingPlan, SplitPlan

    sampling = read_document(FOLDER / "plans" / "sampling-v1" / "sampling_plan.json", SamplingPlan)
    split = read_document(FOLDER / "plans" / "split-v1" / "split_plan.json", SplitPlan)
    assert sampling.dataset_id == split.dataset_id == "summarize_from_feedback"
    assert sampling.task_sample.sample_size == 300
    assert list(sampling.task_sample.development_splits) == ["train"]
    assert list(sampling.task_sample.strata_fields) == []
    group = sampling.worker_sample.per_group
    assert (group.low, group.medium, group.high) == (15, 15, 15)
    assert sampling.task_sample.seed == sampling.worker_sample.seed == split.seed == 20261202
    assert split.sampling_plan_version == sampling.plan_version == "sampling-v1"
    assert split.odd_count_rule == "first_odd_group_extra_to_development_then_alternate"
    text = next(u for u in record.uncertainties if u.id == "development-samples").text
    for part in ("development samples", "300 tasks drawn from the train split only", "balanced by volume on purpose",
                 "not proportionate to the worker population", "Only 53 of the 76 workers have train comparisons",
                 "all 53 eligible workers"):
        assert part in text, part
