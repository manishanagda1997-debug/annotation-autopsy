"""Verified downloader of the study datasets (R3.21 to R3.25, R4.1 to R4.14).

Standard library only, plus ``snapshot`` and ``ingest.fileio`` (both standard library only).
This module opens no connection: the retrieval function ``Fetch`` (``url -> Iterable[bytes]``)
and the clock are injected by the caller; the real retrieval lives only in
``scripts/fetch_study.py``. Bytes are stored exactly as received (never decompressed or
transformed), written chunk by chunk to a temporary file ``.dl-*.part`` in the destination
folder while one SHA-256 is computed in the same pass. Size and SHA-256 are compared with the
approved pin entry BEFORE the file is moved to its final place, so unverified bytes never
reach the destination. An existing destination is verified and never re-fetched or replaced.
Every failure path removes the temporary file and leaves existing files unchanged.

Error text and stream closure (R4.4, R4.18, R4.19, design C3c). A retrieval failure is reported
with the Canonical_Path, the HOST of the URL and the exception type name only
(``urltext.retrieval_error_text``); the message of a foreign exception is never used. The text
is built inside the ``except`` block and the ``DownloadError`` is raised AFTER the block, so the
raised error has neither ``__cause__`` nor ``__context__``. ``raise ... from None`` would hide
the cause only from the displayed traceback and still leave ``__context__`` set, so it is used
nowhere in this module. The stream (and the original fetch result when it differs from the
``iter()`` result) is closed in ``finally`` on every exit, through ``close_quietly``, which
ignores an error raised by ``close()`` so that the original error is never hidden.

Capture_Record (R4.8, R4.20): ``capture_one`` writes ``<captured path>.capture.json`` with
``final_host``, ``redirect_count``, ``size`` and ``sha256`` (no URL, no query, no secret).
``adopt_captured`` copies the two stream values into the Provenance_Record only when the record's
size and SHA-256 equal the verified file's, otherwise it stores null, and then removes the record.
Neither value is part of any hash, the Snapshot_Manifest or the Revision.

Limitation R3.42: preservation outcomes hold only while no other process changes a relevant
filesystem path during the run. A path check and the following operation can be separated by a
race (design S9, check-then-use). Every check and refusal still runs and fails closed:
``safe_destination`` runs before any directory is created, before the temporary file is
written and again immediately before ``os.replace`` (and before a move of a captured file).
A shared or production setting would need platform-specific no-follow handling
(handle-based operations).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import BinaryIO

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.snapshot import (
    Inspection,
    Inspector,
    UnsafeDestinationError,
    canonical_path,
    os_inspect,
    safe_destination,
)
from annotation_autopsy.ingest.study.urltext import retrieval_error_text, safe_host

CHUNK_SIZE: int = 64 * 1024
PROVENANCE_SUFFIX: str = ".provenance.json"
CAPTURE_SUFFIX: str = ".capture.json"
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_HOST_RE = re.compile(r"[a-z0-9_.-]{1,253}")

Fetch = Callable[[str], Iterable[bytes]]
Clock = Callable[[], datetime]


class DownloadError(Exception):
    """A file failed retrieval or verification. The message names the file and at most a host."""


def close_quietly(*streams: object) -> None:
    """Close each distinct stream once and ignore any ``Exception`` raised by ``close``.

    ``None`` and objects without a callable ``close`` (a plain list) are skipped. Call it in a
    ``finally`` block with the ``iter()`` result and the original fetch result: an error from
    ``close()`` never hides the error that is already on its way (R4.19).
    """
    seen: list[object] = []
    for stream in streams:
        if stream is None or any(stream is other for other in seen):
            continue
        seen.append(stream)
        close = getattr(stream, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


@dataclass
class _StreamMeta:
    """``final_host`` and ``redirect_count`` read from a stream; only plausible values are kept."""

    final_host: str | None = None
    redirect_count: int | None = None

    def read(self, stream: object) -> None:
        self.final_host = _clean_host(getattr(stream, "final_host", None))
        self.redirect_count = _clean_count(getattr(stream, "redirect_count", None))


def _clean_host(value: object) -> str | None:
    return value if isinstance(value, str) and _HOST_RE.fullmatch(value) else None


def _clean_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


@dataclass(frozen=True)
class PinEntry:
    """Plain values of one approved Pin_File entry (the script converts the parsed model)."""

    path: str
    url: str
    size: int
    sha256: str
    sha256_label: str
    revision: str
    pin_version: str


@dataclass(frozen=True)
class Provenance:
    """Where a verified file came from and what it was checked against."""

    source_url: str
    revision: str
    pin_version: str
    sha256_label: str
    expected_size: int
    observed_size: int
    expected_sha256: str
    observed_sha256: str
    retrieved_at_utc: str | None
    final_host: str | None = None
    redirect_count: int | None = None


@dataclass(frozen=True)
class RawProblem:
    """One problem found by ``verify_raw``: ``kind`` is missing, not_file, size, sha256 or unsafe."""

    path: str
    kind: str
    expected: str
    observed: str


def format_utc(moment: datetime) -> str:
    """Aware datetime -> ``YYYY-MM-DDTHH:MM:SSZ``."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _name(entry: PinEntry) -> str:
    return ascii(entry.path)


