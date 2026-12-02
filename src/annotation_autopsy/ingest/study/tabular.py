"""Delimiter-aware, text-only readers for study-dataset files (design C5, R9).

Every cell is returned as text exactly as stored. Nothing is converted, trimmed or
rewritten, and the source file is only opened for reading. A missing, unreadable,
empty or undecodable file, a duplicate or unexpected header name, a record with the
wrong number of fields and a malformed JSON record all raise ``LoadError`` naming the
file and the reason.
"""

from __future__ import annotations

import csv
import gzip
import json
import zlib
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import IO, Any, Literal

from annotation_autopsy.ingest.loader import LoadError

JsonText = str

_ENCODING = "utf-8"


class _Number(str):
    """Number literal kept as its exact source text."""


def _fail(path: Path, reason: str) -> LoadError:
    return LoadError(f"{path.name}: {reason}")


JsonKind = Literal["jsonl", "json", "jsonl.gz"]
JSON_KINDS: tuple[str, ...] = ("jsonl", "json", "jsonl.gz")
GZIP_ERRORS = (gzip.BadGzipFile, EOFError, zlib.error)
"""Errors of a damaged gzip stream: a bad header or CRC, a stream cut short, or corrupt compressed data."""


def json_kind(file_format: str) -> JsonKind:
    """Reader kind of a JSON source format of the Scope_Decision: ``json``, ``jsonl.gz`` or ``jsonl``."""
    if file_format == "json":
        return "json"
    if file_format == "jsonl.gz":
        return "jsonl.gz"
    return "jsonl"


def _open_json_text(path: Path, kind: str) -> IO[str]:
    """Open a JSON source as UTF-8 text. ``jsonl.gz`` is read through gzip; the file bytes are never rewritten."""
    if kind == "jsonl.gz":
        return gzip.open(path, "rt", encoding=_ENCODING, newline="")
    return path.open("r", encoding=_ENCODING, newline="")


def _check_delimiter(delimiter: str) -> None:
    if len(delimiter) != 1 or delimiter in ('"', "\r", "\n"):
        raise ValueError("delimiter must be one character other than a quote or a line break")


def _check_unique(path: Path, names: Sequence[str]) -> None:
    counts = Counter(names)
    duplicates = [name for name in dict.fromkeys(names) if counts[name] > 1]
    if duplicates:
        raise _fail(path, "duplicate header names: " + ", ".join(repr(n) for n in duplicates))


def read_header_line(path: Path, delimiter: str = ",") -> list[str]:
    """Parse only the first line of ``path`` (binary read, UTF-8, BOM kept).

    One trailing CRLF or LF is stripped. Colons and spaces in names are kept.
    """
    _check_delimiter(delimiter)
    try:
        with path.open("rb") as handle:
            raw = handle.readline()
        if raw.endswith(b"\n"):
            raw = raw[:-1]
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        text = raw.decode(_ENCODING)
        if text == "":
            raise _fail(path, "the file has no header line")
        return next(csv.reader([text], delimiter=delimiter, strict=True))
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except UnicodeDecodeError:
        raise _fail(path, "the header is not valid UTF-8") from None
    except csv.Error as error:
        raise _fail(path, f"the header cannot be parsed ({error})") from None


def read_records(
    path: Path, header: Sequence[str], delimiter: str = ","
) -> Iterator[list[str]]:
    """Yield each data record of ``path`` as a list of cell texts, in file order.

    The header record of the file must equal ``header`` and have no duplicate names;
    both are checked before the first record is yielded. Each record must have as many
    fields as the header. Quoted cells keep embedded line breaks unchanged.
    """
    _check_delimiter(delimiter)
    expected = list(header)
    _check_unique(path, expected)
    try:
        with path.open("r", encoding=_ENCODING, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter, strict=True)
            first = next(reader, None)
            if first is None:
                raise _fail(path, "the file is empty")
            _check_unique(path, first)
            if first != expected:
                raise _fail(path, "the header differs from the expected header")
            width = len(expected)
            for record in reader:
                if len(record) != width:
                    raise _fail(
                        path,
                        f"record ending at line {reader.line_num} has {len(record)} fields, "
                        f"expected {width}",
                    )
                yield record
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except UnicodeDecodeError:
        raise _fail(path, "the file is not valid UTF-8") from None
    except csv.Error as error:
        raise _fail(path, f"the file cannot be parsed ({error})") from None


