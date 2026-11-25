"""Text-only Parquet reader for study-dataset raw files (design C15, R24).

The reader exists only for the Measuring Hate Speech raw file. It is the only module that imports pyarrow, and it is
used only to read a Parquet Raw_File; every processed table stays CSV. It never calls ``pandas.read_parquet``, opens no
network connection and opens the raw file only for reading (binary, through a Python file object).

Order of work
-------------
1. ``read_parquet_header`` and ``read_parquet_records`` read the Parquet schema first, without any data page, and check
   its top-level field names against the expected names (the mapping's source columns) before any record is produced.
   A duplicate name, a missing name, an unknown name (a name the mapping does not list) and a type that cannot be turned
   into text without loss are refused here, naming the field. Column order does not matter: the names identify the
   columns and every record is yielded in the order of the expected header.
2. Records are streamed by batch (``batch_size`` rows at a time) and every value is converted to text.

Text of a value
---------------
* A null is ``None``. It is never the text ``NA`` and never the empty text; both of those are ordinary strings.
* string: the text itself, unchanged. bool: ``true`` or ``false`` (the form ``read_json_records`` uses).
* integer: ``str(value)``.
* float16, float32, float64: ``repr`` of the shortest decimal text that reads back to the same stored value (for a
  float64 column this is plain ``repr``). A NaN or an infinity is refused: it is not a number text and a NaN loses its
  payload.
* decimal: exact fixed-point text of the stored digits and scale (``format(value, "f")``), so ``1.50`` stays ``1.50``.
* date32: ISO date. (Parquet stores a date as date32; an Arrow date64 type is not produced by this reader and is refused.)
* time32 and time64: ``HH:MM:SS`` followed by the fraction at the stored unit (3, 6 or 9 digits; none for seconds).
* timestamp: ISO date and time of the stored instant, ``YYYY-MM-DDTHH:MM:SS`` followed by the fraction at the stored
  unit, and ``Z`` when the column has a time zone (the stored value is a UTC instant; the zone name is schema
  metadata). The text is built from the stored integer, so nanoseconds are never rounded to microseconds.
* dictionary: the decoded value, converted by its value type.
* bytes (binary, large binary, fixed-size binary) are refused naming the field and the value. Nested types (list,
  struct, map, union), durations, intervals and extension types are refused naming the field and the type.

Every refusal is a ``LoadError`` naming the file and the field, and for a value also the value (shortened).
"""
from __future__ import annotations

import struct
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.types as pat

from annotation_autopsy.ingest.loader import LoadError

DEFAULT_BATCH_SIZE = 8192
_MAX_SHOWN = 60
_EPOCH = datetime(1970, 1, 1)
_UNIT_TICKS = {"s": 1, "ms": 10**3, "us": 10**6, "ns": 10**9}
_FLOAT_FORMS = {16: ("e", 5), 32: ("f", 9), 64: ("d", 17)}

CellText = str | None
Converter = Callable[[pa.Array, str, int], list[CellText]]


def _fail(path: Path, reason: str) -> LoadError:
    return LoadError(f"{path.name}: {reason}")


def _shown(value: object) -> str:
    text = repr(value)
    return text if len(text) <= _MAX_SHOWN else text[: _MAX_SHOWN - 3] + "..."


def _refuse_value(field: str, row: int, value: object, why: str) -> LoadError:
    return LoadError(f"record {row}, field {field!r}: value {_shown(value)} {why}")


# ------------------------------------------------------------------ value conversion


def _shortest_float(value: float, bits: int) -> str:
    """Shortest ``repr`` text that reads back, at the stored width, to ``value``."""
    code, digits = _FLOAT_FORMS[bits]
    if bits == 64:
        return repr(value)
    for precision in range(1, digits + 1):
        candidate = float(f"{value:.{precision}g}")
        if struct.unpack(code, struct.pack(code, candidate))[0] == value:
            return repr(candidate)
    return repr(value)


