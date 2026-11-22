"""Study table writer and reader: Missing_Value handling (R6.6, R6.7, R6.10, R9.4, R9.7, R13.6)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import tables
from annotation_autopsy.ingest.study.tables import (
    SHARED_COLUMNS,
    SimulatedRecordError,
    TableWriteError,
    read_shared_table,
    read_table,
    write_table,
)

TRICKY = [None, "", "0", "NA", " na ", " ", "a,b", 'say "hi"', "line1\nline2", "cr\r\nlf", "x\ry"]


def _shared_row(**over: str | None) -> tuple[str | None, ...]:
    base: dict[str, str | None] = {c: "v" for c in SHARED_COLUMNS}
    base["dataset_id"] = "ds"
    base.update(over)
    return tuple(base[c] for c in SHARED_COLUMNS)


def test_missing_and_lookalike_values_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    columns = ["dataset_id", "value"]
    rows = [("ds", cell) for cell in TRICKY]
    write_table(path, columns, rows)
    got_columns, got_rows = read_table(path, columns)
    assert got_columns == tuple(columns)
    assert got_rows == rows


def test_none_is_unquoted_empty_and_empty_text_is_quoted(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    write_table(path, ["dataset_id", "a", "b"], [("ds", None, "")])
    data = path.read_bytes()
    assert data.endswith(b'"ds",,""\n')
    assert b"\r\n" not in data and not data.startswith(b"\xef\xbb\xbf")


def test_dataset_id_in_every_row(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    for bad in (None, ""):
        with pytest.raises(TableWriteError):
            write_table(path, ["dataset_id", "x"], [("ds", "1"), (bad, "2")])
    assert not path.exists()


def test_failed_write_leaves_no_partial_file(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"

    def rows():  # type: ignore[no-untyped-def]
        yield ("ds", "1")
        raise RuntimeError("injected")

    with pytest.raises(RuntimeError):
        write_table(path, ["dataset_id", "x"], rows())
    assert list(tmp_path.iterdir()) == []


def test_failed_rewrite_keeps_previous_file(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    write_table(path, ["dataset_id", "x"], [("ds", "1")])
    before = path.read_bytes()
    with pytest.raises(TableWriteError):
        write_table(path, ["dataset_id", "x"], [("ds", "2"), ("ds",)])
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["t.csv"]


def test_reader_errors(tmp_path: Path) -> None:
    with pytest.raises(LoadError):
        read_table(tmp_path / "missing.csv")
    empty = tmp_path / "empty.csv"
    empty.write_bytes(b"")
    with pytest.raises(LoadError):
        read_table(empty)
    ragged = tmp_path / "ragged.csv"
    ragged.write_bytes(b'"a","b"\n"1"\n')
    with pytest.raises(LoadError):
        read_table(ragged)
    ok = tmp_path / "ok.csv"
    write_table(ok, ["dataset_id", "x"], [("ds", "1")])
    with pytest.raises(LoadError):
        read_table(ok, ["dataset_id", "y"])


@pytest.mark.parametrize(
    "over",
    [{"worker_id": "SIM-001"}, {"dataset_id": "simulated_core"}, {"original_record_id": "r9"}],
)
def test_simulated_records_rejected(tmp_path: Path, over: dict[str, str]) -> None:
    path = tmp_path / "shared.csv"
    write_table(path, SHARED_COLUMNS, [_shared_row(), _shared_row(**over)])
    if over == {"original_record_id": "r9"}:
        assert len(read_shared_table(path)[1]) == 2
        return
    with pytest.raises(SimulatedRecordError):
        read_shared_table(path)


def test_is_simulated_flag_rejected(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    write_table(path, ["dataset_id", "original_record_id", "is_simulated"], [("ds", "r7", "true")])
    with pytest.raises(SimulatedRecordError, match="r7"):
        read_shared_table(path, expected_columns=None)


def test_shared_table_writes_and_reads_all_columns(tmp_path: Path) -> None:
    path = tmp_path / "shared.csv"
    rows = [_shared_row(worker_id=None, reason=""), _shared_row(worker_id="NA", reason=" na ")]
    write_table(path, SHARED_COLUMNS, rows)
    assert read_shared_table(path) == (tuple(SHARED_COLUMNS), rows)
    assert tables.linked_columns("task", ["a", "b"]) == ("dataset_id", "task_id", "a", "b")


cells = st.one_of(st.none(), st.sampled_from(TRICKY), st.text(max_size=12))


@settings(max_examples=100, deadline=None)
@given(data=st.lists(st.tuples(cells, cells, cells), max_size=8))
def test_property_4_missing_value_round_trip(data: list[tuple[str | None, ...]]) -> None:
    """**Property 4: Missing_Value round trip**

    **Validates: Requirements 6.6, 6.7, 6.10, 9.4**
    """
    columns = ["dataset_id", "a", "b", "c"]
    rows = [("ds", *r) for r in data]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "t.csv"
        write_table(path, columns, rows)
        got_columns, got_rows = read_table(path, columns)
    assert got_columns == tuple(columns)
    assert got_rows == rows
