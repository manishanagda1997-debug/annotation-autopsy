"""Verified downloader (R3.21 to R3.25, R4.1 to R4.10, R4.13, R4.14). No network, ever.

Every test uses an injected fake fetch and a fixed fake clock. The tests assert that every
check and refusal runs, fails closed and cleans up. They make no claim about preservation
under a simulated race (R3.42).
"""
from __future__ import annotations

import ast
import gzip
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study import download
from annotation_autopsy.ingest.study.download import (
    DownloadError,
    PinEntry,
    Provenance,
    RawProblem,
    adopt_captured,
    download_one,
    verify_raw,
)
from annotation_autopsy.ingest.study.snapshot import Inspection, UnsafeDestinationError, os_inspect

REPO_ROOT = Path(__file__).resolve().parents[2]
T1 = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
T2 = datetime(2026, 6, 7, 8, 9, 10, tzinfo=timezone.utc)
URL = "https://example.invalid/data/a.csv"
BODY = b"id,label\n1,a\n2,b\n"


def clock(moment: datetime = T1) -> Any:
    return lambda: moment


def make_entry(body: bytes = BODY, path: str = "data/a.csv", **changes: Any) -> PinEntry:
    values: dict[str, Any] = dict(
        path=path, url=URL, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
        sha256_label="computed_by_download", revision="c" * 40, pin_version="pin-v1",
    )
    values.update(changes)
    return PinEntry(**values)


class Spy:
    """A fake fetch that serves chunks and counts its calls."""

    def __init__(self, chunks: list[bytes] | None = None, error: Exception | None = None,
                 fail_after: int | None = None) -> None:
        self.chunks = [BODY] if chunks is None else chunks
        self.error = error
        self.fail_after = fail_after
        self.calls: list[str] = []

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls.append(url)
        if self.error is not None and self.fail_after is None:
            raise self.error
        return self._iterate()

    def _iterate(self) -> Iterator[bytes]:
        for index, chunk in enumerate(self.chunks):
            if self.error is not None and index == self.fail_after:
                raise self.error
            yield chunk


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    anchor = tmp_path / "raw"
    root = anchor / "ds"
    anchor.mkdir()
    return anchor, root


