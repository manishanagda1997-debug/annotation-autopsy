"""The ``### Shared rows`` opt-in of a Field_Mapping group (key-only Shared_Table rows; design C4, C5).

All values are invented. No real data, no network. The opt-in is generic: these tests use their own small flat
fixture and the Judgement_List fixture, never a study dataset.

What is shown:
* Enabled, a group whose only shared targets are ``shared.worker_id`` and ``shared.task_id`` writes exactly one
  Shared_Table row per source record, with both keys, the flat-file record ID ``<path>#<1-based number>`` and no
  other value, and its record-grain linked rows join to those rows by the record ID.
* Off by default: without the sub-section the same group writes no Shared_Table row, and ``load_checks.json`` has
  no ``key_only_shared_rows`` key. Mappings without the opt-in render and load as before.
* Refused, never silently ignored: a missing key, a model group, a Judgement list, another shared field and every
  malformed sub-section, both by the parser and, for a mapping built in code, by the loader before any output.
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.field_mapping import (
    SHARED_ROWS_HEADING,
    SHARED_ROWS_KEY,
    TABLES_HEADING,
    GroupMapping,
    LinkedTableSpec,
    MappedColumn,
    SharedRows,
    StudyMapping,
    StudyMappingError,
    parse_study_mapping,
)
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table
from tests.fixtures import study_judgement_lists as jl
from tests.support.study_loader_env import FileSpec, build_env, toy_mapping
from tests.support.study_mapping import (
    make_column,
    make_mapping,
    render_mapping,
    shared_rows_lines,
    shared_rows_table,
)

DATASET_ID = "optin"
SOURCE = "invented card, Data Format"
LOCATION = "section 2"
OPT_IN = SharedRows(SOURCE, LOCATION)
TABLES = (LinkedTableSpec("extra", "record"),)
FILE_A, FILE_B, FILE_P = "data/a.csv", "data/b.csv", "data/people.csv"
HEADER = "rater,item,note,flag\n"
TEXT_A = HEADER + 'r1,t1,first,0\nr2,t1,"line one\nline two",1\n,t2,blank rater,0\n'
TEXT_B = HEADER + "r1,t2,second file,1\n"
TEXT_P = HEADER + "r9,t9,people row,0\n"
# (file, 1-based record number, worker, task, note) of the rated files, in load order
RATINGS = [
    (FILE_A, 1, "r1", "t1", "first"),
    (FILE_A, 2, "r2", "t1", "line one\nline two"),
    (FILE_A, 3, "", "t2", "blank rater"),
    (FILE_B, 1, "r1", "t2", "second file"),
]


def key_columns() -> list[MappedColumn]:
    return [
        make_column("rater", target="shared.worker_id"),
        make_column("item", target="shared.task_id"),
        make_column("note", field_class="linked", target="linked.extra", internal_name="note"),
        make_column("flag", field_class="linked", target="linked.extra", internal_name="flag"),
    ]


def mapping_of(columns: list[MappedColumn], shared_rows: SharedRows | None = OPT_IN) -> StudyMapping:
    return make_mapping(columns, dataset_id=DATASET_ID, tables=TABLES, shared_rows=shared_rows)


def rated_files() -> list[FileSpec]:
    return [FileSpec(FILE_A, "main", TEXT_A), FileSpec(FILE_B, "main", TEXT_B)]


def load(root: Path, mapping: StudyMapping, files: list[FileSpec] | None = None) -> Path:
    env = build_env(root / "raw", dataset_id=mapping.dataset_id, mapping=mapping, files=files or rated_files(), timing=[])
    out = root / "out"
    env.load(output_dir=out)
    return out


def rows(path: Path) -> list[dict[str, str | None]]:
    columns, data = read_table(path)
    return [dict(zip(columns, row, strict=True)) for row in data]


def checks(out: Path) -> dict[str, object]:
    return json.loads((out / "load_checks.json").read_text(encoding="utf-8"))


def insert_before_tables(text: str, lines: list[str]) -> str:
    """Put the given sub-section lines at the end of the last group section."""
    marker = TABLES_HEADING + "\n"
    assert text.count(marker) == 1
    return text.replace(marker, "\n".join(lines) + "\n" + marker, 1)


def problems_of(text: str) -> list[str]:
    with pytest.raises(StudyMappingError) as caught:
        parse_study_mapping(text)
    return list(caught.value.problems)


# ---------------------------------------------------------------- the file format


def test_an_enabled_opt_in_renders_and_parses_back() -> None:
    text = render_mapping(mapping_of(key_columns()))
    assert f"{SHARED_ROWS_HEADING}\n\n| key | value | author_source | location |" in text
    assert f"| {SHARED_ROWS_KEY} | true | {SOURCE} | {LOCATION} |" in text
    parsed = parse_study_mapping(text)
    assert parsed.groups["main"].shared_rows == OPT_IN
    assert parsed.groups["main"].judgement_list is None


def test_the_sub_section_may_come_before_the_column_table() -> None:
    base = render_mapping(mapping_of(key_columns(), shared_rows=None))
    heading = "## Group: main\n\n"
    text = base.replace(heading, heading + "\n".join(shared_rows_lines(OPT_IN)) + "\n", 1)
    assert text.index(SHARED_ROWS_HEADING) < text.index("| source_column |")
    assert parse_study_mapping(text).groups["main"].shared_rows == OPT_IN


def test_the_opt_in_is_off_by_default() -> None:
    assert GroupMapping("g", ()).shared_rows is None
    text = render_mapping(mapping_of(key_columns(), shared_rows=None))
    assert SHARED_ROWS_HEADING not in text
    assert parse_study_mapping(text).groups["main"].shared_rows is None
    assert all(g.shared_rows is None for g in toy_mapping().groups.values())


BAD_ROWS = {
    "value false": ([[SHARED_ROWS_KEY, "false", SOURCE, LOCATION]], "must be exactly 'true'"),
    "value blank": ([[SHARED_ROWS_KEY, "", SOURCE, LOCATION]], "must be exactly 'true'"),
    "value True": ([[SHARED_ROWS_KEY, "True", SOURCE, LOCATION]], "must be exactly 'true'"),
    "value 1": ([[SHARED_ROWS_KEY, "1", SOURCE, LOCATION]], "must be exactly 'true'"),
    "unknown key": ([["shared_rows", "true", SOURCE, LOCATION]], "unknown key 'shared_rows'"),
    "two rows": ([[SHARED_ROWS_KEY, "true", SOURCE, LOCATION]] * 2, "has 2 rows"),
    "no row": ([], "has 0 rows"),
    "no author source": ([[SHARED_ROWS_KEY, "true", "", LOCATION]], "needs both an author_source and a location"),
    "no location": ([[SHARED_ROWS_KEY, "true", SOURCE, ""]], "needs both an author_source and a location"),
}


@pytest.mark.parametrize("case", sorted(BAD_ROWS))
def test_a_malformed_sub_section_is_refused(case: str) -> None:
    table, expected = BAD_ROWS[case]
    base = render_mapping(mapping_of(key_columns(), shared_rows=None))
    found = problems_of(insert_before_tables(base, shared_rows_table(table)))
    assert any(expected in p for p in found), found


def test_the_sub_section_twice_and_outside_a_group_are_refused() -> None:
    base = render_mapping(mapping_of(key_columns(), shared_rows=None))
    twice = insert_before_tables(base, [*shared_rows_lines(OPT_IN), *shared_rows_lines(OPT_IN)])
    assert any("'### Shared rows' appears twice" in p for p in problems_of(twice))
    outside = base + "\n" + "\n".join(shared_rows_lines(OPT_IN)) + "\n"
    assert any("'### Shared rows' outside a group section" in p for p in problems_of(outside))


def _without(columns: list[MappedColumn], source: str) -> list[MappedColumn]:
    return [c for c in columns if c.source_column != source]


COLUMN_CASES = {
    "no worker key": (_without(key_columns(), "rater"), "needs a column with target shared.worker_id"),
    "no task key": (_without(key_columns(), "item"), "needs a column with target shared.task_id"),
    "two worker keys": ([*key_columns(), make_column("rater2", target="shared.worker_id")],
                        "exactly one column with target shared.worker_id"),
    "another shared field": ([*key_columns(), make_column("label", target="shared.label_value")],
                             "has no effect because the group already maps shared.label_value"),
    "model group": ([*key_columns(), make_column("model", field_class="linked", target="model_eval.model_id"),
                     make_column("score", field_class="linked", target="model_eval.score")],
                    "refused for a model-evaluation group"),
}


@pytest.mark.parametrize("case", sorted(COLUMN_CASES))
def test_the_parser_refuses_an_unsupported_group(case: str) -> None:
    columns, expected = COLUMN_CASES[case]
    found = problems_of(render_mapping(mapping_of(columns)))
    assert any(expected in p for p in found), found


def test_the_parser_refuses_the_opt_in_together_with_a_judgement_list() -> None:
    group = replace(jl.jl_group(), shared_rows=OPT_IN)
    plain = render_mapping(jl.jl_mapping(jl.jl_group()))
    parse_study_mapping(plain)  # the Judgement_List mapping itself is valid
    found = problems_of(render_mapping(jl.jl_mapping(group)))
    assert any("Shared rows cannot be combined with a Judgement list" in p for p in found), found


# ---------------------------------------------------------------- loading


def test_enabled_writes_one_shared_row_per_record_with_both_keys(tmp_path: Path) -> None:
    mapping = parse_study_mapping(render_mapping(mapping_of(key_columns())))
    out = load(tmp_path, mapping)
    columns, data = read_shared_table(out / "shared_table.csv")
    assert columns == SHARED_COLUMNS
    shared = [dict(zip(columns, row, strict=True)) for row in data]
    assert len(shared) == len(RATINGS)
    assert [r["original_record_id"] for r in shared] == [f"{f}#{n}" for f, n, _, _, _ in RATINGS]
    assert [(r["worker_id"], r["task_id"]) for r in shared] == [(w, t) for _, _, w, t, _ in RATINGS]
    keys = {"dataset_id", "dataset_version", "worker_id", "task_id", "original_record_id", "original_field_names"}
    for row in shared:
        assert row["dataset_id"] == DATASET_ID and row["dataset_version"]
        assert row["original_field_names"] == "{}"
        assert all(row[c] is None for c in SHARED_COLUMNS if c not in keys), row
    document = checks(out)
    assert document["key_only_shared_rows"] == ["main"]
    assert document["counts"]["shared_rows"] == len(RATINGS)  # type: ignore[index]


def test_enabled_rows_join_the_record_grain_linked_table_by_record_id(tmp_path: Path) -> None:
    out = load(tmp_path, mapping_of(key_columns()))
    shared_ids = [r["original_record_id"] for r in rows(out / "shared_table.csv")]
    extra = rows(out / "linked_extra.csv")
    assert [r["original_record_id"] for r in extra] == shared_ids
    assert [r["note"] for r in extra] == [n for _, _, _, _, n in RATINGS]  # the quoted line break is one record
    assert len(set(shared_ids)) == len(shared_ids)


def test_a_blank_worker_id_is_kept_as_read_and_still_gives_its_row(tmp_path: Path) -> None:
    out = load(tmp_path, mapping_of(key_columns()))
    blank = [r for r in rows(out / "shared_table.csv") if r["original_record_id"] == f"{FILE_A}#3"]
    assert len(blank) == 1 and blank[0]["worker_id"] == "" and blank[0]["task_id"] == "t2"


def test_off_by_default_the_same_group_writes_no_shared_row(tmp_path: Path) -> None:
    out = load(tmp_path, mapping_of(key_columns(), shared_rows=None))
    assert not (out / "shared_table.csv").exists()
    document = checks(out)
    assert "key_only_shared_rows" not in document and "shared_table.csv" not in document["tables"]  # type: ignore[operator]
    assert [r["original_record_id"] for r in rows(out / "linked_extra.csv")] == [f"{f}#{n}" for f, n, _, _, _ in RATINGS]


def test_only_the_opted_in_group_writes_shared_rows(tmp_path: Path) -> None:
    main = GroupMapping("main", tuple(key_columns()), None, OPT_IN)
    people = GroupMapping("people", tuple(key_columns()))
    mapping = StudyMapping(DATASET_ID, {"main": main, "people": people}, {t.name: t for t in TABLES})
    out = load(tmp_path, mapping, [*rated_files(), FileSpec(FILE_P, "people", TEXT_P)])
    shared_files = {str(r["original_record_id"]).rpartition("#")[0] for r in rows(out / "shared_table.csv")}
    assert shared_files == {FILE_A, FILE_B}
    assert f"{FILE_P}#1" in {r["original_record_id"] for r in rows(out / "linked_extra.csv")}
    assert checks(out)["key_only_shared_rows"] == ["main"]


def test_a_mapping_without_the_opt_in_keeps_its_original_outputs(tmp_path: Path) -> None:
    env = build_env(tmp_path / "raw")
    out = tmp_path / "out"
    env.load(output_dir=out)
    assert "key_only_shared_rows" not in checks(out)
    assert len(rows(out / "shared_table.csv")) == 3  # the toy fixture, loaded exactly as before


def _env_for(root: Path, mapping: StudyMapping, header: str) -> tuple[object, Path]:
    text = header + ",".join(["x"] * header.count(",")) + ",x\n"
    env = build_env(root / "raw", dataset_id=mapping.dataset_id, mapping=mapping,
                    files=[FileSpec(FILE_A, "main", text)], timing=[])
    return env, root / "out"


LOADER_CASES = {
    "no task key": (_without(key_columns(), "item"), "rater,note,flag\n", r"target shared\.task_id"),
    "no worker key": (_without(key_columns(), "rater"), "item,note,flag\n", r"target shared\.worker_id"),
    "two worker keys": ([*key_columns(), make_column("rater2", target="shared.worker_id")],
                        "rater,item,note,flag,rater2\n", r"exactly one column with target shared\.worker_id"),
    "another shared field": ([*key_columns(), make_column("label", target="shared.label_value")],
                             "rater,item,note,flag,label\n", "has no effect"),
    "model group": ([*key_columns(), make_column("model", field_class="linked", target="model_eval.model_id"),
                     make_column("score", field_class="linked", target="model_eval.score")],
                    "rater,item,note,flag,model,score\n", "model-evaluation group"),
}


@pytest.mark.parametrize("case", sorted(LOADER_CASES))
def test_the_loader_refuses_an_unsupported_group_built_in_code_before_any_output(tmp_path: Path, case: str) -> None:
    columns, header, expected = LOADER_CASES[case]
    env, out = _env_for(tmp_path, StudyMapping(DATASET_ID, {"main": GroupMapping("main", tuple(columns), None, OPT_IN)},
                                               {t.name: t for t in TABLES}), header)
    with pytest.raises(LoadError, match=expected):
        env.load(output_dir=out)  # type: ignore[attr-defined]
    assert not out.exists()


def test_the_loader_refuses_an_opt_in_without_a_source_built_in_code(tmp_path: Path) -> None:
    mapping = StudyMapping(DATASET_ID, {"main": GroupMapping("main", tuple(key_columns()), None, SharedRows(" ", LOCATION))},
                           {t.name: t for t in TABLES})
    env, out = _env_for(tmp_path, mapping, HEADER)
    with pytest.raises(LoadError, match="needs both an author_source and a location"):
        env.load(output_dir=out)  # type: ignore[attr-defined]
    assert not out.exists()


def test_the_loader_refuses_the_opt_in_together_with_a_judgement_list(tmp_path: Path) -> None:
    group = replace(jl.jl_group(), shared_rows=OPT_IN)
    env = jl.build_jl_env(tmp_path / "raw", mapping=jl.jl_mapping(group))
    out = tmp_path / "out"
    with pytest.raises(LoadError, match="cannot be combined with a Judgement list"):
        env.load(output_dir=out)
    assert not out.exists()
