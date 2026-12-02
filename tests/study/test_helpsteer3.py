"""HelpSteer3 Preference (tasks 17.1 to 17.4): committed documents, synthetic fixture, synthetic load and catalogue.

No real data, no network and no model call. The two Preference files are gzip-compressed JSON lines (jsonl.gz),
which the loader reads through gzip. The samples carry no sample ID and no annotator ID: the task ID is the
Derived_Task_ID ``<canonical_path>#<1-based record number>``, valid only within one Revision, and no Worker_Key exists.

The released judgements are a subset selected by the authors by agreement. Each sample first receives judgements from
three to five annotators, and only the most agreeing ones are released, so they do not represent the full original
disagreement. No annotator is identified, so nothing here supports analysis at the level of one annotator.

The committed Scope_Decision, Field_Mapping and Dataset_Record are read as they are. The Synthetic_Fixture is in
``tests/fixtures/study_helpsteer3.py``: invented samples with no ID of any kind.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, duplicate_names
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.helpsteer3 import (
    NAME_RELEASED_SUBSET,
    RELEASED_SUBSET_LABEL,
    build_catalogue,
    check_released_subset_label,
)
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    GroupLevelDataset,
    PinFile,
    ScopeDecision,
    Statement,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.evidence import HELPSTEER3_LABEL
from annotation_autopsy.ingest.study.field_mapping import (
    TASK_ID_BASIS_RECORD_POSITION,
    StudyMapping,
    read_study_mapping,
)
from annotation_autopsy.ingest.study.licence import gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.loader import effective_key, split_annotation_id
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import pin_digest
from annotation_autopsy.ingest.study.tabular import read_json_records
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from tests.fixtures import study_helpsteer3 as hx
from tests.fixtures import study_synthetic as fx
from tests.study.test_dataset_records import LONG_TEXT_LIMIT, check_record_file
from tests.support.study_loader_env import Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "helpsteer3"
RECORD_PATH = FOLDER / "dataset_record.json"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
DOCUMENTS = (RECORD_PATH, SCOPE_PATH, MAPPING_PATH)
ENTRY = "helpsteer3-preference"
CARD_URL = "https://huggingface.co/datasets/nvidia/HelpSteer3"
IN_SCOPE = ("preference/train.jsonl.gz", "preference/validation.jsonl.gz")
OTHER_SUBSETS = ("feedback", "edit", "edit_quality", "principle")
TABLE_TARGETS = {
    "domain": "linked.sample",
    "language": "linked.sample",
    "context": "linked.conversation",
    "response1": "linked.conversation",
    "response2": "linked.conversation",
    "overall_preference": "linked.authors_aggregate",
    "individual_preference[].score": "shared.label_value",
    "individual_preference[].reasoning": "shared.reason",
    "individual_preference[].feedback1": "linked.released_feedback",
    "individual_preference[].feedback2": "linked.released_feedback",
}
ALL_MISSING = {"worker_id", "task_type", "instructions_ref", "human_response", "label_type", *TIMING_FIELDS}
REVISION = "f6d145777bcbde96137596340fab89793acd1031"


@pytest.fixture(scope="module")
def record() -> DatasetRecord:
    return read_document(RECORD_PATH, DatasetRecord)


@pytest.fixture(scope="module")
def scope() -> ScopeDecision:
    return read_document(SCOPE_PATH, ScopeDecision)


@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(MAPPING_PATH)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _uncertainty(record: DatasetRecord, uid: str) -> str:
    return next(u.text for u in record.uncertainties if u.id == uid)


def _context(record: DatasetRecord, scope: ScopeDecision, mapping: StudyMapping, tmp: Path) -> StudyCheckContext:
    return StudyCheckContext(hx.DATASET_ID, record, scope, fx.pin_file(), mapping, tmp / "raw", tmp / "processed")


# ---------------------------------------------------------------- status: pinned


def test_the_pin_file_is_approved_at_the_recorded_revision(record: DatasetRecord, scope: ScopeDecision) -> None:
    pin = read_document(FOLDER / "pin_file.json", PinFile)
    assert pin.status == "approved" and pin.revision_kind == "commit" and pin.revision == REVISION == record.revision
    assert pin.pin_version == "helpsteer3-v1" and pin.scope_version == scope.scope_version == "scope-v2"
    assert pin.allowed_redirect_hosts == scope.allowed_redirect_hosts == ["us.aws.cdn.hf.co"]
    assert tuple(e.path for e in pin.entries) == IN_SCOPE
    assert all(e.sha256_label == "lfs_sha256" and e.revision == REVISION for e in pin.entries)
    assert pin.approval.approved_revision == REVISION and pin.approval.by == "Manisha Nagda"
    assert pin.approval.approved_pin_sha256 == pin_digest(pin)


def test_documents_state_the_status_in_present_tense(record: DatasetRecord) -> None:
    status = _uncertainty(record, "collection-status")
    assert "the licence entry is confirmed" in status and "Pin_File helpsteer3-v1" in status
    assert "Tasks 17.5 to 17.12 are open" in status
    assert "Pin_File helpsteer3-v1 is captured at this commit" in (record.revision_note or "")
    text = _text(MAPPING_PATH)
    assert "their licence entry is confirmed" in text and "Tasks 17.5 to 17.12 are open" in text


def test_documents_state_the_format_and_the_task_id_basis(record: DatasetRecord) -> None:
    gz = _uncertainty(record, "format-gzip")
    assert "gzip-compressed JSON lines" in gz and "reads them through gzip" in gz and "compressed files" in gz
    ids = _uncertainty(record, "task-id-basis")
    for part in ("no sample ID and no annotator ID", "counted from 1 in the original order",
                 "preference/train.jsonl.gz#12", "identical samples would share one ID",
                 "valid only within the pinned Revision", "No annotator ID is derived"):
        assert part in ids, part
    text = _text(MAPPING_PATH)
    assert "The task ID is the Derived_Task_ID" in text and "valid only within the pinned Revision" in text
    assert "counted from 0 in the original list order" in text


def test_documents_use_plain_wording(record: DatasetRecord) -> None:
    for path in DOCUMENTS:
        lowered = _text(path).lower()
        assert not [w for w in ("draft", "owner", "decided", "approve", "will ") if w in lowered], path.name


def test_every_text_is_under_the_length_limit(scope: ScopeDecision, mapping: StudyMapping) -> None:
    assert check_record_file(RECORD_PATH) == []  # includes the very-long-text rule of the harness
    assert all(len(f.reason or "") < LONG_TEXT_LIMIT for f in scope.files)
    paragraphs = [p for p in _text(MAPPING_PATH).split("\n\n") if not p.lstrip().startswith("|")]
    assert paragraphs and all(len(p) < LONG_TEXT_LIMIT for p in paragraphs)
    assert all(len(c.note) < LONG_TEXT_LIMIT for g in mapping.groups.values() for c in g.columns)


# ---------------------------------------------------------------- committed Scope_Decision


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    raw = SCOPE_PATH.read_bytes()
    assert raw == dumps_document(scope).encode("utf-8") and b"\r" not in raw


def test_scope_lists_the_two_preference_files_as_jsonl_gz(scope: ScopeDecision) -> None:
    assert scope.source_type == "huggingface_dataset_repository" and scope.allowed_redirect_hosts == ["us.aws.cdn.hf.co"]
    in_scope = [f for f in scope.files if f.role == "collect"]
    assert tuple(f.path for f in in_scope) == IN_SCOPE == hx.FILES_IN_ORDER
    assert all(f.format == "jsonl.gz" and f.delimiter is None and f.group == "preference" for f in in_scope)
    assert all(f.licence_entries == [ENTRY] and f.model_id is None and f.approval is None for f in in_scope)


def test_scope_excludes_the_other_subsets_and_documents(scope: ScopeDecision) -> None:
    excluded = {f.path: f for f in scope.files if f.role == "exclude"}
    expected = {f"{s}/{part}.jsonl.gz" for s in OTHER_SUBSETS for part in ("train", "validation")}
    assert set(excluded) == expected | {"README.md", ".gitattributes"}
    assert all(f.reason and f.licence_entries == [] for f in excluded.values())
    assert all("Only the Preference subset is in scope" in (excluded[p].reason or "") for p in expected)


# ---------------------------------------------------------------- committed Field_Mapping


def test_mapping_has_the_card_keys_in_order(mapping: StudyMapping) -> None:
    assert mapping.dataset_id == "helpsteer3" and set(mapping.groups) == {"preference"}
    columns = tuple(c.source_column for c in mapping.groups["preference"].columns)
    assert columns == (*hx.KEYS[:-1], *(f"individual_preference[].{k}" for k in hx.ENTRY_KEYS))


def test_mapping_routes_the_parent_keys_to_sample_tables_and_the_entries_to_shared_rows(mapping: StudyMapping) -> None:
    columns = mapping.groups["preference"].columns
    assert {c.source_column: c.target for c in columns} == TABLE_TARGETS
    assert {name: t.grain for name, t in mapping.linked_tables.items()} == {
        "sample": "task", "conversation": "task", "authors_aggregate": "task", "released_feedback": "record"}
    by = {c.source_column: c for c in columns}
    assert by["overall_preference"].derived and not any(c.derived for c in columns if c.source_column != "overall_preference")
    assert {c.field_class for c in columns if c.target.startswith("shared.")} == {"shared"}


def test_mapping_declares_a_judgement_list_with_record_position_task_ids(mapping: StudyMapping) -> None:
    group = mapping.groups["preference"]
    judgement = group.judgement_list
    assert judgement is not None and judgement.list_field == "individual_preference"
    assert judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION and judgement.task_id_field == ""
    assert judgement.element_id_field is None
    assert (judgement.allow_missing, judgement.allow_null, judgement.allow_non_list) == (None, None, None)
    targets = [c.target for c in group.columns]
    assert not [t for t in targets if t in ("shared.task_id", "shared.worker_id")]
    assert not [t for t in targets if t.partition(".")[2] in TIMING_FIELDS]
    assert not [t for t in targets if target_kind(t) not in ("linked", "shared")]
    feedback = [c for c in group.columns if c.target == "linked.released_feedback"]
    assert [c.source_column for c in feedback] == ["individual_preference[].feedback1", "individual_preference[].feedback2"]
    assert all(c.field_class == "linked" and "feedback-fields" in c.note for c in feedback)
    assert group.shared_rows is None and group.records is None
    assert all(c.missing_codes == () and c.missing_code_source == "none documented" for c in group.columns)
    assert not [c for c in group.columns if c.marker]


def test_mapping_separates_the_two_grains(mapping: StudyMapping) -> None:
    text = _text(MAPPING_PATH)
    assert "A sample is one line of a file" in text and "A released judgement is one entry of that list" in text
    assert "one Shared_Table row per released judgement, in the original list order" in text
    assert "Every table below has the grain of one sample and holds one row per sample, except released_feedback" in text
    note = {c.source_column: c.note for c in mapping.groups["preference"].columns}["individual_preference[].score"]
    assert "subset selected by the authors" in note and "not the complete annotator responses" in note
    assert "kept as written with its sign" in note


def test_mapping_states_the_released_subset_and_the_missing_worker_ids() -> None:
    text = _text(MAPPING_PATH)
    assert "do not represent the full original disagreement" in text
    assert "their number is not the number of annotators" in text
    assert "No Worker_Key and no other ID is created" in text and "Missing_Value in every Shared_Table row" in text
    assert "Analysis at the level of one annotator is not possible" in text


# ---------------------------------------------------------------- committed Dataset_Record


def test_record_is_in_canonical_form_and_passes_the_harness(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw
    assert check_record_file(RECORD_PATH) == []
    assert record.dataset_id == "helpsteer3"
    assert re.fullmatch(r"[0-9a-f]{40}", record.revision)


def test_record_uses_the_group_level_statement(record: DatasetRecord) -> None:
    basis = record.worker_id_basis
    assert isinstance(basis, GroupLevelDataset) and basis.statement == GROUP_LEVEL_STATEMENT


def test_record_keeps_task_and_worker_ids_missing_with_reasons(record: DatasetRecord) -> None:
    reasons = {m.field: m for m in record.missing_reasons}
    assert set(reasons) == ALL_MISSING
    assert all(m.author_source.strip() and m.reason.strip() for m in record.missing_reasons)
    worker = reasons["worker_id"].reason
    assert "No Worker_Key and no other ID is created" in worker and "group-level dataset statement" in worker
    assert record.timing == [] and record.strata_forbidden == []


def test_record_holds_one_confirmed_cc_by_entry(record: DatasetRecord, scope: ScopeDecision) -> None:
    (entry,) = record.licence_entries
    assert (entry.entry_id, entry.licence_id, entry.status) == (ENTRY, "CC-BY-4.0", "confirmed")
    assert str(entry.checked_on) == "2026-12-02" and str(entry.recorded_on) == "2026-12-02"
    assert entry.recorded_by == "Manisha Nagda"
    assert entry.permits_redistribution is None and is_complete_confirmed(entry)
    assert tuple(entry.covers) == IN_SCOPE and entry.source_url == CARD_URL
    assert gate_files(record, scope, list(IN_SCOPE)) == []


def test_record_lists_the_upstream_rights_questions(record: DatasetRecord) -> None:
    declaration = _uncertainty(record, "licence-declaration")
    assert "does not settle" in declaration
    prompts = _uncertainty(record, "upstream-prompts")
    assert all(s in prompts for s in ("ShareGPT", "CC0-1.0", "WildChat-1M", "ODC-BY", "is not established"))
    assert "Mistral" in _uncertainty(record, "upstream-mistral")
    assert "is not established" in _uncertainty(record, "upstream-mistral")
    models = _uncertainty(record, "model-count")
    assert "about 20" in models and "17 models" in models
    annotators = _uncertainty(record, "annotator-count")
    assert all(s in annotators for s in ("7,000", "80 regions", "6,400", "77"))
    assert record.annotators.reported_count is None


def test_record_has_human_reasons_with_a_separate_uncertainty(record: DatasetRecord) -> None:
    assert record.human_reasons.state == "exist"
    assert "one to two sentences" in record.human_reasons.author_source
    unchanged = _uncertainty(record, "reasoning-unchanged")
    assert "unchanged from what the annotators wrote is not established" in unchanged


def test_record_states_the_released_subset_limitation(record: DatasetRecord) -> None:
    assert isinstance(record.released_subset, Statement)
    text = record.released_subset.text
    for part in ("three to five", "agree most", "\"neither response is valid\"", "differ by more than 2",
                 "up to three", "one to three", "exactly three per sample is not established",
                 "subset selected by the authors", "do not represent the full original disagreement",
                 "not the number of annotators"):
        assert part in text, part
    assert record.released_subset.author_source.strip()
    assert "exactly three per sample is not established" in "".join(
        u.text for u in record.uncertainties if u.id == "released-count").replace("Exactly", "exactly")


def test_required_output_labels_carry_the_subset_label(record: DatasetRecord) -> None:
    assert RELEASED_SUBSET_LABEL == HELPSTEER3_LABEL
    labels = record.required_output_labels
    assert any(HELPSTEER3_LABEL in label for label in labels)
    assert any("do not represent the full original disagreement" in label for label in labels)
    assert all(len(label) <= 200 and "\n" not in label for label in labels)


def test_record_invents_no_missing_code_and_no_figure_definition(record: DatasetRecord) -> None:
    assert "No missing code is recorded" in _uncertainty(record, "null-values")
    (figure,) = record.author_figures
    assert (figure.figure_id, figure.value, figure.definition_status) == (
        "preference_sample_count", 40476, "definition_unchecked")


def test_documents_hold_no_synthetic_value() -> None:
    text = "".join(_text(p) for p in DOCUMENTS)
    assert hx.REASONING_SENTINEL not in text and hx.RESPONSE_SENTINEL not in text and hx.FEEDBACK_SENTINEL not in text
    assert "synthetic" not in text.lower()


# ---------------------------------------------------------------- the fixture itself


def test_fixture_lines_have_the_card_keys_and_no_id() -> None:
    for text in hx.files().values():
        assert "\r" not in text and text.endswith("\n")
        for line in text.splitlines():
            sample = json.loads(line)
            assert tuple(sample) == hx.KEYS
            assert all(tuple(e) == hx.ENTRY_KEYS for e in sample["individual_preference"])
    keys = {k for s in hx.all_samples() for k in s} | {k for s in hx.all_samples() for e in s["individual_preference"] for k in e}
    assert not [k for k in keys if "id" in k.lower().split("_")]


def test_fixture_holds_one_to_three_released_judgements_per_sample() -> None:
    counts = [len(s["individual_preference"]) for s in hx.all_samples()]
    assert counts == [3, 2, 1]
    assert all(-3 <= e["score"] <= 3 for s in hx.all_samples() for e in s["individual_preference"])


def test_fixture_gzip_bytes_hold_the_same_text() -> None:
    plain, packed = hx.files(), hx.gzip_files()
    assert set(packed) == set(plain) == set(IN_SCOPE)
    assert all(gzip.decompress(packed[p]).decode("utf-8") == plain[p] for p in plain)
    assert hx.gzip_files() == packed  # fixed bytes


# ---------------------------------------------------------------- reading and loading the gzip files


def test_the_plain_json_reader_refuses_gzip_bytes(tmp_path: Path) -> None:
    path = tmp_path / "train.jsonl.gz"
    path.write_bytes(hx.gzip_files()[hx.TRAIN])
    with pytest.raises(LoadError):
        list(read_json_records(path, "jsonl"))


def _env(root: Path, mapping: StudyMapping, packed: dict[str, bytes] | None = None, revision: str = "c" * 40) -> Env:
    """Write gzip raw files under ``root`` and build a pin, a scope and a record that match them."""
    packed = packed if packed is not None else hx.gzip_files()
    paths = StudyPaths(root)
    entries = []
    for path, body in packed.items():
        target = paths.raw_dir(hx.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=revision, identifiers=[], unclassified=[]))
    scope = fx.scope_decision(
        files=[fx.scope_file_data(path=p, group="preference", format="jsonl.gz", delimiter=None) for p in packed]
    )
    pin = fx.pin_file(revision_kind="commit", revision=revision, manifest_format=None, entries=entries)
    record = fx.dataset_record(dataset_id=hx.DATASET_ID, timing=[]).model_copy(update={"revision": revision})
    return Env(root, paths, mapping, record, scope, pin, hx.DATASET_ID)


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load(env: Env, out: Path) -> tuple[list[dict[str, str]], dict[str, object]]:
    env.load(output_dir=out)
    return _rows(out / "shared_table.csv"), json.loads((out / "load_checks.json").read_text(encoding="utf-8"))


def test_the_committed_mapping_loads_one_row_per_released_judgement(tmp_path: Path, mapping: StudyMapping) -> None:
    rows, checks = _load(_env(tmp_path / "root", mapping), tmp_path / "out")
    expected = [
        (f"{path}#{n}", f"{path}#{n}#{i}", str(e["score"]), e["reasoning"])
        for path in hx.FILES_IN_ORDER
        for n, sample in enumerate(hx.SAMPLES[path], start=1)
        for i, e in enumerate(sample["individual_preference"])
    ]
    assert len(rows) == sum(len(s["individual_preference"]) for s in hx.all_samples()) == 6
    assert [(r["task_id"], r["original_record_id"], r["label_value"], r["reason"]) for r in rows] == expected
    assert {r["worker_id"] for r in rows} == {""}  # a Missing_Value, never a made-up ID
    assert "-3" in [r["label_value"] for r in rows]  # the sign is kept as written
    assert checks["task_id_basis"] == {"preference": TASK_ID_BASIS_RECORD_POSITION}
    assert checks["annotation_id_basis"] == "derived_position"
    assert checks["judgement_counts"] == {"tasks": 3, "judgements": 6, "tasks_empty_list": 0,  # type: ignore[comparison-overlap]
                                          "tasks_allowed_missing": 0, "tasks_allowed_null": 0, "tasks_allowed_non_list": 0}
    assert all(split_annotation_id(r["original_record_id"])[0] == r["task_id"] for r in rows)


def test_the_feedback_table_has_one_row_per_released_judgement(tmp_path: Path, mapping: StudyMapping) -> None:
    out = tmp_path / "out"
    rows, _ = _load(_env(tmp_path / "root", mapping), out)
    feedback = _rows(out / "linked_released_feedback.csv")
    assert [r["original_record_id"] for r in feedback] == [r["original_record_id"] for r in rows]
    entries = [e for s in hx.all_samples() for e in s["individual_preference"]]
    assert [(r["feedback1"], r["feedback2"]) for r in feedback] == [(e["feedback1"], e["feedback2"]) for e in entries]
    assert all(hx.FEEDBACK_SENTINEL not in r["reason"] for r in rows)
    with (out / "linked_released_feedback.csv").open(encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == ["dataset_id", "original_record_id", "feedback1", "feedback2"]
    by_id = {r["original_record_id"]: r for r in rows}
    assert len(by_id) == len(feedback)  # each feedback row belongs to exactly one released judgement
    assert all(split_annotation_id(f["original_record_id"])[0] == by_id[f["original_record_id"]]["task_id"] for f in feedback)
    text = _text(MAPPING_PATH)
    assert "keyed by the Derived_Annotation_ID of its released judgement" in text and "one for each response" in text
    assert "does not establish the same collection process as the Feedback subset" in text


def test_the_record_states_the_feedback_fields(record: DatasetRecord) -> None:
    text = _uncertainty(record, "feedback-fields")
    for part in ("feedback1 and feedback2", "lists score and reasoning only", "Feedback subset",
                 "Who writes the feedback texts of the Preference entries", "not recorded as human reasons"):
        assert part in text, part
    assert "does not establish the same collection process as the Feedback subset" in text
    scale = _uncertainty(record, "score-scale")
    assert "no released judgement has the score 0 or -100" in scale and "not a rule for other revisions" in scale
    keys = _uncertainty(record, "record-keys")
    assert "score, reasoning, feedback1 and feedback2" in keys and "exactly these seven keys" in keys


def test_each_sample_table_has_one_row_per_task(tmp_path: Path, mapping: StudyMapping) -> None:
    out = tmp_path / "out"
    _load(_env(tmp_path / "root", mapping), out)
    tasks = [f"{path}#{n}" for path in hx.FILES_IN_ORDER for n in range(1, len(hx.SAMPLES[path]) + 1)]
    for table in ("sample", "conversation", "authors_aggregate"):
        assert [r["task_id"] for r in _rows(out / f"linked_{table}.csv")] == tasks, table
    overall = [r["overall_preference"] for r in _rows(out / "linked_authors_aggregate.csv")]
    assert overall == [str(s["overall_preference"]) for s in hx.all_samples()]


def test_the_same_pinned_files_give_the_same_ids_and_bytes(tmp_path: Path, mapping: StudyMapping) -> None:
    env = _env(tmp_path / "root", mapping)
    env.load(output_dir=tmp_path / "one")
    env.load(output_dir=tmp_path / "two")
    names = sorted(p.name for p in (tmp_path / "one").iterdir())
    assert names == sorted(p.name for p in (tmp_path / "two").iterdir())
    assert all((tmp_path / "one" / n).read_bytes() == (tmp_path / "two" / n).read_bytes() for n in names)


def test_identical_samples_at_different_positions_get_different_ids(tmp_path: Path, mapping: StudyMapping) -> None:
    sample = hx.SAMPLES[hx.TRAIN][0]
    text = hx.jsonl_text((sample, sample))
    packed = {hx.TRAIN: gzip.compress(text.encode("utf-8"), mtime=0)}
    rows, _ = _load(_env(tmp_path / "root", mapping, packed), tmp_path / "out")
    assert sorted({r["task_id"] for r in rows}) == [f"{hx.TRAIN}#1", f"{hx.TRAIN}#2"]
    assert len({r["original_record_id"] for r in rows}) == len(rows) == 6


def test_two_revisions_give_different_effective_keys(tmp_path: Path, mapping: StudyMapping) -> None:
    rows_one, _ = _load(_env(tmp_path / "a", mapping, revision="c" * 40), tmp_path / "one")
    rows_two, _ = _load(_env(tmp_path / "b", mapping, revision="e" * 40), tmp_path / "two")
    assert [r["original_record_id"] for r in rows_one] == [r["original_record_id"] for r in rows_two]
    keys = [effective_key(r) for r in (*rows_one, *rows_two)]
    assert len(set(keys)) == len(keys) == 12


def _damaged(kind: str) -> bytes:
    good = hx.gzip_files()[hx.TRAIN]
    if kind == "not gzip":
        return b"plain text, not a gzip stream\n"
    if kind == "truncated":
        return good[: len(good) // 2]
    if kind == "bad crc":
        return good[:-8] + bytes(b ^ 0xFF for b in good[-8:-4]) + good[-4:]
    if kind == "bad utf-8":
        return gzip.compress(b'{"domain": "\xff"}\n', mtime=0)
    return gzip.compress(b'{"domain": \n', mtime=0)  # malformed JSON


@pytest.mark.parametrize("kind", ["not gzip", "truncated", "bad crc", "bad utf-8", "malformed json"])
def test_a_damaged_gzip_file_stops_the_load_before_any_output(tmp_path: Path, mapping: StudyMapping, kind: str) -> None:
    packed = {hx.TRAIN: _damaged(kind), hx.VALIDATION: hx.gzip_files()[hx.VALIDATION]}
    out = tmp_path / "out"
    with pytest.raises(LoadError):
        _env(tmp_path / "root", mapping, packed).load(output_dir=out)
    assert not out.exists()


def test_the_judgement_list_needs_a_json_format(tmp_path: Path, mapping: StudyMapping) -> None:
    env = _env(tmp_path / "root", mapping)
    files = [f.model_copy(update={"format": "csv", "delimiter": ","}) for f in env.scope.files]
    bad = replace(env, scope=env.scope.model_copy(update={"files": files}))
    with pytest.raises(LoadError, match="needs json, jsonl or jsonl.gz files only"):
        bad.load(output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- catalogue


def test_catalogue_names_are_unique_and_registered() -> None:
    assert [n for spec in build_catalogue() for n in spec.names] == [NAME_RELEASED_SUBSET]
    full = build_full_catalogue(hx.DATASET_ID)
    assert duplicate_names(full) == [] and [n for spec in full for n in spec.names][-1] == NAME_RELEASED_SUBSET


def test_released_subset_label_passes_on_the_committed_record(
    tmp_path: Path, record: DatasetRecord, scope: ScopeDecision, mapping: StudyMapping
) -> None:
    (result,) = check_released_subset_label(_context(record, scope, mapping, tmp_path))
    assert result.status == "pass" and result.details["problems"] == [], result.details  # type: ignore[index]
    assert "not the number of annotators" in result.details["meaning"]  # type: ignore[index]
    assert "worker" not in json.dumps(result.to_json()).lower()


@pytest.mark.parametrize(
    ("label", "update", "expected"),
    [
        ("no label", {"required_output_labels": ["synthetic-label"]}, "lacks the label"),
        ("label without disagreement", {"required_output_labels": [RELEASED_SUBSET_LABEL]}, "full original disagreement"),
        ("no statement", {"released_subset": None}, "no released_subset statement"),
        ("statement without limitation",
         {"released_subset": Statement(text="synthetic-text", author_source="synthetic-source")},
         "subset selected by the authors"),
    ],
)
def test_released_subset_label_fails_on_each_planted_defect(
    tmp_path: Path, record: DatasetRecord, scope: ScopeDecision, mapping: StudyMapping,
    label: str, update: dict[str, object], expected: str,
) -> None:
    (result,) = check_released_subset_label(_context(record.model_copy(update=update), scope, mapping, tmp_path))
    problems = result.details["problems"]  # type: ignore[index]
    assert result.status == "fail" and any(expected in p for p in problems), (label, problems)
