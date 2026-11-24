"""Loader: required links and headerless groups declared by ``### Records`` (R8.4; design of task 12.1).

All text is invented. A record without a required link stops the load before any output folder exists, and the
error names the file, the record number and the link but never a cell value. A headerless group is read by its
declared positions. A group without the declaration loads exactly as before.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.field_mapping import AllowedCase, GroupMapping, LinkedTableSpec, RecordRules, StudyMapping
from annotation_autopsy.ingest.study.tables import read_table
from tests.support.study_loader_env import Env, FileSpec, build_env
from tests.support.study_mapping import make_column

DATASET_ID = "links"
SOURCE = AllowedCase("invented card, Requirement 8.4 note", "invented card, section 2")
RATINGS_PATH = "data/ratings.csv"
REFS_PATH = "data/refs.tsv"
SECRET = "invented-secret-answer"
HEADER = "rater,item,answer\n"
GOOD_ROWS = "w01,t1,first answer\nNA,t2,second answer\n"


def ratings_group(links: tuple[str, ...] | None = ("task_id", "worker_id"), worker_codes: tuple[str, ...] = ()) -> GroupMapping:
    columns = (
        make_column("rater", target="shared.worker_id", missing_codes=worker_codes),
        make_column("item", target="shared.task_id"),
        make_column("answer", target="shared.human_response"),
    )
    rules = RecordRules(required_links=links, links_source=SOURCE) if links else None
    return GroupMapping("ratings", columns, records=rules)


def refs_group() -> GroupMapping:
    columns = (
        make_column("ref_item", target="shared.task_id"),
        make_column("ref_text", field_class="linked", target="linked.refs", internal_name="ref_text"),
    )
    rules = RecordRules(positions=("ref_item", "ref_text"), required_links=("task_id",), header_source=SOURCE, links_source=SOURCE)
    return GroupMapping("refs", columns, records=rules)


def mapping(*groups: GroupMapping) -> StudyMapping:
    return StudyMapping(DATASET_ID, {g.group_id: g for g in groups}, {"refs": LinkedTableSpec("refs", "task")})


def env(root: Path, groups: tuple[GroupMapping, ...], ratings: str = HEADER + GOOD_ROWS, refs: str | None = None,
        refs_format: str = "tsv") -> Env:
    files = [FileSpec(RATINGS_PATH, "ratings", ratings)]
    if refs is not None:
        files.append(FileSpec(REFS_PATH, "refs", refs, refs_format, None))
    return build_env(root, dataset_id=DATASET_ID, mapping=mapping(*groups), files=files, timing=[])


def load(root: Path, environment: Env) -> Path:
    out = root / "out"
    environment.load(output_dir=out, attributes_path=root / "attrs" / f"{DATASET_ID}_attributes_research_only.csv")
    return out


def refused(tmp_path: Path, environment: Env) -> str:
    with pytest.raises(LoadError) as caught:
        load(tmp_path, environment)
    assert not (tmp_path / "out").exists() and not (tmp_path / "attrs").exists()
    return str(caught.value)


def checks(out: Path) -> dict[str, object]:
    return json.loads((out / "load_checks.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


# ---------------------------------------------------------------- missing links stop the load


@pytest.mark.parametrize(("label", "line", "link"), [
    ("empty worker", f",t3,{SECRET}\n", "worker_id"),
    ("whitespace worker", f"  ,t3,{SECRET}\n", "worker_id"),
    ("empty task", f"w02,,{SECRET}\n", "task_id"),
    ("whitespace task", f"w02, ,{SECRET}\n", "task_id"),
])
def test_a_record_without_a_required_link_stops_the_load_before_any_output(tmp_path: Path, label: str, line: str, link: str) -> None:
    error = refused(tmp_path, env(tmp_path / "raw", (ratings_group(),), HEADER + GOOD_ROWS + line))
    assert error.startswith(f"{RATINGS_PATH}: record 3: missing {link} link: column "), label
    assert SECRET not in error and "w02" not in error


def test_a_documented_missing_code_of_the_worker_column_is_a_missing_link(tmp_path: Path) -> None:
    group = ratings_group(worker_codes=("NA",))
    error = refused(tmp_path, env(tmp_path / "raw", (group,)))
    assert error.startswith(f"{RATINGS_PATH}: record 2: missing worker_id link")


def test_an_undocumented_na_worker_id_is_present(tmp_path: Path) -> None:
    out = load(tmp_path, env(tmp_path / "raw", (ratings_group(),)))
    columns, rows = read_table(out / "shared_table.csv")
    assert [row[columns.index("worker_id")] for row in rows] == ["w01", "NA"]
    assert checks(out)["records"] == {"ratings": {"header_row": "present", "required_links": ["task_id", "worker_id"]}}


def test_a_task_link_only_allows_a_blank_worker(tmp_path: Path) -> None:
    out = load(tmp_path, env(tmp_path / "raw", (ratings_group(("task_id",)),), HEADER + "  ,t1,answer\n"))
    columns, rows = read_table(out / "shared_table.csv")
    assert [row[columns.index("worker_id")] for row in rows] == ["  "]


# ---------------------------------------------------------------- headerless reference group


def test_a_headerless_group_is_read_by_position_and_gives_no_shared_rows(tmp_path: Path) -> None:
    refs = "t1\tReference One, Kept\nt2\tReference Two\n"
    out = load(tmp_path, env(tmp_path / "raw", (ratings_group(), refs_group()), refs=refs))
    columns, rows = read_table(out / "linked_refs.csv")
    assert columns == ("dataset_id", "task_id", "ref_text")
    assert rows == [(DATASET_ID, "t1", "Reference One, Kept"), (DATASET_ID, "t2", "Reference Two")]
    shared_columns, shared = read_table(out / "shared_table.csv")
    assert [r[shared_columns.index("original_record_id")] for r in shared] == [f"{RATINGS_PATH}#1", f"{RATINGS_PATH}#2"]
    document = checks(out)
    assert document["records"]["refs"] == {"header_row": "absent", "required_links": ["task_id"]}  # type: ignore[index]
    assert document["counts"][f"source_rows.{REFS_PATH}"] == 2  # type: ignore[index]


def test_a_reference_without_a_task_link_stops_the_load(tmp_path: Path) -> None:
    error = refused(tmp_path, env(tmp_path / "raw", (ratings_group(), refs_group()), refs=f"t1\tone\n\t{SECRET}\n"))
    assert error.startswith(f"{REFS_PATH}: record 2: missing task_id link") and SECRET not in error


def test_a_headerless_file_with_the_wrong_width_stops_the_load(tmp_path: Path) -> None:
    error = refused(tmp_path, env(tmp_path / "raw", (ratings_group(), refs_group()), refs="t1\tone\textra\n"))
    assert "has 3 fields, expected 2" in error


def test_a_headerless_layout_on_a_json_file_is_refused_before_any_output(tmp_path: Path) -> None:
    error = refused(tmp_path, env(tmp_path / "raw", (ratings_group(), refs_group()), refs='{"ref_item":"t1"}\n', refs_format="jsonl"))
    assert "a headerless layout needs a csv or tsv file" in error


def test_records_rules_built_in_code_are_checked_by_the_loader(tmp_path: Path) -> None:
    bad = GroupMapping("ratings", ratings_group().columns, records=RecordRules(required_links=("task_id",)))
    error = refused(tmp_path, env(tmp_path / "raw", (bad,)))
    assert "Group ratings: Records required_links needs an author_source and a location" in error


# ---------------------------------------------------------------- without the declaration


def test_a_group_without_the_declaration_loads_as_before(tmp_path: Path) -> None:
    ratings = HEADER + GOOD_ROWS + f",t3,{SECRET}\n"
    plain = load(tmp_path / "plain", env(tmp_path / "plain" / "raw", (ratings_group(None),), ratings))
    assert "records" not in checks(plain)
    columns, rows = read_table(plain / "shared_table.csv")
    assert [row[columns.index("worker_id")] for row in rows] == ["w01", "NA", ""]  # kept unchanged, no link rule
