"""Tar archive reader with an exact-path permit-list (Requirement 23, standard-library tarfile only).

``open_archive`` checks that a file really is the expected kind (plain ``tar`` or ``tar.gz``)
from its headers and returns a handle. ``read_permitted`` yields the bytes of the members whose
full path is a key of the permit-list and of no other member.

For a plain ``.tar`` the headers are iterated and the data of every other member is skipped by
seeking. For a ``.tar.gz`` the file is read in stream mode, which decompresses past the other
members without keeping, decoding or passing on their bytes. ``extract`` and ``extractall`` are
never called. Member names are compared exactly, whatever the extension or content of a member.

What this proves: only permitted members are opened. What it does not prove: that a permitted
member is valid JSON, or that an unpermitted member is not an image; the permit-list is the
safeguard, not content inspection.
"""

from __future__ import annotations

import tarfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Literal

ArchiveKind = Literal["tar", "tar.gz"]
KINDS: tuple[str, ...] = ("tar", "tar.gz")
_GZIP_MAGIC = b"\x1f\x8b"


class ArchiveFormatError(ValueError):
    """The archive is not of the expected format. The message names the archive."""


class ArchiveReadError(ValueError):
    """A permitted member could not be read safely. The message names archive and member."""


@dataclass(frozen=True)
class ArchiveHandle:
    """A verified archive. ``opener`` returns a fresh binary file object on every call."""

    path: Path
    kind: ArchiveKind
    opener: Callable[[], BinaryIO] = field(repr=False, compare=False)


def _fail(path: Path, kind: str, reason: str) -> ArchiveFormatError:
    return ArchiveFormatError(f"archive {path.name}: expected {kind}, {reason}")


def _first_header(handle: BinaryIO, mode: str) -> None:
    with tarfile.open(fileobj=handle, mode=mode) as archive:  # type: ignore[call-overload]
        archive.next()


def open_archive(
    path: Path,
    expected_kind: ArchiveKind,
    opener: Callable[[], BinaryIO] | None = None,
) -> ArchiveHandle:
    """Verify the format from the headers and return a handle. A wrong format raises."""
    if expected_kind not in KINDS:
        raise ValueError(f"unknown archive kind: {expected_kind!r}")
    make = opener if opener is not None else (lambda: path.open("rb"))
    try:
        with make() as raw:
            is_gzip = raw.read(2) == _GZIP_MAGIC
            raw.seek(0)
            if expected_kind == "tar.gz" and not is_gzip:
                raise _fail(path, expected_kind, "the file has no gzip header")
            if expected_kind == "tar" and is_gzip:
                raise _fail(path, expected_kind, "the file has a gzip header")
            _first_header(raw, "r|gz" if expected_kind == "tar.gz" else "r:")
    except ArchiveFormatError:
        raise
    except (tarfile.TarError, OSError, EOFError) as error:
        raise _fail(path, expected_kind, "the tar header cannot be read") from error
    return ArchiveHandle(path=path, kind=expected_kind, opener=make)


def _iter_members(archive: tarfile.TarFile) -> Iterator[tarfile.TarInfo]:
    while True:
        member = archive.next()
        if member is None:
            return
        yield member


def read_permitted(
    handle: ArchiveHandle, permitted: Mapping[str, str], max_bytes: int
) -> Iterator[tuple[str, bytes]]:
    """Yield ``(member path, bytes)`` for each member whose exact path is a key of ``permitted``.

    A permitted member that is not a regular file, is larger than ``max_bytes`` or occurs twice
    raises ``ArchiveReadError``. A permitted path absent from the archive yields nothing; the
    caller reports it as a shortfall.
    """
    mode = "r|gz" if handle.kind == "tar.gz" else "r:"
    seen: set[str] = set()
    try:
        with handle.opener() as raw:
            with tarfile.open(fileobj=raw, mode=mode) as archive:  # type: ignore[call-overload]
                for member in _iter_members(archive):
                    if member.name not in permitted:
                        continue
                    yield _read_member(handle, archive, member, max_bytes, seen)
    except (tarfile.TarError, OSError, EOFError) as error:
        raise ArchiveReadError(f"archive {handle.path.name}: read failed") from error


def _read_member(
    handle: ArchiveHandle,
    archive: tarfile.TarFile,
    member: tarfile.TarInfo,
    max_bytes: int,
    seen: set[str],
) -> tuple[str, bytes]:
    where = f"archive {handle.path.name}, member {member.name}"
    if member.name in seen:
        raise ArchiveReadError(f"{where}: occurs more than once")
    seen.add(member.name)
    if not member.isreg():
        raise ArchiveReadError(f"{where}: not a regular file")
    if member.size > max_bytes:
        raise ArchiveReadError(f"{where}: larger than {max_bytes} bytes")
    stream = archive.extractfile(member)
    if stream is None:
        raise ArchiveReadError(f"{where}: cannot be opened")
    with stream:
        return member.name, stream.read()
