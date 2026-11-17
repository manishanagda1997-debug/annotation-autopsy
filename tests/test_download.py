"""Tests for the pinned sources, atomic writes and the Stage 1 downloader.

No test uses the network: every download goes through an injected fetcher.
Hypothesis runs with reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import ast
import hashlib
import sys
import tempfile
import urllib.error
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import download_dices as dl
from annotation_autopsy.ingest.fileio import write_atomic, write_bytes_atomic
from annotation_autopsy.ingest.sources import COMMIT, CSV_SOURCE, README_SOURCE, SourceFile

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXED_NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def chunked(data: bytes, cuts: list[int]) -> list[bytes]:
    points = sorted({c % (len(data) + 1) for c in cuts} | {0, len(data)})
    return [data[a:b] for a, b in zip(points, points[1:])]


def listing(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.exists() else {}


class CountingFetch:
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.calls = 0

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls += 1
        yield from self.chunks


# ---------------------------------------------------------------- pinned values


def test_pinned_csv_source() -> None:
    assert COMMIT == "b5596d9edd585361967991a591abc7b11fb1f7a3"
    assert CSV_SOURCE.url == (
        "https://raw.githubusercontent.com/google-research-datasets/dices-dataset/"
        "b5596d9edd585361967991a591abc7b11fb1f7a3/350/diverse_safety_adversarial_dialog_350.csv"
    )
    assert CSV_SOURCE.size == 31_143_485
    assert CSV_SOURCE.sha256 == "63cb8620eb04e64957f9e45b1f7cb3d079c4eed8e8b28909f46e0b7038ce4301"


def test_pinned_readme_source() -> None:
    assert README_SOURCE.url == (
        "https://raw.githubusercontent.com/google-research-datasets/dices-dataset/"
        "b5596d9edd585361967991a591abc7b11fb1f7a3/350/README.md"
    )
    assert README_SOURCE.size == 9_203
    assert README_SOURCE.sha256 == "0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3"


def test_downloader_modules_use_only_the_standard_library() -> None:
    files = [
        REPO_ROOT / "scripts" / "download_dices.py",
        REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "sources.py",
        REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "fileio.py",
    ]
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                assert top in sys.stdlib_module_names or top in {"__future__", "annotation_autopsy"}, (
                    f"{path.name} imports {name}"
                )
    assert (REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "__init__.py").read_text() == ""


# ---------------------------------------------------------------- atomic writes


def test_write_atomic_writes_bytes(tmp_path: Path) -> None:
    dest = tmp_path / "out.bin"
    write_bytes_atomic(dest, b"abc\r\n")
    assert dest.read_bytes() == b"abc\r\n"
    assert listing(tmp_path) == {"out.bin": b"abc\r\n"}


def test_write_atomic_failure_keeps_previous_content(tmp_path: Path) -> None:
    dest = tmp_path / "out.bin"
    dest.write_bytes(b"old")

    def broken(handle) -> None:
        handle.write(b"partial")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        write_atomic(dest, broken)
    assert listing(tmp_path) == {"out.bin": b"old"}


# ---------------------------------------------------------------- property tests


# Feature: dices-data-foundation, Property 1: Download stores the verified bytes or nothing
@given(
    payload=st.binary(max_size=2048),
    cuts=st.lists(st.integers(min_value=0, max_value=4096), max_size=5),
    mismatch=st.sampled_from(["none", "size", "sha", "both"]),
)
def test_download_stores_verified_bytes_or_nothing(payload: bytes, cuts: list[int], mismatch: str) -> None:
    size = len(payload) + (1 if mismatch in ("size", "both") else 0)
    digest = sha(payload + b"x") if mismatch in ("sha", "both") else sha(payload)
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=size, sha256=digest)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw"
        raw.mkdir()
        fetch = CountingFetch(chunked(payload, cuts))
        if mismatch == "none":
            record = dl.download_one(source, raw, fetch, now=lambda: FIXED_NOW)
            assert (raw / "file.bin").read_bytes() == payload
            assert set(listing(raw)) == {"file.bin", "file.bin.provenance.json"}
            assert record.observed_sha256 == digest
        else:
            with pytest.raises(dl.DownloadError) as info:
                dl.download_one(source, raw, fetch, now=lambda: FIXED_NOW)
            message = str(info.value)
            assert "file.bin" in message and "expected" in message and "observed" in message
            assert listing(raw) == {}


# Feature: dices-data-foundation, Property 2: An existing destination is verified and never replaced
@given(existing=st.binary(max_size=1024), valid=st.booleans())
def test_existing_destination_verified_never_replaced(existing: bytes, valid: bool) -> None:
    digest = sha(existing) if valid else sha(existing + b"!")
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=len(existing), sha256=digest)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp)
        (raw / "file.bin").write_bytes(existing)
        fetch = CountingFetch([b"new content"])
        if valid:
            dl.download_one(source, raw, fetch)
        else:
            with pytest.raises(dl.DownloadError) as info:
                dl.download_one(source, raw, fetch)
            assert "expected" in str(info.value) and "observed" in str(info.value)
        assert fetch.calls == 0
        assert (raw / "file.bin").read_bytes() == existing


# ---------------------------------------------------------------- example tests


@pytest.mark.parametrize(
    "error",
    [urllib.error.URLError("no route"), TimeoutError("timed out"), dl.DownloadError("non-success response 404")],
)
def test_retrieval_failure_leaves_raw_dir_unchanged(tmp_path: Path, error: Exception) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=3, sha256=sha(b"abc"))

    def failing(url: str) -> Iterator[bytes]:
        yield b"ab"
        raise error

    with pytest.raises(dl.DownloadError) as info:
        dl.download_one(source, raw, failing)
    assert "file.bin" in str(info.value)
    assert source.url in str(info.value)
    assert listing(raw) == {}


def test_provenance_content(tmp_path: Path) -> None:
    payload = b"hello"
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=5, sha256=sha(payload))
    record = dl.download_one(source, tmp_path, CountingFetch([payload]), now=lambda: FIXED_NOW)
    stored = dl.read_provenance(tmp_path / "file.bin.provenance.json")
    assert stored == record
    assert record.source_url == source.url
    assert record.commit == COMMIT
    assert (record.expected_size, record.observed_size) == (5, 5)
    assert record.expected_sha256 == record.observed_sha256 == sha(payload)
    assert record.retrieved_at_utc == "2026-01-02T03:04:05Z"
    dl.verify_provenance(record, source)


def test_verify_provenance_rejects_tampered_record(tmp_path: Path) -> None:
    payload = b"hello"
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=5, sha256=sha(payload))
    record = dl.download_one(source, tmp_path, CountingFetch([payload]))
    tampered = dl.Provenance(**{**record.__dict__, "observed_sha256": "0" * 64})
    with pytest.raises(dl.DownloadError, match="observed_sha256"):
        dl.verify_provenance(tampered, source)


def test_existing_valid_file_without_record_gets_record_without_time(tmp_path: Path) -> None:
    payload = b"hello"
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=5, sha256=sha(payload))
    (tmp_path / "file.bin").write_bytes(payload)
    record = dl.download_one(source, tmp_path, CountingFetch([]))
    assert record.retrieved_at_utc is None
    dl.verify_provenance(record, source)


def test_main_reports_failure_with_exit_code_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=1, sha256=sha(b"a"))
    code = dl.main(["--raw-dir", str(tmp_path)], fetch=CountingFetch([b"b"]), sources=[source])
    assert code == 2
    assert "file.bin" in capsys.readouterr().err
    assert listing(tmp_path) == {}


def test_main_succeeds_with_exit_code_0(tmp_path: Path) -> None:
    source = SourceFile(name="file.bin", url="https://example.invalid/file.bin", size=1, sha256=sha(b"a"))
    assert dl.main(["--raw-dir", str(tmp_path)], fetch=CountingFetch([b"a"]), sources=[source]) == 0
    assert (tmp_path / "file.bin").read_bytes() == b"a"


def test_gitignore_lists_raw_and_processed() -> None:
    lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/raw/" in lines
    assert "data/processed/" in lines
    assert not any(line.strip().startswith("results") for line in lines)