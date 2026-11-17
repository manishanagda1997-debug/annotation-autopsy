"""Atomic file writing: a failure never leaves a partial destination file."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import IO


def write_atomic(dest: Path, write: Callable[[IO[bytes]], None]) -> None:
    """Write ``dest`` through a temporary file in the same folder, then replace it.

    On any exception the temporary file is removed, ``dest`` keeps its previous
    content (or stays absent), and the exception is re-raised.
    """
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_bytes_atomic(dest: Path, data: bytes) -> None:
    """Write ``data`` to ``dest`` atomically."""
    write_atomic(dest, lambda handle: handle.write(data))