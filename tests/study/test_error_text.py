"""Host-only error text from the downloader and the licence gate (R1.13, R4.4, R4.18).

Dummy secrets sit in the URL path, query, user information and fragment, and in the message of
an injected exception. None may appear in ``str``, ``repr``, the formatted traceback or the
standard error output of the errors from ``download_one``, ``capture_one``, ``UnclearedUrlError``
and ``LicenceRefused``. The pin script's text reader is added in task 5.13 and is tested there.

Exception chaining, stated accurately: ``raise X from None`` hides the cause from the DISPLAYED
traceback but leaves ``__context__`` set, so the original exception (and its message) stays
reachable. The downloader therefore builds the text inside the ``except`` block and raises the
error AFTER the block: ``__cause__`` and ``__context__`` are then both ``None``. The tests below
assert that for every path raised outside an ``except`` block, and for every path that the
formatted traceback has no secret. No test imports ``urllib.request`` or ``urllib.error``.
"""

from __future__ import annotations

import ast
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from annotation_autopsy.ingest.study import download
from annotation_autopsy.ingest.study.download import CaptureMismatchError, DownloadError, capture_one, download_one
from annotation_autopsy.ingest.study.licence import GateRefusal, LicenceRefused, UnclearedUrlError, make_gated_fetch
from tests.support.stream_doubles import (
    BODY,
    HOST,
    MESSAGE_SECRET,
    PATH_SECRET,
    QUERY_SECRET,
    SECRET_URL,
    SECRETS,
    Fetcher,
    PlainError,
    SafeMessageError,
    Stream,
    error_texts,
    fixed_clock,
    make_layout,
    pin_entry,
)

NOW = fixed_clock(datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc))


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    return make_layout(tmp_path)


def assert_clean(exc: BaseException, capsys: pytest.CaptureFixture[str], secrets: tuple[str, ...] = SECRETS) -> None:
    """No secret in str, repr, the formatted traceback or the printed traceback on stderr."""
    capsys.readouterr()
    traceback.print_exception(exc)
    texts = error_texts(exc) + [capsys.readouterr().err]
    for secret in secrets:
        for text in texts:
            assert secret not in text, (secret, text)
    assert SECRET_URL not in "".join(texts)


def assert_no_chain(exc: BaseException) -> None:
    assert exc.__cause__ is None and exc.__context__ is None


# ---------------------------------------------------------------- the fetch failures


def _raises_at_call() -> Fetcher:
    return Fetcher(call_error=PlainError(f"cannot reach {SECRET_URL} {MESSAGE_SECRET}"))


def _raises_mid_stream() -> Fetcher:
    return Fetcher(Stream([BODY[:4], BODY[4:]], error=PlainError(f"{SECRET_URL} {MESSAGE_SECRET}"), fail_after=1))


def _safe_message_with_url_parts() -> Fetcher:
    # A safe_message is trusted text of our own fetch module; scrub still removes URL parts from it.
    message = f"retrieval failed from host {HOST}: /{PATH_SECRET}/file.csv?token={QUERY_SECRET}"
    return Fetcher(call_error=SafeMessageError(message))


def _non_bytes_chunk() -> Fetcher:
    return Fetcher(Stream([BODY[:2], f"text {MESSAGE_SECRET}"]))


def _not_iterable() -> Fetcher:
    return Fetcher(result=42)


FETCH_FAILURES = {
    "call": _raises_at_call,
    "mid_stream": _raises_mid_stream,
    "safe_message": _safe_message_with_url_parts,
    "non_bytes": _non_bytes_chunk,
    "not_iterable": _not_iterable,
}


@pytest.mark.parametrize("kind", sorted(FETCH_FAILURES))
def test_download_one_error_text_is_host_only_and_unchained(
    layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, FETCH_FAILURES[kind](), NOW)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)
    assert "data/a.csv" in str(caught.value)
    if kind != "non_bytes":
        assert HOST in str(caught.value)


@pytest.mark.parametrize("kind", sorted(FETCH_FAILURES))
def test_capture_one_error_text_is_host_only_and_unchained(
    layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        capture_one("data/a.csv", SECRET_URL, anchor, root, FETCH_FAILURES[kind]())
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)
    assert "data/a.csv" in str(caught.value)


def test_a_safe_message_is_kept_but_scrubbed(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, _safe_message_with_url_parts(), NOW)
    text = str(caught.value)
    assert "SafeMessageError" in text and "retrieval failed from host example.org" in text
    assert PATH_SECRET not in text


def test_size_limit_text_has_no_url_or_secret(layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str]) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, Fetcher(Stream([BODY + b"x"])), NOW)
    assert "more bytes than the pin" in str(caught.value)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)


def test_hash_mismatch_text_has_no_url_or_secret(layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str]) -> None:
    anchor, root = layout
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, Fetcher(Stream([b"x" * len(BODY)])), NOW)
    assert "failed verification" in str(caught.value)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)


def test_capture_size_limit_and_mismatch_text_have_no_secret(
    layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    anchor, root = layout
    with pytest.raises(CaptureMismatchError) as caught:
        capture_one("data/a.csv", SECRET_URL, anchor, root, Fetcher(Stream([BODY])), expected_size=3)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)