def read_headerless_records(path: Path, width: int, delimiter: str = ",") -> Iterator[list[str]]:
    """Yield each record of a file that has NO header line, in file order; the first line is record 1.

    Used only for a group whose Field_Mapping declares ``header_row`` absent with column positions. Nothing is
    detected: the caller says that the file has no header. Each record must have ``width`` fields, with the same
    error as ``read_records``. An empty file is refused, and so is a file whose first cell starts with a byte-order
    mark, so a BOM never becomes part of a value. Quoted cells follow the same rules as ``read_records``.
    """
    _check_delimiter(delimiter)
    if width < 1:
        raise ValueError("width must be at least 1")
    try:
        with path.open("r", encoding=_ENCODING, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter, strict=True)
            seen = 0
            for record in reader:
                if seen == 0 and record and record[0].startswith("\ufeff"):
                    raise _fail(path, "the file starts with a byte-order mark")
                if len(record) != width:
                    raise _fail(
                        path,
                        f"record ending at line {reader.line_num} has {len(record)} fields, expected {width}",
                    )
                seen += 1
                yield record
            if seen == 0:
                raise _fail(path, "the file is empty")
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except UnicodeDecodeError:
        raise _fail(path, "the file is not valid UTF-8") from None
    except csv.Error as error:
        raise _fail(path, f"the file cannot be parsed ({error})") from None


def _no_constant(name: str) -> Any:
    raise ValueError(f"the constant {name} is not valid JSON")


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("an object has a duplicate key")
    return dict(pairs)


def _loads(text: str) -> Any:
    return json.loads(
        text,
        parse_int=_Number,
        parse_float=_Number,
        parse_constant=_no_constant,
        object_pairs_hook=_pairs,
    )


def _dump(value: Any) -> str:
    """Compact JSON text of a parsed value, keeping number literals and key order."""
    if isinstance(value, _Number):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, list):
        return "[" + ",".join(_dump(item) for item in value) + "]"
    return (
        "{"
        + ",".join(json.dumps(key, ensure_ascii=False) + ":" + _dump(item) for key, item in value.items())
        + "}"
    )


def _cell(value: Any) -> JsonText:
    if isinstance(value, _Number):
        return str(value)
    if isinstance(value, str):
        return str(value)
    return _dump(value)


def _record(path: Path, value: Any, index: int) -> dict[str, JsonText]:
    if not isinstance(value, dict):
        raise _fail(path, f"record {index} is not a JSON object")
    return {key: _cell(item) for key, item in value.items()}


def parse_json_text(text: str) -> Any:
    """Parse JSON text with the reader rules: exact number literals, duplicate keys and constants refused.

    Raises ``ValueError`` (``json.JSONDecodeError`` is a subclass) and, for a very deep value,
    ``RecursionError``. The error text never holds a source value.
    """
    return _loads(text)


def cell_text(value: Any) -> JsonText:
    """Cell text of a parsed JSON value, by the rules ``read_json_records`` applies to every value."""
    return _cell(value)


def json_id_text(value: Any) -> str | None:
    """Exact text of a JSON string or a JSON number literal; None for any other kind of value."""
    # A number literal is a ``_Number``, which is a ``str`` subclass, so one check covers both kinds.
    return str(value) if isinstance(value, str) else None


