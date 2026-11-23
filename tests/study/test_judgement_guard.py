"""Temporary guard of task 9.7, step 2: a Judgement_List mapping stops the load before any output.

Step 3 replaces the guard with the real loading and replaces this test.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from tests.support.study_loader_env import FileSpec, build_env
from tests.support.study_mapping import make_column, make_judgement_list, make_mapping

RECORD = '{"item": "t1", "annotations": [{"aid": "a1", "rater": "w1", "age": "30"}]}\n'


def _snapshot(root: Path) -> set[Path]:
    return {p for p in root.rglob("*")}


def test_guard_stops_the_load_and_creates_no_output(tmp_path: Path) -> None:
    columns = [
        make_column("item", target="shared.task_id"),
        make_column("annotations[].rater", target="shared.worker_id"),
        make_column("annotations[].aid", target="shared.original_record_id"),
        make_column("annotations[].age", field_class="research_only"),
    ]
    mapping = make_mapping(columns, dataset_id="toy", judgement_list=make_judgement_list(element_id_field="aid"))
    env = build_env(
        tmp_path / "root",
        mapping=mapping,
        files=[FileSpec("data/items.jsonl", "main", RECORD, format="jsonl", delimiter=None)],
        timing=[],
    )
    out = tmp_path / "root" / "out"
    attributes = tmp_path / "root" / "attributes" / "toy_attributes.csv"
    before = _snapshot(tmp_path)

    with pytest.raises(LoadError, match=r"group\(s\): main"):
        env.load(output_dir=out, attributes_path=attributes)

    assert not out.exists()
    assert not attributes.exists() and not attributes.parent.exists()
    assert not (env.paths.data / "processed").exists()
    assert _snapshot(tmp_path) == before  # no folder and no file of any kind was created


def test_guard_error_names_the_group_not_the_content(tmp_path: Path) -> None:
    columns = [
        make_column("item", target="shared.task_id"),
        make_column("annotations[].rater", target="shared.worker_id"),
    ]
    mapping = make_mapping(columns, dataset_id="toy", group_id="ratings", judgement_list=make_judgement_list())
    env = build_env(
        tmp_path,
        mapping=mapping,
        files=[FileSpec("data/items.jsonl", "ratings", RECORD, format="jsonl", delimiter=None)],
        timing=[],
    )
    with pytest.raises(LoadError) as info:
        env.load(output_dir=tmp_path / "out")
    assert "ratings" in str(info.value)
    assert "w1" not in str(info.value) and "a1" not in str(info.value)
