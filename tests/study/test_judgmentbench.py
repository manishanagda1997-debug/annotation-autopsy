"""JudgmentBench: committed draft documents, CRLF fixture and catalogue.

No real data, no network and no model call. The drafted Field_Mapping is read as it is. The Scope_Decision
used for loading is synthetic: it keeps the path, group, format, delimiter and model_id of every collected
file of the draft and replaces only the licence entries. The Dataset_Record used for loading is synthetic,
with the timing entries of the draft. The Synthetic_Fixture (``tests/fixtures/study_judgmentbench.py``)
uses CRLF line endings and holds quoted cells with an embedded CRLF.

Worker IDs are the exact source text in the gitignored processed outputs. The permitted output columns for
a human annotator ID are the Shared_Table ``worker_id``, the research-only key, the ``annotator_id`` column
of the assignment Linked_Table and ``corresponding_annotator_ref`` of the Model_Evaluation_Table.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from annotation_autopsy.ingest.identity import make_git_runner
from annotation_autopsy.ingest.study.checks.catalogue import build_full_catalogue, duplicate_names
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext
from annotation_autopsy.ingest.study.checks.judgmentbench import CHECK_NAME, build_catalogue, check_autograder_not_workers
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import DatasetRecord, ScopeDecision, dumps_document, read_document
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, read_study_mapping
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.tables import read_table, write_table
from tests.fixtures import study_judgmentbench as jb
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import COMMIT, Env

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "data" / "study_datasets" / "judgmentbench"
RECORD_PATH = FOLDER / "dataset_record.json"
SCOPE_PATH = FOLDER / "scope_decision.json"
MAPPING_PATH = FOLDER / "field_mapping.md"
PINNED = "e4ae23e37c50065d4740b35bf7643616b709e436"
TIMING_MEANING = "elapsed time that may include time away"
ATTRIBUTES_NAME = "judgmentbench_attributes_research_only.csv"
REFERENCE = "corresponding_annotator_ref"
MODEL_IDS = {
    jb.GPT_RUBRIC: "gpt-5.4", jb.GPT_COMPARATIVE: "gpt-5.4", jb.GPT_ITEMS: "gpt-5.4",
    jb.MINI_RUBRIC: "gpt-5.4-mini", jb.MINI_COMPARATIVE: "gpt-5.4-mini", jb.MINI_ITEMS: "gpt-5.4-mini",
}
PERMITTED = {
    ("shared_table.csv", "worker_id"),
    (ATTRIBUTES_NAME, "worker_id"),
    ("linked_assignment.csv", "annotator_id"),
    ("model_evaluation.csv", REFERENCE),
}
SYNTHETIC_IDS = (*jb.ANNOTATOR_IDS, jb.REFERENCE_ONLY_ID)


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


def synthetic_scope(draft: ScopeDecision) -> ScopeDecision:
    """The collected files of the draft with their path, group, format, delimiter and model_id; synthetic licence."""
    files = [
        fx.scope_file_data(path=f.path, group=f.group, format=f.format, delimiter=f.delimiter, model_id=f.model_id)
        for f in draft.files
        if f.role == "collect"
    ]
    return fx.scope_decision(files=files)


def build(root: Path, draft_scope: ScopeDecision, draft_record: DatasetRecord, mapping: StudyMapping) -> Env:
    paths = StudyPaths(root)
    entries = []
    for path, text in jb.FILES.items():
        body = text.encode("utf-8")
        target = paths.raw_dir(jb.DATASET_ID).joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        entries.append(fx.pin_entry_data(path=path, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
                                         revision=COMMIT, identifiers=[], unclassified=[]))
    pin = fx.pin_file(revision_kind="commit", revision=COMMIT, manifest_format=None, entries=entries)
    timing = [t.model_dump(mode="json") for t in draft_record.timing]
    record = fx.dataset_record(dataset_id=jb.DATASET_ID, timing=timing)
    return Env(root, paths, mapping, record, synthetic_scope(draft_scope), pin, jb.DATASET_ID)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory, scope: ScopeDecision, record: DatasetRecord,
           mapping: StudyMapping) -> Loaded:
    root = tmp_path_factory.mktemp("judgmentbench")
    env = build(root, scope, record, mapping)
    out = root / "data" / "processed" / jb.DATASET_ID
    env.load(output_dir=out, attributes_path=out / ATTRIBUTES_NAME)
    return Loaded(env, out)


def output_cells(loaded: Loaded) -> Iterator[tuple[str, str, str | None]]:
    """(table file, column, cell) of every CSV the load wrote, the research-only file included."""
    for path in sorted(loaded.out.glob("*.csv")):
        columns, rows = read_table(path)
        for row in rows:
            for column, cell in zip(columns, row, strict=True):
                yield path.name, column, cell


def worker_keys(loaded: Loaded) -> set[str | None]:
    return {r["worker_id"] for r in loaded.rows("shared_table.csv")}


def research_keys(loaded: Loaded) -> set[str | None]:
    return {r["worker_id"] for r in loaded.rows(ATTRIBUTES_NAME)}


# ---------------------------------------------------------------- draft Scope_Decision

COLLECTED = (
    jb.ANNOTATORS, jb.ASSIGNMENTS, jb.HUMAN_RUBRIC, jb.HUMAN_COMPARATIVE, jb.HUMAN_ITEMS,
    jb.GPT_RUBRIC, jb.GPT_COMPARATIVE, jb.GPT_ITEMS, jb.MINI_RUBRIC, jb.MINI_COMPARATIVE, jb.MINI_ITEMS, jb.OUTPUTS,
)


def test_scope_is_in_canonical_form(scope: ScopeDecision) -> None:
    assert SCOPE_PATH.read_bytes() == dumps_document(scope).encode("utf-8")


def test_scope_collects_the_twelve_files_with_their_real_paths(scope: ScopeDecision) -> None:
    collected = [f for f in scope.files if f.role == "collect"]
    assert [f.path for f in collected] == list(COLLECTED)
    assert all(f.format == "csv" and f.delimiter == "," and f.licence_entries for f in collected)
    assert set(jb.FILES) == set(COLLECTED)


def test_model_id_is_declared_per_autograder_file_only(scope: ScopeDecision) -> None:
    declared = {f.path: f.model_id for f in scope.files if f.model_id is not None}
    assert declared == MODEL_IDS


def test_scope_excludes_each_file_individually_with_a_reason(scope: ScopeDecision) -> None:
    excluded = [f for f in scope.files if f.role == "exclude"]
    assert all(f.reason for f in excluded)
    pdfs = [f for f in excluded if f.path.lower().endswith(".pdf")]
    assert len(pdfs) == 27 and len({f.path for f in pdfs}) == 27
    assert {f.reason for f in pdfs} == {"use in Stage 4 not decided"}
    paths = {f.path for f in excluded}
    assert {"base/tasks.csv", "base/rubric_items.csv", "base/documents.csv", "camera_ready_manifest.json",
            "human/annotator_experience_summary.csv"} <= paths
    assert sum(p.startswith("autograders/") for p in paths) == 18
    assert sum(p.startswith(("followup/", "supplemental/")) for p in paths) == 8
    assert not paths & {"README.md", "croissant.json", ".gitattributes", ".DS_Store"}
    assert not any(p.endswith("/") for p in paths)
    assert scope.allowed_redirect_hosts == ["us.aws.cdn.hf.co"]


# ---------------------------------------------------------------- draft Field_Mapping


def test_mapping_groups_match_the_collected_groups(mapping: StudyMapping, scope: ScopeDecision) -> None:
    assert set(mapping.groups) == {f.group for f in scope.files if f.role == "collect"}


def test_autograder_groups_have_model_targets_and_no_worker_target(mapping: StudyMapping, scope: ScopeDecision) -> None:
    model_groups = {f.group for f in scope.files if f.model_id is not None}
    assert model_groups == {"autograder_rubric", "autograder_comparative", "autograder_item_scores"}
    for group_id in model_groups:
        kinds = {target_kind(c.target) for c in mapping.groups[group_id].columns}
        assert kinds & {"model_eval", "model_expl"}, group_id
        assert not kinds & {"shared", "research"}, group_id
        assert "model_id" not in {c.source_column for c in mapping.groups[group_id].columns}
        assert "model_eval.model_id" not in {c.target for c in mapping.groups[group_id].columns}


def test_corresponding_annotator_id_targets_the_reference_only(mapping: StudyMapping) -> None:
    targets = {c.target for g in mapping.groups.values() for c in g.columns if c.source_column == "corresponding_annotator_id"}
    assert targets == {f"model_eval.{REFERENCE}"}


def test_annotator_id_routes(mapping: StudyMapping) -> None:
    def target(group: str) -> str:
        return next(c.target for c in mapping.groups[group].columns if c.source_column == "annotator_id")

    assert {target(g) for g in ("human_annotators", "human_rubric", "human_comparative")} == {"shared.worker_id"}
    assert target("human_assignments") == "linked.assignment"


# ---------------------------------------------------------------- draft Dataset_Record


def test_record_is_in_canonical_form(record: DatasetRecord) -> None:
    raw = RECORD_PATH.read_bytes()
    assert raw == dumps_document(record).encode("utf-8") and b"\r" not in raw


def test_record_statements(record: DatasetRecord) -> None:
    assert record.revision == PINNED
    assert record.licence_entries and {e.status for e in record.licence_entries} == {"confirmed"}
    assert all(e.permits_redistribution is True and e.recorded_by == "Manisha Nagda" and e.recorded_on == "2026-11-23"
               for e in record.licence_entries)
    assert {e.licence_id for e in record.licence_entries} == {"MIT"}
    assert record.worker_id_basis.route == "hash_only"  # type: ignore[union-attr]
    assert record.human_reasons.state == "unconfirmed"
    assert "model explanations and not human reasons" in record.human_reasons.author_source
    assert record.instructions.kind == "reconstructed"
    assert [s.source.split(" of ")[0] for s in record.instructions.sources] == ["README.md"]
    assert {m.field for m in record.missing_reasons} == {"task_type", "instructions_ref", "human_response", "label_type", "reason"}


def test_timing_meaning_text_is_recorded(record: DatasetRecord) -> None:
    (entry,) = record.timing
    assert (entry.field, entry.meaning, entry.unit) == ("time_spent_seconds", TIMING_MEANING, "s")


def test_project_documents_name_no_synthetic_annotator_id() -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in (RECORD_PATH, SCOPE_PATH, MAPPING_PATH))
    assert not [i for i in SYNTHETIC_IDS if i in text]


# ---------------------------------------------------------------- CRLF and model identifiers


def test_fixture_uses_crlf_and_the_embedded_crlf_survives(loaded: Loaded) -> None:
    for path, text in jb.FILES.items():
        assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", ""), path
    comments = [r["comment"] for r in loaded.rows("linked_human_rubric.csv")]
    assert jb.EMBEDDED_HUMAN_COMMENT in comments
    explanations = [r["explanation_text"] for r in loaded.rows("model_explanation.csv")]
    assert jb.EMBEDDED_MODEL_COMMENT in explanations


def test_every_model_row_carries_the_model_id_of_its_file(loaded: Loaded) -> None:
    evaluations = loaded.rows("model_evaluation.csv")
    explanations = loaded.rows("model_explanation.csv")
    assert {r["source_file"] for r in evaluations} == set(MODEL_IDS)
    for row in [*evaluations, *explanations]:
        assert row["model_id"] == MODEL_IDS[row["source_file"]]  # type: ignore[index]
    assert len(evaluations) == 2 + 1 + 2 + 2 + 1 + 1


# ---------------------------------------------------------------- blank comments

# The optional comment columns each group declares (README, Table Schema), with the explanation name the
# autograder groups give them. A group declares only the columns listed for it.
HUMAN_COMMENTS = {
    "human_rubric": (jb.HUMAN_RUBRIC, jb.HUMAN_RUBRIC_HEADER, jb.HUMAN_RUBRIC_ROWS, "linked_human_rubric.csv", ("comment",)),
    "human_comparative": (jb.HUMAN_COMPARATIVE, jb.HUMAN_COMPARATIVE_HEADER, jb.HUMAN_COMPARATIVE_ROWS,
                          "linked_human_comparative.csv", ("comment_a", "comment_b")),
}
AUTOGRADER_COMMENTS = {
    "autograder_rubric": (
        ((jb.GPT_RUBRIC, jb.GPT_RUBRIC_ROWS), (jb.MINI_RUBRIC, jb.MINI_RUBRIC_ROWS)),
        jb.AUTOGRADER_RUBRIC_HEADER, {"comment": "response_output"},
    ),
    "autograder_comparative": (
        ((jb.GPT_COMPARATIVE, jb.GPT_COMPARATIVE_ROWS), (jb.MINI_COMPARATIVE, jb.MINI_COMPARATIVE_ROWS)),
        jb.AUTOGRADER_COMPARATIVE_HEADER, {"comment_a": "response_a", "comment_b": "response_b"},
    ),
}


def test_declared_comment_columns_have_the_blank_missing_code(mapping: StudyMapping) -> None:
    declared = {g: ("comment",) if g.endswith("rubric") else ("comment_a", "comment_b")
                for g in (*HUMAN_COMMENTS, *AUTOGRADER_COMMENTS)}
    for group_id, columns in mapping.groups.items():
        comments = tuple(c for c in columns.columns if c.source_column.startswith("comment"))
        assert tuple(c.source_column for c in comments) == declared.get(group_id, ()), group_id  # none added
        for column in comments:
            assert column.missing_codes == ("",), (group_id, column.source_column)
            assert "is optional, so a blank cell is an absent comment" in column.missing_code_source


def test_blank_autograder_comment_adds_no_model_explanation_row(loaded: Loaded) -> None:
    rows = {r["explanation_id"]: r for r in loaded.rows("model_explanation.csv")}
    expected: dict[str, str] = {}
    blanks = 0
    for files, header, names in AUTOGRADER_COMMENTS.values():
        for path, source_rows in files:
            for number, row in enumerate(source_rows, start=1):
                for column, name in names.items():
                    text = row[header.index(column)]
                    if text == "":
                        blanks += 1
                        assert f"{path}#{number}:{name}" not in rows
                    else:
                        expected[f"{path}#{number}:{name}"] = text
    assert blanks == 3  # one blank each in comment, comment_a and comment_b of the autograder fixture files
    assert {k: r["explanation_text"] for k, r in rows.items()} == expected
    assert all(r["explanation_text"] != "" for r in rows.values())
    for column, name in {"comment": "response_output", "comment_a": "response_a", "comment_b": "response_b"}.items():
        assert any(k.endswith(f":{name}") for k in expected), column  # the other rows of the column still load


def test_blank_human_comment_is_stored_as_the_missing_value(loaded: Loaded) -> None:
    for path, header, source_rows, table, columns in HUMAN_COMMENTS.values():
        stored = {r["original_record_id"]: r for r in loaded.rows(table)}
        assert len(stored) == len(source_rows)
        for column in columns:
            values = [row[header.index(column)] for row in source_rows]
            assert "" in values and any(values), (path, column)  # a blank and a non-blank cell to compare
            for number, value in enumerate(values, start=1):
                got = stored[f"{path}#{number}"][column]
                assert got == (value if value != "" else None), (path, column, number)
                assert got != ""


def test_no_model_identifier_is_a_worker_key_or_research_value(loaded: Loaded) -> None:
    research_values = {cell for name, _, cell in output_cells(loaded) if name == ATTRIBUTES_NAME}
    for model_id in set(MODEL_IDS.values()):
        assert model_id not in worker_keys(loaded) and model_id not in research_values


# ---------------------------------------------------------------- annotator IDs


def test_human_annotator_ids_are_kept_exactly_as_worker_keys(loaded: Loaded) -> None:
    shared = loaded.rows("shared_table.csv")
    expected = [(f"{jb.HUMAN_RUBRIC}#{n}", row[1]) for n, row in enumerate(jb.HUMAN_RUBRIC_ROWS, start=1)]
    expected += [(f"{jb.HUMAN_COMPARATIVE}#{n}", row[1]) for n, row in enumerate(jb.HUMAN_COMPARATIVE_ROWS, start=1)]
    assert [(r["original_record_id"], r["worker_id"]) for r in shared] == expected


def test_one_annotator_id_is_the_same_across_human_tables_and_research_key(loaded: Loaded) -> None:
    rubric = {r[1] for r in jb.HUMAN_RUBRIC_ROWS}
    comparative = {r[1] for r in jb.HUMAN_COMPARATIVE_ROWS}
    assert jb.ALPHA in rubric & comparative and jb.CHARLIE in rubric & comparative
    assert worker_keys(loaded) == rubric | comparative
    assert research_keys(loaded) == set(jb.ANNOTATOR_IDS)
    assert worker_keys(loaded) <= research_keys(loaded)
    bravo = next(r for r in loaded.rows(ATTRIBUTES_NAME) if r["worker_id"] == jb.BRAVO)
    assert (bravo["title"], bravo["years_experience"], bravo["practice_areas"]) == (None, None, None)  # Not reported


def test_assignment_records_keep_annotator_id_and_add_no_shared_rows(loaded: Loaded) -> None:
    assignments = loaded.rows("linked_assignment.csv")
    assert [r["annotator_id"] for r in assignments] == [row[1] for row in jb.ASSIGNMENT_ROWS]
    assert [r["original_record_id"] for r in assignments] == [f"{jb.ASSIGNMENTS}#{n}" for n in range(1, 5)]
    assert assignments[0]["option_a_output_id"] is None and assignments[1]["output_id"] is None  # blank otherwise
    assert assignments[2]["time_spent_seconds"] == ""  # no documented missing code
    sources = {str(r["original_record_id"]).rpartition("#")[0] for r in loaded.rows("shared_table.csv")}
    assert sources == set(jb.HUMAN_RATING_FILES)
    assert len(loaded.rows("shared_table.csv")) == len(jb.HUMAN_RUBRIC_ROWS) + len(jb.HUMAN_COMPARATIVE_ROWS)
    assert len(loaded.rows("linked_outputs.csv")) == len(jb.OUTPUT_ROWS)


def test_corresponding_annotator_ref_is_in_the_evaluation_table_only(loaded: Loaded) -> None:
    evaluations = loaded.rows("model_evaluation.csv")
    refs = [(r["source_file"], r[REFERENCE]) for r in evaluations if r[REFERENCE] is not None]
    expected = [(path, row[1]) for path, rows in (
        (jb.GPT_RUBRIC, jb.GPT_RUBRIC_ROWS), (jb.GPT_COMPARATIVE, jb.GPT_COMPARATIVE_ROWS),
        (jb.MINI_RUBRIC, jb.MINI_RUBRIC_ROWS), (jb.MINI_COMPARATIVE, jb.MINI_COMPARATIVE_ROWS),
    ) for row in rows]
    assert sorted(refs) == sorted(expected)
    holders = {(name, column) for name, column, cell in output_cells(loaded) if column == REFERENCE}
    assert holders == {("model_evaluation.csv", REFERENCE)}


def test_reference_values_never_become_worker_keys(loaded: Loaded) -> None:
    keys = worker_keys(loaded) | research_keys(loaded)
    assert jb.REFERENCE_ONLY_ID not in keys
    assert worker_keys(loaded) == {r[1] for r in (*jb.HUMAN_RUBRIC_ROWS, *jb.HUMAN_COMPARATIVE_ROWS)}


def test_corresponding_annotator_id_is_no_output_column(loaded: Loaded) -> None:
    columns = {column for _, column, _ in output_cells(loaded)}
    for path in loaded.out.glob("*.csv"):
        columns |= set(read_table(path)[0])
    assert "corresponding_annotator_id" not in columns
    assert "corresponding_annotator_id" not in (loaded.out / "load_checks.json").read_text(encoding="utf-8")


def test_synthetic_ids_appear_only_in_the_permitted_columns(loaded: Loaded) -> None:
    found = {(name, column) for name, column, cell in output_cells(loaded)
             if cell is not None and any(i in cell for i in SYNTHETIC_IDS)}
    assert found <= PERMITTED and {("shared_table.csv", "worker_id"), ("linked_assignment.csv", "annotator_id")} <= found
    for name, column, cell in output_cells(loaded):
        if (name, column) in PERMITTED and cell is not None and any(i in cell for i in SYNTHETIC_IDS):
            assert cell in SYNTHETIC_IDS  # the exact text, never part of a longer value
    text = (loaded.out / "load_checks.json").read_text(encoding="utf-8")
    assert not [i for i in SYNTHETIC_IDS if i in text]


def test_item_score_rows_have_an_empty_task_id_and_their_columns(loaded: Loaded) -> None:
    items = [r for r in loaded.rows("model_evaluation.csv") if r["source_file"] in (jb.GPT_ITEMS, jb.MINI_ITEMS)]
    assert len(items) == len(jb.GPT_ITEM_ROWS) + len(jb.MINI_ITEM_ROWS)
    assert {r["task_id"] for r in items} == {None}
    got = [(r["annotation_id"], r["rubric_item_id"], r["score_order"], r["raw_value"], r["awarded_points"]) for r in items]
    assert got == [tuple(row) for row in (*jb.GPT_ITEM_ROWS, *jb.MINI_ITEM_ROWS)]
    human_items = loaded.rows("linked_human_item_scores.csv")
    assert [r["annotation_id"] for r in human_items] == [row[0] for row in jb.HUMAN_ITEM_ROWS]


def test_timing_value_comes_from_the_two_rating_files_with_its_meaning_key(loaded: Loaded) -> None:
    shared = loaded.rows("shared_table.csv")
    assert {(r["timing_unit"], r["timing_meaning"]) for r in shared} == {("s", "judgmentbench:time_spent_seconds")}
    assert [r["timing_value"] for r in shared] == [row[11] for row in jb.HUMAN_RUBRIC_ROWS] + [row[14] for row in jb.HUMAN_COMPARATIVE_ROWS]
    assert {t.meaning for t in loaded.env.record.timing} == {TIMING_MEANING}


# ---------------------------------------------------------------- catalogue


def _context(loaded: Loaded, processed: Path | None = None) -> StudyCheckContext:
    env = loaded.env
    return StudyCheckContext(env.dataset_id, env.record, env.scope, env.pin, env.mapping,
                             env.paths.raw_dir(env.dataset_id), processed or loaded.out)


def test_catalogue_has_the_one_check_and_no_duplicate_name() -> None:
    assert [n for spec in build_catalogue() for n in spec.names] == [CHECK_NAME]
    assert duplicate_names(build_full_catalogue("judgmentbench")) == []
    assert CHECK_NAME in [n for spec in build_full_catalogue("judgmentbench") for n in spec.names]


def test_autograder_not_workers_passes_on_the_fixture(loaded: Loaded) -> None:
    (result,) = check_autograder_not_workers(_context(loaded))
    assert result.status == "pass" and result.observed == 0, result.details


def test_autograder_not_workers_fails_when_a_model_id_is_a_worker(loaded: Loaded, tmp_path: Path) -> None:
    planted = tmp_path / "processed"
    shutil.copytree(loaded.out, planted)
    columns, rows = read_table(planted / "shared_table.csv")
    w = columns.index("worker_id")
    write_table(planted / "shared_table.csv", columns, [(*r[:w], "gpt-5.4", *r[w + 1:]) for r in rows])
    (result,) = check_autograder_not_workers(_context(loaded, planted))
    assert result.status == "fail" and any("gpt-5.4" in p for p in result.details["problems"])  # type: ignore[index, union-attr]


def test_autograder_not_workers_fails_when_the_reference_keeps_its_name(loaded: Loaded, tmp_path: Path) -> None:
    planted = tmp_path / "processed"
    shutil.copytree(loaded.out, planted)
    columns, rows = read_table(planted / "model_evaluation.csv")
    renamed = tuple("corresponding_annotator_id" if c == REFERENCE else c for c in columns)
    write_table(planted / "model_evaluation.csv", renamed, rows)
    (result,) = check_autograder_not_workers(_context(loaded, planted))
    assert result.status == "fail"


def test_autograder_not_workers_fails_when_the_mapping_makes_the_reference_a_worker(loaded: Loaded) -> None:
    from dataclasses import replace

    from annotation_autopsy.ingest.study.field_mapping import GroupMapping

    group = loaded.env.mapping.groups["autograder_rubric"]
    columns = tuple(replace(c, target="shared.worker_id") if c.target == f"model_eval.{REFERENCE}" else c
                    for c in group.columns)
    mapping = StudyMapping(loaded.env.mapping.dataset_id,
                           {**loaded.env.mapping.groups, group.group_id: GroupMapping(group.group_id, columns)},
                           loaded.env.mapping.linked_tables)
    env = loaded.env
    ctx = StudyCheckContext(env.dataset_id, env.record, env.scope, env.pin, mapping, env.paths.raw_dir(env.dataset_id), loaded.out)
    (result,) = check_autograder_not_workers(ctx)
    assert result.status == "fail" and any("shared.worker_id" in p for p in result.details["problems"])  # type: ignore[index, union-attr]


def test_load_checks_tables_do_not_list_the_research_file(loaded: Loaded) -> None:
    tables = json.loads((loaded.out / "load_checks.json").read_text(encoding="utf-8"))["tables"]
    assert ATTRIBUTES_NAME not in tables and "model_evaluation.csv" in tables


# ---------------------------------------------------------------- git


def _git() -> object:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("git or the repository is not available")
    return make_git_runner(ROOT)


@pytest.mark.parametrize("rel", [
    "data/processed/judgmentbench/shared_table.csv",
    f"data/processed/judgmentbench/{ATTRIBUTES_NAME}",
    "data/processed/judgmentbench/model_evaluation.csv",
])
def test_processed_outputs_are_ignored_by_the_repository_rules(rel: str) -> None:
    git = _git()
    line = git(["check-ignore", "-v", "--", rel])  # type: ignore[operator]
    source = line.split(":", 1)[0]
    assert source == ".gitignore", line


def test_no_tracked_file_is_under_data_processed() -> None:
    git = _git()
    assert git(["ls-files", "--", "data/processed"]).strip() == ""  # type: ignore[operator]
