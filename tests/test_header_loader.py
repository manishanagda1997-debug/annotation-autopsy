"""Tests for the header check and the text-only loader.

Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import csv
import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest import loader as loader_module
from annotation_autopsy.ingest.header import HeaderError, check_header, compare_header, read_header_line
from annotation_autopsy.ingest.loader import LoadError, load_raw_csv, rename_to_internal
from annotation_autopsy.ingest.mapping import FieldMapping, read_mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
MAPPING = read_mapping(REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md")
EXPECTED = list(MAPPING.csv_names())

SPECIAL_VALUES = ["", "NA", "NaN", "None", "null", "N/A", "nan", "#N/A", "007", " x ", "  ", '"', '""', ",", "a,b", "\n", "\r", "\r\n", "line1\nline2", "tab\t", "Yes", "No", "Unsure"]
cell = st.one_of(
    st.sampled_from(SPECIAL_VALUES),
    st.text(alphabet=st.characters(exclude_categories=["Cs"], exclude_characters="\x00"), max_size=8),
)


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


# ---------------------------------------------------------------- Property 3

header_name = st.one_of(
    st.sampled_from(EXPECTED),
    st.sampled_from(EXPECTED).map(str.upper),
    st.sampled_from(EXPECTED).map(lambda n: " " + n),
    st.sampled_from(EXPECTED).map(lambda n: n + " "),
    st.text(min_size=1, max_size=6),
)


# Feature: dices-data-foundation, Property 3: The header check reports exactly the set differences
@given(header=st.one_of(st.permutations(EXPECTED).map(list), st.lists(header_name, max_size=50)))
def test_header_check_reports_exact_set_differences(header: list[str]) -> None:
    problems = compare_header(header, EXPECTED)
    counts = Counter(header)
    if header:
        assert set(problems.duplicates) == {n for n, c in counts.items() if c > 1}
        assert set(problems.missing) == set(EXPECTED) - set(header)
        assert set(problems.unexpected) == set(header) - set(EXPECTED)
    passes = len(header) == 41 and all(counts[n] == 1 for n in EXPECTED)
    assert problems.ok == passes


def test_header_order_does_not_matter() -> None:
    assert compare_header(list(reversed(EXPECTED)), EXPECTED).ok


def test_all_header_problems_reported_in_one_error(tmp_path: Path) -> None:
    header = EXPECTED[1:] + [EXPECTED[2], "extra"]
    path = tmp_path / "h.csv"
    write_csv(path, header, [])
    with pytest.raises(HeaderError) as info:
        check_header(path, EXPECTED)
    problems = info.value.problems
    assert problems.duplicates == (EXPECTED[2],)
    assert problems.missing == (EXPECTED[0],)
    assert problems.unexpected == ("extra",)
    message = str(info.value)
    assert EXPECTED[2] in message and EXPECTED[0] in message and "extra" in message


# ---------------------------------------------------------------- Property 4


# Feature: dices-data-foundation, Property 4: The loader preserves every cell as text
@given(rows=st.lists(st.lists(cell, min_size=41, max_size=41), max_size=4))
def test_loader_preserves_every_cell_as_text(rows: list[list[str]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "data.csv"
        write_csv(path, EXPECTED, rows)
        before = path.read_bytes()
        df = load_raw_csv(path, MAPPING)
        assert path.read_bytes() == before
    assert list(df.columns) == EXPECTED
    assert df.shape == (len(rows), 41)
    assert not df.isna().to_numpy().any()
    assert df.values.tolist() == rows
    assert all(type(v) is str for v in df.to_numpy().ravel())


def test_rename_to_internal_keeps_values(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    rows = [[f"v{i}" for i in range(41)]]
    write_csv(path, EXPECTED, rows)
    renamed = rename_to_internal(load_raw_csv(path, MAPPING), MAPPING)
    assert list(renamed.columns) == list(MAPPING.internal_names())
    assert renamed.values.tolist() == rows


# ---------------------------------------------------------------- examples


def test_empty_file_has_no_header(tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    with pytest.raises(HeaderError) as info:
        load_raw_csv(path, MAPPING)
    assert info.value.problems.no_header
    assert "no header" in str(info.value)


def test_bom_is_not_stripped(tmp_path: Path) -> None:
    path = tmp_path / "bom.csv"
    write_csv(path, EXPECTED, [])
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert read_header_line(path)[0] == "\ufeff" + EXPECTED[0]
    with pytest.raises(HeaderError) as info:
        load_raw_csv(path, MAPPING)
    assert info.value.problems.missing == (EXPECTED[0],)
    assert info.value.problems.unexpected == ("\ufeff" + EXPECTED[0],)


def test_failing_header_loads_no_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "dup.csv"
    write_csv(path, EXPECTED + [EXPECTED[0]], [["x"] * 42])

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("data rows must not be loaded")

    monkeypatch.setattr(loader_module, "_read_records", forbidden)
    with pytest.raises(HeaderError) as info:
        load_raw_csv(path, MAPPING)
    assert info.value.problems.duplicates == (EXPECTED[0],)


def test_row_with_too_few_fields(tmp_path: Path) -> None:
    path = tmp_path / "short.csv"
    write_csv(path, EXPECTED, [["x"] * 41, ["x"] * 40])
    with pytest.raises(LoadError, match="has 40 fields, 41 expected"):
        load_raw_csv(path, MAPPING)


def test_blank_line_inside_data_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "blank.csv"
    write_csv(path, EXPECTED, [["x"] * 41])
    path.write_bytes(path.read_bytes() + b"\n" + ",".join(["y"] * 41).encode() + b"\n")
    with pytest.raises(LoadError, match="has 0 fields"):
        load_raw_csv(path, MAPPING)


def test_row_with_too_many_fields(tmp_path: Path) -> None:
    path = tmp_path / "long.csv"
    write_csv(path, EXPECTED, [["x"] * 42])
    with pytest.raises(LoadError, match="has 42 fields"):
        load_raw_csv(path, MAPPING)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="missing"):
        load_raw_csv(tmp_path / "absent.csv", MAPPING)


def test_directory_is_not_a_file(tmp_path: Path) -> None:
    with pytest.raises(LoadError):
        load_raw_csv(tmp_path, MAPPING)


def test_undecodable_data_row(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    write_csv(path, EXPECTED, [])
    path.write_bytes(path.read_bytes() + b"\xff\xfe" + b"," * 40 + b"\n")
    before = path.read_bytes()
    with pytest.raises(LoadError, match="cannot be read as text"):
        load_raw_csv(path, MAPPING)
    assert path.read_bytes() == before


def test_undecodable_header(tmp_path: Path) -> None:
    path = tmp_path / "bad_header.csv"
    path.write_bytes(b"\xff\xfeid\n")
    with pytest.raises(LoadError, match="cannot be read as text"):
        load_raw_csv(path, MAPPING)