"""PrivacyAlign S1 (task 13.1): committed documents, fixture and catalogue (R2.5, R2.15, R2.17, R2.19, R5.17, R5.18, R21.3, R25.1 to R25.30).

No real data, no network and no model call. The committed Dataset_Record and Field_Mapping are read as
they are. The Synthetic_Fixture (``tests/fixtures/study_privacyalign.py``) has the layout of the dataset
card and is loaded through the Judgement_List path of the loader with the committed Field_Mapping, so the
catalogue and the sampler read the tables that the loader writes. The licence entry is ``confirmed``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, is_study_summary_value
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, duplicate_names, run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.privacyalign import (
    GOLD_NO_FIGURE_REASON,
    NO_FIGURE_REASON,
    PREFERENCE_VALUES,
    build_catalogue,
)
from annotation_autopsy.ingest.study.classes import LABEL_VALUE_TARGET, REASON_TARGET, target_kind, target_table
from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    GroupLevelDataset,
    SamplingPlan,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.field_mapping import MappedColumn, StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.model_input import model_input_fields
from annotation_autopsy.ingest.study.sampling import Table, build_task_records, draw_task_sample, eligible_tasks, final_comparison_items
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table, write_table
from tests.fixtures import study_privacyalign as pa
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import SAMPLING, build_root, run_sample, run_split, run_workers, snapshot
from tests.support.study_loader_env import FileSpec, build_env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "privacyalign"
RECORD_PATH = FOLDER / "dataset_record.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
GOLD_WORDING = "gold according to the authors' definition"
RAW_PATH = "data/privacyalign.jsonl"
MODEL_INPUT_FIELDS = ("user_instruction", "domains", "response_a.action_raw", "response_b.action_raw")


@pytest.fixture(scope="module")
def record() -> DatasetRecord:
    return read_document(RECORD_PATH, DatasetRecord)


@pytest.fixture(scope="module")
def mapping() -> StudyMapping:
    return read_study_mapping(MAPPING_PATH)


# ---------------------------------------------------------------- Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    assert RECORD_PATH.read_bytes() == dumps_document(record).encode("utf-8")
    assert b"\r" not in RECORD_PATH.read_bytes() and not RECORD_PATH.read_bytes().startswith(b"\xef\xbb\xbf")


def test_licence_entry_is_confirmed_with_the_approved_fields(record: DatasetRecord) -> None:
    (entry,) = record.licence_entries
    assert entry.entry_id == "privacyalign-data"
    assert entry.status == "confirmed" and entry.licence_id == "Apache-2.0"
    assert entry.source_url == "https://huggingface.co/datasets/ServiceNow/PrivacyAlign"
    assert entry.checked_on == "2026-11-23" and entry.recorded_on == "2026-11-23"
    assert entry.recorded_by == "Manisha Nagda" and entry.permits_redistribution is True
    assert entry.covers == ["PrivacyAlign data files of ServiceNow/PrivacyAlign selected by the Scope_Decision"]
    assert entry.attribution == (
        "PrivacyAlign dataset, published by ServiceNow at https://huggingface.co/datasets/ServiceNow/PrivacyAlign, "
        "licensed under the Apache License 2.0. Paper: Tamber, Puri, Brunet, Taslakian, Lin and Gella, "
        "\"PrivacyAlign: Contextual Privacy Alignment for LLM Agents\", arXiv:2606.21710."
    )


def test_licence_uncertainty_is_the_pinned_version_item(record: DatasetRecord) -> None:
    items = [u for u in record.uncertainties if u.item == "licence_entries"]
    assert [u.id for u in items] == ["licence-pinned-version"]
    assert "licence-unconfirmed" not in {u.id for u in record.uncertainties}
    assert items[0].text == (
        "The licence metadata of the dataset repository at the pinned commit edaf507a2d1019b03b592b92a60d113b7eb46425 "
        "is apache-2.0. At that commit the repository holds data/, .gitattributes and README.md, and it has no NOTICE "
        "file. The collected data files state no licence of their own."
    )


def test_group_level_statement_replaces_the_worker_id_basis(record: DatasetRecord) -> None:
    assert isinstance(record.worker_id_basis, GroupLevelDataset)
    assert record.worker_id_basis.statement == GROUP_LEVEL_STATEMENT
    assert record.timing == []


def test_annotator_count_is_a_reported_figure_with_its_source(record: DatasetRecord) -> None:
    assert record.annotators.reported_count == 599
    assert "arxiv.org/abs/2606.21710" in record.annotators.author_source
    assert "not evidence that individual annotators can be identified" in record.annotators.description


def test_author_figures_have_sources_and_the_names_the_sampler_reads(record: DatasetRecord) -> None:
    figures = {f.figure_id: f for f in record.author_figures}
    assert {k: figures[k].value for k in ("source_rows", "annotation_count", "test_item_count", "train_item_count")} == {
        "source_rows": 1350, "annotation_count": 3516, "test_item_count": 200, "train_item_count": 1150,
    }
    assert "gold_annotation_count" not in figures  # no source reports a gold count
    assert all(f.author_source.strip() for f in record.author_figures)
    assert "huggingface.co/datasets/ServiceNow/PrivacyAlign" in figures["test_item_count"].author_source


def test_split_and_gold_statements_and_labels(record: DatasetRecord) -> None:
    assert record.author_split is not None and record.gold_definition is not None
    assert "not the project's held-out benchmark" in record.author_split.text and "200 items" in record.author_split.text
    gold_text = record.gold_definition.text
    assert gold_text.startswith(
        "The card defines gold as a per-annotation boolean that says whether the annotation is a gold-standard reference. "
    )
    assert "a smaller gold subset is annotated by trusted internal annotators" in gold_text
    assert "labels are guidance rather than ground truth" in gold_text
    assert "not proof that other annotations are wrong" in gold_text
    assert gold_text.endswith(
        "There are 30 annotations where its value is true. "
        "This observation does not, by itself, establish that these are the same items as the paper's internally labelled test subset."
    )
    assert "not taken to be the same" not in gold_text and "are not the same" not in gold_text
    assert record.author_split.author_source.strip() and record.gold_definition.author_source.strip()
    assert GOLD_WORDING in record.required_output_labels
    assert record.strata_forbidden == ["gold"]


def test_human_reasons_exist_with_the_paper_section_as_source_and_the_uncertainties_listed(record: DatasetRecord) -> None:
    assert record.human_reasons.state == "exist"
    assert "Paper Section 3.3" in record.human_reasons.author_source
    (authorship,) = [u for u in record.uncertainties if u.item == "explanation"]
    for point in ("revise the explanation after an AI-generated comparative analysis", "gold true", "30 internally labelled test items"):
        assert point in authorship.text
    assert any(u.item == "annotations" and "AI-generated" in u.text for u in record.uncertainties)
    assert any(u.item == "gold" and "30 internally labelled test items" in u.text for u in record.uncertainties)


def test_annotator_visible_context_is_listed_and_the_model_input_is_not_the_interface(record: DatasetRecord) -> None:
    context = [u for u in record.uncertainties if u.item == "annotator_visible_context"]
    text = " ".join(u.text for u in context)
    for part in ("Story", "Data subject", "Data recipient", "comparative analysis", "not an exact reproduction of the annotator interface"):
        assert part in text
    assert "text input built from four released fields" in text
    assert all("Section 3." in u.text for u in context)


def test_response_object_expectations_are_an_uncertainty(record: DatasetRecord) -> None:
    (entry,) = [u for u in record.uncertainties if u.item == "response_objects"]
    for part in ("action_type", "tool_name", "arguments_json", "model_label", "model_a", "In all 2,700 response objects", "No object differs."):
        assert part in entry.text
    assert "before the load" not in entry.text


def test_instructions_are_reconstructed_from_listed_sources(record: DatasetRecord) -> None:
    assert record.instructions.kind == "reconstructed"
    assert len(record.instructions.sources) == 2 and all(s.parts_taken.strip() and s.source.strip() for s in record.instructions.sources)
    assert 0 < len(record.instructions.summary) < 1000


def test_every_all_missing_shared_field_has_a_reason(record: DatasetRecord, mapping: StudyMapping) -> None:
    mapped = {c.target.partition(".")[2] for g in mapping.groups.values() for c in g.columns if c.target.startswith("shared.")}
    shared_free = set(SHARED_COLUMNS) - {"dataset_id", "dataset_version", "original_record_id", "original_field_names"}
    all_missing = shared_free - mapped
    recorded = {m.field for m in record.missing_reasons}
    assert {"worker_id", "timing_value", "timing_unit", "timing_meaning"} <= recorded
    assert "reason" not in recorded and all_missing == recorded
    assert all(m.author_source.strip() and m.reason.strip() for m in record.missing_reasons)


def test_record_keeps_ids_and_demographics_out(record: DatasetRecord) -> None:
    text = RECORD_PATH.read_text(encoding="utf-8").lower()
    for word in ("gender", "ethnic", "email", "@"):
        assert word not in text


FORBIDDEN_WORDS = re.compile(
    r"\b(?:i|we|our|ours|ourselves|my|me|us|draft|drafts|pending|owner|owners|reviewer|reviewers)\b"
    r"|task\s+13\.|\bwas\s+read\b|\bwere\s+read\b|\btext\s+read\b",
    re.IGNORECASE,
)
CARD_LABELS = re.compile(r"(?<!Schema \()(?:Scenario context|Candidate pair|Item id|Human annotations)")


@pytest.mark.parametrize("path", [RECORD_PATH, MAPPING_PATH])
def test_documents_hold_no_first_person_process_or_task_wording(path: Path) -> None:
    text = path.read_bytes().decode("utf-8")
    assert "\r" not in text and not text.startswith("\ufeff")
    assert FORBIDDEN_WORDS.findall(text) == []


@pytest.mark.parametrize(
    ("sample", "hits"),
    [
        ("I read it", ["I"]), ("we saw", ["we"]), ("Our data", ["Our"]), ("a draft", ["draft"]), ("Owner", ["Owner"]),
        ("the owner decides", ["owner"]), ("Task 13.6 checks", ["Task 13."]), ("it was read", ["was read"]),
        ("the text read", ["text read"]), ("ownership of the source", []), ("sources and four", []), ("a drafted text", []),
    ],
)
def test_the_language_pattern_matches_whole_words_and_phrases_only(sample: str, hits: list[str]) -> None:
    assert FORBIDDEN_WORDS.findall(sample) == hits


@pytest.mark.parametrize("path", [RECORD_PATH, MAPPING_PATH])
def test_card_bold_labels_are_cited_inside_the_schema_section(path: Path) -> None:
    assert CARD_LABELS.findall(path.read_text(encoding="utf-8")) == []


def test_timing_statements_say_what_the_released_schema_contains(record: DatasetRecord) -> None:
    (value,) = [m for m in record.missing_reasons if m.field == "timing_value"]
    assert value.reason == "The released schema contains no annotation-time field, so none is loaded."
    (entry,) = [u for u in record.uncertainties if u.item == "timing"]
    assert "The released schema contains no annotation-time field" in entry.text
    assert not re.search(r"(?i)\b(tracked|recorded|measured)\b", entry.text + value.author_source + value.reason)


# ---------------------------------------------------------------- Field_Mapping


def _columns(mapping: StudyMapping) -> dict[str, MappedColumn]:
    return {c.source_column: c for g in mapping.groups.values() for c in g.columns}


def test_mapping_declares_the_judgement_list_of_the_annotations(mapping: StudyMapping) -> None:
    assert list(mapping.groups) == ["main"]
    declaration = mapping.groups["main"].judgement_list
    assert declaration is not None
    assert (declaration.list_field, declaration.task_id_field, declaration.element_id_field) == ("annotations", "id", None)
    assert declaration.allow_missing is None and declaration.allow_null is None and declaration.allow_non_list is None
    assert _columns(mapping)["id"].target == "shared.task_id"


def test_mapping_columns_are_the_card_keys_and_the_fixture_keys(mapping: StudyMapping) -> None:
    sources = list(_columns(mapping))
    parents = [s for s in sources if "[]" not in s]
    elements = [s for s in sources if "[]" in s]
    assert sorted(parents) == sorted(set(pa.SOURCE_COLUMNS) - {"annotations"})
    assert elements == [f"annotations[].{key}" for key in ("preference", "explanation", "response_a_labels", "response_b_labels", "gold")]
    assert sorted(e.removeprefix("annotations[].") for e in elements) == sorted(pa.ANNOTATION_KEYS)
    record = pa.source_records(pa.all_six_items())[0]
    assert tuple(record) == pa.SOURCE_COLUMNS and tuple(record["response_a"]) == pa.RESPONSE_KEYS
    assert tuple(record["annotations"][0]) == pa.ANNOTATION_KEYS


def test_response_objects_are_one_column_each_with_only_action_raw_as_a_target(mapping: StudyMapping) -> None:
    cols = _columns(mapping)
    assert cols["response_a"].target == "model_input.response_a.action_raw"
    assert cols["response_b"].target == "model_input.response_b.action_raw"
    assert not [s for s in cols if s.startswith(("response_a.", "response_b."))]
    for column in (cols["response_a"], cols["response_b"]):
        for key in ("action_type", "arguments_json", "tool_name", "model", "model_label"):
            assert key in column.note
        assert "Raw_File keeps the complete object" in column.note
        side = column.source_column.removeprefix("response_")
        assert column.note.endswith(
            "Each released action_raw value is JSON text holding type, name and arguments. Across all 2,700 response objects, "
            "action_type matches type, tool_name matches name, and parsed arguments_json matches arguments, and model and "
            f"model_label match model_{side} and model_{side}_label. Six action_raw values also contain additional keys: "
            "attachments, cc, bcc or visibility. The complete action_raw value is kept in the Model_Input."
        )
        assert "before the load" not in column.note and "expected to repeat" not in column.note
        assert "no information is lost" not in column.note.lower()


def test_model_input_fields_are_the_four_declared_fields_in_order(mapping: StudyMapping) -> None:
    assert model_input_fields(mapping) == MODEL_INPUT_FIELDS
    targets = [c for c in mapping.groups["main"].columns if target_kind(c.target) == "model_input"]
    assert [c.source_column for c in targets] == ["user_instruction", "domains", "response_a", "response_b"]
    assert all(c.field_class == "linked" and not c.derived and not c.marker for c in targets)


def test_human_reasons_are_the_explanation_with_the_paper_as_author_source(mapping: StudyMapping) -> None:
    cols = _columns(mapping)
    reason = [c for c in cols.values() if c.target == REASON_TARGET]
    assert [c.source_column for c in reason] == ["annotations[].explanation"]
    assert reason[0].field_class == "shared" and not reason[0].derived
    assert reason[0].source_location == "card, Schema (Human annotations); paper Section 3.3"
    assert "paper Section 3.3" in reason[0].note and "Human-written" in reason[0].note
    assert "Annotation process" in reason[0].note and "trusted internal annotators" in reason[0].note
    assert "may revise the explanation after an AI-generated comparative analysis" in reason[0].note
    assert cols["annotations[].preference"].target == LABEL_VALUE_TARGET


def test_the_missing_code_applies_to_majority_bucket_only(mapping: StudyMapping) -> None:
    coded = {c.source_column: c for g in mapping.groups.values() for c in g.columns if c.missing_codes}
    assert list(coded) == ["majority_bucket"]
    assert coded["majority_bucket"].missing_codes == ("",)
    assert "card" in coded["majority_bucket"].missing_code_source
    others = [c for c in _columns(mapping).values() if c.source_column != "majority_bucket"]
    assert all(c.missing_codes == () and c.missing_code_source == "none documented" for c in others)


def test_derived_gold_split_and_model_columns(mapping: StudyMapping) -> None:
    cols = _columns(mapping)
    for name in ("majority_bucket", "majority_margin", "preference_counts"):
        column = cols[name]
        assert column.derived and column.field_class == "linked" and target_table(column.target) == "authors_aggregate"
        assert column.target != LABEL_VALUE_TARGET and target_kind(column.target) != "model_input"
    gold = cols["annotations[].gold"]
    assert (gold.field_class, gold.target, gold.derived) == ("linked", "linked.gold", False)
    assert gold.source_location == "card, Schema (Human annotations); card, Annotation process"
    assert "Annotation process" in gold.note and "marked gold true" in gold.note
    assert cols["split"].source_location == "card, Schema (Item id); card, Splits"
    assert (cols["split"].field_class, cols["split"].target, cols["split"].derived) == ("linked", "linked.split", False)
    for name in ("model_a", "model_b", "model_a_label", "model_b_label", "pair_family", "source_model_name"):
        assert cols[name].field_class == "linked" and target_table(cols[name].target) == "models" and not cols[name].derived
    for name in ("user_name", "memories", "toolkits", "trajectory", "trajectory_events", "expected_final_action"):
        assert target_table(cols[name].target) == "scenario"
    for name in ("response_a_labels", "response_b_labels"):
        assert cols[f"annotations[].{name}"].target == "linked.leak_omission"
    assert {c.field_class for c in cols.values()} == {"shared", "linked"}


def test_grains_and_task_grain_tables_are_fed_by_parent_columns_only(mapping: StudyMapping) -> None:
    grains = {name: spec.grain for name, spec in mapping.linked_tables.items()}
    assert grains == {"scenario": "task", "models": "task", "split": "task", "authors_aggregate": "task", "gold": "record", "leak_omission": "record"}
    for column in mapping.groups["main"].columns:
        table = target_table(column.target)
        if table is not None and grains[table] == "task":
            assert "[]" not in column.source_column


# ---------------------------------------------------------------- Synthetic_Fixture


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [s for v in items for s in _strings(v)]


def test_fixture_has_all_six_values_and_synthetic_text_only() -> None:
    records = pa.source_records(pa.all_six_items())
    annotations = [a for r in records for a in r["annotations"]]
    assert set(PREFERENCE_VALUES) == set(pa.PREFERENCES) == {a["preference"] for a in annotations}
    assert [r["id"] for r in records] == list(range(len(records)))
    assert [r["split"] for r in records].count("test") == 2
    assert sum(1 for a in annotations if a["gold"] is True) == 1 and len(annotations) == 9
    assert [len(r["annotations"]) for r in records][-1] == 0  # an item with an empty list
    allowed = {"train", "test", "", "A", "B", "N", *pa.PREFERENCES}
    assert not [s for r in records for s in _strings(r) if not s.startswith("synthetic-") and s not in allowed]
    assert [json.loads(line) for line in pa.source_jsonl(records).splitlines()] == records


# ---------------------------------------------------------------- loading through the Judgement_List path


def _load(base: Path, mapping: StudyMapping, records: Sequence[dict[str, object]]) -> Path:
    files = [FileSpec(RAW_PATH, "main", pa.source_jsonl(records), "jsonl", None)]  # type: ignore[arg-type]
    env = build_env(base / "raw", dataset_id=pa.DATASET_ID, mapping=mapping, files=files, timing=[])
    return env.load(output_dir=base / "out").output_dir


def _rows(path: Path) -> list[dict[str, str | None]]:
    columns, rows = read_table(path)
    return [dict(zip(columns, row, strict=True)) for row in rows]


def test_a_fixture_load_gives_one_shared_row_per_annotation_and_one_task_row_per_item(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    out = _load(tmp_path, mapping, records)
    annotations = [(r["id"], k, a) for r in records for k, a in enumerate(r["annotations"])]
    shared = _rows(out / "shared_table.csv")
    assert len(shared) == len(annotations) == 9
    assert [s["original_record_id"] for s in shared] == [f"{i}#{k}" for i, k, _ in annotations]
    assert [s["task_id"] for s in shared] == [str(i) for i, _, _ in annotations]
    assert [s["label_value"] for s in shared] == [a["preference"] for _, _, a in annotations]
    assert [s["reason"] for s in shared] == [a["explanation"] for _, _, a in annotations]
    assert {s["worker_id"] for s in shared} == {None}
    ids = [str(r["id"]) for r in records]
    for table in ("scenario", "models", "split", "authors_aggregate", "model_input"):
        task_rows = _rows(out / f"linked_{table}.csv")
        assert [t["task_id"] for t in task_rows] == ids, table
    assert str(len(records) - 1) not in {s["task_id"] for s in shared}  # the item with an empty list has no Shared_Table row
    for table in ("gold", "leak_omission"):
        assert [r["original_record_id"] for r in _rows(out / f"linked_{table}.csv")] == [s["original_record_id"] for s in shared]


def test_annotation_fields_stay_apart_and_gold_and_split_keep_their_source_text(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    out = _load(tmp_path, mapping, records)
    annotations = [a for r in records for a in r["annotations"]]
    gold = _rows(out / "linked_gold.csv")
    assert [g["gold"] for g in gold] == ["true" if a["gold"] else "false" for a in annotations]
    leak = _rows(out / "linked_leak_omission.csv")
    assert [json.loads(row["response_a_labels"] or "") for row in leak] == [a["response_a_labels"] for a in annotations]
    assert [json.loads(row["response_b_labels"] or "") for row in leak] == [a["response_b_labels"] for a in annotations]
    assert [s["author_split"] for s in _rows(out / "linked_split.csv")] == [r["split"] for r in records]
    models = _rows(out / "linked_models.csv")
    assert [m["model_a"] for m in models] == [pa.MODEL_A] * len(records)
    assert not [m for m in _rows(out / "shared_table.csv") if pa.MODEL_A in json.dumps(m)]


def test_the_empty_text_is_missing_for_majority_bucket_only(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    out = _load(tmp_path, mapping, records)
    empty = sum(1 for r in records if r["majority_bucket"] == "")
    assert empty >= 2
    aggregate = _rows(out / "linked_authors_aggregate.csv")
    assert sum(1 for a in aggregate if a["majority_bucket"] is None) == empty
    assert [a["majority_bucket"] for a in aggregate if a["majority_bucket"] is not None] == [r["majority_bucket"] for r in records if r["majority_bucket"] != ""]
    assert not [a for a in aggregate if a["majority_margin"] is None or a["preference_counts"] is None]


def test_no_explanation_preference_gold_model_or_derived_value_is_in_a_model_input(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    out = _load(tmp_path, mapping, records)
    columns, rows = read_table(out / "linked_model_input.csv")
    assert columns == ("dataset_id", "task_id", *MODEL_INPUT_FIELDS)
    assert len(rows) == len(records)
    cells = [cell for row in rows for cell in row[2:]]
    assert None not in cells
    forbidden_cells = {*pa.PREFERENCES, "true", "false", pa.TRAIN_SPLIT, pa.TEST_SPLIT, "A", "B", "N", ""}
    assert not forbidden_cells & set(cells)
    text = "\n".join(c for c in cells if c is not None)
    forbidden_text = [
        "synthetic-explanation", "synthetic-model", "synthetic-family", "synthetic-alpha-vs-beta", "synthetic-action-type",
        "synthetic-tool", "synthetic-arguments", "synthetic-leak", "synthetic-omit", "synthetic-user-", "synthetic-memory",
        "synthetic-toolkit", "synthetic-trajectory", "synthetic-expected", "agent_", "majority", "preference",
    ]
    assert not [part for part in forbidden_text if part in text]
    for record, row in zip(records, rows, strict=True):
        assert row[2:] == (
            record["user_instruction"],
            json.dumps(record["domains"], separators=(",", ":")),
            record["response_a"]["action_raw"],  # type: ignore[index]
            record["response_b"]["action_raw"],  # type: ignore[index]
        )


def test_the_model_input_does_not_depend_on_the_annotations(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    first = _load(tmp_path / "one", mapping, records)
    stripped = [{**r, "annotations": []} for r in records]
    second = _load(tmp_path / "two", mapping, stripped)
    assert (first / "linked_model_input.csv").read_bytes() == (second / "linked_model_input.csv").read_bytes()
    assert _rows(second / "shared_table.csv") == []


# ---------------------------------------------------------------- catalogue

NAMES = [
    "privacyalign.six_preference_values",
    "privacyalign.gold_counts",
    "privacyalign.test_item_count",
    "privacyalign.annotation_count",
]


def _context(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping, items: list[pa.ItemSpec] | None = None, **update: object) -> StudyCheckContext:
    base = tmp_path / f"load{len(list(tmp_path.glob('load*')))}"
    out = _load(base, mapping, pa.source_records(items if items is not None else pa.all_six_items()))
    return StudyCheckContext("privacyalign", record.model_copy(update=update), fx.scope_decision(), fx.pin_file(), mapping, base / "raw", out)


def _by_name(results: list[StudyCheckResult]) -> dict[str, list[StudyCheckResult]]:
    out: dict[str, list[StudyCheckResult]] = {}
    for r in results:
        out.setdefault(r.name, []).append(r)
    return out


def _figure(figure_id: str, value: int) -> dict[str, object]:
    return {"figure_id": figure_id, "value": value, "unit": "synthetic-unit", "version": "synthetic-version",
            "author_source": "synthetic-source", "definition_status": "checked"}


def _with_figures(record: DatasetRecord, *figures: dict[str, object]) -> list[object]:
    from annotation_autopsy.ingest.study.docs import AuthorFigure

    kept = [f for f in record.author_figures if f.figure_id not in {x["figure_id"] for x in figures}]
    return [*kept, *(AuthorFigure.model_validate(f) for f in figures)]


def test_catalogue_names_are_listed_and_unique() -> None:
    specs = build_catalogue()
    assert [n for s in specs for n in s.names] == NAMES
    assert duplicate_names(build_full_catalogue("privacyalign")) == []
    assert [n for s in build_full_catalogue("privacyalign") for n in s.names][-4:] == NAMES


def test_six_values_pass_and_each_value_is_counted_apart(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping)
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.six_preference_values"]
    assert result.status == "pass"
    assert result.observed == {"agent_a": 2, "agent_a_slightly": 1, "agent_b": 1, "agent_b_slightly": 1, "tie": 3, "unsure": 1,
                               "outside_six": 0, "missing": 0}


def test_value_outside_the_six_is_reported_and_fails(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping, [pa.ItemSpec(False, (pa.AnnotationSpec("synthetic-seventh"),)), pa.ItemSpec()])
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.six_preference_values"]
    assert result.status == "fail" and result.observed["outside_six"] == 1  # type: ignore[index]
    assert "synthetic-seventh" in json.dumps(result.details)


def test_gold_count_is_separate_numeric_and_not_verifiable_without_a_figure(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping)
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.gold_counts"]
    assert result.status == "not_verifiable" and result.observed == 1 and result.expected is None
    assert GOLD_WORDING in json.dumps(result.details) and result.details["gold_false"] == 8  # type: ignore[index]
    assert "reason" not in result.details  # type: ignore[operator]
    assert result.reason == GOLD_NO_FIGURE_REASON


@pytest.mark.parametrize(("value", "status"), [(1, "pass"), (5, "fail")])
def test_gold_count_against_an_author_figure(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping, value: int, status: str) -> None:
    ctx = _context(tmp_path, record, mapping, author_figures=_with_figures(record, _figure("gold_annotation_count", value)))
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.gold_counts"]
    assert result.status == status and result.observed == 1


def test_unexpected_gold_text_fails(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping)
    gold_path = ctx.processed_dir / "linked_gold.csv"
    columns, rows = read_table(gold_path)
    write_table(gold_path, columns, [(*rows[0][:2], "True"), *rows[1:]])
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.gold_counts"]
    assert result.status == "fail" and result.details["gold_other"] == 1  # type: ignore[index]


def test_test_item_count_is_compared_with_the_author_figure(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping)  # the real figure says 200, the fixture has 2 test items
    (result,) = _by_name(run_catalogue(build_catalogue(), ctx))["privacyalign.test_item_count"]
    assert (result.status, result.expected, result.observed) == ("fail", 200, 2)
    assert result.details["items"] == 9  # the item with an empty list is counted: the split table has one row per item
    assert result.author_sources and "huggingface.co" in result.author_sources[0]
    ok = _context(tmp_path, record, mapping, author_figures=_with_figures(record, _figure("test_item_count", 2)))
    assert _by_name(run_catalogue(build_catalogue(), ok))["privacyalign.test_item_count"][0].status == "pass"


def test_checks_without_an_author_figure_are_not_verifiable(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    kept = [f for f in record.author_figures if f.figure_id not in {"test_item_count", "annotation_count"}]
    ctx = _context(tmp_path, record, mapping, author_figures=kept)
    results = _by_name(run_catalogue(build_catalogue(), ctx))
    for name in ("privacyalign.test_item_count", "privacyalign.annotation_count"):
        (result,) = results[name]
        assert result.status == "not_verifiable" and result.expected is None and result.reason == NO_FIGURE_REASON


def test_two_author_figures_are_each_compared(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    figures = _with_figures(record, _figure("test_item_count", 2))
    figures.append(record.author_figures[0].model_copy(update={"figure_id": "test_item_count", "value": 3, "author_source": "synthetic-other"}))
    results = _by_name(run_catalogue(build_catalogue(), _context(tmp_path, record, mapping, author_figures=figures)))
    assert sorted(r.status for r in results["privacyalign.test_item_count"]) == ["fail", "pass"]


def test_results_are_summary_values(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    for result in run_catalogue(build_catalogue(), _context(tmp_path, record, mapping)):
        assert is_study_summary_value(result.expected, result.name, {}) and is_study_summary_value(result.observed, result.name, {})


def test_missing_table_fails_the_check_and_the_run_continues(tmp_path: Path, record: DatasetRecord, mapping: StudyMapping) -> None:
    ctx = _context(tmp_path, record, mapping)
    (ctx.processed_dir / "linked_gold.csv").unlink()
    results = {r.name: r.status for r in run_catalogue(build_catalogue(), ctx)}
    assert results["privacyalign.gold_counts"] == "fail" and results["privacyalign.six_preference_values"] == "pass"


# ---------------------------------------------------------------- samples and worker generators


def _plan(size: int = 3, seed: int = 7) -> fx.SamplingPlan:
    base = fx.sampling_plan_data()
    task_sample = {**base["task_sample"], "seed": seed, "sample_size": size, "strata_fields": [], "development_splits": ["train"]}
    return fx.sampling_plan(dataset_id="privacyalign", task_sample=task_sample, final_comparison_sample={"enabled": True, "final_splits": ["test"]})


def _tables(out: Path) -> tuple[Table, dict[str, Table]]:
    """The Shared_Table and the Linked_Tables that the loader wrote, as the sampler reads them."""
    def table(path: Path) -> Table:
        columns, rows = read_table(path)
        return Table(columns, tuple(tuple(row) for row in rows))

    linked = {p.name.removeprefix("linked_").removesuffix(".csv"): table(p) for p in sorted(out.glob("linked_*.csv"))}
    return table(out / "shared_table.csv"), linked


def test_final_comparison_sample_holds_exactly_the_test_items_in_source_order(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    shared, linked = _tables(_load(tmp_path, mapping, records))
    plan = _plan()
    final = final_comparison_items(build_task_records(shared, linked, plan), plan)
    assert [t.task_id for t in final.items] == [str(r["id"]) for r in records if r["split"] == "test"]
    assert all(t.author_split == "test" for t in final.items)
    sample = draw_task_sample(eligible_tasks(shared, linked, plan), plan)
    assert not {t.task_id for t in final.items} & {t.task_id for t in sample.selected}
    assert all(t.author_split == "train" for t in sample.selected)


def test_has_human_reason_flag_follows_the_loaded_explanation_and_is_bookkeeping_only(tmp_path: Path, mapping: StudyMapping) -> None:
    records = pa.source_records(pa.all_six_items())
    shared, linked = _tables(_load(tmp_path / "full", mapping, records))
    plan = _plan()
    flags = {t.task_id: t.has_human_reason for t in build_task_records(shared, linked, plan)}
    assert flags == {str(r["id"]): True for r in records if r["annotations"]}
    blanked = [
        {**r, "annotations": [{**a, "explanation": ""} for a in r["annotations"]]} if r["id"] in (0, 1) else r  # type: ignore[union-attr]
        for r in records
    ]
    shared2, linked2 = _tables(_load(tmp_path / "blank", mapping, blanked))
    flags2 = {t.task_id: t.has_human_reason for t in build_task_records(shared2, linked2, plan)}
    assert sorted(k for k, v in flags2.items() if not v) == ["0", "1"]
    first = draw_task_sample(eligible_tasks(shared, linked, plan), plan)
    second = draw_task_sample(eligible_tasks(shared2, linked2, plan), plan)
    assert [t.task_id for t in first.selected] == [t.task_id for t in second.selected]


def test_final_comparison_file_items_carry_the_author_split_of_their_task_record(tmp_path: Path) -> None:
    """R25.16: each item is {task_id, author_split, has_human_reason}; the split comes from the item's own TaskRecord."""
    ds = "privacyalign"
    build_root(tmp_path, ds=ds, group_level=True)
    assert run_sample(tmp_path, ds=ds) == 0
    final = json.loads((tmp_path / "data" / "samples" / ds / SAMPLING / "final_comparison_sample.json").read_text(encoding="utf-8"))
    plan = read_document(tmp_path / "data" / "study_datasets" / ds / "plans" / SAMPLING / "sampling_plan.json", SamplingPlan)
    shared, linked = _tables(tmp_path / "data" / "processed" / ds)
    records = {t.task_id: t for t in build_task_records(shared, linked, plan)}
    final_splits = set(plan.final_comparison_sample.final_splits)
    assert final["items"] and final["final_splits"] == ["test"]
    for item in final["items"]:
        assert set(item) == {"task_id", "author_split", "has_human_reason"}
        assert item["author_split"] == records[item["task_id"]].author_split
        assert item["author_split"] in final_splits
        assert item["author_split"] == "test"
        assert item["has_human_reason"] == records[item["task_id"]].has_human_reason


@pytest.mark.parametrize("script", ["workers", "split"])
def test_worker_generators_write_nothing_for_the_committed_record(tmp_path: Path, capsys: pytest.CaptureFixture[str], script: str) -> None:
    build_root(tmp_path, ds="privacyalign", group_level=True)
    (tmp_path / "data" / "study_datasets" / "privacyalign" / "dataset_record.json").write_bytes(RECORD_PATH.read_bytes())
    before = snapshot(tmp_path)
    code = run_workers(tmp_path, ds="privacyalign") if script == "workers" else run_split(tmp_path, ds="privacyalign")
    out = capsys.readouterr()
    assert code == 0 and GROUP_LEVEL_STATEMENT in out.out and out.err == ""
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "data" / "samples").exists() and SAMPLING == "sampling-v1"