def tree(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def no_temp_files(folder: Path) -> bool:
    return not [p for p in folder.rglob("*") if p.name.startswith(".dl-") or p.name.endswith(".part")]


def provenance_file(root: Path, path: str = "data/a.csv") -> Path:
    return root / (path + ".provenance.json")


# ---------------------------------------------------------------- success


def test_success_stores_identical_bytes_and_provenance(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    entry = make_entry()
    record = download_one(entry, anchor, root, Spy([BODY[:5], BODY[5:]]), clock())
    assert (root / "data" / "a.csv").read_bytes() == BODY
    assert record == Provenance(URL, "c" * 40, "pin-v1", "computed_by_download", len(BODY), len(BODY),
                                entry.sha256, entry.sha256, "2025-01-02T03:04:05Z")
    stored = json.loads(provenance_file(root).read_text(encoding="utf-8"))
    assert stored["retrieved_at_utc"] == "2025-01-02T03:04:05Z" and stored["source_url"] == URL
    assert sorted(tree(root)) == ["data/a.csv", "data/a.csv.provenance.json"]
    assert no_temp_files(root)


def test_empty_file_is_stored(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    download_one(make_entry(b""), anchor, root, Spy([]), clock())
    assert (root / "data" / "a.csv").read_bytes() == b""


def test_gzip_body_is_stored_as_received(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    body = gzip.compress(b"hello")
    download_one(make_entry(body), anchor, root, Spy([body]), clock())
    assert (root / "data" / "a.csv").read_bytes() == body


def test_temp_file_grows_chunk_by_chunk_in_the_destination_folder(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    chunk = b"x" * 70000
    seen: list[tuple[str, int]] = []

    def fetch(url: str) -> Iterator[bytes]:
        for _ in range(3):
            parts = list((root / "data").glob(".dl-*.part"))
            assert len(parts) <= 1
            seen.append((parts[0].name, parts[0].stat().st_size) if parts else ("", 0))
            yield chunk

    download_one(make_entry(chunk * 3), anchor, root, fetch, clock())
    assert [size for _, size in seen] == [0, 70000, 140000]
    assert seen[1][0] == seen[2][0] and seen[1][0].startswith(".dl-")
    assert no_temp_files(root)


# ---------------------------------------------------------------- failures leave nothing


@pytest.mark.parametrize("chunks,needle", [
    ([BODY[:-1]], "size expected"),
    ([BODY + b"zz"], "size expected"),
    ([], "size expected"),
    ([b"X" + BODY[1:]], "sha256 expected"),
])
def test_size_or_hash_mismatch_names_expected_and_observed(layout: tuple[Path, Path], chunks: list[bytes],
                                                          needle: str) -> None:
    anchor, root = layout
    entry = make_entry()
    with pytest.raises(DownloadError) as caught:
        download_one(entry, anchor, root, Spy(chunks), clock())
    text = str(caught.value)
    assert "data/a.csv" in text and needle in text and "observed" in text
    if needle == "sha256 expected":
        assert entry.sha256 in text and hashlib.sha256(chunks[0]).hexdigest() in text
    assert tree(root) == {} and no_temp_files(root)


def test_more_bytes_than_the_pin_are_cut_off_early(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    pulled: list[int] = []

    def fetch(url: str) -> Iterator[bytes]:
        for index in range(1000):
            pulled.append(index)
            yield b"y" * 100

    with pytest.raises(DownloadError, match="more bytes"):
        download_one(make_entry(b"y" * 150), anchor, root, fetch, clock())
    assert len(pulled) == 2 and tree(root) == {}


@pytest.mark.parametrize("error", [OSError("down"), TimeoutError("slow"), FileNotFoundError("404")])
def test_retrieval_failure_at_start(layout: tuple[Path, Path], error: Exception) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        download_one(make_entry(), anchor, root, Spy(error=error), clock())
    assert "data/a.csv" in str(caught.value) and "example.invalid" in str(caught.value)
    assert URL not in str(caught.value)  # host only since R4.18
    assert tree(root) == {} and no_temp_files(root)


def test_retrieval_failure_in_the_middle_of_the_stream(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    fetch = Spy([BODY[:4], BODY[4:]], error=OSError("reset"), fail_after=1)
    with pytest.raises(DownloadError) as caught:
        download_one(make_entry(), anchor, root, fetch, clock())
    assert "example.invalid" in str(caught.value) and "data/a.csv" in str(caught.value)
    assert URL not in str(caught.value)  # host only since R4.18
    assert tree(root) == {} and no_temp_files(root)


def test_exception_during_the_final_replace_cleans_the_temp_file(layout: tuple[Path, Path],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    anchor, root = layout

    def boom(src: Any, dst: Any) -> None:
        raise PermissionError("injected")

    monkeypatch.setattr(download.os, "replace", boom)
    with pytest.raises(PermissionError):
        download_one(make_entry(), anchor, root, Spy(), clock())
    assert tree(root) == {} and no_temp_files(root)


@pytest.mark.parametrize("refuse_at", [1, 2, 3])
def test_refusal_at_each_check_point_writes_nothing(layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch,
                                                    refuse_at: int) -> None:
    anchor, root = layout
    real = download.safe_destination
    calls: list[int] = []

    def wrapper(*args: Any, **kwargs: Any) -> Path:
        calls.append(1)
        if len(calls) == refuse_at:
            raise UnsafeDestinationError(root, "link")
        return real(*args, **kwargs)

    monkeypatch.setattr(download, "safe_destination", wrapper)
    fetch = Spy()
    with pytest.raises(UnsafeDestinationError):
        download_one(make_entry(), anchor, root, fetch, clock())
    assert tree(root) == {} and no_temp_files(anchor)
    assert len(fetch.calls) == (0 if refuse_at < 3 else 1)


def test_link_in_the_chain_refuses_before_anything_is_created(layout: tuple[Path, Path]) -> None:
    anchor, root = layout

    def inspector(path: Path) -> Inspection:
        if path.name == "ds":
            return Inspection(exists=True, is_link=True)
        return os_inspect(path)

    fetch = Spy()
    with pytest.raises(UnsafeDestinationError):
        download_one(make_entry(), anchor, root, fetch, clock(), inspector)
    assert fetch.calls == [] and list(anchor.iterdir()) == []


def test_the_three_checks_run_in_order_around_the_effects(layout: tuple[Path, Path],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    anchor, root = layout
    events: list[str] = []
    real_check, real_makedirs, real_replace = download.safe_destination, os.makedirs, os.replace

    def check(*args: Any, **kwargs: Any) -> Path:
        events.append("check")
        return real_check(*args, **kwargs)

    def makedirs(*args: Any, **kwargs: Any) -> None:
        if events[-1:] != ["mkdir"]:  # os.makedirs calls itself for the parent folders
            events.append("mkdir")
        real_makedirs(*args, **kwargs)

    def replace(src: Any, dst: Any) -> None:
        events.append("replace")
        real_replace(src, dst)

    def fetch(url: str) -> Iterator[bytes]:
        events.append("fetch")
        yield BODY

    monkeypatch.setattr(download, "safe_destination", check)
    monkeypatch.setattr(download.os, "makedirs", makedirs)
    monkeypatch.setattr(download.os, "replace", replace)
    download_one(make_entry(), anchor, root, fetch, clock())
    assert events[:6] == ["check", "mkdir", "check", "fetch", "check", "replace"]


# ---------------------------------------------------------------- existing destination


def test_existing_valid_file_is_not_fetched_and_its_provenance_is_kept(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    download_one(make_entry(), anchor, root, Spy(), clock(T1))
    before = tree(root)
    fetch = Spy()
    record = download_one(make_entry(), anchor, root, fetch, clock(T2))
    assert fetch.calls == [] and tree(root) == before
    assert record.retrieved_at_utc == "2025-01-02T03:04:05Z"


@pytest.mark.parametrize("damage", ["missing", "garbage", "other_revision"])
def test_existing_valid_file_gets_a_provenance_without_time(layout: tuple[Path, Path], damage: str) -> None:
    anchor, root = layout
    download_one(make_entry(), anchor, root, Spy(), clock(T1))
    record_path = provenance_file(root)
    if damage == "missing":
        record_path.unlink()
    elif damage == "garbage":
        record_path.write_bytes(b"not json")
    else:
        record_path.write_text(json.dumps({**json.loads(record_path.read_text(encoding="utf-8")),
                                           "revision": "d" * 40}), encoding="utf-8")
    data = (root / "data" / "a.csv").read_bytes()
    fetch = Spy()
    record = download_one(make_entry(), anchor, root, fetch, clock(T2))
    assert fetch.calls == [] and record.retrieved_at_utc is None
    assert json.loads(record_path.read_text(encoding="utf-8"))["retrieved_at_utc"] is None
    assert (root / "data" / "a.csv").read_bytes() == data and no_temp_files(root)


@pytest.mark.parametrize("content", [b"other bytes", BODY[:-1], b""])
def test_existing_invalid_file_is_reported_and_never_replaced(layout: tuple[Path, Path], content: bytes) -> None:
    anchor, root = layout
    target = root / "data" / "a.csv"
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    fetch = Spy()
    with pytest.raises(DownloadError) as caught:
        download_one(make_entry(), anchor, root, fetch, clock())
    assert fetch.calls == [] and "expected" in str(caught.value) and "observed" in str(caught.value)
    assert tree(root) == {"data/a.csv": content}


def test_existing_folder_at_the_destination_is_refused(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    (root / "data" / "a.csv").mkdir(parents=True)
    fetch = Spy()
    with pytest.raises(DownloadError, match="folder"):
        download_one(make_entry(), anchor, root, fetch, clock())
    assert fetch.calls == []


# ---------------------------------------------------------------- adopt_captured


def captured_file(tmp_path: Path, body: bytes = BODY) -> Path:
    path = tmp_path / "quarantine" / "data" / "a.csv"
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    return path


def test_adopt_moves_a_matching_captured_file_without_a_fetch(layout: tuple[Path, Path], tmp_path: Path) -> None:
    anchor, root = layout
    source = captured_file(tmp_path)
    record = adopt_captured(make_entry(), anchor, root, source, clock())
    assert record is not None and record.retrieved_at_utc == "2025-01-02T03:04:05Z"
    assert (root / "data" / "a.csv").read_bytes() == BODY and not source.exists()
    assert provenance_file(root).exists()


def test_adopt_refuses_a_mismatch_and_leaves_the_captured_file(layout: tuple[Path, Path], tmp_path: Path) -> None:
    anchor, root = layout
    source = captured_file(tmp_path, b"changed")
    with pytest.raises(DownloadError, match="captured file"):
        adopt_captured(make_entry(), anchor, root, source, clock())
    assert source.read_bytes() == b"changed" and tree(root) == {}


def test_adopt_returns_none_when_there_is_nothing_to_adopt(layout: tuple[Path, Path], tmp_path: Path) -> None:
    anchor, root = layout
    assert adopt_captured(make_entry(), anchor, root, tmp_path / "absent", clock()) is None
    download_one(make_entry(), anchor, root, Spy(), clock())
    source = captured_file(tmp_path)
    assert adopt_captured(make_entry(), anchor, root, source, clock()) is None and source.exists()


@pytest.mark.parametrize("refuse_at", [2, 3])
def test_adopt_checks_the_destination_before_and_immediately_before_the_move(
    layout: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refuse_at: int
) -> None:
    anchor, root = layout
    source = captured_file(tmp_path)
    real = download.safe_destination
    calls: list[int] = []

    def wrapper(*args: Any, **kwargs: Any) -> Path:
        calls.append(1)
        if len(calls) == refuse_at:
            raise UnsafeDestinationError(root, "link")
        return real(*args, **kwargs)

    monkeypatch.setattr(download, "safe_destination", wrapper)
    with pytest.raises(UnsafeDestinationError):
        adopt_captured(make_entry(), anchor, root, source, clock())
    assert source.read_bytes() == BODY and not (root / "data" / "a.csv").exists()


# ---------------------------------------------------------------- verify_raw


def test_verify_raw_reports_problems_and_changes_nothing(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    good, short, bad, gone = (make_entry(b"g", "g.csv"), make_entry(b"s", "s.csv"),
                              make_entry(b"b", "b.csv"), make_entry(b"m", "m.csv"))
    root.mkdir()
    (root / "g.csv").write_bytes(b"g")
    (root / "s.csv").write_bytes(b"ss")
    (root / "b.csv").write_bytes(b"x")
    before = tree(root)
    problems = verify_raw([good, short, bad, gone], anchor, root)
    kinds = {(p.path, p.kind) for p in problems}
    assert kinds == {("'s.csv'", "size"), ("'s.csv'", "sha256"), ("'b.csv'", "sha256"), ("'m.csv'", "missing")}
    assert all(isinstance(p, RawProblem) for p in problems) and tree(root) == before
    assert verify_raw([good], anchor, root) == []


def test_verify_raw_reports_an_unsafe_destination(layout: tuple[Path, Path]) -> None:
    anchor, root = layout

    def inspector(path: Path) -> Inspection:
        return Inspection(exists=True, is_link=True) if path.name == "ds" else os_inspect(path)

    [problem] = verify_raw([make_entry()], anchor, root, inspector)
    assert problem.kind == "unsafe"


# ---------------------------------------------------------------- module hygiene (R4.10)


def test_download_module_imports_no_network_library() -> None:
    tree_ = ast.parse((REPO_ROOT / "src/annotation_autopsy/ingest/study/download.py").read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree_):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    allowed_own = {
        "annotation_autopsy.ingest.fileio",
        "annotation_autopsy.ingest.study.snapshot",
        "annotation_autopsy.ingest.study.urltext",
    }
    forbidden = {"urllib", "http", "socket", "ssl", "requests", "httpx", "aiohttp", "urllib3", "ftplib",
                 "smtplib", "subprocess", "asyncio", "pydantic", "pandas", "numpy"}
    assert not {n for n in names if n.split(".")[0] in forbidden}, names
    assert {n for n in names if n.startswith("annotation_autopsy")} <= allowed_own


def test_importing_download_does_not_load_pydantic_pandas_or_numpy() -> None:
    code = ("import sys; import annotation_autopsy.ingest.study.download; "
            "bad = {'pydantic', 'pandas', 'numpy'} & set(sys.modules); "
            "sys.exit(1 if bad else 0)")
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    result = subprocess.run([sys.executable, "-c", code], env=env, cwd=REPO_ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------- folders created by a failed call


DEEP = "x/y/z.txt"


def full_tree(folder: Path) -> dict[str, str]:
    """Every folder and file below `folder` (names), with the SHA-256 of each file."""
    return {p.relative_to(folder).as_posix(): "<dir>" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*"))}


def _fail_replace(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(src: Any, dst: Any) -> None:
        raise PermissionError("injected")

    monkeypatch.setattr(download.os, "replace", boom)


def _fail_check(monkeypatch: pytest.MonkeyPatch, root: Path, at: int) -> None:
    real = download.safe_destination
    calls: list[int] = []

    def wrapper(*args: Any, **kwargs: Any) -> Path:
        calls.append(1)
        if len(calls) == at:
            raise UnsafeDestinationError(root, "link")
        return real(*args, **kwargs)

    monkeypatch.setattr(download, "safe_destination", wrapper)


@pytest.mark.parametrize("kind", ["size", "hash", "start", "stream", "extra", "check2", "check3", "replace"])
def test_failed_download_from_an_empty_root_leaves_no_folder_and_no_file(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    anchor, root = layout
    before = full_tree(anchor)
    fetch: Any = Spy()
    if kind == "size":
        fetch = Spy([BODY[:-1]])
    elif kind == "hash":
        fetch = Spy([b"X" + BODY[1:]])
    elif kind == "start":
        fetch = Spy(error=OSError("down"))
    elif kind == "stream":
        fetch = Spy([BODY[:4], BODY[4:]], error=OSError("reset"), fail_after=1)
    elif kind == "extra":
        fetch = Spy([BODY + b"zz"])
    elif kind in ("check2", "check3"):
        _fail_check(monkeypatch, root, 2 if kind == "check2" else 3)
    else:
        _fail_replace(monkeypatch)
    with pytest.raises((DownloadError, UnsafeDestinationError, PermissionError)):
        download_one(make_entry(path=DEEP), anchor, root, fetch, clock())
    assert full_tree(anchor) == before == {}


def test_unexpected_exception_while_fetching_also_removes_created_folders(layout: tuple[Path, Path]) -> None:
    anchor, root = layout

    def fetch(url: str) -> Iterator[bytes]:
        raise KeyboardInterrupt
        yield b""  # pragma: no cover

    with pytest.raises(KeyboardInterrupt):
        download_one(make_entry(path=DEEP), anchor, root, fetch, clock())
    assert full_tree(anchor) == {}


def test_success_keeps_the_created_folders(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    download_one(make_entry(path=DEEP), anchor, root, Spy(), clock())
    assert set(full_tree(anchor)) == {"ds", "ds/x", "ds/x/y", "ds/x/y/z.txt", "ds/x/y/z.txt.provenance.json"}


def test_failure_never_removes_a_folder_that_existed_before(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    (root / "x").mkdir(parents=True)
    before = full_tree(anchor)
    with pytest.raises(DownloadError):
        download_one(make_entry(path=DEEP), anchor, root, Spy([BODY[:-1]]), clock())
    assert full_tree(anchor) == before == {"ds": "<dir>", "ds/x": "<dir>"}


def test_non_empty_created_folder_is_kept_and_the_original_error_propagates(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    sentinel = root / "x" / "y" / "sentinel.txt"

    def fetch(url: str) -> Iterator[bytes]:
        sentinel.write_bytes(b"not ours")  # another process writes into the new folder
        yield BODY[:-1]

    with pytest.raises(DownloadError, match="size expected"):
        download_one(make_entry(path=DEEP), anchor, root, fetch, clock())
    assert full_tree(anchor) == {"ds": "<dir>", "ds/x": "<dir>", "ds/x/y": "<dir>",
                                 "ds/x/y/sentinel.txt": hashlib.sha256(b"not ours").hexdigest()}


@pytest.mark.parametrize("kind", ["mismatch", "check2", "check3", "replace"])
def test_failed_adopt_removes_only_the_folders_it_created(
    layout: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    anchor, root = layout
    source = captured_file(tmp_path, b"changed" if kind == "mismatch" else BODY)
    before = full_tree(anchor)
    if kind == "check2":
        _fail_check(monkeypatch, root, 2)
    elif kind == "check3":
        _fail_check(monkeypatch, root, 3)
    elif kind == "replace":
        _fail_replace(monkeypatch)
    with pytest.raises((DownloadError, UnsafeDestinationError, PermissionError)):
        adopt_captured(make_entry(), anchor, root, source, clock())
    assert full_tree(anchor) == before == {} and source.exists()


def test_successful_adopt_keeps_the_created_folders(layout: tuple[Path, Path], tmp_path: Path) -> None:
    anchor, root = layout
    adopt_captured(make_entry(), anchor, root, captured_file(tmp_path), clock())
    assert set(full_tree(anchor)) == {"ds", "ds/data", "ds/data/a.csv", "ds/data/a.csv.provenance.json"}


# Property 3 (task 5.4) is appended below this line.

import contextlib
import random
import tempfile
from dataclasses import asdict
from datetime import timedelta
from unittest import mock

from hypothesis import given, strategies as st

# No test below simulates a race or asserts preservation under one (R3.42). The properties
# hold for a filesystem that no other process changes during the run.

_NAMES = ["data/a.csv", "a.bin", "x/y/z.txt"]
_BIG = st.builds(lambda seed, n: random.Random(seed).randbytes(n),
                 st.integers(0, 2**32), st.integers(20_000, 65_536))
BODIES = st.one_of(
    st.just(b""),
    st.binary(max_size=300),
    st.binary(max_size=200).map(lambda tail: b"\x1f\x8b\x08\x00" + tail),
    st.binary(max_size=200).map(lambda raw: gzip.compress(raw)),
    _BIG,
)
CUTS = st.lists(st.integers(0, 70_000), max_size=6)
PATHS = st.sampled_from(_NAMES)
MODES = st.sampled_from(["match", "wrong_size", "wrong_hash", "both"])
OFFSETS = st.integers(-12, 14)
MOMENTS = st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2099, 12, 31))


@contextlib.contextmanager
def fresh_layout(precreate: bool = True) -> Iterator[tuple[Path, Path, Path]]:
    """A new anchor and a quarantine folder; with `precreate`, also `ds/data/` and `ds/x/y/`.

    The failure properties use `precreate=False`: the destination root does not exist, so a
    failed download must also leave no folder behind.
    """
    with tempfile.TemporaryDirectory() as base_name:
        base = Path(base_name)
        anchor = base / "raw"
        root = anchor / "ds"
        folders = [anchor, base / "quarantine"]
        if precreate:
            folders += [root / "data", root / "x" / "y"]
        for folder in folders:
            folder.mkdir(parents=True)
        yield anchor, root, base / "quarantine"


def snapshot(folder: Path) -> dict[str, str]:
    """Every folder and file below `folder`: names, with the SHA-256 of each file."""
    result: dict[str, str] = {}
    for p in sorted(folder.rglob("*")):
        result[p.relative_to(folder).as_posix()] = "<dir>" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def split_chunks(body: bytes, cuts: list[int]) -> list[bytes]:
    """Cut `body` at the given points (duplicates give 0-length chunks)."""
    points = [0] + sorted(c % (len(body) + 1) for c in cuts) + [len(body)]
    return [body[a:b] for a, b in zip(points, points[1:])]


def pin_for(body: bytes, mode: str, path: str, delta: int = 1) -> tuple[PinEntry, bool]:
    """An entry for `body` that matches or differs; the oracle says whether it should match."""
    size = len(body)
    if mode in ("wrong_size", "both"):
        size = len(body) + delta if delta != 0 and len(body) + delta >= 0 else len(body) + 1
    digest = hashlib.sha256(body).hexdigest() if mode in ("match", "wrong_size") else hashlib.sha256(body + b"!").hexdigest()
    entry = make_entry(body, path, size=size, sha256=digest)
    return entry, hashlib.sha256(body).hexdigest() == entry.sha256 and len(body) == entry.size


class Failing:
    """A fake fetch that serves `chunks[:k]` and then raises `error` (or raises at the call)."""

    def __init__(self, chunks: list[bytes], k: int, error: Exception, at_call: bool) -> None:
        self.chunks, self.k, self.error, self.at_call = chunks, k, error, at_call
        self.calls = 0

    def __call__(self, url: str) -> Iterator[bytes]:
        self.calls += 1
        if self.at_call:
            raise self.error
        return self._iterate()

    def _iterate(self) -> Iterator[bytes]:
        yield from self.chunks[: self.k]
        raise self.error


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.1, 4.2, 4.3, 4.6, 4.7, 4.13, 4.14
@given(body=BODIES, cuts=CUTS, mode=MODES, delta=st.integers(-3, 3), path=PATHS)
def test_property3_match_stores_bytes_exactly_or_nothing_changes(
    body: bytes, cuts: list[int], mode: str, delta: int, path: str
) -> None:
    entry, should_match = pin_for(body, mode, path, delta)
    assert should_match == (mode == "match")
    with fresh_layout(precreate=False) as (anchor, root, _):
        before = snapshot(anchor)
        fetch = Spy(split_chunks(body, cuts))
        if should_match:
            record = download_one(entry, anchor, root, fetch, clock())
            assert (root / path).read_bytes() == body  # stored as received (R4.7)
            assert provenance_file(root, path).is_file()
            assert record.observed_sha256 == hashlib.sha256(body).hexdigest()
            parents = {p.as_posix() for p in Path(f"ds/{path}").parents if p.as_posix() != "."}
            assert set(snapshot(anchor)) - set(before) == {f"ds/{path}", f"ds/{path}.provenance.json"} | parents
        else:
            with pytest.raises(DownloadError) as caught:
                download_one(entry, anchor, root, fetch, clock())
            assert snapshot(anchor) == before
            text = str(caught.value)
            assert ascii(path) in text and "expected" in text and "observed" in text
            if len(body) != entry.size:
                assert str(entry.size) in text
            if len(body) == entry.size:  # a hash mismatch with the right size
                assert entry.sha256 in text and hashlib.sha256(body).hexdigest() in text
            elif len(body) < entry.size:
                assert str(len(body)) in text
        assert no_temp_files(anchor) and not [p for p in anchor.rglob("*.part")]
        assert len(fetch.calls) == 1


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.4, 4.13
@given(
    body=BODIES, cuts=CUTS, k=st.integers(0, 8), path=PATHS,
    kind=st.sampled_from(["oserror", "timeout", "oserror_at_call", "truncated", "extra"]),
    drop=st.integers(1, 50), extra=st.binary(min_size=1, max_size=50),
)
def test_property3_failure_anywhere_in_the_stream_changes_nothing(
    body: bytes, cuts: list[int], k: int, path: str, kind: str, drop: int, extra: bytes
) -> None:
    entry = make_entry(body, path)
    chunks = split_chunks(body, cuts)
    with fresh_layout(precreate=False) as (anchor, root, _):
        before = snapshot(anchor)
        if kind in ("oserror", "timeout", "oserror_at_call"):
            error: Exception = TimeoutError("slow") if kind == "timeout" else OSError("down")
            fetch: Any = Failing(chunks, min(k, len(chunks)), error, kind == "oserror_at_call")
        elif kind == "truncated":
            if not body:
                return
            fetch = Spy(split_chunks(body[: max(0, len(body) - drop)], cuts))
        else:
            fetch = Spy(chunks + [extra])
        with pytest.raises(DownloadError) as caught:
            download_one(entry, anchor, root, fetch, clock())
        assert snapshot(anchor) == before and no_temp_files(anchor)
        text = str(caught.value)
        assert ascii(path) in text
        if kind in ("oserror", "timeout", "oserror_at_call"):
            assert "example.invalid" in text and ascii(URL) not in text  # R4.4, R4.18: file and host only
        else:
            assert "expected" in text and "observed" in text


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.5, 4.6
@given(content=BODIES, valid=st.booleans(), record_state=st.sampled_from(["valid", "none", "garbage"]),
       path=PATHS, other=BODIES)
def test_property3_existing_destination_is_verified_never_fetched_never_replaced(
    content: bytes, valid: bool, record_state: str, path: str, other: bytes
) -> None:
    entry = make_entry(content if valid else other + b"?", path)
    with fresh_layout() as (anchor, root, _):
        (root / path).write_bytes(content)
        record_file = provenance_file(root, path)
        if record_state == "valid":
            download_record = Provenance(
                source_url=entry.url, revision=entry.revision, pin_version=entry.pin_version,
                sha256_label=entry.sha256_label, expected_size=entry.size, observed_size=entry.size,
                expected_sha256=entry.sha256, observed_sha256=entry.sha256, retrieved_at_utc="2024-05-06T07:08:09Z",
            )
            record_file.write_text(json.dumps(asdict(download_record)), encoding="utf-8")
        elif record_state == "garbage":
            record_file.write_bytes(b"{not json")
        before = snapshot(anchor)
        fetch = Spy()
        if not valid:
            with pytest.raises(DownloadError) as caught:
                download_one(entry, anchor, root, fetch, clock(T2))
            assert snapshot(anchor) == before  # byte-identical, no record written, never replaced
            assert "expected" in str(caught.value) and "observed" in str(caught.value)
            assert entry.sha256 in str(caught.value) or str(entry.size) in str(caught.value)
        else:
            result = download_one(entry, anchor, root, fetch, clock(T2))
            assert (root / path).read_bytes() == content
            if record_state == "valid":
                assert snapshot(anchor) == before
                assert result.retrieved_at_utc == "2024-05-06T07:08:09Z"
            else:
                assert json.loads(record_file.read_text(encoding="utf-8"))["retrieved_at_utc"] is None
                assert result.retrieved_at_utc is None
        assert fetch.calls == [] and no_temp_files(anchor)


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.8
@given(body=BODIES, cuts=CUTS, path=PATHS, moment=MOMENTS, hours=OFFSETS, revision=st.text("abcdef0123456789", min_size=1, max_size=40),
       label=st.sampled_from(["computed_by_download", "published_by_source"]))
def test_property3_provenance_record_holds_the_pinned_and_observed_values(
    body: bytes, cuts: list[int], path: str, moment: datetime, hours: int, revision: str, label: str
) -> None:
    entry = make_entry(body, path, revision=revision, sha256_label=label)
    aware = moment.replace(tzinfo=timezone(timedelta(hours=hours)))
    expected_time = (moment - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with fresh_layout() as (anchor, root, _):
        download_one(entry, anchor, root, Spy(split_chunks(body, cuts)), clock(aware))
        raw = provenance_file(root, path).read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf") and raw.endswith(b"\n")
        assert json.loads(raw) == {
            "source_url": URL, "revision": revision, "pin_version": "pin-v1", "sha256_label": label,
            "expected_size": len(body), "observed_size": len(body),
            "expected_sha256": hashlib.sha256(body).hexdigest(), "observed_sha256": hashlib.sha256(body).hexdigest(),
            "retrieved_at_utc": expected_time, "final_host": None, "redirect_count": None,
        }
        assert no_temp_files(anchor)


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.8
@given(body=BODIES, path=PATHS)
def test_property3_failed_provenance_write_leaves_no_partial_record(body: bytes, path: str) -> None:
    entry = make_entry(body, path)
    with fresh_layout() as (anchor, root, _):
        with mock.patch.object(download, "write_bytes_atomic", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                download_one(entry, anchor, root, Spy([body]), clock())
        assert not provenance_file(root, path).exists() and no_temp_files(anchor)
        assert set(snapshot(anchor)) - {"ds", "ds/data", "ds/x", "ds/x/y"} == {f"ds/{path}"}


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.1, 4.2, 4.3, 4.13 (independent oracle: hashlib and len only)
@given(sent=BODIES, pinned=BODIES, cuts=CUTS, path=PATHS)
def test_property3_outcome_equals_the_independent_oracle(sent: bytes, pinned: bytes, cuts: list[int], path: str) -> None:
    entry = make_entry(pinned, path)
    expected_ok = len(sent) == len(pinned) and hashlib.sha256(sent).hexdigest() == hashlib.sha256(pinned).hexdigest()
    with fresh_layout(precreate=False) as (anchor, root, _):
        before = snapshot(anchor)
        try:
            download_one(entry, anchor, root, Spy(split_chunks(sent, cuts)), clock())
            stored = True
        except DownloadError:
            stored = False
        assert stored == expected_ok
        assert ((root / path).is_file() and (root / path).read_bytes() == sent) == expected_ok
        if not expected_ok:
            assert snapshot(anchor) == before


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.13
@given(bodies=st.lists(BODIES, min_size=1, max_size=4), states=st.lists(st.sampled_from(["missing", "ok", "other"]), min_size=4, max_size=4),
       others=st.lists(BODIES, min_size=4, max_size=4))
def test_property3_verify_raw_matches_an_oracle_and_changes_nothing(
    bodies: list[bytes], states: list[str], others: list[bytes]
) -> None:
    entries = [make_entry(b, f"f{i}.bin") for i, b in enumerate(bodies)]
    expected: set[tuple[str, str, str, str]] = set()
    with fresh_layout() as (anchor, root, _):
        for i, (b, entry) in enumerate(zip(bodies, entries)):
            name = ascii(entry.path)
            if states[i] == "missing":
                expected.add((name, "missing", "a file", "absent"))
                continue
            disk = b if states[i] == "ok" else others[i]
            (root / entry.path).write_bytes(disk)
            if len(disk) != len(b):
                expected.add((name, "size", str(len(b)), str(len(disk))))
            if hashlib.sha256(disk).hexdigest() != hashlib.sha256(b).hexdigest():
                expected.add((name, "sha256", hashlib.sha256(b).hexdigest(), hashlib.sha256(disk).hexdigest()))
        before = snapshot(anchor)
        problems = verify_raw(entries, anchor, root)
        assert {(p.path, p.kind, p.expected, p.observed) for p in problems} == expected
        assert len(problems) == len(expected) and snapshot(anchor) == before


# Feature: study-datasets-collection, Property 3: Verified storage or no change
# Validates: Requirements 4.14
@given(body=BODIES, captured=st.sampled_from(["absent", "match", "other"]), other=BODIES, path=PATHS, moment=MOMENTS)
def test_property3_adopt_moves_only_a_matching_file_and_never_uses_the_network(
    body: bytes, captured: str, other: bytes, path: str, moment: datetime
) -> None:
    entry = make_entry(body, path)
    aware = moment.replace(tzinfo=timezone.utc)
    with fresh_layout(precreate=False) as (anchor, root, quarantine):
        source = quarantine / "captured.bin"
        content = body if captured == "match" else other
        if captured != "absent":
            source.write_bytes(content)
        before = snapshot(anchor)
        with mock.patch("socket.socket.connect", side_effect=AssertionError("network used")):
            if captured == "absent":
                assert adopt_captured(entry, anchor, root, source, clock(aware)) is None
                assert snapshot(anchor) == before
            elif content == body:
                record = adopt_captured(entry, anchor, root, source, clock(aware))
                assert record is not None and record.retrieved_at_utc == moment.strftime("%Y-%m-%dT%H:%M:%SZ")
                assert (root / path).read_bytes() == body and not source.exists()
                assert provenance_file(root, path).is_file()
            else:
                with pytest.raises(DownloadError):
                    adopt_captured(entry, anchor, root, source, clock(aware))
                assert snapshot(anchor) == before and source.read_bytes() == content
        assert no_temp_files(anchor)


# ---------------------------------------------------------------- capture_one (pin capture quarantine, task 5.6)

from annotation_autopsy.ingest.study.download import (  # noqa: E402
    CaptureMismatchError,
    capture_one,
    rollback_captures,
)


def _all_paths(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")}


def test_capture_one_stores_bytes_in_the_quarantine_and_reports_size_and_sha(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    result = capture_one("data/a.csv", URL, anchor, root, Spy(), len(BODY), hashlib.sha256(BODY).hexdigest())
    assert result.destination == root / ".captured" / "data" / "a.csv"
    assert result.destination.read_bytes() == BODY
    assert (result.size, result.sha256) == (len(BODY), hashlib.sha256(BODY).hexdigest())
    assert no_temp_files(anchor)


@pytest.mark.parametrize("kind", ["sha", "size", "too_long"])
def test_capture_one_refuses_bytes_that_contradict_a_published_value_and_leaves_nothing(
    layout: tuple[Path, Path], kind: str
) -> None:
    anchor, root = layout
    sha = hashlib.sha256(BODY).hexdigest()
    expected = {"sha": (len(BODY), "0" * 64), "size": (len(BODY) + 1, sha), "too_long": (3, None)}[kind]
    with pytest.raises(CaptureMismatchError) as caught:
        capture_one("data/a.csv", URL, anchor, root, Spy(), expected[0], expected[1])
    assert "data/a.csv" in str(caught.value)
    assert _all_paths(anchor) == set()


def test_capture_one_failure_in_the_stream_removes_created_folders_but_not_old_ones(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    root.mkdir()
    before = _all_paths(anchor)
    with pytest.raises(DownloadError) as caught:
        capture_one("x/y/a.csv", URL, anchor, root, Spy([BODY[:4], BODY[4:]], error=OSError("reset"), fail_after=1))
    assert URL not in str(caught.value)
    assert _all_paths(anchor) == before


def test_capture_one_refuses_a_link_and_an_existing_captured_file(layout: tuple[Path, Path]) -> None:
    anchor, root = layout

    def inspector(path: Path) -> Inspection:
        if path.name == ".captured":
            return Inspection(exists=True, is_link=True)
        return os_inspect(path)

    with pytest.raises(UnsafeDestinationError):
        capture_one("a.csv", URL, anchor, root, Spy(), inspect=inspector)
    assert _all_paths(anchor) == set()
    capture_one("a.csv", URL, anchor, root, Spy())
    with pytest.raises(DownloadError):
        capture_one("a.csv", URL, anchor, root, Spy())
    assert (root / ".captured" / "a.csv").read_bytes() == BODY


def test_rollback_captures_removes_files_and_created_folders(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    results = [capture_one("d/a.csv", URL, anchor, root, Spy()), capture_one("d/e/b.csv", URL, anchor, root, Spy())]
    rollback_captures(results)
    assert _all_paths(anchor) == set()


# ---------------------------------------------------------------- stream values in the Provenance_Record (task 5.11, R4.8)


class _AttributeStream:
    """An iterator double with ``final_host`` and ``redirect_count`` like a FetchStream, and a counted ``close``."""

    def __init__(self, chunks: list[bytes], final_host: object, redirect_count: object) -> None:
        self._iterator = iter(chunks)
        self.final_host = final_host
        self.redirect_count = redirect_count
        self.closed = 0

    def __iter__(self) -> "_AttributeStream":
        return self

    def __next__(self) -> bytes:
        return next(self._iterator)

    def close(self) -> None:
        self.closed += 1


def test_provenance_holds_final_host_and_redirect_count_from_the_stream(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    stream = _AttributeStream([BODY], "cdn.example.org", 1)
    record = download_one(make_entry(), anchor, root, lambda url: stream, clock())
    assert (record.final_host, record.redirect_count) == ("cdn.example.org", 1) and stream.closed == 1
    stored = json.loads(provenance_file(root).read_text(encoding="utf-8"))
    assert stored["final_host"] == "cdn.example.org" and stored["redirect_count"] == 1


def test_an_implausible_stream_value_is_stored_as_null(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    stream = _AttributeStream([BODY], "https://x.org/p?sig=abc", True)
    record = download_one(make_entry(), anchor, root, lambda url: stream, clock())
    assert (record.final_host, record.redirect_count) == (None, None)
