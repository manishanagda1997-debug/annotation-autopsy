"""Load the raw DICES CSV with every value as text and blanks kept as empty strings.

Parsing uses the standard ``csv`` module, not ``pandas.read_csv``. With
``na_filter=False``, pandas 3 pads a row that has too few fields with empty
strings and turns a blank line into a row of blanks, without any error. The
``csv`` module reports the exact fields of every record, so such rows are
rejected instead of silently filled (design decision O7).
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from annotation_autopsy.ingest.header import check_header
from annotation_autopsy.ingest.mapping import FieldMapping


class LoadError(Exception):
    """The file could not be read as text. No partial table is returned."""


def _read_records(path: Path, header: list[str]) -> list[list[str]]:
    """All data records, each with exactly ``len(header)`` fields, as read."""
    width = len(header)
    rows: list[list[str]] = []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            first = next(reader, None)
            if first != header:
                raise LoadError(f"{path}: the parsed header differs from the header line")
            for record in reader:
                if len(record) != width:
                    raise LoadError(
                        f"{path}: record {reader.line_num} has {len(record)} fields, {width} expected"
                    )
                rows.append(record)
    except (UnicodeDecodeError, csv.Error, OSError) as exc:
        raise LoadError(f"{path}: cannot be read as text: {exc}") from exc
    return rows


def load_raw_csv(path: Path, mapping: FieldMapping) -> pd.DataFrame:
    """Header check first, then load every cell as ``str``. Column names stay as in the CSV."""
    if not path.is_file():
        raise LoadError(f"{path}: file is missing or is not a regular file")
    try:
        header = check_header(path, mapping.csv_names())
    except (OSError, UnicodeDecodeError) as exc:
        raise LoadError(f"{path}: cannot be read as text: {exc}") from exc
    rows = _read_records(path, header)
    df = pd.DataFrame(rows, columns=header, dtype=object)
    if df.isna().to_numpy().any():
        raise LoadError(f"{path}: a cell was loaded as a missing value")
    return df


def rename_to_internal(df: pd.DataFrame, mapping: FieldMapping) -> pd.DataFrame:
    """Return a copy with internal column names. Values are not touched."""
    rename = mapping.rename_map()
    unknown = [c for c in df.columns if c not in rename]
    if unknown:
        raise LoadError(f"columns not in the mapping: {', '.join(unknown)}")
    return df.rename(columns=rename)