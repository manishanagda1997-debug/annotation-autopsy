"""HelpSteer3 Preference (task 17.1): committed documents, synthetic fixture, loader refusals and catalogue.

No real data, no network and no model call. The dataset is identified but not collected: the two Preference files
are in scope and not downloaded. Two things block collection. The loader reads plain-text JSON lines only, and the
files are gzip-compressed. The samples carry no sample ID and no annotator ID, so no task ID and no Worker_Key exist.

The released judgements are a subset selected by the authors by agreement. Each sample first receives judgements from
three to five annotators, and only the most agreeing ones are released, so they do not represent the full original
disagreement. No annotator is identified, so nothing here supports analysis at the level of one annotator.

The committed Scope_Decision, Field_Mapping and Dataset_Record are read as they are. The Synthetic_Fixture is in
``tests/fixtures/study_helpsteer3.py``: invented samples with no ID of any kind.
"""
from __future__ import annotations

import gzip
import json
import re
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
    ScopeDecision,
    Statement,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.evidence import HELPSTEER3_LABEL
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.licence import gate_files, is_complete_confirmed
from annotation_autopsy.ingest.study.paths import StudyPaths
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
    "individual_preference": "linked.released_judgements",
}
ALL_MISSING = {"task_id", "worker_id", "task_type", "instructions_ref", "human_response", "label_type",
               "label_value", "reason", *TIMING_FIELDS}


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


# ---------------------------------------------------------------- status: identified, not collected


def test_no_source_file_is_downloaded_and_no_pin_or_output_exists() -> None:
    assert not (ROOT / "data" / "raw" / "helpsteer3").exists()
    assert not (ROOT / "data" / "processed" / "helpsteer3").exists()
    assert not list(FOLDER.glob("pin*.json")) and not (FOLDER / "plans").exists()
    assert not (ROOT / "data" / "samples" / "helpsteer3").exists()
    assert not list((ROOT / "results" / "study_datasets_validation").glob("helpsteer3*"))


def test_documents_state_the_status_in_present_tense(record: DatasetRecord) -> None:
    status = _uncertainty(record, "collection-status")
    assert status.startswith("This dataset is identified but not collected.")
    assert "neither is downloaded" in status and "Tasks 17.2 to 17.12 are open" in status
    assert "identified but not collected" in (record.revision_note or "")
    text = _text(MAPPING_PATH)
    assert "This dataset is identified but not collected." in text
    assert "are in scope but not downloaded" in text and "tasks 17.2 to 17.12 are open" in text


def test_documents_name_both_blockers(record: DatasetRecord) -> None:
    gz = _uncertainty(record, "blocked-gzip")
    assert "gzip-compressed JSON lines" in gz and "cannot read them" in gz
    ids = _uncertainty(record, "blocked-no-ids")
    assert "no sample ID and no annotator ID" in ids and "no such ID is derived" in ids
    text = _text(MAPPING_PATH)
    assert "Two things block collection." in text and "no task ID is derived" in text


def test_documents_use_plain_wording(record: DatasetRecord) -> None:
    for path in DOCUMENTS:
        lowered = _text(path).lower()
        assert not [w for w in ("draft", "owner", "decided", "approve", "will ") if w in lowered], path.name
        assert "confirmed" not in lowered.replace("unconfirmed", ""), path.name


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
    assert scope.source_type == "huggingface_dataset_repository" and scope.allowed_redirect_hosts == []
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


def test_mapping_has_the_seven_card_keys_in_order(mapping: StudyMapping) -> None:
    assert mapping.dataset_id == "helpsteer3" and set(mapping.groups) == {"preference"}
    assert tuple(c.source_column for c in mapping.groups["preference"].columns) == hx.KEYS


def test_mapping_routes_every_key_to_a_sample_grain_table(mapping: StudyMapping) -> None:
    columns = mapping.groups["preference"].columns
    assert {c.source_column: c.target for c in columns} == TABLE_TARGETS
    assert all(c.field_class == "linked" for c in columns)
    assert {name: t.grain for name, t in mapping.linked_tables.items()} == {
        "sample": "task", "conversation": "task", "authors_aggregate": "task", "released_judgements": "task"}
    by = {c.source_column: c for c in columns}
    assert by["overall_preference"].derived and not any(c.derived for c in columns if c.source_column != "overall_preference")


