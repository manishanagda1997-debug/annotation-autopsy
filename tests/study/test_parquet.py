"""``ingest/study/parquet.py``: schema-first check, text conversion without loss, null kept distinct (R24, design C15).

Every Parquet file is built here, in a temporary folder, from invented values. No real file is read and no
network is used (the ``tests/study`` guard fails any socket use). This is the only test module that imports pyarrow.
"""
from __future__ import annotations

import ast
import hashlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import parquet as parquet_module
from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records

SOURCE = Path(parquet_module.__file__)


def write(tmp_path: Path, columns: dict[str, pa.Array], name: str = "fixture.parquet", **options: Any) -> Path:
    path = tmp_path / name
    pq.write_table(pa.table(columns), path, **options)
    return path


def write_strings(path: Path, columns: dict[str, list[str | None]], row_group_size: int | None = None) -> bytes:
    """Write string columns (``None`` is a native null) to ``path`` and return the file bytes.

    Used by ``test_loader_null_cells.py``, so that this module stays the only one that imports pyarrow.
    """
    pq.write_table(pa.table({name: pa.array(values, pa.string()) for name, values in columns.items()}), path, row_group_size=row_group_size)
    return path.read_bytes()


def records(path: Path, header: list[str], **options: Any) -> list[list[str | None]]:
    return list(read_parquet_records(path, header, **options))


def texts(array: pa.Array) -> list[str | None]:
    """Text of every value of a single-column file built from ``array``."""
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = write(Path(folder), {"v": array})
        return [row[0] for row in read_parquet_records(path, ["v"])]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ successful load


def test_successful_load_gives_text_in_header_order(tmp_path: Path) -> None:
    path = write(tmp_path, {
        "comment_id": pa.array([1, 2, 3], pa.int64()),
        "text": pa.array(["first", "second, with comma", 'said "go"'], pa.string()),
        "score": pa.array([0.1, -1.5, 2.0], pa.float64()),
    })
    assert read_parquet_header(path) == ["comment_id", "text", "score"]
    assert records(path, ["comment_id", "text", "score"]) == [
        ["1", "first", "0.1"], ["2", "second, with comma", "-1.5"], ["3", 'said "go"', "2.0"],
    ]


def test_column_order_of_the_file_does_not_matter(tmp_path: Path) -> None:
    path = write(tmp_path, {"b": pa.array(["b1", "b2"]), "a": pa.array(["a1", "a2"])})
    assert records(path, ["a", "b"]) == [["a1", "b1"], ["a2", "b2"]]


def test_batches_stream_and_keep_file_order(tmp_path: Path) -> None:
    values = list(range(25))
    path = write(tmp_path, {"n": pa.array(values, pa.int32())}, row_group_size=7)
    assert [r[0] for r in records(path, ["n"], batch_size=4)] == [str(v) for v in values]


def test_records_are_a_lazy_stream_of_batches(tmp_path: Path) -> None:
    path = write(tmp_path, {"n": pa.array(range(100), pa.int64())})
    stream = read_parquet_records(path, ["n"], batch_size=10)
    assert next(stream) == ["0"]
    stream.close()  # type: ignore[attr-defined]


def test_a_file_with_no_rows_gives_no_records(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array([], pa.string())})
    assert records(path, ["a"]) == []


