"""Tabular readers (task 6.5) and Property 6: text-only loading preserves cells (task 6.6)."""

from __future__ import annotations

import csv
import io
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.tabular import (
    read_header_line,
    read_json_records,
    read_records,
)

HEADER = ["a", "b", "c"]


def _render(rows: list[list[str]], delimiter: str, terminator: str) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator=terminator)
    writer.writerow(HEADER)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


_CELL = st.one_of(
    st.text(
        alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\x00"),
        max_size=12,
    ),
    st.sampled_from(["007", " lead", "trail ", '"q"', "a\r\nb", "x\ny", "NA", " na ", "0", ""]),
)


@settings(max_examples=100, deadline=None)
@given(
    rows=st.lists(st.lists(_CELL, min_size=3, max_size=3), max_size=8),
    delimiter=st.sampled_from([",", "\t"]),
    terminator=st.sampled_from(["\n", "\r\n"]),
)
def test_property_6_text_only_loading_preserves_cells(
    rows: list[list[str]], delimiter: str, terminator: str
) -> None:
    """**Validates: Requirements 6.11, 9.1, 9.4, 9.5, 9.9**"""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "data.txt"
        raw = _render(rows, delimiter, terminator)
        path.write_bytes(raw)
        assert read_header_line(path, delimiter) == HEADER
        assert list(read_records(path, HEADER, delimiter)) == rows
        assert path.read_bytes() == raw


def test_header_keeps_colons_and_bom(tmp_path: Path) -> None:
    path = tmp_path / "h.tsv"
    path.write_bytes("\ufeffASSIGNMENT:worker_id\tINPUT:text\r\n".encode("utf-8"))
    assert read_header_line(path, "\t") == ["\ufeffASSIGNMENT:worker_id", "INPUT:text"]


def test_duplicate_header_fails_before_any_row(tmp_path: Path) -> None:
    path = tmp_path / "d.csv"
    path.write_bytes(b"a,a\n1,2\n")
    with pytest.raises(LoadError, match="duplicate"):
        next(read_records(path, ["a", "a"]))


def test_wrong_field_count_fails(tmp_path: Path) -> None:
    path = tmp_path / "w.csv"
    path.write_bytes(b"a,b\n1,2\n3\n")
    reader = read_records(path, ["a", "b"])
    assert next(reader) == ["1", "2"]
    with pytest.raises(LoadError, match="fields"):
        next(reader)


def test_header_mismatch_fails(tmp_path: Path) -> None:
    path = tmp_path / "m.csv"
    path.write_bytes(b"a,b\n1,2\n")
    with pytest.raises(LoadError, match="header"):
        list(read_records(path, ["a", "c"]))


def test_empty_missing_and_undecodable_files(tmp_path: Path) -> None:
    empty = tmp_path / "e.csv"
    empty.write_bytes(b"")
    bad = tmp_path / "b.csv"
    bad.write_bytes(b"a,b\n\xff,2\n")
    for path in (empty, tmp_path / "missing.csv"):
        with pytest.raises(LoadError):
            read_header_line(path)
        with pytest.raises(LoadError):
            list(read_records(path, ["a", "b"]))
    with pytest.raises(LoadError, match="UTF-8"):
        list(read_records(bad, ["a", "b"]))


def test_jsonl_keeps_exact_numbers_and_compact_nested_text(tmp_path: Path) -> None:
    path = tmp_path / "r.jsonl"
    path.write_text(
        '{"n": 1.10, "i": 007x}\n',
        encoding="utf-8",
        newline="",
    )
    with pytest.raises(LoadError, match="line 1"):
        list(read_json_records(path, "jsonl", None))
    path.write_text(
        '{"n": 1.10, "e": 1E5, "t": true, "z": null, "l": [1, "é", {"k": 2.0}], "s": "x"}\n\n'
        '{"n": -0}\n',
        encoding="utf-8",
        newline="",
    )
    rows = list(read_json_records(path, "jsonl", None))
    assert rows[0] == {
        "n": "1.10",
        "e": "1E5",
        "t": "true",
        "z": "null",
        "l": '[1,"é",{"k":2.0}]',
        "s": "x",
    }
    assert rows[1] == {"n": "-0"}


def test_json_with_record_path_and_errors(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    path.write_text('{"data": {"items": [{"a": 1}, {"a": 2.50}]}}', encoding="utf-8")
    assert list(read_json_records(path, "json", "data.items")) == [{"a": "1"}, {"a": "2.50"}]
    with pytest.raises(LoadError, match="not found"):
        list(read_json_records(path, "json", "data.nope"))
    path.write_text("[1]", encoding="utf-8")
    with pytest.raises(LoadError, match="not a JSON object"):
        list(read_json_records(path, "json", None))
    path.write_text("", encoding="utf-8")
    with pytest.raises(LoadError):
        list(read_json_records(path, "jsonl", None))