def _check_entry(entry: PinEntry) -> None:
    canonical_path(entry.path)
    if type(entry.size) is not int or entry.size < 0:
        raise DownloadError(f"{_name(entry)}: pin size must be a non-negative integer")
    if not isinstance(entry.sha256, str) or _SHA256_RE.fullmatch(entry.sha256) is None:
        raise DownloadError(f"{_name(entry)}: pin SHA-256 must be 64 lowercase hex characters")


def _inspect(path: Path, inspect: Inspector) -> Inspection:
    try:
        return inspect(path)
    except FileNotFoundError:
        return Inspection(exists=False)
    except OSError as exc:
        raise UnsafeDestinationError(path, "cannot_inspect") from exc


def _size_and_sha(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def _mismatch_text(entry: PinEntry, size: int, sha: str) -> str:
    parts: list[str] = []
    if size != entry.size:
        parts.append(f"size expected {entry.size}, observed {size}")
    if sha != entry.sha256:
        parts.append(f"sha256 expected {entry.sha256}, observed {sha}")
    return "; ".join(parts)


def _raise_if_mismatch(entry: PinEntry, size: int, sha: str, where: str) -> None:
    text = _mismatch_text(entry, size, sha)
    if text:
        raise DownloadError(f"{_name(entry)}: {where} failed verification: {text}")


def _make_provenance(
    entry: PinEntry,
    size: int,
    sha: str,
    retrieved: str | None,
    final_host: str | None = None,
    redirect_count: int | None = None,
) -> Provenance:
    return Provenance(
        source_url=entry.url,
        revision=entry.revision,
        pin_version=entry.pin_version,
        sha256_label=entry.sha256_label,
        expected_size=entry.size,
        observed_size=size,
        expected_sha256=entry.sha256,
        observed_sha256=sha,
        retrieved_at_utc=retrieved,
        final_host=final_host,
        redirect_count=redirect_count,
    )


def _provenance_destination(
    entry: PinEntry, anchor: Path, root: Path, inspect: Inspector
) -> Path:
    return safe_destination(anchor, root, entry.path + PROVENANCE_SUFFIX, inspect)


def _write_provenance(path: Path, record: Provenance) -> None:
    text = json.dumps(asdict(record), indent=2) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))


