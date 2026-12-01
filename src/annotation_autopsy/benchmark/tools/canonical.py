"""Deterministic JSON bytes and SHA-256 helpers for the benchmark tools.

The same value always gives the same bytes: two-space indent, keys sorted, non-ASCII kept as is, one trailing
newline; NaN and infinity are refused, because they are not JSON. ``sha256_file_lf`` hashes a text file with CRLF line endings read as LF, so a frozen input hashes the
same on Windows and Linux checkouts; every other byte counts.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

_CHUNK = 1 << 20


def canonical_json_bytes(value: object) -> bytes:
    """``value`` as canonical JSON text, UTF-8 encoded, ending in one newline."""
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """SHA-256 of the raw bytes of ``path``, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def lf_normalised(data: bytes) -> bytes:
    """``data`` with every CRLF pair read as LF. A lone CR and every other byte are kept."""
    return data.replace(b"\r\n", b"\n")


def sha256_file_lf(path: Path) -> str:
    """SHA-256 of ``path`` after ``lf_normalised``: line endings are the only difference it ignores."""
    return sha256_bytes(lf_normalised(path.read_bytes()))