def test_local_write_failure_text_names_the_type_only(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    anchor, root = layout
    real = download.os.fdopen

    class FailingHandle:
        def __init__(self, handle: Any) -> None:
            self.handle = handle

        def __enter__(self) -> FailingHandle:
            return self

        def __exit__(self, *exc: object) -> None:
            self.handle.close()

        def write(self, data: bytes) -> int:
            raise OSError(f"disk full {MESSAGE_SECRET}")

    monkeypatch.setattr(download.os, "fdopen", lambda fd, mode: FailingHandle(real(fd, mode)))
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, Fetcher(), NOW)
    assert "writing the temporary file failed (OSError)" in str(caught.value)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)


# ---------------------------------------------------------------- the gate


def test_uncleared_url_error_names_the_host_only(capsys: pytest.CaptureFixture[str]) -> None:
    gated = make_gated_fetch(Fetcher(), {"data/a.csv": "https://example.org/cleared.csv"})
    with pytest.raises(UnclearedUrlError) as caught:
        gated(SECRET_URL)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)
    assert HOST in str(caught.value) and str(caught.value) == caught.value.safe_message
    assert caught.value.args == (caught.value.safe_message,)


def test_uncleared_url_error_through_the_downloader_is_host_only(
    layout: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    anchor, root = layout
    gated = make_gated_fetch(Fetcher(), {"data/a.csv": "https://example.org/cleared.csv"})
    with pytest.raises(DownloadError) as caught:
        download_one(pin_entry(), anchor, root, gated, NOW)
    assert_clean(caught.value, capsys)
    assert_no_chain(caught.value)
    assert "UnclearedUrlError" in str(caught.value) and "not the URL of a cleared file" in str(caught.value)


def test_unparseable_url_in_uncleared_error_is_not_echoed(capsys: pytest.CaptureFixture[str]) -> None:
    gated = make_gated_fetch(Fetcher(), {})
    bad = f"https://[{PATH_SECRET}/{QUERY_SECRET}"
    with pytest.raises(UnclearedUrlError) as caught:
        gated(bad)
    assert_clean(caught.value, capsys, (PATH_SECRET, QUERY_SECRET))
    assert "<unparseable URL>" in str(caught.value)


def test_licence_refused_text_holds_no_url(capsys: pytest.CaptureFixture[str]) -> None:
    refusal = GateRefusal("synthetic-dataset", "data/a.csv", (("entry-1", "unconfirmed"),), "licence status is not confirmed")
    error = LicenceRefused([refusal])
    assert_clean(error, capsys)
    assert "https://" not in str(error) and "data/a.csv" in str(error)


# ---------------------------------------------------------------- chaining facts and source rule


def test_raise_from_none_hides_the_cause_but_keeps_the_context() -> None:
    """Why the downloader raises after the ``except`` block: ``from None`` leaves ``__context__`` set."""
    try:
        try:
            raise PlainError(MESSAGE_SECRET)
        except PlainError:
            raise DownloadError("host only") from None
    except DownloadError as exc:
        assert exc.__cause__ is None and exc.__suppress_context__ is True
        assert isinstance(exc.__context__, PlainError)  # still reachable
        assert MESSAGE_SECRET not in "".join(traceback.format_exception(exc))  # but not displayed


def test_downloader_source_never_uses_raise_from_none() -> None:
    tree = ast.parse(Path(download.__file__).read_text(encoding="utf-8"))
    raises = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Raise) and isinstance(n.cause, ast.Constant) and n.cause.value is None
    ]
    assert raises == []


# ---------------------------------------------------------------- Property 38


# Feature: study-datasets-collection, Property 38: Error text never carries URL parts or exception messages
# Validates: Requirements 1.13, 4.4, 4.18
_TOKEN = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=6, max_size=12)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    path_part=_TOKEN, query_part=_TOKEN, user_part=_TOKEN, fragment_part=_TOKEN, message_part=_TOKEN,
    kind=st.sampled_from(sorted(FETCH_FAILURES) + ["capture"]),
)
def test_property38_no_url_part_or_exception_message_in_any_error(
    path_part: str, query_part: str, user_part: str, fragment_part: str, message_part: str, kind: str
) -> None:
    secrets = (f"pp{path_part}", f"qq{query_part}", f"uu{user_part}", f"ff{fragment_part}", f"ee{message_part}")
    url = f"https://{secrets[2]}:{secrets[2]}x@{HOST}/{secrets[0]}/f.csv?token={secrets[1]}#{secrets[3]}"
    error = PlainError(f"{url} {secrets[4]}")
    if kind == "mid_stream":
        fetch = Fetcher(Stream([BODY[:3], BODY[3:]], error=error, fail_after=1))
    elif kind == "safe_message":
        fetch = Fetcher(call_error=SafeMessageError(f"failed /{secrets[0]}/f.csv {secrets[1]} {secrets[3]}"))
    elif kind == "non_bytes":
        fetch = Fetcher(Stream([f"text {secrets[4]}"]))
    elif kind == "not_iterable":
        fetch = Fetcher(result=7)
    else:
        fetch = Fetcher(call_error=error)
    with tempfile.TemporaryDirectory() as folder:
        anchor, root = make_layout(Path(folder))
        with pytest.raises(DownloadError) as caught:
            if kind == "capture":
                capture_one("data/a.csv", url, anchor, root, fetch)
            else:
                download_one(pin_entry(url=url), anchor, root, fetch, NOW)
    for text in error_texts(caught.value):
        for secret in secrets:
            assert secret not in text
    assert_no_chain(caught.value)
