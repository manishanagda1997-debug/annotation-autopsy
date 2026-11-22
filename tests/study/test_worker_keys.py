"""Property 11: Worker_Keys never merge across datasets (task 6.15)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.field_mapping import GroupMapping, StudyMapping
from annotation_autopsy.ingest.study.tables import read_shared_table
from annotation_autopsy.ingest.study.worker_ids import count_tasks
from tests.support.study_loader_env import FileSpec, build_env
from tests.support.study_mapping import make_column

TRICKY = ["007", "7", " 007", "007 ", "ABC", "abc", "NA", " na ", "N/A", "a b"]
IDS = st.sampled_from(TRICKY)


def _mapping(dataset_id: str) -> StudyMapping:
    columns = (
        make_column("w", target="shared.worker_id"),
        make_column("t", target="shared.task_id"),
        make_column("v", target="shared.label_value"),
    )
    return StudyMapping(dataset_id, {"main": GroupMapping("main", columns)}, {})


def _csv(ids: list[str]) -> str:
    def cell(value: str) -> str:
        return '"' + value + '"'

    rows = [f"{cell(w)},t{i},x" for i, w in enumerate(ids)]
    return "w,t,v\n" + "\n".join(rows) + "\n"


def _load(root: Path, dataset_id: str, ids: list[str]) -> list[tuple[str, str | None]]:
    env = build_env(
        root, dataset_id=dataset_id, mapping=_mapping(dataset_id),
        files=[FileSpec("data/r.csv", "main", _csv(ids))],
        timing=[{"field": "none", "meaning": "m", "unit": "s", "author_source": "x"}],
    )
    columns, rows = read_shared_table(env.load().output_dir / "shared_table.csv")
    index = {c: i for i, c in enumerate(columns)}
    return [(str(r[index["dataset_id"]]), r[index["worker_id"]]) for r in rows]


@settings(max_examples=25, deadline=None)
@given(a=st.lists(IDS, min_size=1, max_size=6), b=st.lists(IDS, min_size=1, max_size=6))
def test_worker_ids_stored_exactly_and_never_merged_across_datasets(a: list[str], b: list[str]) -> None:
    """**Validates: Requirements 6.4, 6.5, 14.11, 14.18**"""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        keys_a = _load(root, "toy-a", a)
        keys_b = _load(root, "toy-b", b)
        assert [w for _, w in keys_a] == a
        assert [w for _, w in keys_b] == b
        combined = [*keys_a, *keys_b]
        distinct_ids = {w for _, w in combined}
        shared_ids = set(a) & set(b)
        # a Worker_Key is (dataset_id, exact text): an ID used by both datasets gives two keys
        assert len(set(combined)) == len(set(keys_a)) + len(set(keys_b))
        assert len(set(combined)) == len(distinct_ids) + len(shared_ids)


def test_tricky_ids_count_as_distinct_workers_per_dataset() -> None:
    ids = ["007", "7", " 007", "007 ", "ABC", "abc"]
    pairs = [(w, f"t{i}") for i, w in enumerate(ids)]
    counts = count_tasks(pairs, frozenset(t for _, t in pairs))
    assert dict(counts.counts) == dict.fromkeys(ids, 1)
    assert counts.excluded_rows == 0


def test_na_and_blank_ids_are_stored_as_read_and_not_usable() -> None:
    with tempfile.TemporaryDirectory() as folder:
        stored = _load(Path(folder), "toy-a", ["NA", " na ", " ", "w1"])
    assert [w for _, w in stored] == ["NA", " na ", " ", "w1"]
    counts = count_tasks([(w, f"t{i}") for i, (_, w) in enumerate(stored)], frozenset(f"t{i}" for i in range(4)))
    assert counts.excluded_rows == 1 and set(counts.counts) == {"NA", " na ", "w1"}
