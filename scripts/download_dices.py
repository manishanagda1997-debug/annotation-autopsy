"""Stage 1: download the pinned DICES-350 files into data/raw/ and verify them.

Standard library only. Each file is written to a temporary file in the
destination folder, checked against its pinned byte size and SHA-256, and only
then moved into place. An existing file is verified instead of skipped, and is
never replaced.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.fileio import write_bytes_atomic  # noqa: E402
from annotation_autopsy.ingest.sources import ALL_SOURCES, COMMIT, SourceFile  # noqa: E402

DEFAULT_RAW_DIR: Path = REPO_ROOT / "data" / "raw"
CHUNK_SIZE: int = 64 * 1024
TIMEOUT_SECONDS: int = 60

Fetch = Callable[[str], Iterable[bytes]]
Clock = Callable[[], datetime]


class DownloadError(Exception):
    """A file failed retrieval or verification. The message names the file."""


@dataclass(frozen=True)
class Provenance:
    """Where a verified file came from and what it was checked against."""

    source_url: str
    commit: str
    expected_size: int
    observed_size: int
    expected_sha256: str
    observed_sha256: str
    retrieved_at_utc: str | None


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_utc(moment: datetime) -> str:
    """Aware datetime -> ``YYYY-MM-DDTHH:MM:SSZ``."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_and_size(path: Path) -> tuple[int, str]:
    """Byte size and SHA-256 of a file, read in binary mode."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def verify_file(path: Path, source: SourceFile) -> None:
    """Raise ``DownloadError`` unless size and SHA-256 both match ``source``."""
    size, sha = sha256_and_size(path)
    problems = []
    if size != source.size:
        problems.append(f"size expected {source.size}, observed {size}")
    if sha != source.sha256:
        problems.append(f"sha256 expected {source.sha256}, observed {sha}")
    if problems:
        raise DownloadError(f"{source.name}: verification failed: " + "; ".join(problems))


def default_fetch(url: str) -> Iterator[bytes]:
    """Yield the response body of ``url`` in chunks, unchanged."""
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        status = getattr(response, "status", 200)
        if status != 200:
            raise DownloadError(f"non-success response {status} from {url}")
        while chunk := response.read(CHUNK_SIZE):
            yield chunk


def provenance_path(raw_dir: Path, source: SourceFile) -> Path:
    return raw_dir / f"{source.name}.provenance.json"


def make_provenance(source: SourceFile, path: Path, retrieved_at_utc: str | None) -> Provenance:
    size, sha = sha256_and_size(path)
    return Provenance(
        source_url=source.url,
        commit=COMMIT,
        expected_size=source.size,
        observed_size=size,
        expected_sha256=source.sha256,
        observed_sha256=sha,
        retrieved_at_utc=retrieved_at_utc,
    )


def verify_provenance(record: Provenance, source: SourceFile) -> None:
    """Raise ``DownloadError`` unless the record matches the pinned values."""
    expected = {
        "source_url": source.url,
        "commit": COMMIT,
        "expected_size": source.size,
        "observed_size": source.size,
        "expected_sha256": source.sha256,
        "observed_sha256": source.sha256,
    }
    actual = asdict(record)
    problems = [
        f"{key} expected {value!r}, recorded {actual[key]!r}"
        for key, value in expected.items()
        if actual[key] != value
    ]
    if problems:
        raise DownloadError(f"{source.name}: provenance mismatch: " + "; ".join(problems))


def write_provenance(path: Path, record: Provenance) -> None:
    text = json.dumps(asdict(record), indent=2) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))


def read_provenance(path: Path) -> Provenance | None:
    """Read a provenance record, or ``None`` if it is absent or malformed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Provenance(**data)
    except (OSError, ValueError, TypeError):
        return None


def _existing(source: SourceFile, raw_dir: Path) -> Provenance:
    """Verify an existing destination; keep a valid record, else write one without a time."""
    verify_file(raw_dir / source.name, source)
    record_path = provenance_path(raw_dir, source)
    record = read_provenance(record_path)
    if record is not None:
        try:
            verify_provenance(record, source)
            return record
        except DownloadError:
            pass
    record = make_provenance(source, raw_dir / source.name, None)
    write_provenance(record_path, record)
    return record


def _fetch_to_temp(source: SourceFile, raw_dir: Path, fetch: Fetch) -> Path:
    """Write the fetched bytes to a temp file in ``raw_dir`` and verify it."""
    fd, tmp_name = tempfile.mkstemp(dir=raw_dir, prefix=".dl-", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            for chunk in fetch(source.url):
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise DownloadError(f"{source.name}: retrieval failed from {source.url}: {exc}") from exc
    try:
        verify_file(tmp, source)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def download_one(
    source: SourceFile, raw_dir: Path, fetch: Fetch = default_fetch, now: Clock = utc_now
) -> Provenance:
    """Download, verify and store one file, or verify it if it already exists."""
    if (raw_dir / source.name).exists():
        return _existing(source, raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    tmp = _fetch_to_temp(source, raw_dir, fetch)
    retrieved = format_utc(now())
    os.replace(tmp, raw_dir / source.name)
    record = make_provenance(source, raw_dir / source.name, retrieved)
    write_provenance(provenance_path(raw_dir, source), record)
    return record


def main(
    argv: Sequence[str] | None = None,
    fetch: Fetch = default_fetch,
    sources: Sequence[SourceFile] = ALL_SOURCES,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    args = parser.parse_args(argv)
    status = 0
    for source in sources:
        try:
            record = download_one(source, args.raw_dir, fetch)
        except DownloadError as exc:
            print(f"ERROR {exc}", file=sys.stderr)
            status = 2
            continue
        print(f"OK {source.name}: {record.observed_size} bytes, sha256 {record.observed_sha256}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())