"""Stage 2: build the operational table and split off the rater attribute file.

The path of the attribute file is passed in by the stage script. This module
writes that file but never reads it.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import IO

import pandas as pd

from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.fileio import write_atomic, write_bytes_atomic
from annotation_autopsy.ingest.loader import load_raw_csv, rename_to_internal
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.split import check_demographic_consistency, split_demographics


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 16):
            digest.update(chunk)
    return digest.hexdigest()


def _write_rows(handle: IO[bytes], df: pd.DataFrame) -> None:
    text = io.TextIOWrapper(handle, encoding="utf-8", newline="")
    writer = csv.writer(text, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(list(df.columns))
    writer.writerows(df.values.tolist())
    text.flush()
    text.detach()


def write_table_csv(path: Path, df: pd.DataFrame) -> None:
    """Write every value exactly, quoted, LF line endings, UTF-8 without BOM, atomically."""
    write_atomic(path, lambda handle: _write_rows(handle, df))


def ingest_checks_payload(source_sha256: str, results: list[CheckResult]) -> bytes:
    payload = {"source_raw_csv_sha256": source_sha256, "checks": [r.to_json() for r in results]}
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def build_operational(
    raw_csv: Path,
    mapping_path: Path,
    operational_path: Path,
    demographics_path: Path,
    ingest_checks_path: Path,
) -> CheckResult:
    """Load, rename, check and split the raw CSV, then write the three stage 2 files.

    Every check that can stop the stage runs before the first write, so a header
    or load error writes nothing. The raw file is only read.
    """
    mapping = read_mapping(mapping_path)
    renamed = rename_to_internal(load_raw_csv(raw_csv, mapping), mapping)
    source_sha256 = sha256_of(raw_csv)
    consistency = check_demographic_consistency(renamed)
    operational, attributes, _ = split_demographics(renamed)
    del renamed
    checks_bytes = ingest_checks_payload(source_sha256, [consistency])
    for path in (operational_path, demographics_path, ingest_checks_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    write_table_csv(operational_path, operational)
    write_table_csv(demographics_path, attributes)
    write_bytes_atomic(ingest_checks_path, checks_bytes)
    return consistency