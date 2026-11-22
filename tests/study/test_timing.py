"""Tests for the timing registry (R7.1 to R7.8, design C6)."""

from __future__ import annotations

import pytest

from annotation_autopsy.ingest.study.timing import (
    MixedTimingError,
    NoTimingError,
    TimingMeaning,
    TimingSeries,
    timing_series,
)

JB = "judgmentbench:time_spent_seconds"


def _row(dataset_id: str, value=None, unit=None, meaning=None, **extra):
    row = {"dataset_id": dataset_id, "timing_value": value, "timing_unit": unit, "timing_meaning": meaning}
    row.update(extra)
    return row


def test_goemotions_shaped_fixture_gives_no_timing() -> None:
    # created_utc is content time; it sits outside the timing fields.
    rows = [_row("goemotions", created_utc=1546300800 + i) for i in range(3)]
    with pytest.raises(NoTimingError):
        timing_series(rows, "goemotions:created_utc")


def test_submission_only_fixture_gives_no_timing() -> None:
    rows = [_row("study_x", submitted_at=f"2024-01-0{i}T10:00:00Z") for i in range(1, 4)]
    with pytest.raises(NoTimingError):
        timing_series(rows, "study_x:submitted_at")


def test_series_for_one_meaning() -> None:
    rows = [_row("judgmentbench", v, "seconds", JB) for v in (12, "30.5", 7.0)]
    series = timing_series(rows, JB)
    assert isinstance(series, TimingSeries)
    assert series.values == (12.0, 30.5, 7.0)
    assert series.meaning.unit == "seconds"


def test_missing_rows_skipped() -> None:
    rows = [_row("judgmentbench"), _row("judgmentbench", 5, "seconds", JB)]
    assert timing_series(rows, JB).values == (5.0,)


def test_declared_meaning_is_used() -> None:
    meaning = TimingMeaning(JB, "seconds", "elapsed time that may include time away", None, "paper")
    series = timing_series([_row("judgmentbench", 1, "seconds", JB)], JB, meaning=meaning)
    assert series.meaning is meaning


@pytest.mark.parametrize(
    "rows",
    [
        [_row("judgmentbench", 1, "seconds", JB), _row("dices", 1, "seconds", JB)],
        [_row("judgmentbench", 1, "seconds", JB), _row("judgmentbench", 1, "seconds", "judgmentbench:other")],
        [_row("judgmentbench", 1, "seconds", JB), _row("judgmentbench", 1000, "milliseconds", JB)],
        [_row("judgmentbench", 1, None, JB)],
    ],
)
def test_mixed_input_raises(rows) -> None:
    with pytest.raises(MixedTimingError):
        timing_series(rows, JB)


def test_declared_unit_mismatch_raises() -> None:
    meaning = TimingMeaning(JB, "milliseconds", "t", None, "paper")
    with pytest.raises(MixedTimingError):
        timing_series([_row("judgmentbench", 1, "seconds", JB)], JB, meaning=meaning)


def test_bad_values_rejected() -> None:
    for bad in (True, -1, float("nan")):
        with pytest.raises(ValueError):
            timing_series([_row("judgmentbench", bad, "seconds", JB)], JB)


def test_meaning_id_shape() -> None:
    with pytest.raises(ValueError):
        TimingMeaning("nocolon", "seconds", "t", None, "s")


# --- Property 13: Timing is never pooled (R7.1 to R7.5, R7.7, R7.8) ---------------------------
# Feature: study-datasets-collection, Property 13: Timing is never pooled

from pathlib import Path  # noqa: E402

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from annotation_autopsy.ingest.study.tables import (  # noqa: E402
    SHARED_COLUMNS,
    read_shared_table,
    write_table,
)

_IDS = st.sampled_from(["ds_a", "ds_b", "ds_c"])
_COLUMNS = st.sampled_from(["time_a", "time_b", "time_c"])
_UNITS = st.sampled_from(["seconds", "milliseconds", "minutes"])
_VALUES = st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False)


def _shared_row(dataset_id: str, value=None, unit=None, meaning=None) -> dict:
    row = dict.fromkeys(SHARED_COLUMNS)
    row.update(dataset_id=dataset_id, timing_value=value, timing_unit=unit, timing_meaning=meaning)
    return row


@settings(max_examples=100, deadline=None)
@given(ds=_IDS, col=_COLUMNS, unit=_UNITS, values=st.lists(_VALUES, min_size=1, max_size=8))
def test_one_meaning_gives_one_series(ds, col, unit, values) -> None:
    key = f"{ds}:{col}"
    rows = [_shared_row(ds, repr(v), unit, key) for v in values]
    series = timing_series(rows, key)
    assert series.meaning.meaning_id == key
    assert series.meaning.unit == unit
    assert series.values == tuple(values)


@settings(max_examples=100, deadline=None)
@given(
    ds1=_IDS,
    ds2=_IDS,
    col1=_COLUMNS,
    col2=_COLUMNS,
    unit1=_UNITS,
    unit2=_UNITS,
    v1=_VALUES,
    v2=_VALUES,
)
def test_two_meanings_never_pooled(ds1, ds2, col1, col2, unit1, unit2, v1, v2) -> None:
    key1, key2 = f"{ds1}:{col1}", f"{ds2}:{col2}"
    if (key1, unit1) == (key2, unit2):
        return  # the same meaning and unit: pooling is legitimate
    rows = [_shared_row(ds1, repr(v1), unit1, key1), _shared_row(ds2, repr(v2), unit2, key2)]
    for requested in (key1, key2):
        with pytest.raises(MixedTimingError):
            timing_series(rows, requested)


@settings(max_examples=100, deadline=None)
@given(
    ds=_IDS,
    col=st.sampled_from(["created_utc", "submitted_at", "created_at", "timestamp"]),
    stamps=st.lists(st.integers(min_value=0, max_value=2_000_000_000), min_size=1, max_size=6),
)
def test_timestamp_only_rows_give_no_timing(ds, col, stamps) -> None:
    rows = [_shared_row(ds) | {col: s} for s in stamps]
    with pytest.raises(NoTimingError):
        timing_series(rows, f"{ds}:{col}")


@settings(max_examples=30, deadline=None)
@given(ds=_IDS, n=st.integers(min_value=1, max_value=6))
def test_undeclared_dataset_table_has_missing_timing(tmp_path_factory, ds, n) -> None:
    path = Path(tmp_path_factory.mktemp("shared")) / "shared.csv"
    rows = [
        tuple(ds if c == "dataset_id" else (f"t{i}" if c == "task_id" else None) for c in SHARED_COLUMNS)
        for i in range(n)
    ]
    write_table(path, SHARED_COLUMNS, rows)
    columns, read_rows = read_shared_table(path)
    index = {c: i for i, c in enumerate(columns)}
    for row in read_rows:
        assert all(row[index[c]] is None for c in ("timing_value", "timing_unit", "timing_meaning"))
    with pytest.raises(NoTimingError):
        timing_series(
            [dict(zip(columns, r, strict=True)) for r in read_rows], f"{ds}:duration"
        )


def test_timing_column_names_only_in_allowed_modules() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy"
    allowed = {"tables.py", "loader.py", "timing.py"}
    names = ("timing_value", "timing_unit", "timing_meaning")
    offenders = [
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if p.name not in allowed and any(n in p.read_text(encoding="utf-8") for n in names)
    ]
    assert offenders == []
