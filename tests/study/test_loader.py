"""Loader tests (task 6.12) and Property 7, header and mapping completeness (task 6.13)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, LinkedTableSpec, StudyMapping
from annotation_autopsy.ingest.study.loader import check_attribute_consistency
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table
from tests.support.study_loader_env import FileSpec, build_env, toy_files, toy_mapping
from tests.support.study_mapping import make_column

ATTRIBUTES = "toy_attributes.csv"


def _shared(out: Path) -> list[dict[str, str | None]]:
    columns, rows = read_shared_table(out / "shared_table.csv")
    return [dict(zip(columns, row, strict=True)) for row in rows]


def test_one_shared_row_per_judgement_and_exact_cells(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    summary = env.load()
    rows = _shared(summary.output_dir)
    assert len(rows) == 3
    assert [r["worker_id"] for r in rows] == ["w01", "w01", " 007 "]
    assert rows[0]["human_response"] == "ans, 1"
    assert rows[1]["reason"] is None and rows[1]["timing_value"] is None and rows[1]["timing_unit"] is None
    assert rows[0]["timing_unit"] == "s" and rows[0]["timing_meaning"] == "toy:secs"
    assert rows[0]["original_record_id"] == "data/ratings.csv#1"
    assert json.loads(rows[0]["original_field_names"] or "") == {
        "human_response": "answer", "label_value": "label", "reason": "why", "timing_value": "secs",
    }
    assert list(read_table(summary.output_dir / "shared_table.csv")[0]) == list(SHARED_COLUMNS)


def test_linked_table_joins_on_record_key(tmp_path: Path) -> None:
    summary = build_env(tmp_path).load()
    shared_ids = [r["original_record_id"] for r in _shared(summary.output_dir)]
    columns, rows = read_table(summary.output_dir / "linked_extra.csv")
    assert columns == ("dataset_id", "original_record_id", "severity", "meta")
    assert [r[1] for r in rows] == shared_ids
    assert all(r[0] == "toy" for r in rows)


def test_dropped_columns_never_reach_an_output(tmp_path: Path) -> None:
    summary = build_env(tmp_path).load()
    for path in summary.output_dir.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "alice" not in text and "bob" not in text


def test_derived_values_not_in_label_value(tmp_path: Path) -> None:
    summary = build_env(tmp_path).load()
    labels = {r["label_value"] for r in _shared(summary.output_dir)}
    assert labels == {"yes", "no"}
    shared_text = (summary.output_dir / "shared_table.csv").read_text(encoding="utf-8")
    assert not any(v in shared_text for v in ("D-991", "D-992", "D-993"))
    assert "D-991" in (summary.output_dir / "linked_extra.csv").read_text(encoding="utf-8")


def test_derived_column_cannot_feed_label_value(tmp_path: Path) -> None:
    mapping = toy_mapping(with_models=False)
    columns = list(mapping.groups["main"].columns)
    columns[4] = make_column("label", target="shared.label_value", field_class="linked", derived=True)
    bad = StudyMapping("toy", {"main": GroupMapping("main", tuple(columns))}, mapping.linked_tables)
    env = build_env(tmp_path, mapping=bad, files=toy_files(with_models=False))
    with pytest.raises(LoadError, match="derived"):
        env.load()
    assert not (tmp_path / "data" / "processed").exists()


def test_failing_header_writes_nothing(tmp_path: Path) -> None:
    files = toy_files(with_models=False)
    broken = FileSpec(files[0].path, "main", files[0].text.replace("rater,item", "rater,item,item", 1).replace("w01,t1", "w01,t1,t1", 1))
    env = build_env(tmp_path, mapping=toy_mapping(with_models=False), files=[broken])
    with pytest.raises(LoadError, match="duplicate columns: item"):
        env.load()
    assert not (tmp_path / "data" / "processed").exists()


def test_raw_file_differing_from_pin_stops_load(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    raw = env.paths.raw_dir("toy") / "data" / "ratings.csv"
    raw.write_bytes(raw.read_bytes() + b"extra\n")
    with pytest.raises(LoadError, match=r"data/ratings\.csv.*expected size.*observed size"):
        env.load()
    assert not (tmp_path / "data" / "processed").exists()


def test_injected_write_failure_leaves_no_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = build_env(tmp_path)
    real = os.replace
    calls: list[str] = []

    def failing(src: object, dst: object) -> None:
        calls.append(str(dst))
        if len(calls) == 2:
            raise OSError("injected")
        real(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr("annotation_autopsy.ingest.fileio.os.replace", failing)
    with pytest.raises(OSError, match="injected"):
        env.load()
    assert sorted(p.name for p in (tmp_path / "data" / "processed" / "toy").iterdir()) == []


def test_research_only_file_is_written_not_read(tmp_path: Path) -> None:
    attributes = tmp_path / "out" / ATTRIBUTES
    summary = build_env(tmp_path).load(attributes_path=attributes)
    columns, rows = read_table(attributes)
    assert columns == ("dataset_id", "worker_id", "gender")
    assert rows == [("toy", "w01", "F"), ("toy", " 007 ", "M")]
    assert "gender" not in (summary.output_dir / "shared_table.csv").read_text(encoding="utf-8")
    assert "F" not in "".join(p.read_text(encoding="utf-8") for p in summary.output_dir.glob("*.json"))


def test_inconsistent_attribute_gets_no_row_and_names_key_and_field_only(tmp_path: Path) -> None:
    files = toy_files(with_models=False)
    text = files[0].text.replace("w01,t2,qa,ans2,no,NA,NA,F", "w01,t2,qa,ans2,no,NA,NA,X")
    env = build_env(tmp_path, mapping=toy_mapping(with_models=False), files=[FileSpec(files[0].path, "main", text)])
    attributes = tmp_path / "out" / ATTRIBUTES
    summary = env.load(attributes_path=attributes)
    assert dict(summary.inconsistent_workers) == {"w01": ("gender",)}
    assert read_table(attributes)[1] == [("toy", " 007 ", "M")]
    checks = (summary.output_dir / "load_checks.json").read_text(encoding="utf-8")
    assert '"X"' not in checks


def test_check_attribute_consistency_reports_keys_and_fields_only() -> None:
    observed = {"a": {"f": {"1"}, "g": {"1", None}}, "b": {"f": {"1"}}}
    assert check_attribute_consistency(observed) == {"a": ("g",)}


def test_load_checks_has_counts_and_element_counts(tmp_path: Path) -> None:
    summary = build_env(tmp_path).load()
    checks = json.loads((summary.output_dir / "load_checks.json").read_text(encoding="utf-8"))
    assert checks["schema_version"] == 1 and checks["dataset_id"] == "toy"
    assert checks["counts"]["shared_rows"] == 3
    assert checks["counts"]["model_evaluation_rows"] == 2
    assert checks["counts"]["model_explanation_rows"] == 4
    assert {s["path"] for s in checks["source_files"]} == {"data/ratings.csv", "data/models.csv"}


def test_json_nested_cells_keep_text_and_element_counts(tmp_path: Path) -> None:
    mapping = StudyMapping(
        "toy",
        {"main": GroupMapping("main", (
            make_column("id", target="shared.task_id"),
            make_column("tags", target="shared.label_value"),
        ))},
        {},
    )
    text = '{"id":"7","tags":["a", "b"]}\n{"id":"8","tags":[]}\n'
    env = build_env(tmp_path, mapping=mapping, files=[FileSpec("data/a.jsonl", "main", text, "jsonl", None)], timing=[
        {"field": "none", "meaning": "m", "unit": "s", "author_source": "x"}])
    summary = env.load()
    assert [r["label_value"] for r in _shared(summary.output_dir)] == ['["a","b"]', "[]"]
    checks = json.loads((summary.output_dir / "load_checks.json").read_text(encoding="utf-8"))
    assert checks["element_counts"] == {"main.tags": 2}


def test_processed_tables_identical(tmp_path: Path) -> None:
    """R14.2, mechanism B: two output roots, with and without the research-only file, same bytes."""
    env = build_env(tmp_path)
    with_file = env.load(output_dir=tmp_path / "run_a", attributes_path=tmp_path / "attrs" / ATTRIBUTES)
    without = env.load(output_dir=tmp_path / "run_b")
    names = sorted(p.name for p in with_file.output_dir.iterdir())
    assert names == sorted(p.name for p in without.output_dir.iterdir())
    assert names, "no tables written"
    for name in names:
        assert (with_file.output_dir / name).read_bytes() == (without.output_dir / name).read_bytes(), name
    assert not (tmp_path / "run_b" / ATTRIBUTES).exists()


# ---------------------------------------------------------------- Property 7

BASE = ("a", "b", "c")
NAMES = st.text(alphabet="abcdefghxyz", min_size=1, max_size=3)


def _mapping() -> StudyMapping:
    columns = (
        make_column("a", target="shared.task_id"),
        make_column("b", target="shared.label_value"),
        make_column("c", field_class="linked", target="linked.t"),
    )
    return StudyMapping("toy", {"main": GroupMapping("main", columns)}, {"t": LinkedTableSpec("t", "record")})


@settings(max_examples=40, deadline=None)
@given(
    missing=st.sets(st.sampled_from(BASE), max_size=3),
    extras=st.lists(NAMES.filter(lambda n: n not in BASE), max_size=2, unique=True),
    dupes=st.sets(st.sampled_from(BASE), max_size=3),
)
def test_header_and_mapping_completeness(missing: set[str], extras: list[str], dupes: set[str]) -> None:
    """**Validates: Requirements 5.3, 9.1, 9.2, 9.10**"""
    kept = [c for c in BASE if c not in missing]
    repeated = [c for c in kept if c in dupes]
    header = [*kept, *extras, *repeated]
    assume(header)
    body = ",".join(header) + "\n" + ",".join("1" for _ in header) + "\n"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        env = build_env(root, mapping=_mapping(), files=[FileSpec("data/x.csv", "main", body)], timing=[
            {"field": "none", "meaning": "m", "unit": "s", "author_source": "x"}])
        problem = bool(missing or extras or repeated)
        if not problem:
            summary = env.load()
            assert summary.counts["shared_rows"] == 1
            return
        with pytest.raises(LoadError) as caught:
            env.load()
        message = str(caught.value)
        for name in (*missing, *extras, *repeated):
            assert name in message
        assert not (root / "data" / "processed").exists()
