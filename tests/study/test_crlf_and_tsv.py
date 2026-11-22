"""CRLF, TSV and colon-header fixtures for the tabular readers (task 6.5)."""

from __future__ import annotations

from pathlib import Path

from annotation_autopsy.ingest.study.tabular import read_header_line, read_records


def test_crlf_file_with_embedded_crlf_in_quoted_cell(tmp_path: Path) -> None:
    path = tmp_path / "judgment.csv"
    raw = b'id,comment\r\n001,"line one\r\nline two"\r\n002,plain\r\n'
    path.write_bytes(raw)
    assert read_header_line(path) == ["id", "comment"]
    assert list(read_records(path, ["id", "comment"])) == [
        ["001", "line one\r\nline two"],
        ["002", "plain"],
    ]
    assert path.read_bytes() == raw


def test_tsv_with_colon_header_names(tmp_path: Path) -> None:
    path = tmp_path / "pairs.tsv"
    path.write_bytes(b"ASSIGNMENT:worker_id\tOUTPUT:text\n W1\t\"a,b\"\n")
    header = read_header_line(path, "\t")
    assert header == ["ASSIGNMENT:worker_id", "OUTPUT:text"]
    assert list(read_records(path, header, "\t")) == [[" W1", "a,b"]]
