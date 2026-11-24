"""``read_headerless_records``: a file with no header line, read only when the Field_Mapping declares it.

All text is invented. The first line is record 1; nothing is detected, trimmed or changed, and the raw bytes stay
as they were.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.tabular import read_headerless_records, read_records


def write(tmp_path: Path, data: bytes, name: str = "refs.tsv") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_the_first_line_is_record_one_and_cells_are_kept_exactly(tmp_path: Path) -> None:
    path = write(tmp_path, "k1\tFirst Line, Kept\nk2\t  spaced  \nk3\tsaid \"go\" here\nk4\t\n".encode("utf-8"))
    assert list(read_headerless_records(path, 2, "\t")) == [
        ["k1", "First Line, Kept"], ["k2", "  spaced  "], ["k3", 'said "go" here'], ["k4", ""],
    ]


def test_crlf_line_ends_give_the_same_records(tmp_path: Path) -> None:
    lf = write(tmp_path, b"k1\tone\nk2\ttwo\n", "lf.tsv")
    crlf = write(tmp_path, b"k1\tone\r\nk2\ttwo\r\n", "crlf.tsv")
    assert list(read_headerless_records(lf, 2, "\t")) == list(read_headerless_records(crlf, 2, "\t"))


def test_a_header_reader_would_lose_the_first_record(tmp_path: Path) -> None:
    """The reason for a declared layout: the header reader treats line 1 as names."""
    path = write(tmp_path, b"k1\tone\nk2\ttwo\n")
    assert len(list(read_headerless_records(path, 2, "\t"))) == 2
    assert len(list(read_records(path, ["k1", "one"], "\t"))) == 1


def test_a_record_with_the_wrong_width_names_its_line(tmp_path: Path) -> None:
    path = write(tmp_path, b"k1\tone\nk2\ttwo\textra\n")
    with pytest.raises(LoadError, match="record ending at line 2 has 3 fields, expected 2"):
        list(read_headerless_records(path, 2, "\t"))


@pytest.mark.parametrize(("label", "data", "message"), [
    ("empty", b"", "the file is empty"),
    ("byte-order mark", "\ufeffk1\tone\n".encode("utf-8"), "starts with a byte-order mark"),
    ("not utf-8", b"k1\t\xff\n", "not valid UTF-8"),
])
def test_bad_files_are_refused_naming_the_file(tmp_path: Path, label: str, data: bytes, message: str) -> None:
    path = write(tmp_path, data)
    with pytest.raises(LoadError) as caught:
        list(read_headerless_records(path, 2, "\t"))
    assert str(caught.value).startswith("refs.tsv: ") and message in str(caught.value), label


def test_a_missing_file_and_a_bad_width_or_delimiter_are_refused(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="cannot be read"):
        list(read_headerless_records(tmp_path / "absent.tsv", 2, "\t"))
    path = write(tmp_path, b"k1\tone\n")
    with pytest.raises(ValueError, match="width"):
        list(read_headerless_records(path, 0, "\t"))
    with pytest.raises(ValueError, match="delimiter"):
        list(read_headerless_records(path, 2, '"'))


def test_reading_leaves_the_raw_bytes_unchanged(tmp_path: Path) -> None:
    data = 'k1\tsaid "go"\r\nk2\tTwo, Kept\n'.encode("utf-8")
    path = write(tmp_path, data)
    list(read_headerless_records(path, 2, "\t"))
    assert path.read_bytes() == data