def _read_provenance(path: Path) -> Provenance | None:
    try:
        return Provenance(**json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None


def _record_matches(record: Provenance, entry: PinEntry) -> bool:
    """True when the record fits the pin. ``final_host`` and ``redirect_count`` are not compared (R4.8)."""
    expected = _make_provenance(
        entry, entry.size, entry.sha256, record.retrieved_at_utc, record.final_host, record.redirect_count
    )
    retrieved = record.retrieved_at_utc
    extras_ok = (record.final_host is None or isinstance(record.final_host, str)) and (
        record.redirect_count is None or type(record.redirect_count) is int
    )
    return record == expected and (retrieved is None or isinstance(retrieved, str)) and extras_ok


def _existing(
    entry: PinEntry, anchor: Path, root: Path, dest: Path, found: Inspection, inspect: Inspector
) -> Provenance:
    """Verify an existing destination; keep a valid record, else write one without a time."""
    if found.is_dir:
        raise DownloadError(f"{_name(entry)}: existing destination is a folder, not a file")
    size, sha = _size_and_sha(dest)
    _raise_if_mismatch(entry, size, sha, "existing file")
    record_path = _provenance_destination(entry, anchor, root, inspect)
    record = _read_provenance(record_path)
    if record is not None and _record_matches(record, entry):
        return record
    record = _make_provenance(entry, size, sha, None)
    _write_provenance(record_path, record)
    return record


def _receive(entry: PinEntry, handle: BinaryIO, fetch: Fetch, meta: _StreamMeta | None = None) -> tuple[int, str]:
    """Write chunks to ``handle`` while hashing in ONE pass; stop once more than the pin size arrives.

    Every stop (size limit, invalid chunk, write failure, mid-stream error, end of data) closes the
    ``iter()`` result and the original fetch result in ``finally``. The failure text is built in
    or before the ``except`` block and the ``DownloadError`` is raised after it, so the raised
    error has neither ``__cause__`` nor ``__context__``. The text names the file and the host only.
    """
    digest = hashlib.sha256()
    size = 0
    result: object = None
    stream: object = None
    failure: str | None = None
    try:
        result = fetch(entry.url)
        stream = iter(result)  # type: ignore[call-overload]
        for chunk in stream:  # type: ignore[attr-defined]
            if not isinstance(chunk, (bytes, bytearray, memoryview)):
                failure = f"{_name(entry)}: retrieval from host {safe_host(entry.url)} gave a non-bytes chunk"
                break
            data = bytes(chunk)
            digest.update(data)
            size += len(data)
            try:
                handle.write(data)
            except OSError as write_error:
                failure = f"{_name(entry)}: writing the temporary file failed ({type(write_error).__name__})"
                break
            if size > entry.size:
                failure = (
                    f"{_name(entry)}: received more bytes than the pin: size expected {entry.size}, "
                    f"observed at least {size}"
                )
                break
        if meta is not None:
            meta.read(stream)
    except Exception as exc:
        failure = retrieval_error_text(entry.path, entry.url, exc)
    finally:
        close_quietly(stream, result)
    if failure is not None:
        raise DownloadError(failure)
    handle.flush()
    os.fsync(handle.fileno())
    return size, digest.hexdigest()


def _receive_to_temp(entry: PinEntry, folder: Path, fetch: Fetch, meta: _StreamMeta | None = None) -> Path:
    """Stream the fetch into a verified temporary file; on any failure the file is removed."""
    fd, tmp_name = tempfile.mkstemp(dir=folder, prefix=".dl-", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            size, sha = _receive(entry, handle, fetch, meta)
        _raise_if_mismatch(entry, size, sha, "received file")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def _place(
    entry: PinEntry, anchor: Path, root: Path, source: Path, inspect: Inspector, keep_source: bool
) -> Path:
    """Check the destination immediately before the move, then ``os.replace`` it into place."""
    try:
        dest = safe_destination(anchor, root, entry.path, inspect)
        os.replace(source, dest)
    except BaseException:
        if not keep_source:
            source.unlink(missing_ok=True)
        raise
    return dest


def _finish(
    entry: PinEntry,
    anchor: Path,
    root: Path,
    dest: Path,
    now: Clock,
    inspect: Inspector,
    final_host: str | None = None,
    redirect_count: int | None = None,
) -> Provenance:
    retrieved = format_utc(now())
    record_path = _provenance_destination(entry, anchor, root, inspect)
    size, sha = _size_and_sha(dest)
    record = _make_provenance(entry, size, sha, retrieved, final_host, redirect_count)
    _write_provenance(record_path, record)
    return record


def _missing_folders(folder: Path) -> list[Path]:
    """Ancestors of ``folder`` (and ``folder``) that do not exist yet, shallowest first."""
    missing: list[Path] = []
    current = folder
    while not os.path.lexists(current):
        missing.append(current)
        if current.parent == current:
            break
        current = current.parent
    missing.reverse()
    return missing


def _remove_created(created: Sequence[Path]) -> None:
    """Remove the folders this call created, deepest first; ``os.rmdir`` never removes content."""
    for folder in reversed(created):
        try:
            os.rmdir(folder)
        except OSError:
            pass


def _prepare_folder(
    entry: PinEntry, anchor: Path, root: Path, dest: Path, inspect: Inspector
) -> list[Path]:
    """Create the missing destination folders (`dest` passed the first check), then check again.

    Returns the folders this call created. On any failure they are removed again.
    """
    created = _missing_folders(dest.parent)
    try:
        os.makedirs(dest.parent, exist_ok=True)
        safe_destination(anchor, root, entry.path, inspect)
    except BaseException:
        _remove_created(created)
        raise
    return created


def download_one(
    entry: PinEntry,
    anchor: Path,
    root: Path,
    fetch: Fetch,
    now: Clock,
    inspect: Inspector = os_inspect,
) -> Provenance:
    """Download, verify and store one file, or verify it if it already exists.

    Order: ``safe_destination`` before any directory is created; folders created;
    ``safe_destination`` before the temporary file is written; verification of size and
    SHA-256; ``safe_destination`` immediately before ``os.replace``; then the provenance
    record. An existing destination is verified, never re-fetched and never replaced.
    Raises ``DownloadError`` (retrieval or verification) or ``UnsafeDestinationError``.
    """
    _check_entry(entry)
    dest = safe_destination(anchor, root, entry.path, inspect)
    found = _inspect(dest, inspect)
    if found.exists:
        return _existing(entry, anchor, root, dest, found, inspect)
    created = _prepare_folder(entry, anchor, root, dest, inspect)
    meta = _StreamMeta()
    try:
        tmp = _receive_to_temp(entry, dest.parent, fetch, meta)
        dest = _place(entry, anchor, root, tmp, inspect, keep_source=False)
        return _finish(entry, anchor, root, dest, now, inspect, meta.final_host, meta.redirect_count)
    except BaseException:
        _remove_created(created)
        raise


def adopt_captured(
    entry: PinEntry,
    anchor: Path,
    root: Path,
    captured_path: Path,
    now: Clock,
    inspect: Inspector = os_inspect,
) -> Provenance | None:
    """Move a captured quarantine file into place (no network), or return ``None``.

    ``None`` means there is nothing to adopt: the captured file is absent, or the destination
    exists already (``download_one`` verifies an existing destination). The captured file is
    moved only after its size and SHA-256 match the approved entry; a mismatch raises
    ``DownloadError`` and leaves the captured file where it is. The recorded retrieval time is
    the time of adoption from the injected clock. ``final_host`` and ``redirect_count`` are copied
    from the Capture_Record only when its size and SHA-256 equal the verified file's; a missing,
    unparseable or differing record gives null for both. After a successful adoption the
    Capture_Record is removed (best effort).
    """
    _check_entry(entry)
    dest = safe_destination(anchor, root, entry.path, inspect)
    if _inspect(dest, inspect).exists:
        return None
    captured = _inspect(captured_path, inspect)
    if not captured.exists:
        return None
    if captured.is_any_link:
        raise UnsafeDestinationError(captured_path, "link")
    if captured.is_dir:
        raise DownloadError(f"{_name(entry)}: captured path is a folder, not a file")
    size, sha = _size_and_sha(captured_path)
    _raise_if_mismatch(entry, size, sha, "captured file")
    carried = read_capture_record(captured_path, inspect)
    matching = carried is not None and carried.size == size and carried.sha256 == sha
    final_host = carried.final_host if matching and carried is not None else None
    redirect_count = carried.redirect_count if matching and carried is not None else None
    created = _prepare_folder(entry, anchor, root, dest, inspect)
    try:
        dest = _place(entry, anchor, root, captured_path, inspect, keep_source=True)
        record = _finish(entry, anchor, root, dest, now, inspect, final_host, redirect_count)
    except BaseException:
        _remove_created(created)
        raise
    _remove_capture_record(captured_path)
    return record


def _verify_one(entry: PinEntry, anchor: Path, root: Path, inspect: Inspector) -> list[RawProblem]:
    name = ascii(entry.path)
    try:
        _check_entry(entry)
        dest = safe_destination(anchor, root, entry.path, inspect)
        found = _inspect(dest, inspect)
    except UnsafeDestinationError as exc:
        return [RawProblem(name, "unsafe", "a regular file inside the anchor", exc.reason)]
    if not found.exists:
        return [RawProblem(name, "missing", "a file", "absent")]
    if found.is_dir:
        return [RawProblem(name, "not_file", "a file", "a folder")]
    size, sha = _size_and_sha(dest)
    problems: list[RawProblem] = []
    if size != entry.size:
        problems.append(RawProblem(name, "size", str(entry.size), str(size)))
    if sha != entry.sha256:
        problems.append(RawProblem(name, "sha256", entry.sha256, sha))
    return problems


def verify_raw(
    entries: Sequence[PinEntry], anchor: Path, root: Path, inspect: Inspector = os_inspect
) -> list[RawProblem]:
    """Check every listed file on disk (size and SHA-256, chunked) and change nothing."""
    problems: list[RawProblem] = []
    for entry in entries:
        problems.extend(_verify_one(entry, anchor, root, inspect))
    return problems


# ---------------------------------------------------------------- pin capture (quarantine)

CAPTURED_DIR: str = ".captured"


class CaptureMismatchError(DownloadError):
    """Captured bytes contradict a published size or SHA-256 (the script maps it to exit code 4)."""


@dataclass(frozen=True)
class CaptureResult:
    """One captured file: where it is, what was observed and which folders this call created."""

    path: str
    destination: Path
    size: int
    sha256: str
    created: tuple[Path, ...]
    final_host: str | None = None
    redirect_count: int | None = None


@dataclass(frozen=True)
class CaptureRecord:
    """Stream values kept beside a captured file (R4.8, R4.20). No URL, query or secret."""

    final_host: str | None
    redirect_count: int | None
    size: int
    sha256: str


def capture_record_path(captured: Path) -> Path:
    """``<captured path>.capture.json``."""
    return captured.with_name(captured.name + CAPTURE_SUFFIX)


def _capture_record_bytes(record: CaptureRecord) -> bytes:
    return (json.dumps(asdict(record), indent=2, sort_keys=True) + "\n").encode("utf-8")


def _parse_capture_record(text: str) -> CaptureRecord | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or set(data) != {"final_host", "redirect_count", "size", "sha256"}:
        return None
    host, count, size, sha = data["final_host"], data["redirect_count"], data["size"], data["sha256"]
    if (host is not None and _clean_host(host) is None) or (count is not None and _clean_count(count) is None):
        return None
    if type(size) is not int or size < 0 or not isinstance(sha, str) or _SHA256_RE.fullmatch(sha) is None:
        return None
    return CaptureRecord(host, count, size, sha)


def read_capture_record(captured: Path, inspect: Inspector = os_inspect) -> CaptureRecord | None:
    """Read the Capture_Record beside ``captured``; ``None`` when it is absent, a link, a folder or unparseable."""
    path = capture_record_path(captured)
    try:
        found = _inspect(path, inspect)
        if not found.exists or found.is_any_link or found.is_dir:
            return None
        return _parse_capture_record(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnsafeDestinationError):
        return None


def _remove_capture_record(captured: Path) -> None:
    """Best effort: remove the Capture_Record beside ``captured`` (a link is never followed)."""
    try:
        capture_record_path(captured).unlink(missing_ok=True)
    except OSError:
        pass


def _capture_chunks(path: str, fetch: Fetch, url: str, meta: _StreamMeta | None = None) -> Iterator[bytes]:
    """Yield the chunks of ``fetch(url)``; the caller holds it in ``contextlib.closing``.

    The ``finally`` block closes the ``iter()`` result and the original fetch result on every
    stop, including when the consumer stops early (``GeneratorExit``). Messages name the file
    and the host only. The error is raised after the ``except`` block, so it has neither
    ``__cause__`` nor ``__context__``.
    """
    result: object = None
    stream: object = None
    failure: str | None = None
    try:
        result = fetch(url)
        stream = iter(result)  # type: ignore[call-overload]
        for chunk in stream:  # type: ignore[attr-defined]
            if not isinstance(chunk, (bytes, bytearray, memoryview)):
                failure = f"{ascii(path)}: retrieval from host {safe_host(url)} gave a non-bytes chunk"
                break
            yield bytes(chunk)
        if meta is not None:
            meta.read(stream)
    except Exception as exc:
        failure = retrieval_error_text(path, url, exc)
    finally:
        close_quietly(stream, result)
    if failure is not None:
        raise DownloadError(failure)


def _capture_mismatch(
    path: str, size: int, sha: str, expected_size: int | None, expected_sha256: str | None
) -> None:
    parts: list[str] = []
    if expected_size is not None and size != expected_size:
        parts.append(f"size expected {expected_size}, observed {size}")
    if expected_sha256 is not None and sha != expected_sha256:
        parts.append(f"sha256 expected {expected_sha256}, observed {sha}")
    if parts:
        raise CaptureMismatchError(f"{ascii(path)}: captured bytes contradict published values: " + "; ".join(parts))


def _capture_to_temp(
    path: str,
    url: str,
    folder: Path,
    fetch: Fetch,
    expected_size: int | None,
    expected_sha256: str | None,
    meta: _StreamMeta | None = None,
) -> tuple[Path, int, str]:
    """Stream into a temporary file while hashing once; remove the file on any failure.

    The chunks come from ``_capture_chunks`` held in ``contextlib.closing``, so every stop (size
    limit, invalid chunk, write failure, mid-stream error) closes the stream. Failures that
    concern the stream are raised outside any ``except`` block.
    """
    fd, tmp_name = tempfile.mkstemp(dir=folder, prefix=".cap-", suffix=".part")
    tmp = Path(tmp_name)
    try:
        digest = hashlib.sha256()
        size = 0
        overflow = False
        failure: str | None = None
        with os.fdopen(fd, "wb") as handle:
            with closing(_capture_chunks(path, fetch, url, meta)) as chunks:
                for chunk in chunks:
                    digest.update(chunk)
                    size += len(chunk)
                    try:
                        handle.write(chunk)
                    except OSError as write_error:
                        failure = f"{ascii(path)}: writing the temporary file failed ({type(write_error).__name__})"
                        break
                    if expected_size is not None and size > expected_size:
                        overflow = True
                        break
            if failure is None and not overflow:
                try:
                    handle.flush()
                    os.fsync(handle.fileno())
                except OSError as flush_error:
                    failure = f"{ascii(path)}: writing the temporary file failed ({type(flush_error).__name__})"
        if failure is not None:
            raise DownloadError(failure)
        if overflow:
            _capture_mismatch(path, size, digest.hexdigest(), expected_size, None)
        _capture_mismatch(path, size, digest.hexdigest(), expected_size, expected_sha256)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp, size, digest.hexdigest()


def capture_one(
    path: str,
    url: str,
    anchor: Path,
    root: Path,
    fetch: Fetch,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    inspect: Inspector = os_inspect,
) -> CaptureResult:
    """Retrieve one file once into ``root/.captured/<path>`` and report size and SHA-256 (R3.7).

    Standard library only; the fetch is injected. ``safe_destination`` runs before any folder is
    created, again after the folders exist, and immediately before ``os.replace`` (R3.36, R3.37).
    The bytes are hashed in one pass while they are written to a temporary file in the target
    folder. When ``expected_size`` or ``expected_sha256`` is given (a published value) and the
    bytes contradict it, ``CaptureMismatchError`` is raised and nothing stays on disk. An
    existing captured file is never replaced (``DownloadError``). On any failure the temporary
    file and the folders THIS call created are removed. Raises ``UnsafeDestinationError`` for a
    link or an escaping destination.

    After the file is in place the Capture_Record ``<captured path>.capture.json`` is written
    atomically (``final_host``, ``redirect_count``, ``size``, ``sha256``), after the same
    ``safe_destination`` checks as the file. If the record cannot be written, this capture is
    rolled back (file, record and created folders) and the error is raised.
    """
    canonical_path(path)
    relative = f"{CAPTURED_DIR}/{path}"
    dest = safe_destination(anchor, root, relative, inspect)
    if _inspect(dest, inspect).exists:
        raise DownloadError(f"{ascii(path)}: a captured file exists already and is never replaced")
    record_relative = relative + CAPTURE_SUFFIX
    safe_destination(anchor, root, record_relative, inspect)
    created = _missing_folders(dest.parent)
    meta = _StreamMeta()
    placed = False
    try:
        os.makedirs(dest.parent, exist_ok=True)
        safe_destination(anchor, root, relative, inspect)
        safe_destination(anchor, root, record_relative, inspect)
        tmp, size, sha = _capture_to_temp(path, url, dest.parent, fetch, expected_size, expected_sha256, meta)
        try:
            dest = safe_destination(anchor, root, relative, inspect)
            record_dest = safe_destination(anchor, root, record_relative, inspect)
            os.replace(tmp, dest)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        placed = True
        record = CaptureRecord(meta.final_host, meta.redirect_count, size, sha)
        write_bytes_atomic(record_dest, _capture_record_bytes(record))
    except BaseException:
        if placed:
            dest.unlink(missing_ok=True)
        _remove_created(created)
        raise
    return CaptureResult(path, dest, size, sha, tuple(created), meta.final_host, meta.redirect_count)


def rollback_captures(results: Sequence[CaptureResult]) -> None:
    """Remove the captured files and their Capture_Records, then the folders the captures created."""
    for result in reversed(results):
        result.destination.unlink(missing_ok=True)
        capture_record_path(result.destination).unlink(missing_ok=True)
    for result in reversed(results):
        _remove_created(result.created)