def _select(path: Path, document: Any, record_path: str | None) -> list[Any]:
    node = document
    if record_path:
        for key in record_path.split("."):
            if not isinstance(node, dict) or key not in node:
                raise _fail(path, f"record path {record_path!r} is not found")
            node = node[key]
    if not isinstance(node, list):
        raise _fail(path, "the records are not a JSON list")
    return node


def read_json_records(
    path: Path, kind: JsonKind, record_path: str | None = None
) -> Iterator[dict[str, JsonText]]:
    """Yield each JSON record of ``path`` as a dict of texts, in file order.

    Number literals keep their exact text. Booleans become ``true`` and ``false``, a JSON
    ``null`` becomes the text ``null`` and a nested list or object becomes compact JSON text.
    ``record_path`` is a dotted key path to the list of records, used for ``json`` only.
    ``jsonl.gz`` is gzip-compressed JSON lines, read through gzip under the same rules; a damaged
    gzip stream raises ``LoadError``.
    """
    if kind not in JSON_KINDS:
        raise ValueError(f"unknown JSON kind {kind!r}")
    try:
        with _open_json_text(path, kind) as handle:
            if kind == "json":
                items = _select(path, _loads(handle.read()), record_path)
                for index, item in enumerate(items, start=1):
                    yield _record(path, item, index)
                return
            seen = 0
            for line_no, line in enumerate(handle, start=1):
                if line.strip() == "":
                    continue
                try:
                    value = _loads(line)
                except ValueError as error:
                    raise _fail(path, f"line {line_no} is not valid JSON ({error})") from None
                seen += 1
                yield _record(path, value, seen)
            if seen == 0:
                raise _fail(path, "the file has no records")
    except GZIP_ERRORS:
        raise _fail(path, "the file is not a valid gzip stream") from None
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except UnicodeDecodeError:
        raise _fail(path, "the file is not valid UTF-8") from None
    except RecursionError:
        raise _fail(path, "the JSON is nested too deeply") from None
    except ValueError as error:
        if isinstance(error, LoadError):
            raise
        raise _fail(path, f"the file is not valid JSON ({error})") from None


def _object(path: Path, value: Any, index: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(path, f"record {index} is not a JSON object")
    return value


def read_json_objects(
    path: Path, kind: JsonKind, record_path: str | None = None
) -> Iterator[dict[str, Any]]:
    """Yield each JSON record of ``path`` as a dict of parsed values, in file order.

    This reads the records exactly as ``read_json_records`` does (same ``_loads`` with exact number
    literals, duplicate-key refusal and NaN or Infinity refusal, same record selection, record
    numbering and errors) but keeps the parsed values instead of converting them to text. A number is
    a ``_Number`` text, a string is a ``str``, and a nested list or object is returned parsed. The
    caller converts a value to cell text with ``cell_text``.
    """
    if kind not in JSON_KINDS:
        raise ValueError(f"unknown JSON kind {kind!r}")
    try:
        with _open_json_text(path, kind) as handle:
            if kind == "json":
                items = _select(path, _loads(handle.read()), record_path)
                for index, item in enumerate(items, start=1):
                    yield _object(path, item, index)
                return
            seen = 0
            for line_no, line in enumerate(handle, start=1):
                if line.strip() == "":
                    continue
                try:
                    value = _loads(line)
                except ValueError as error:
                    raise _fail(path, f"line {line_no} is not valid JSON ({error})") from None
                seen += 1
                yield _object(path, value, seen)
            if seen == 0:
                raise _fail(path, "the file has no records")
    except GZIP_ERRORS:
        raise _fail(path, "the file is not a valid gzip stream") from None
    except OSError as error:
        raise _fail(path, f"the file cannot be read ({type(error).__name__})") from None
    except UnicodeDecodeError:
        raise _fail(path, "the file is not valid UTF-8") from None
    except RecursionError:
        raise _fail(path, "the JSON is nested too deeply") from None
    except ValueError as error:
        if isinstance(error, LoadError):
            raise
        raise _fail(path, f"the file is not valid JSON ({error})") from None
