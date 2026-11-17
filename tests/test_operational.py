"""Tests for the stage 2 operational table and the demographics split.

Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import csv
import tempfile
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest import operational
from annotation_autopsy.ingest.fileio import write_atomic
from annotation_autopsy.ingest.header import HeaderError
from annotation_autopsy.ingest.loader import load_operational_csv, load_text_csv, rename_to_internal
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS, check_demographic_consistency, split_demographics
from tests.fixtures.synthetic import REAL_HEADER_ORDER, make_synthetic_frame, synthetic_tables, write_synthetic_csv

REPO_ROOT = Path(__file__).resolve().parents[1]
MAPPING_PATH = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
MAPPING = read_mapping(MAPPING_PATH)
RENAME = MAPPING.rename_map()


def run_stage2(folder: Path, raw: Path) -> dict[str, Path]:
    paths = {
        "operational": folder / "op.csv",
        "demographics": folder / "demo.csv",
        "checks": folder / "checks.json",
    }
    operational.build_operational(raw, MAPPING_PATH, paths["operational"], paths["demographics"], paths["checks"])
    return paths


def files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


# Feature: dices-data-foundation, Property 5: An atomic write never leaves a partial file
@given(content=st.binary(max_size=512), fail_at=st.none() | st.integers(min_value=0, max_value=600), previous=st.none() | st.binary(max_size=64))
def test_atomic_write_never_leaves_partial_file(content: bytes, fail_at: int | None, previous: bytes | None) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        dest = folder / "out.bin"
        if previous is not None:
            dest.write_bytes(previous)

        def write(handle) -> None:
            if fail_at is not None and fail_at <= len(content):
                handle.write(content[:fail_at])
                raise OSError("injected failure")
            handle.write(content)

        if fail_at is not None and fail_at <= len(content):
            with pytest.raises(OSError):
                write_atomic(dest, write)
            assert files(folder) == ({} if previous is None else {"out.bin": previous})
        else:
            write_atomic(dest, write)
            assert files(folder) == {"out.bin": content}


# Feature: dices-data-foundation, Property 6: The operational CSV round-trips the retained columns
@given(table=synthetic_tables())
def test_operational_csv_round_trips_retained_columns(table: pd.DataFrame) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        raw = folder / "raw.csv"
        write_synthetic_csv(raw, table)
        raw_before = raw.read_bytes()
        paths = run_stage2(folder, raw)
        loaded = load_operational_csv(paths["operational"], MAPPING)
        assert raw.read_bytes() == raw_before
    retained = [c for c in REAL_HEADER_ORDER if RENAME[c] not in DEMOGRAPHIC_FIELDS]
    assert list(loaded.columns) == [RENAME[c] for c in retained]
    assert not set(DEMOGRAPHIC_FIELDS) & set(loaded.columns)
    assert loaded.values.tolist() == table[retained].values.tolist()
    assert all(type(v) is str for v in loaded.to_numpy().ravel())


def test_write_table_csv_round_trip_with_awkward_text(tmp_path: Path) -> None:
    frame = pd.DataFrame([["a\r", '"q"', "x\ny", "", " s ", "NA"]], columns=list("abcdef"), dtype=object)
    operational.write_table_csv(tmp_path / "t.csv", frame)
    assert (tmp_path / "t.csv").read_bytes().startswith(b'"a","b"')
    assert load_text_csv(tmp_path / "t.csv", list("abcdef")).values.tolist() == frame.values.tolist()


# Feature: dices-data-foundation, Property 7: Demographics are split per rater and inconsistency is isolated
@given(table=synthetic_tables())
def test_demographics_split_per_rater_with_isolated_inconsistency(table: pd.DataFrame) -> None:
    renamed = rename_to_internal(table, MAPPING)
    op, demo, inconsistent = split_demographics(renamed)
    by_rater: dict[str, list[dict[str, str]]] = {}
    for row in renamed.to_dict("records"):
        by_rater.setdefault(row["rater_id"], []).append(row)
    expected_bad = {r: tuple(f for f in DEMOGRAPHIC_FIELDS if len({x[f] for x in rows}) > 1) for r, rows in by_rater.items()}
    expected_bad = {r: f for r, f in expected_bad.items() if f}
    assert {i.rater_id: i.fields for i in inconsistent} == expected_bad
    assert list(demo["rater_id"]) == [r for r in by_rater if r not in expected_bad]
    for row in demo.to_dict("records"):
        assert row == {"rater_id": row["rater_id"], **{f: by_rater[row["rater_id"]][0][f] for f in DEMOGRAPHIC_FIELDS}}
    assert op.values.tolist() == renamed.drop(columns=list(DEMOGRAPHIC_FIELDS)).values.tolist()
    check = check_demographic_consistency(renamed)
    assert check.status == ("pass" if not expected_bad else "fail")
    assert check.observed == len(expected_bad)
    attribute_values = {str(v) for f in DEMOGRAPHIC_FIELDS for v in renamed[f]}
    for entry in check.details["inconsistent_raters"]:
        assert set(entry) == {"rater_id", "fields"}
        assert set(entry["fields"]) <= set(DEMOGRAPHIC_FIELDS)
    assert check.expected == 0 and isinstance(check.observed, int)
    del attribute_values


def test_failing_header_writes_nothing(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    frame = make_synthetic_frame().drop(columns=["phase"])
    write_synthetic_csv(raw, frame)
    out = tmp_path / "out"
    out.mkdir()
    (out / "op.csv").write_bytes(b"previous")
    with pytest.raises(HeaderError, match="missing columns: phase"):
        run_stage2(out, raw)
    assert files(out) == {"op.csv": b"previous"}


def test_injected_write_failure_leaves_no_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    out = tmp_path / "out"
    out.mkdir()

    def broken(handle, df) -> None:
        handle.write(b'"partial"')
        raise OSError("disk full")

    monkeypatch.setattr(operational, "_write_rows", broken)
    with pytest.raises(OSError, match="disk full"):
        run_stage2(out, raw)
    assert files(out) == {}


def test_operational_columns_exclude_all_demographic_fields(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    paths = run_stage2(tmp_path, raw)
    with paths["operational"].open(encoding="utf-8", newline="") as handle:
        header = next(csv.reader(handle))
    assert len(header) == 36
    assert not set(DEMOGRAPHIC_FIELDS) & set(header)
    assert "rater_id" in header
    with paths["demographics"].open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["rater_id", *DEMOGRAPHIC_FIELDS]
    assert len(rows) == 1 + 3


def test_loading_operational_file_with_a_demographic_column_fails(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    renamed = rename_to_internal(make_synthetic_frame(), MAPPING)
    operational.write_table_csv(tmp_path / "bad.csv", renamed)
    with pytest.raises(HeaderError, match="unexpected columns"):
        load_operational_csv(tmp_path / "bad.csv", MAPPING)