def _float_converter(bits: int) -> Converter:
    def convert(array: pa.Array, field: str, first_row: int) -> list[CellText]:
        out: list[CellText] = []
        for offset, value in enumerate(array.cast(pa.float64()).to_pylist()):
            if value is None:
                out.append(None)
            elif value != value or value in (float("inf"), float("-inf")):
                raise _refuse_value(field, first_row + offset, value, "is not a finite number and cannot be kept as text")
            else:
                out.append(_shortest_float(value, bits))
        return out
    return convert


def _plain(text_of: Callable[[object], str]) -> Converter:
    def convert(array: pa.Array, field: str, first_row: int) -> list[CellText]:
        return [None if v is None else text_of(v) for v in array.to_pylist()]
    return convert


def _fraction(ticks: int, unit: str) -> str:
    width = len(str(_UNIT_TICKS[unit])) - 1
    return f".{ticks:0{width}d}" if width else ""


def _clock(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _timestamp_converter(unit: str, zoned: bool) -> Converter:
    def convert(array: pa.Array, field: str, first_row: int) -> list[CellText]:
        out: list[CellText] = []
        for offset, value in enumerate(array.view(pa.int64()).to_pylist()):
            if value is None:
                out.append(None)
                continue
            seconds, ticks = divmod(value, _UNIT_TICKS[unit])
            try:
                moment = _EPOCH + timedelta(seconds=seconds)
            except OverflowError:
                raise _refuse_value(field, first_row + offset, f"{value} {unit} since the epoch",
                                    "is outside the years 1 to 9999 and cannot be kept as text") from None
            text = f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}T{_clock(seconds % 86400)}"
            out.append(text + _fraction(ticks, unit) + ("Z" if zoned else ""))
        return out
    return convert


def _time_converter(unit: str, storage: pa.DataType) -> Converter:
    def convert(array: pa.Array, field: str, first_row: int) -> list[CellText]:
        out: list[CellText] = []
        for offset, value in enumerate(array.view(storage).to_pylist()):
            if value is None:
                out.append(None)
                continue
            seconds, ticks = divmod(value, _UNIT_TICKS[unit])
            if not 0 <= seconds < 86400:
                raise _refuse_value(field, first_row + offset, f"{value} {unit}", "is not a time of day")
            out.append(_clock(seconds) + _fraction(ticks, unit))
        return out
    return convert


def _date_converter() -> Converter:
    def convert(array: pa.Array, field: str, first_row: int) -> list[CellText]:
        out: list[CellText] = []
        for offset, value in enumerate(array.view(pa.int32()).to_pylist()):
            if value is None:
                out.append(None)
                continue
            try:
                out.append(date.fromordinal(date(1970, 1, 1).toordinal() + value).isoformat())
            except (ValueError, OverflowError):
                raise _refuse_value(field, first_row + offset, value, "is a date outside the years 1 to 9999") from None
        return out
    return convert


def _bytes_converter(array: pa.Array, field: str, first_row: int) -> list[CellText]:
    for offset, value in enumerate(array.to_pylist()):
        if value is not None:
            raise _refuse_value(field, first_row + offset, value, "is bytes, which this reader never converts to text")
    return [None] * len(array)


def _all_null(array: pa.Array, field: str, first_row: int) -> list[CellText]:
    return [None] * len(array)


def _is_text(t: pa.DataType) -> bool:
    return pat.is_string(t) or pat.is_large_string(t) or pat.is_string_view(t)


def _is_bytes(t: pa.DataType) -> bool:
    return pat.is_binary(t) or pat.is_large_binary(t) or pat.is_fixed_size_binary(t) or pat.is_binary_view(t)


def converter_for(t: pa.DataType) -> Converter | None:
    """The text converter of an Arrow type, or None when the type cannot be turned into text without loss."""
    if pat.is_null(t):
        return _all_null
    if _is_text(t):
        return _plain(str)
    if pat.is_boolean(t):
        return _plain(lambda v: "true" if v else "false")
    if pat.is_integer(t):
        return _plain(str)
    if pat.is_floating(t):
        return _float_converter(t.bit_width)
    if pat.is_decimal(t):
        return _plain(lambda v: format(v, "f") if isinstance(v, Decimal) else str(v))
    if pat.is_timestamp(t):
        return _timestamp_converter(t.unit, t.tz is not None)
    if pat.is_date32(t):
        return _date_converter()
    if pat.is_time(t):
        return _time_converter(t.unit, pa.int32() if pat.is_time32(t) else pa.int64())
    if _is_bytes(t):
        return _bytes_converter
    return None