def test_mapping_has_no_shared_id_reason_timing_model_or_research_column(mapping: StudyMapping) -> None:
    group = mapping.groups["preference"]
    targets = [c.target for c in group.columns]
    assert not [t for t in targets if target_kind(t) != "linked"]
    assert not [t for t in targets if "task_id" in t or "worker_id" in t or "reason" in t]
    assert not [t for t in targets if t.partition(".")[2] in TIMING_FIELDS]
    assert group.judgement_list is None and group.shared_rows is None and group.records is None
    assert all(c.missing_codes == () and c.missing_code_source == "none documented" for c in group.columns)
    assert not [c for c in group.columns if c.marker]


def test_mapping_separates_the_two_grains(mapping: StudyMapping) -> None:
    text = _text(MAPPING_PATH)
    assert "A sample is one line of a file" in text and "A released judgement is one entry of that list" in text
    assert "Every table below has the grain of one sample." in text
    assert "No table has the grain of one released judgement" in text
    note = {c.source_column: c.note for c in mapping.groups["preference"].columns}["individual_preference"]
    assert "subset selected by the authors" in note and "not the complete annotator responses" in note


def test_mapping_states_the_released_subset_and_the_missing_ids() -> None:
    text = _text(MAPPING_PATH)
    assert "do not represent the full original disagreement" in text
    assert "their number is not the number of annotators" in text
    assert "No Worker_Key and no other ID is created" in text and "the task ID is a Missing_Value" in text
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
    task = reasons["task_id"].reason
    assert "no publisher-provided sample ID" in task and "no task ID is derived" in task
    worker = reasons["worker_id"].reason
    assert "No Worker_Key and no other ID is created" in worker and "group-level dataset statement" in worker
    assert record.timing == [] and record.strata_forbidden == []


def test_record_holds_one_unconfirmed_cc_by_entry(record: DatasetRecord, scope: ScopeDecision) -> None:
    (entry,) = record.licence_entries
    assert (entry.entry_id, entry.licence_id, entry.status) == (ENTRY, "CC-BY-4.0", "unconfirmed")
    assert entry.checked_on is None and entry.recorded_by is None and entry.recorded_on is None
    assert entry.permits_redistribution is None and not is_complete_confirmed(entry)
    assert tuple(entry.covers) == IN_SCOPE and entry.source_url == CARD_URL
    refused = gate_files(record, scope, list(IN_SCOPE))
    assert sorted(r.file for r in refused) == sorted(IN_SCOPE)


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
    assert hx.REASONING_SENTINEL not in text and hx.RESPONSE_SENTINEL not in text and "synthetic" not in text.lower()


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


# ---------------------------------------------------------------- loader refusals (the two blockers)


def test_the_json_reader_refuses_gzip_bytes(tmp_path: Path) -> None:
    path = tmp_path / "train.jsonl.gz"
    path.write_bytes(hx.gzip_files()[hx.TRAIN])
    with pytest.raises(LoadError):
        list(read_json_records(path, "jsonl"))


def _env(tmp_path: Path, mapping: StudyMapping, record: DatasetRecord, scope: ScopeDecision) -> Env:
    return Env(tmp_path, StudyPaths(tmp_path), mapping, record, scope, fx.pin_file(), hx.DATASET_ID)


def test_the_loader_refuses_the_committed_scope_before_reading_anything(
    tmp_path: Path, mapping: StudyMapping, record: DatasetRecord, scope: ScopeDecision
) -> None:
    out = tmp_path / "data" / "processed" / hx.DATASET_ID
    with pytest.raises(LoadError, match="has no collected tabular file"):
        _env(tmp_path, mapping, record, scope).load(output_dir=out)
    assert not out.exists()


def test_without_a_task_id_the_sample_tables_are_refused_even_as_plain_jsonl(
    tmp_path: Path, mapping: StudyMapping, record: DatasetRecord, scope: ScopeDecision
) -> None:
    files = [f.model_copy(update={"format": "jsonl"}) if f.role == "collect" else f for f in scope.files]
    plain = scope.model_copy(update={"files": files})
    out = tmp_path / "data" / "processed" / hx.DATASET_ID
    with pytest.raises(LoadError, match="needs a shared.task_id column"):
        _env(tmp_path, mapping, record, plain).load(output_dir=out)
    assert not out.exists()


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
