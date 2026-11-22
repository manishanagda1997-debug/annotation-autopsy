"""Tests for the dataset worker splitter (tasks 8.9 and 8.10, Property 18)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.paths import HASH_RECORD_NAME, SPLIT_GENERATION_RECORD_NAME
from annotation_autopsy.ingest.study.records import GenerationRecord, RecordEntry, write_record
from annotation_autopsy.ingest.study.splitting import (
    Dices350SplitRefused,
    GroupLevelDatasetRefused,
    SplitRefused,
    check_split_conditions,
    row_counts,
    split_group,
    split_workers,
)
from annotation_autopsy.ingest.study.splitting_input import WorkerCountFileError, verify_worker_count_file
from annotation_autopsy.ingest.study.worker_ids import VOLUME_GROUPS, assign_volume_groups

TIE = "boundary_value_to_lower_group"
COUNTS_NAME = "worker_counts.json"


@dataclass(frozen=True)
class Rule:
    kind: str = "terciles"
    tie_rule: str = TIE


def _all_keys(split) -> list[str]:
    return split.development_keys() + split.evaluation_keys()


def _ok(**kw) -> dict:
    base = dict(licences_confirmed=True, raw_files_verified=True, mapping_check_passed=True, plan_committed=True, usable_worker_rows=5)
    base.update(kw)
    return base


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


# ------------------------------------------------------------ examples


def test_equal_counts_every_worker_has_one_group() -> None:
    counts = {f"w{i}": 3 for i in range(10)}
    split = split_workers(counts, Rule(), seed=1)
    assert sorted(_all_keys(split)) == sorted(counts)
    assert len(set(_all_keys(split))) == 10
    assert split.group_sizes()["low"] == {"development": 5, "evaluation": 5}


def test_odd_sized_groups_alternate_extra_worker() -> None:
    counts = {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6, "g": 7, "h": 8, "i": 9}
    groups = assign_volume_groups(counts, Rule())
    assert [list(groups.values()).count(g) for g in VOLUME_GROUPS] == [3, 3, 3]
    sizes = split_workers(counts, Rule(), seed=4).group_sizes()
    assert [sizes[g]["development"] for g in VOLUME_GROUPS] == [2, 1, 2]
    assert [sizes[g]["evaluation"] for g in VOLUME_GROUPS] == [1, 2, 1]


def test_split_group_sizes_and_order() -> None:
    dev, ev = split_group(["x", "y", "z"], 3, "low", 2)
    assert len(dev) == 2 and len(ev) == 1 and sorted(dev + ev) == ["x", "y", "z"]
    with pytest.raises(ValueError):
        split_group(["x"], 3, "low", 2)


def test_unsupported_odd_rule_and_seed_refused() -> None:
    with pytest.raises(SplitRefused):
        split_workers({"a": 1}, Rule(), 1, "other")
    with pytest.raises(SplitRefused):
        split_workers({"a": 1}, Rule(), True)  # type: ignore[arg-type]


def test_rows_without_usable_id_are_excluded_and_counted() -> None:
    counts = {"w1": 2, "w2": 1, " na ": 1}
    split = split_workers(counts, Rule(), 5)
    rows = ["w1", "w1", "w2", None, "", "   ", " na ", "w3"]
    c = row_counts(rows, split)
    assert (c.total, c.usable, c.unusable) == (8, 5, 3)
    assert c.unique_workers == 4  # w1, w2, " na ", w3 (w3 has no eligible task, so is not in the split)
    assert c.included == 4 and c.excluded == 4
    assert "" not in _all_keys(split) and None not in _all_keys(split)


# ------------------------------------------------------------ refusals


def test_splitter_refuses_dices350(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_bytes(b"x")
    before = _snapshot(tmp_path)
    with pytest.raises(Dices350SplitRefused) as caught:
        check_split_conditions("dices350", tmp_path, **_ok())
    assert type(caught.value).__name__ == "Dices350SplitRefused"
    assert isinstance(caught.value, SplitRefused)
    assert _snapshot(tmp_path) == before


def test_unmet_conditions_are_all_named(tmp_path: Path) -> None:
    with pytest.raises(SplitRefused) as caught:
        check_split_conditions("ds1", tmp_path, **_ok(licences_confirmed=False, plan_committed=False))
    assert len(caught.value.unmet) == 2


def test_results_file_for_dataset_refuses(tmp_path: Path) -> None:
    results = tmp_path / "experiments" / "timing_analysis" / "results"
    results.mkdir(parents=True)
    (results / "ds1_table.csv").write_bytes(b"x")
    (results / "other.csv").write_bytes(b"x")
    with pytest.raises(SplitRefused, match="ds1_table.csv"):
        check_split_conditions("ds1", tmp_path, **_ok())
    check_split_conditions("ds2", tmp_path, **_ok())


def test_group_level_dataset_refused(tmp_path: Path) -> None:
    with pytest.raises(GroupLevelDatasetRefused):
        check_split_conditions("ds1", tmp_path, **_ok(usable_worker_rows=0))


# ------------------------------------------------------------ worker count file check (both routes)


def _setup(tmp_path: Path, record_name: str, content: bytes = b'{"w1": 2}\n', with_entry: bool = True):
    counts = tmp_path / COUNTS_NAME
    counts.write_bytes(content)
    record = tmp_path / record_name
    entries = (RecordEntry(COUNTS_NAME, hashlib.sha256(content).hexdigest(), 3),) if with_entry else (RecordEntry("other.json", "c" * 64, 3),)
    write_record(record, GenerationRecord("ds1", "sampling-v1", "b" * 64, "a" * 40, "2025-01-01T00:00:00Z", entries))
    return counts, record


@pytest.mark.parametrize("record_name", [HASH_RECORD_NAME, SPLIT_GENERATION_RECORD_NAME])
def test_worker_count_file_checks(tmp_path: Path, record_name: str) -> None:
    counts, record = _setup(tmp_path, record_name)
    before = _snapshot(tmp_path)
    assert verify_worker_count_file(counts, record) == b'{"w1": 2}\n'
    assert _snapshot(tmp_path) == before

    expected = hashlib.sha256(b'{"w1": 2}\n').hexdigest()
    counts.write_bytes(b'{"w1": 3}\n')
    changed = _snapshot(tmp_path)
    with pytest.raises(WorkerCountFileError) as caught:
        verify_worker_count_file(counts, record)
    err = caught.value
    assert err.file_name == COUNTS_NAME and err.expected_sha256 == expected
    assert err.observed_sha256 == hashlib.sha256(b'{"w1": 3}\n').hexdigest()
    assert expected in str(err) and err.observed_sha256 in str(err)
    assert _snapshot(tmp_path) == changed


@pytest.mark.parametrize("record_name", [HASH_RECORD_NAME, SPLIT_GENERATION_RECORD_NAME])
def test_worker_count_file_missing_pieces(tmp_path: Path, record_name: str) -> None:
    counts, record = _setup(tmp_path, record_name)
    counts.unlink()
    with pytest.raises(WorkerCountFileError) as caught:
        verify_worker_count_file(counts, record)
    assert caught.value.missing_path == counts.as_posix()

    counts, record = _setup(tmp_path, record_name)
    record.unlink()
    with pytest.raises(WorkerCountFileError) as caught:
        verify_worker_count_file(counts, record)
    assert caught.value.missing_path == record.as_posix()

    counts, record = _setup(tmp_path, record_name, with_entry=False)
    with pytest.raises(WorkerCountFileError, match="no SHA-256"):
        verify_worker_count_file(counts, record)


# ------------------------------------------------------------ Property 18


@settings(max_examples=60, deadline=None)
@given(
    counts=st.dictionaries(st.text(st.characters(codec="ascii", categories=("L", "N")), min_size=1, max_size=6), st.integers(1, 30), max_size=40),
    seed=st.integers(0, 2**31),
)
def test_property_18_worker_split_is_balanced_partition(counts: dict[str, int], seed: int) -> None:
    """**Validates: Requirements 20.4, 20.6, 20.7, 20.16, 20.17, 20.19**"""
    first = split_workers(counts, Rule(), seed)
    second = split_workers(dict(reversed(list(counts.items()))), Rule(), seed)  # equal input, other order
    assert first.development == second.development and first.evaluation == second.evaluation
    keys = _all_keys(first)
    assert sorted(keys) == sorted(counts) and len(set(keys)) == len(keys)
    groups = assign_volume_groups(counts, Rule())
    extra_dev = True
    for g in VOLUME_GROUPS:
        dev, ev = first.development[g], first.evaluation[g]
        assert set(dev) | set(ev) == {w for w in counts if groups[w] == g}
        assert abs(len(dev) - len(ev)) <= 1
        if (len(dev) + len(ev)) % 2:
            assert len(dev) - len(ev) == (1 if extra_dev else -1)
            extra_dev = not extra_dev


@settings(max_examples=30, deadline=None)
@given(n=st.integers(1, 30), seed=st.integers(0, 1000))
def test_property_18_rows_follow_worker(n: int, seed: int) -> None:
    """**Validates: Requirements 20.4, 20.17, 20.19**"""
    counts = {f"w{i}": 4 for i in range(n)}
    split = split_workers(counts, Rule(), seed)
    rows = [f"w{i % n}" for i in range(3 * n)] + [None, "", " "]
    c = row_counts(rows, split)
    assert c.included == 3 * n and c.excluded == 3 and c.unusable == 3