def _value_type(t: pa.DataType) -> pa.DataType:
    return t.value_type if pat.is_dictionary(t) else t


# ------------------------------------------------------------------ schema


def _schema(path: Path) -> pa.Schema:
    """The Arrow schema of ``path``, read from the file footer without any data page."""
    try:
        with path.open("rb") as handle:
            return pq.ParquetFile(handle).schema_arrow
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except pa.ArrowException:
        raise _fail(path, "the file is not a readable Parquet file") from None


def read_parquet_header(path: Path) -> list[str]:
    """Top-level field names of the Parquet file, in file order, read from the schema only."""
    return list(_schema(path).names)


def _check_names(path: Path, found: Sequence[str], expected: Sequence[str]) -> None:
    for label, names in (("the expected header", expected), ("the Parquet schema", found)):
        counts = Counter(names)
        duplicates = [n for n in dict.fromkeys(names) if counts[n] > 1]
        if duplicates:
            raise _fail(path, f"duplicate field names in {label}: " + ", ".join(repr(n) for n in duplicates))
    unknown = [n for n in found if n not in set(expected)]
    if unknown:
        raise _fail(path, "unknown field names, not in the mapping: " + ", ".join(repr(n) for n in unknown))
    missing = [n for n in expected if n not in set(found)]
    if missing:
        raise _fail(path, "fields of the mapping missing from the Parquet schema: " + ", ".join(repr(n) for n in missing))


def _converters(path: Path, schema: pa.Schema, header: Sequence[str]) -> list[Converter]:
    converters: list[Converter] = []
    for name in header:
        t = schema.field(name).type
        converter = converter_for(_value_type(t))
        if converter is None:
            raise _fail(path, f"field {name!r} has type {t}, which cannot be converted to text without loss")
        converters.append(converter)
    return converters


def _checked(path: Path, header: Sequence[str], batch_size: int) -> tuple[pa.Schema, list[Converter]]:
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")
    schema = _schema(path)
    _check_names(path, schema.names, list(header))
    return schema, _converters(path, schema, header)


# ------------------------------------------------------------------ records


def _batch_rows(batch: pa.RecordBatch, header: Sequence[str], converters: Sequence[Converter], first_row: int) -> list[list[CellText]]:
    columns: list[list[CellText]] = []
    for name, convert in zip(header, converters):
        array = batch.column(batch.schema.get_field_index(name))
        if pat.is_dictionary(array.type):
            array = array.dictionary_decode()
        columns.append(convert(array, name, first_row))
    return [list(row) for row in zip(*columns)] if columns else []


def read_parquet_records(path: Path, header: Sequence[str], batch_size: int = DEFAULT_BATCH_SIZE) -> Iterator[list[CellText]]:
    """Yield each record of ``path`` as a list of cell texts in the order of ``header``, streaming ``batch_size`` rows.

    The schema is read and checked against ``header`` (and every column type checked) when this function is called,
    before any data page is read. A null cell is ``None``. A refused value raises ``LoadError`` naming the record
    number (1-based), the field and the value. The file is opened for reading only and is never modified.
    """
    schema, converters = _checked(path, header, batch_size)
    return _stream(path, list(header), schema, converters, batch_size)


def _stream(path: Path, header: list[str], schema: pa.Schema, converters: list[Converter], batch_size: int) -> Iterator[list[CellText]]:
    try:
        with path.open("rb") as handle:
            reader = pq.ParquetFile(handle)
            if not reader.schema_arrow.equals(schema):
                raise _fail(path, "the Parquet schema changed while the file was being read")
            row = 1
            for batch in reader.iter_batches(batch_size=batch_size, columns=header):
                try:
                    rows = _batch_rows(batch, header, converters, row)
                except LoadError as error:
                    raise _fail(path, str(error)) from None
                yield from rows
                row += batch.num_rows
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except pa.ArrowException as error:
        raise _fail(path, f"the Parquet data cannot be read ({type(error).__name__})") from None
