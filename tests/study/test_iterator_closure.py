"""Streams are closed on every stop (R4.19, design C3c). Iterator doubles only, no network library.

Each stop reason of ``download_one`` and ``capture_one`` leaves the stream (and the original fetch
result when it differs from the ``iter()`` result) closed exactly once, and the error that reaches
the caller is the original one even when ``close()`` raises. The text reader of the pin script
(``pin_study._read_text``, with its 4 MiB limit) is changed in task 5.13 and is tested there; it
will use ``close_quietly``, which is tested directly here.
"""

from __future__ import annotations

import hashlib
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings, strategies as st

from annotation_autopsy.ingest.study import download
from annotation_autopsy.ingest.study.download import (
    CaptureMismatchError,
    DownloadError,
    capture_one,
    close_quietly,
    download_one,
)
from tests.support.stream_doubles import (
    BODY,
    MESSAGE_SECRET,
    Fetcher,
    PlainError,
    Result,
    Stream,
    all_paths,
    fixed_clock,
    make_layout,
    pin_entry,
)

NOW = fixed_clock(datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
URL = "https://example.org/data/a.csv"


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    return make_layout(tmp_path)


class FailingHandle:
    """A file handle double whose ``write`` fails."""

    def __init__(self, handle: Any) -> None:
        self.handle = handle

    def __enter__(self) -> FailingHandle:
        return self

    def __exit__(self, *exc: object) -> None:
        self.handle.close()

    def write(self, data: bytes) -> int:
        raise OSError(f"disk full {MESSAGE_SECRET}")


def fail_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    real = download.os.fdopen
    monkeypatch.setattr(download.os, "fdopen", lambda fd, mode: FailingHandle(real(fd, mode)))


def make_stream(reason: str, close_raises: bool) -> Stream:
    """A stream that ends in the given stop reason (for a pin of ``BODY``)."""
    if reason == "size_limit":
        return Stream([BODY, b"extra"], close_raises=close_raises)
    if reason == "invalid_chunk":
        return Stream([BODY[:3], "text"], close_raises=close_raises)
    if reason == "mid_stream":
        return Stream([BODY[:3], BODY[3:]], error=PlainError(MESSAGE_SECRET), fail_after=1, close_raises=close_raises)
    if reason == "hash_mismatch":
        return Stream([b"x" * len(BODY)], close_raises=close_raises)
    if reason == "success":
        return Stream([BODY[:5], BODY[5:]], close_raises=close_raises)
    raise AssertionError(reason)


DOWNLOAD_REASONS = ["size_limit", "invalid_chunk", "mid_stream", "hash_mismatch", "success"]


def run_download(layout: tuple[Path, Path], fetch: Any) -> None:
    anchor, root = layout
    download_one(pin_entry(url=URL), anchor, root, fetch, NOW)


def run_capture(layout: tuple[Path, Path], fetch: Any, **limits: Any) -> None:
    anchor, root = layout
    capture_one("data/a.csv", URL, anchor, root, fetch, **limits)


# ---------------------------------------------------------------- close_quietly


def test_close_quietly_closes_each_distinct_stream_once_and_skips_objects_without_close() -> None:
    first, second = Stream(), Stream()
    close_quietly(first, None, first, [b"plain list"], second, 42)
    assert (first.closes, second.closes) == (1, 1)


def test_close_quietly_ignores_an_error_from_close_and_goes_on() -> None:
    raising, quiet = Stream(close_raises=True), Stream()
    close_quietly(raising, quiet)
    assert (raising.closes, quiet.closes) == (1, 1)


# ---------------------------------------------------------------- download_one


@pytest.mark.parametrize("close_raises", [False, True])
@pytest.mark.parametrize("reason", DOWNLOAD_REASONS)
def test_download_one_closes_the_stream_on_every_stop(
    layout: tuple[Path, Path], reason: str, close_raises: bool
) -> None:
    stream = make_stream(reason, close_raises)
    if reason == "success":
        run_download(layout, Fetcher(stream))
    else:
        expected = {"size_limit": "more bytes than the pin", "invalid_chunk": "non-bytes chunk",
                    "mid_stream": r"retrieval failed from host example.org \(PlainError\)",
                    "hash_mismatch": "failed verification"}[reason]
        with pytest.raises(DownloadError, match=expected) as caught:
            run_download(layout, Fetcher(stream))
        assert MESSAGE_SECRET not in str(caught.value) and "close failed" not in str(caught.value)
        assert all_paths(layout[0]) == set()
    assert stream.closes == 1


@pytest.mark.parametrize("close_raises", [False, True])
def test_download_one_write_failure_closes_the_stream(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, close_raises: bool
) -> None:
    stream = make_stream("success", close_raises)
    fail_writes(monkeypatch)
    with pytest.raises(DownloadError, match=r"writing the temporary file failed \(OSError\)"):
        run_download(layout, Fetcher(stream))
    assert stream.closes == 1 and all_paths(layout[0]) == set()


def test_download_one_closes_the_original_result_and_the_iter_result_when_they_differ(
    layout: tuple[Path, Path]
) -> None:
    inner = Stream([BODY, b"extra"])
    result = Result(inner)
    with pytest.raises(DownloadError, match="more bytes than the pin"):
        run_download(layout, Fetcher(result))
    assert (result.closes, inner.closes) == (1, 1)


def test_download_one_close_error_of_the_result_does_not_hide_the_original_error(layout: tuple[Path, Path]) -> None:
    inner = Stream([BODY[:3], BODY[3:]], error=PlainError(MESSAGE_SECRET), fail_after=1, close_raises=True)
    result = Result(inner, close_raises=True)
    with pytest.raises(DownloadError, match=r"retrieval failed from host example.org \(PlainError\)"):
        run_download(layout, Fetcher(result))
    assert (result.closes, inner.closes) == (1, 1)


def test_download_one_accepts_a_plain_list_that_has_no_close(layout: tuple[Path, Path]) -> None:
    run_download(layout, Fetcher([BODY]))
    assert (layout[1] / "data" / "a.csv").read_bytes() == BODY


def test_download_one_plain_list_over_the_limit_is_refused(layout: tuple[Path, Path]) -> None:
    with pytest.raises(DownloadError, match="more bytes than the pin"):
        run_download(layout, Fetcher([BODY, b"extra"]))


def test_download_one_error_raised_by_the_fetch_call_has_nothing_to_close(layout: tuple[Path, Path]) -> None:
    with pytest.raises(DownloadError, match=r"\(PlainError\)"):
        run_download(layout, Fetcher(call_error=PlainError(MESSAGE_SECRET)))


# ---------------------------------------------------------------- capture_one

CAPTURE_REASONS = ["size_limit", "invalid_chunk", "mid_stream", "hash_mismatch", "success"]


@pytest.mark.parametrize("close_raises", [False, True])
@pytest.mark.parametrize("reason", CAPTURE_REASONS)
def test_capture_one_closes_the_stream_on_every_stop(
    layout: tuple[Path, Path], reason: str, close_raises: bool
) -> None:
    stream = make_stream(reason, close_raises)
    limits: dict[str, Any] = {"expected_size": len(BODY), "expected_sha256": hashlib.sha256(BODY).hexdigest()}
    if reason == "success":
        run_capture(layout, Fetcher(stream), **limits)
    else:
        error_type = CaptureMismatchError if reason in ("size_limit", "hash_mismatch") else DownloadError
        with pytest.raises(error_type) as caught:
            run_capture(layout, Fetcher(stream), **limits)
        assert MESSAGE_SECRET not in str(caught.value) and "close failed" not in str(caught.value)
        assert all_paths(layout[0]) == set()
    assert stream.closes == 1


@pytest.mark.parametrize("close_raises", [False, True])
def test_capture_one_write_failure_closes_the_stream(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, close_raises: bool
) -> None:
    stream = make_stream("success", close_raises)
    fail_writes(monkeypatch)
    with pytest.raises(DownloadError, match=r"writing the temporary file failed \(OSError\)"):
        run_capture(layout, Fetcher(stream))
    assert stream.closes == 1 and all_paths(layout[0]) == set()


def test_capture_size_limit_stops_reading_and_closes_the_stream(layout: tuple[Path, Path]) -> None:
    stream = Stream([b"abcd", b"efgh", b"ijkl"])
    with pytest.raises(CaptureMismatchError, match="size expected 6"):
        run_capture(layout, Fetcher(stream), expected_size=6)
    assert stream.index == 2 and stream.closes == 1


def test_capture_invalid_chunk_closes_the_stream(layout: tuple[Path, Path]) -> None:
    stream = Stream([b"ab", 17])
    with pytest.raises(DownloadError, match="non-bytes chunk"):
        run_capture(layout, Fetcher(stream))
    assert stream.closes == 1


def test_capture_closes_the_original_result_and_the_iter_result_when_they_differ(layout: tuple[Path, Path]) -> None:
    inner = Stream([b"abcd", b"efgh"])
    result = Result(inner, close_raises=True)
    with pytest.raises(CaptureMismatchError):
        run_capture(layout, Fetcher(result), expected_size=2)
    assert (result.closes, inner.closes) == (1, 1)


def test_capture_accepts_a_plain_list_that_has_no_close(layout: tuple[Path, Path]) -> None:
    run_capture(layout, Fetcher([BODY]))
    assert (layout[1] / ".captured" / "data" / "a.csv").read_bytes() == BODY


def test_capture_close_error_does_not_hide_the_mid_stream_error(layout: tuple[Path, Path]) -> None:
    stream = Stream([b"ab", b"cd"], error=PlainError(MESSAGE_SECRET), fail_after=1, close_raises=True)
    with pytest.raises(DownloadError, match=r"retrieval failed from host example.org \(PlainError\)"):
        run_capture(layout, Fetcher(stream))
    assert stream.closes == 1


# ---------------------------------------------------------------- Property 39


# Feature: study-datasets-collection, Property 39: Streams are closed on every stop
# Validates: Requirements 4.19, 4.21
@settings(max_examples=60, deadline=None)
@given(
    reason=st.sampled_from(DOWNLOAD_REASONS + ["write_failure"]),
    close_raises=st.booleans(),
    separate_result=st.booleans(),
    via_capture=st.booleans(),
)
def test_property39_every_stream_is_closed_once_and_the_original_error_wins(
    reason: str, close_raises: bool, separate_result: bool, via_capture: bool
) -> None:
    stream = make_stream("success" if reason == "write_failure" else reason, close_raises)
    result = Result(stream, close_raises=close_raises) if separate_result else None
    fetch = Fetcher(result if result is not None else stream)
    with tempfile.TemporaryDirectory() as folder, pytest.MonkeyPatch.context() as patch:
        layout = make_layout(Path(folder))
        if reason == "write_failure":
            fail_writes(patch)
        limits: dict[str, Any] = {"expected_size": len(BODY), "expected_sha256": hashlib.sha256(BODY).hexdigest()}
        failing = reason != "success"
        try:
            if via_capture:
                run_capture(layout, fetch, **limits)
            else:
                run_download(layout, fetch)
        except DownloadError as exc:
            assert failing
            assert "close failed" not in str(exc) and MESSAGE_SECRET not in str(exc)
            assert exc.__cause__ is None and exc.__context__ is None
        else:
            assert not failing
    assert stream.closes == 1
    if result is not None:
        assert result.closes == 1