def test_batch_size_must_be_positive(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x"])})
    with pytest.raises(ValueError):
        read_parquet_records(path, ["a"], batch_size=0)


# ------------------------------------------------------------------ null stays distinct


def test_null_is_none_and_differs_from_na_and_empty_text(tmp_path: Path) -> None:
    path = write(tmp_path, {"t": pa.array([None, "NA", "", " ", "null", "None"], pa.string())})
    assert [r[0] for r in records(path, ["t"])] == [None, "NA", "", " ", "null", "None"]


def test_nulls_of_every_supported_type_are_none() -> None:
    arrays = [
        pa.array([None], pa.int64()), pa.array([None], pa.float64()), pa.array([None], pa.bool_()),
        pa.array([None], pa.decimal128(5, 2)), pa.array([None], pa.timestamp("ns")), pa.array([None], pa.date32()),
        pa.array([None], pa.time64("us")), pa.array([None], pa.string()), pa.array([None], pa.binary()),
        pa.array([None], pa.null()),
    ]
    assert [texts(a) for a in arrays] == [[None]] * len(arrays)


# ------------------------------------------------------------------ conversion without loss


def test_integers_use_str_including_the_extremes() -> None:
    assert texts(pa.array([0, -1, 2**63 - 1, -(2**63)], pa.int64())) == ["0", "-1", "9223372036854775807", "-9223372036854775808"]
    assert texts(pa.array([2**64 - 1], pa.uint64())) == ["18446744073709551615"]
    assert texts(pa.array([-128, 127], pa.int8())) == ["-128", "127"]


def test_floats_use_the_shortest_text_that_reads_back() -> None:
    values = [0.1, 1 / 3, 1e-7, 1e22, 100.0, -0.0, 5e-324, 1.7976931348623157e308]
    assert texts(pa.array(values, pa.float64())) == [repr(v) for v in values]
    assert [float(t) for t in texts(pa.array(values, pa.float64())) if t is not None] == values


def test_float32_text_is_the_shortest_text_of_the_stored_width() -> None:
    assert texts(pa.array([0.1, 16777216.0, 1.5], pa.float32())) == ["0.1", "16777216.0", "1.5"]


def test_float16_text_is_the_shortest_text_of_the_stored_width() -> None:
    assert texts(pa.array([0.5, 1.0], pa.float16())) == ["0.5", "1.0"]


def test_decimals_keep_their_exact_digits_and_scale() -> None:
    values = [Decimal("1.50"), Decimal("-0.0000001"), Decimal("12345678901234567890.12"), Decimal("0.00")]
    assert texts(pa.array(values, pa.decimal128(38, 7))) == ["1.5000000", "-0.0000001", "12345678901234567890.1200000", "0.0000000"]
    assert texts(pa.array([Decimal("1.50"), Decimal("100")], pa.decimal128(10, 2))) == ["1.50", "100.00"]


def test_timestamps_keep_nanoseconds_and_the_zone_marker() -> None:
    nanos = 1_700_000_000_123_456_789
    assert texts(pa.array([nanos], pa.timestamp("ns"))) == ["2023-11-14T22:13:20.123456789"]
    assert texts(pa.array([nanos], pa.timestamp("ns", tz="UTC"))) == ["2023-11-14T22:13:20.123456789Z"]
    assert texts(pa.array([1_700_000_000_123], pa.timestamp("ms"))) == ["2023-11-14T22:13:20.123"]
    # Parquet has no seconds unit: the writer stores seconds as milliseconds, and the reader reports the stored unit.
    assert texts(pa.array([1_700_000_000], pa.timestamp("s"))) == ["2023-11-14T22:13:20.000"]
    assert texts(pa.array([1], pa.timestamp("us"))) == ["1970-01-01T00:00:00.000001"]


def test_timestamps_before_the_epoch_use_floor_division() -> None:
    assert texts(pa.array([-1], pa.timestamp("ns"))) == ["1969-12-31T23:59:59.999999999"]


def test_dates_are_iso_text() -> None:
    assert texts(pa.array([date(2024, 2, 29), date(1, 1, 1), date(1969, 12, 31)], pa.date32())) == ["2024-02-29", "0001-01-01", "1969-12-31"]


def test_times_keep_the_stored_unit() -> None:
    assert texts(pa.array([3_723_000_000_001], pa.time64("ns"))) == ["01:02:03.000000001"]
    assert texts(pa.array([3_723_000], pa.time32("ms"))) == ["01:02:03.000"]
    assert texts(pa.array([3_723], pa.time32("s"))) == ["01:02:03.000"]  # stored as milliseconds, see the timestamp test


def test_booleans_and_dictionary_values() -> None:
    assert texts(pa.array([True, False, None], pa.bool_())) == ["true", "false", None]
    assert texts(pa.array(["x", "NA", None, "x"]).dictionary_encode()) == ["x", "NA", None, "x"]


def test_strings_are_returned_unchanged() -> None:
    values = ["  padded  ", "line\nbreak", "tab\there", "caf\u00e9 \U0001f600", "\u00a0nbsp", "0012", "1e5"]
    assert texts(pa.array(values, pa.string())) == values
    assert texts(pa.array(values, pa.large_string())) == values


# ------------------------------------------------------------------ header failure and unknown column


def test_header_failure_names_the_missing_field(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x"])})
    with pytest.raises(LoadError) as caught:
        read_parquet_records(path, ["a", "wanted"])
    assert "fixture.parquet" in str(caught.value) and "'wanted'" in str(caught.value) and "missing" in str(caught.value)


def test_unknown_column_is_refused_and_named(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x"]), "surprise": pa.array(["y"])})
    with pytest.raises(LoadError) as caught:
        read_parquet_records(path, ["a"])
    assert "unknown" in str(caught.value) and "'surprise'" in str(caught.value)


def test_duplicate_names_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "dup.parquet"
    pq.write_table(pa.table([pa.array(["x"]), pa.array(["y"])], names=["a", "a"]), path)
    with pytest.raises(LoadError, match="duplicate"):
        read_parquet_records(path, ["a"])
    clean = write(tmp_path, {"a": pa.array(["x"])})
    with pytest.raises(LoadError, match="duplicate"):
        read_parquet_records(clean, ["a", "a"])


def test_names_are_checked_before_any_data_is_read(tmp_path: Path) -> None:
    """A bytes value and a NaN sit in the file; the name problem is still the one reported, at call time."""
    path = write(tmp_path, {"a": pa.array([b"\x00\x01"], pa.binary()), "n": pa.array([float("nan")]), "extra": pa.array(["z"])})
    with pytest.raises(LoadError, match="unknown"):
        read_parquet_records(path, ["a", "n"])


def test_the_check_happens_at_call_time_not_at_first_record(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x"])})
    with pytest.raises(LoadError):
        read_parquet_records(path, ["other"])


def test_column_names_match_exactly_without_trimming_or_case_folding(tmp_path: Path) -> None:
    path = write(tmp_path, {"Comment_ID": pa.array(["x"]), "hate speech score": pa.array(["y"])})
    assert records(path, ["Comment_ID", "hate speech score"]) == [["x", "y"]]
    with pytest.raises(LoadError):
        read_parquet_records(path, ["comment_id", "hate speech score"])


def test_a_file_that_is_not_parquet_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "plain.parquet"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(LoadError, match="not a readable Parquet file"):
        read_parquet_header(path)
    with pytest.raises(LoadError):
        read_parquet_records(path, ["a", "b"])


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LoadError, match="cannot be read"):
        read_parquet_header(tmp_path / "absent.parquet")


# ------------------------------------------------------------------ lossy conversion refused


def refused(array: pa.Array, tmp_path: Path, field: str = "score") -> str:
    path = write(tmp_path, {field: array})
    with pytest.raises(LoadError) as caught:
        records(path, [field])
    return str(caught.value)


def test_nan_is_refused_naming_field_record_and_value(tmp_path: Path) -> None:
    message = refused(pa.array([0.5, float("nan")], pa.float64()), tmp_path)
    assert "fixture.parquet" in message and "'score'" in message and "record 2" in message and "nan" in message


@pytest.mark.parametrize("value, shown", [(float("inf"), "inf"), (float("-inf"), "-inf")])
def test_infinities_are_refused_naming_the_value(tmp_path: Path, value: float, shown: str) -> None:
    message = refused(pa.array([value], pa.float32()), tmp_path)
    assert "'score'" in message and shown in message


def test_bytes_are_refused_naming_field_and_value(tmp_path: Path) -> None:
    message = refused(pa.array([None, b"\x89PNG\r\n"], pa.binary()), tmp_path, field="payload")
    assert "'payload'" in message and "record 2" in message and "b'\\x89PNG" in message and "bytes" in message


@pytest.mark.parametrize("make", [
    lambda: pa.array([b"ab"], pa.large_binary()),
    lambda: pa.array([b"ab"], pa.binary(2)),
])
def test_every_kind_of_bytes_is_refused(tmp_path: Path, make: Callable[[], pa.Array]) -> None:
    assert "bytes" in refused(make(), tmp_path, field="blob")


def test_a_date_outside_years_1_to_9999_is_refused(tmp_path: Path) -> None:
    message = refused(pa.array([0, 2**31 - 1], pa.date32()), tmp_path, field="day")
    assert "'day'" in message and str(2**31 - 1) in message and "record 2" in message


def test_a_timestamp_outside_years_1_to_9999_is_refused(tmp_path: Path) -> None:
    message = refused(pa.array([2**50], pa.timestamp("ms")), tmp_path, field="when")
    assert "'when'" in message and str(2**50) in message


def test_a_time_outside_one_day_is_refused(tmp_path: Path) -> None:
    message = refused(pa.array([86_400], pa.time32("s")), tmp_path, field="clock")
    assert "'clock'" in message and "86400" in message


def test_a_long_value_is_shortened_in_the_message(tmp_path: Path) -> None:
    message = refused(pa.array([b"x" * 5000], pa.binary()), tmp_path, field="blob")
    assert len(message) < 400


@pytest.mark.parametrize("array", [
    pa.array([[1, 2]], pa.list_(pa.int64())),
    pa.array([{"k": 1}], pa.struct([("k", pa.int64())])),
    pa.array([1], pa.duration("ms")),
])
def test_types_without_a_lossless_text_are_refused_at_the_schema_naming_the_field(tmp_path: Path, array: pa.Array) -> None:
    path = write(tmp_path, {"odd": array})
    with pytest.raises(LoadError) as caught:
        read_parquet_records(path, ["odd"])
    assert "'odd'" in str(caught.value) and "without loss" in str(caught.value)


def test_records_before_a_refused_value_are_still_streamed_and_nothing_is_guessed(tmp_path: Path) -> None:
    path = write(tmp_path, {"x": pa.array([1.0, 2.0, float("nan")])})
    stream = read_parquet_records(path, ["x"], batch_size=1)
    assert next(stream) == ["1.0"] and next(stream) == ["2.0"]
    with pytest.raises(LoadError, match="record 3"):
        next(stream)


# ------------------------------------------------------------------ raw file, pandas and network


def test_the_raw_file_is_never_modified(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x", None]), "n": pa.array([1, 2])})
    before = (sha256(path), path.stat().st_mtime_ns, path.stat().st_size)
    read_parquet_header(path)
    records(path, ["a", "n"])
    with pytest.raises(LoadError):
        read_parquet_records(path, ["a"])
    assert (sha256(path), path.stat().st_mtime_ns, path.stat().st_size) == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["fixture.parquet"]


def test_a_read_only_raw_file_can_be_read(tmp_path: Path) -> None:
    path = write(tmp_path, {"a": pa.array(["x"])})
    path.chmod(0o444)
    try:
        assert records(path, ["a"]) == [["x"]]
    finally:
        path.chmod(0o666)


def test_the_stream_closes_the_file_when_it_is_closed(tmp_path: Path) -> None:
    path = write(tmp_path, {"n": pa.array(range(50), pa.int64())})
    stream = read_parquet_records(path, ["n"], batch_size=5)
    next(stream)
    stream.close()  # type: ignore[attr-defined]
    path.unlink()  # fails on Windows while the handle is still open
    assert not path.exists()


def imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_the_reader_imports_no_pandas_and_no_network_module() -> None:
    names = {n.split(".")[0] for n in imported_modules(SOURCE)}
    assert names.isdisjoint({"pandas", "numpy", "socket", "ssl", "urllib", "http", "requests", "httpx", "urllib3", "aiohttp", "ftplib"})
    called = {n.attr for n in ast.walk(ast.parse(SOURCE.read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
    assert "read_parquet" not in called and "read_table" not in called


def test_only_the_two_allowed_files_import_pyarrow() -> None:
    root = Path(__file__).resolve().parents[2]
    allowed = {SOURCE.resolve(), Path(__file__).resolve()}
    users = {
        p.resolve() for folder in ("src", "scripts", "tests") for p in (root / folder).rglob("*.py")
        if any(n.split(".")[0] == "pyarrow" for n in imported_modules(p))
    }
    assert users == allowed
