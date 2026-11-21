"""Tests of ``scripts/fetch_study.py`` with fake responses and fake redirect chains (R15.2).

Every test runs under the autouse guard ``no_real_network`` in ``tests/study/conftest.py``.
The module is never run against a URL. Two fakes stand in for the network:

* ``FakeOpener`` (an object with ``open(url, timeout=...)``) replaces the whole opener;
* ``FakeHttps`` is a fake ``https_open`` handler given to the real ``build_opener``, so urllib's
  own redirect code runs on canned responses and no socket is involved.

This is the only test file that imports ``urllib.request`` and ``urllib.error``.
"""

from __future__ import annotations

import ast
from email.message import Message
import gzip
import importlib.util
import io
from pathlib import Path
import socket
import sys
from typing import Any
import urllib.error
import urllib.request

from hypothesis import HealthCheck, given, settings, strategies as st
import pytest

import fetch_study
from fetch_study import (
    FetchError,
    FetchStream,
    RedirectPolicy,
    build_opener,
    check_https_url,
    check_redirect,
    default_fetch,
    fetch_text,
)

SCRIPT = Path(fetch_study.__file__)
URL = "https://example.org/data/file.csv?token=secret123"
SECRETS = ("secret123", "token")
START = "https://example.org/start?sig=SIGSECRET1"
SIGNED = "SIGSECRET1"


class FakeResponse:
    """Response with ``status``, ``geturl()``, ``read(n)`` and ``close()``."""

    def __init__(
        self,
        body: bytes,
        status: int = 200,
        fail_after: int | None = None,
        url: str | None = None,
        close_raises: bool = False,
    ) -> None:
        self.status = status
        self.url = url
        self._buffer = io.BytesIO(body)
        self._fail_after = fail_after
        self._close_raises = close_raises
        self._reads = 0
        self.closed = False
        self.sizes: list[int] = []

    def geturl(self) -> Any:
        return self.url

    def read(self, size: int) -> bytes:
        if self._fail_after is not None and self._reads >= self._fail_after:
            raise OSError("connection reset secret123")
        self._reads += 1
        self.sizes.append(size)
        return self._buffer.read(size)

    def close(self) -> None:
        self.closed = True
        if self._close_raises:
            raise RuntimeError("close failed")


class FakeOpener:
    """An injected opener: records calls, returns one prepared response or raises an error."""

    def __init__(
        self,
        response: FakeResponse | None = None,
        error: BaseException | None = None,
        redirect_count: int | None = None,
        none_result: bool = False,
    ) -> None:
        self.response = response
        self.error = error
        self.none_result = none_result
        if redirect_count is not None:
            self.redirect_count = redirect_count
        self.calls: list[tuple[str, float]] = []

    def open(self, url: str, timeout: float) -> FakeResponse | None:
        self.calls.append((url, timeout))
        if self.error is not None:
            raise self.error
        if self.none_result:
            return None
        assert self.response is not None
        if self.response.url is None:
            self.response.url = url
        return self.response


def opener_for(body: bytes = b"", **kwargs: Any) -> tuple[FakeOpener, FakeResponse]:
    response = FakeResponse(body, **kwargs)
    return FakeOpener(response), response


def chunks_of(body: bytes, chunk_size: int) -> list[bytes]:
    opener, _ = opener_for(body)
    return list(default_fetch(URL, opener=opener, chunk_size=chunk_size))


def assert_host_only(error: FetchError, *forbidden: str) -> None:
    """The text is the safe message, names no forbidden text and hides any original exception."""
    text = str(error)
    assert error.safe_message == text
    for item in forbidden:
        assert item not in text and item not in repr(error), item
    assert error.__cause__ is None and error.__context__ is None


# ------------------------------------------------------------------ fake redirect chains


class ChainResponse:
    """A canned HTTPS response that urllib's error processor and redirect handler accept."""

    def __init__(self, url: str, code: int, location: str | None, body: bytes) -> None:
        self.url = url
        self.code = code
        self.status = code
        self.msg = "canned"
        self._headers = Message()
        if location is not None:
            self._headers["Location"] = location
        self._buffer = io.BytesIO(body)
        self.closed = False

    def info(self) -> Message:
        return self._headers

    def geturl(self) -> str:
        return self.url

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    def close(self) -> None:
        self.closed = True


class FakeHttps(urllib.request.BaseHandler):
    """A fake ``https_open``. Routes map a request URL to ``(status, Location or None, body)``."""

    def __init__(self, routes: dict[str, tuple[int, str | None, bytes]]) -> None:
        self.routes = routes
        self.requests: list[urllib.request.Request] = []
        self.responses: list[ChainResponse] = []

    def https_open(self, req: urllib.request.Request) -> ChainResponse:
        self.requests.append(req)
        code, location, body = self.routes[req.full_url]
        response = ChainResponse(req.full_url, code, location, body)
        self.responses.append(response)
        return response


def redir(location: str, code: int = 302) -> tuple[int, str | None, bytes]:
    return (code, location, b"")


def ok(body: bytes = b"payload") -> tuple[int, str | None, bytes]:
    return (200, None, body)


def chain(
    routes: dict[str, tuple[int, str | None, bytes]],
    policy: RedirectPolicy | None = None,
    url: str = START,
    chunk_size: int = 64 * 1024,
) -> tuple[FetchStream, FakeHttps]:
    policy = policy if policy is not None else RedirectPolicy()
    fake = FakeHttps(routes)
    opener = build_opener(policy, https_handler=fake)
    return default_fetch(url, policy=policy, opener=opener, chunk_size=chunk_size), fake


@pytest.fixture(autouse=True)
def no_environment_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the tests independent of proxy variables of the machine."""
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)


# ------------------------------------------------------------------ chunking and unchanged bytes


@pytest.mark.parametrize(
    ("body", "chunk_size", "expected"),
    [
        (b"", 4, []),
        (b"abc", 4, [b"abc"]),
        (b"abcd", 4, [b"abcd"]),
        (b"abcdefghij", 4, [b"abcd", b"efgh", b"ij"]),
    ],
)
def test_chunks_are_exact_and_respect_chunk_size(body: bytes, chunk_size: int, expected: list[bytes]) -> None:
    assert chunks_of(body, chunk_size) == expected


def test_default_chunk_size_is_passed_to_read() -> None:
    opener, response = opener_for(b"x" * 10)
    assert b"".join(default_fetch(URL, opener=opener)) == b"x" * 10
    assert response.sizes[0] == 64 * 1024


def test_gzip_body_stays_gzip() -> None:
    body = gzip.compress(b"a,b\n1,2\n" * 50)
    assert b"".join(chunks_of(body, 7)) == body


@pytest.mark.parametrize("chunk_size", [0, -1, 1.5, True])
def test_invalid_chunk_size_is_refused(chunk_size: Any) -> None:
    opener, _ = opener_for(b"x")
    with pytest.raises(ValueError):
        default_fetch(URL, opener=opener, chunk_size=chunk_size)
    assert opener.calls == []


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(body=st.binary(max_size=300), chunk_size=st.integers(min_value=1, max_value=64))
def test_property_chunks_join_to_the_body(body: bytes, chunk_size: int) -> None:
    """**Validates: Requirements 4.10**"""
    chunks = chunks_of(body, chunk_size)
    assert b"".join(chunks) == body
    assert all(0 < len(c) <= chunk_size for c in chunks)


# ------------------------------------------------------------------ status and transport errors


def test_non_200_status_names_the_host_only() -> None:
    opener, response = opener_for(b"x", status=206)
    with pytest.raises(FetchError) as caught:
        list(default_fetch(URL, opener=opener))
    message = str(caught.value)
    assert "example.org" in message and "206" in message
    assert "/data" not in message and "file.csv" not in message
    assert_host_only(caught.value, *SECRETS)
    assert response.closed


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (urllib.error.URLError("no route secret123"), "URLError"),
        (urllib.error.HTTPError(URL, 404, "Not Found", None, None), "HTTP status 404"),  # type: ignore[arg-type]
        (TimeoutError("timed out secret123"), "TimeoutError"),
        (OSError("reset token"), "OSError"),
        (RuntimeError(URL), "RuntimeError"),
    ],
)
def test_every_error_from_open_becomes_a_host_only_fetch_error(error: BaseException, detail: str) -> None:
    """Changed: a ``TimeoutError`` or other error used to pass through or keep its cause."""
    opener = FakeOpener(error=error)
    with pytest.raises(FetchError) as caught:
        list(default_fetch(URL, opener=opener))
    assert isinstance(caught.value, OSError)
    assert str(caught.value) == f"retrieval failed from host example.org: {detail}"
    assert_host_only(caught.value, *SECRETS, "/data", "file.csv")


def test_timeout_argument_reaches_the_opener() -> None:
    opener, _ = opener_for(b"x")
    list(default_fetch(URL, opener=opener, timeout=12.5))
    assert opener.calls == [(URL, 12.5)]


def test_default_timeout_is_sixty_seconds() -> None:
    opener, _ = opener_for(b"x")
    list(default_fetch(URL, opener=opener))
    assert opener.calls == [(URL, 60.0)]


def test_nothing_is_opened_until_the_first_chunk_is_requested() -> None:
    opener, _ = opener_for(b"x")
    stream = default_fetch(URL, opener=opener)
    assert opener.calls == []
    assert next(stream) == b"x"
    assert len(opener.calls) == 1


def test_a_none_result_from_open_is_a_refusal() -> None:
    opener = FakeOpener(none_result=True)
    with pytest.raises(FetchError) as caught:
        list(default_fetch(URL, opener=opener))
    assert "no handler accepted the URL" in str(caught.value)
    assert_host_only(caught.value, *SECRETS, "/data")


def test_a_non_bytes_chunk_is_refused_and_the_response_closed() -> None:
    response = FakeResponse(b"x")
    response.read = lambda size: "text"  # type: ignore[method-assign,assignment]
    with pytest.raises(FetchError, match="non-bytes chunk"):
        list(default_fetch(URL, opener=FakeOpener(response)))
    assert response.closed


# ------------------------------------------------------------------ refusals happen before any opener call


REFUSED = [
    "file:///etc/passwd",
    "ftp://example.org/file.csv",
    "data:text/plain;base64,aGk=",
    "javascript:alert(1)",
    "",
    "https:///nohost",
    "https://user:pw@example.org/file.csv",
    "https://:pw@example.org/file.csv",
    "https://example.org/a\ud800b",
    "https://example.org/a\x00b",
    "https://example.org/a\nb",
    "https://example.org/a\x7fb",
    "https://example.org/a\x85b",
    "https://example.org:notaport/x",
    "http://example.org/x",
    "https://example.org:8443/x",
    "https://example.org:80/x",
    "https://127.0.0.1/x",
    "https://[::1]/x",
    "https://2130706433/x",
    "https://0x7f000001/x",
    "https://0177.0.0.1/x",
    "https://localhost/x",
]


@pytest.mark.parametrize("url", REFUSED)
def test_refused_urls_never_reach_the_opener(url: str) -> None:
    opener, _ = opener_for(b"x")
    with pytest.raises(FetchError) as caught:
        default_fetch(url, opener=opener)
    assert opener.calls == []
    assert "pw" not in str(caught.value)
    with pytest.raises(FetchError):
        fetch_text(url, opener=opener)
    assert opener.calls == []


def test_a_refusal_builds_no_opener_and_opens_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[object] = []
    monkeypatch.setattr(fetch_study, "build_opener", lambda *a, **k: built.append(a))
    for url in ("http://example.org/x", "https://127.0.0.1/x"):
        with pytest.raises(FetchError):
            default_fetch(url)
    assert built == []


def test_non_text_url_is_refused() -> None:
    opener, _ = opener_for(b"x")
    with pytest.raises(FetchError):
        default_fetch(b"https://example.org/x", opener=opener)  # type: ignore[arg-type]
    assert opener.calls == []


def test_https_is_accepted_in_any_letter_case_and_http_is_not() -> None:
    """Changed: ``http://example.org/x`` used to be accepted."""
    for url in ("https://example.org/x", "HTTPS://Example.org/x", "https://example.org:443/x"):
        opener, _ = opener_for(b"ok")
        assert b"".join(default_fetch(url, opener=opener)) == b"ok"
    with pytest.raises(FetchError, match="scheme is not https"):
        default_fetch("http://example.org/x", opener=opener_for(b"ok")[0])


# ------------------------------------------------------------------ pure decisions


def test_check_https_url_returns_the_parts() -> None:
    split = check_https_url("https://Example.org/a/b?q=1")
    assert split.hostname == "example.org" and split.path == "/a/b"


@pytest.mark.parametrize("pattern", ["*", "*.com", "a.*.co", "https://x.org", "x.org/", "127.0.0.1", ""])
def test_policy_rejects_a_bad_pattern_naming_it(pattern: str) -> None:
    with pytest.raises(ValueError, match="invalid host pattern"):
        RedirectPolicy(allowed_hosts=(pattern,))


def test_policy_is_frozen_lower_cases_and_checks_the_limit() -> None:
    policy = RedirectPolicy(allowed_hosts=("CDN.Example.NET", "*.HF.co"))
    assert policy.allowed_hosts == ("cdn.example.net", "*.hf.co") and policy.max_redirects == 5
    with pytest.raises(AttributeError):
        policy.max_redirects = 9  # type: ignore[misc]
    for bad in (-1, True, 2.5):
        with pytest.raises(ValueError):
            RedirectPolicy(max_redirects=bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        RedirectPolicy(allowed_hosts="hf.co")  # type: ignore[arg-type]


def test_host_matches_is_the_urltext_function() -> None:
    from annotation_autopsy.ingest.study import urltext

    assert fetch_study.host_matches is urltext.host_matches
    assert fetch_study.host_matches("a.hf.co", "*.hf.co")
    assert not fetch_study.host_matches("hf.co", "*.hf.co")
    assert not fetch_study.host_matches("evilhf.co", "*.hf.co")


def test_check_redirect_decisions() -> None:
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net", "*.hf.co"))
    allowed = ["https://example.org/x", "https://EXAMPLE.org/x?q=1", "https://cdn.example.net/x", "https://a.b.hf.co/x"]
    for url in allowed:
        assert check_redirect("example.org", url, policy).hostname is not None
    refused = ["http://example.org/x", "https://hf.co/x", "https://evilhf.co/x", "https://other.org/x",
               "https://example.org:444/x", "https://127.0.0.1/x", "https://u:p@example.org/x", "ftp://example.org/x"]
    for url in refused:
        with pytest.raises(FetchError) as caught:
            check_redirect("example.org", url, policy)
        assert_host_only(caught.value, "/x", "q=1")


_LABELS = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=5)
_HOSTS = st.lists(_LABELS, min_size=2, max_size=4).map(".".join)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(host=st.one_of(_HOSTS, _LABELS.map(lambda s: f"{s}.hf.co"), _LABELS.map(lambda s: f"{s}hf.co")))
def test_property_redirect_decision_is_origin_or_listed_host(host: str) -> None:
    """**Validates: Requirements 4.16, 4.17**"""
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net", "*.hf.co"))
    expected = host in ("example.org", "cdn.example.net") or host.endswith(".hf.co")
    try:
        check_redirect("example.org", f"https://{host}/x", policy)
        allowed = True
    except FetchError:
        allowed = False
    assert allowed == expected


# ------------------------------------------------------------------ redirect chains (real urllib redirect code)


def test_a_chain_with_a_relative_location_is_followed() -> None:
    stream, fake = chain({START: redir("/other/path?x=1"), "https://example.org/other/path?x=1": ok(b"data")})
    assert b"".join(stream) == b"data"
    assert stream.final_host == "example.org" and stream.redirect_count == 1
    assert [r.full_url for r in fake.requests] == [START, "https://example.org/other/path?x=1"]
    assert all(r.closed for r in fake.responses)


def test_no_redirect_gives_count_zero_and_the_host() -> None:
    stream, _ = chain({START: ok(b"abc")})
    assert b"".join(stream) == b"abc"
    assert (stream.final_host, stream.redirect_count) == ("example.org", 0)


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_every_redirect_code_is_followed_with_a_fresh_get(code: int) -> None:
    stream, fake = chain({START: redir("https://example.org/b", code), "https://example.org/b": ok()})
    assert b"".join(stream) == b"payload"
    assert [r.get_method() for r in fake.requests] == ["GET", "GET"]


REFUSED_HOPS = [
    ("http://example.org/x", "scheme is not https"),
    ("ftp://example.org/x", "scheme is not https"),
    ("https://127.0.0.1/x", "IP literal"),
    ("https://[::1]/x", "IP literal"),
    ("https://2130706433/x", "IP literal"),
    ("https://0x7f000001/x", "IP literal"),
    ("https://0177.0.0.1/x", "IP literal"),
    ("https://example.org:8443/x", "port is not 443"),
    ("https://other.example.net/x", "not the requested host"),
    ("https://user:pw@example.org/x", "user information"),
]


@pytest.mark.parametrize(("location", "reason"), REFUSED_HOPS)
def test_a_refused_redirect_target_is_never_requested(location: str, reason: str) -> None:
    stream, fake = chain({START: redir(location), location: ok()})
    with pytest.raises(FetchError) as caught:
        list(stream)
    assert reason in str(caught.value) and str(caught.value).startswith("redirect refused")
    assert_host_only(caught.value, "/x", "pw", SIGNED, "sig")
    assert len(fake.requests) == 1
    assert all(r.closed for r in fake.responses)
    assert (stream.final_host, stream.redirect_count) == (None, None)


def test_a_downgrade_to_plain_http_is_refused_by_the_real_chain() -> None:
    stream, fake = chain({START: redir("http://example.org/start")})
    with pytest.raises(FetchError, match="scheme is not https"):
        next(stream)
    assert len(fake.requests) == 1


def test_a_redirect_urllib_itself_refuses_becomes_a_host_only_error() -> None:
    stream, fake = chain({START: redir("file:///etc/passwd")})
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert str(caught.value) == "retrieval failed from host example.org: HTTP status 302"
    assert_host_only(caught.value, "passwd", "/etc", "file:", SIGNED)
    assert all(r.closed for r in fake.responses)


def test_an_exact_listed_host_is_followed() -> None:
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net",))
    stream, fake = chain({START: redir("https://CDN.Example.Net/f"), "https://CDN.Example.Net/f": ok(b"cdn")}, policy)
    assert b"".join(stream) == b"cdn"
    assert (stream.final_host, stream.redirect_count) == ("cdn.example.net", 1)


@pytest.mark.parametrize("location", ["https://cdn.hf.co/f", "https://a.b.hf.co/f", "https://A.HF.CO/f"])
def test_a_wildcard_listed_host_is_followed(location: str) -> None:
    policy = RedirectPolicy(allowed_hosts=("*.hf.co",))
    stream, _ = chain({START: redir(location), location: ok()}, policy)
    assert b"".join(stream) == b"payload"
    assert stream.redirect_count == 1 and stream.final_host == location.split("/")[2].lower()


@pytest.mark.parametrize("location", ["https://evilhf.co/f", "https://hf.co/f", "https://hf.co.evil.org/f"])
def test_a_look_alike_or_the_bare_suffix_is_refused(location: str) -> None:
    policy = RedirectPolicy(allowed_hosts=("*.hf.co",))
    stream, fake = chain({START: redir(location), location: ok()}, policy)
    with pytest.raises(FetchError, match="not the requested host"):
        next(stream)
    assert len(fake.requests) == 1


def test_a_listed_host_may_return_to_the_origin_but_not_reach_an_unlisted_host() -> None:
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net",))
    stream, _ = chain({START: redir("https://cdn.example.net/a"),
                       "https://cdn.example.net/a": redir("https://example.org/back"),
                       "https://example.org/back": ok(b"home")}, policy)
    assert b"".join(stream) == b"home" and stream.redirect_count == 2
    stream, fake = chain({START: redir("https://cdn.example.net/a"),
                          "https://cdn.example.net/a": redir("https://third.example.com/z")}, policy)
    with pytest.raises(FetchError, match="third.example.com"):
        next(stream)
    assert len(fake.requests) == 2


@pytest.mark.parametrize(
    "routes",
    [
        {"https://example.org/a": redir("/b"), "https://example.org/b": redir("/a")},
        {"https://example.org/a": redir("/a")},
    ],
)
def test_a_redirect_loop_ends_in_a_host_only_error(routes: dict[str, tuple[int, str | None, bytes]]) -> None:
    stream, fake = chain(routes, url="https://example.org/a")
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert "example.org" in str(caught.value)
    assert_host_only(caught.value, "/a", "/b")
    assert len(fake.requests) <= 6
    assert all(r.closed for r in fake.responses)


def _hops(n: int) -> dict[str, tuple[int, str | None, bytes]]:
    routes = {f"https://example.org/h{i}": redir(f"https://example.org/h{i + 1}") for i in range(n)}
    routes[f"https://example.org/h{n}"] = ok(b"end")
    return routes


def test_five_hops_are_allowed_and_a_sixth_is_refused() -> None:
    stream, _ = chain(_hops(5), url="https://example.org/h0")
    assert b"".join(stream) == b"end" and stream.redirect_count == 5
    stream, fake = chain(_hops(6), url="https://example.org/h0")
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert "more than 5 redirects" in str(caught.value)
    assert_host_only(caught.value, "/h")
    assert len(fake.requests) == 6 and all(r.closed for r in fake.responses)


def test_the_hop_limit_comes_from_the_policy() -> None:
    stream, _ = chain(_hops(2), RedirectPolicy(max_redirects=2), url="https://example.org/h0")
    assert b"".join(stream) == b"end"
    stream, _ = chain(_hops(1), RedirectPolicy(max_redirects=0), url="https://example.org/h0")
    with pytest.raises(FetchError, match="more than 0 redirects"):
        next(stream)


def test_a_signed_query_on_a_hop_is_never_shown_or_recorded() -> None:
    signed = f"https://example.org/mid?X-Amz-Signature={SIGNED}"
    stream, _ = chain({START: redir(signed), signed: ok(b"x")})
    assert b"".join(stream) == b"x"
    assert (stream.final_host, stream.redirect_count) == ("example.org", 1)
    for value in (stream.final_host, stream.redirect_count):
        assert SIGNED not in str(value) and "Signature" not in str(value)
    bad = f"https://evil.example.net/p?X-Amz-Signature={SIGNED}"
    stream, _ = chain({START: redir(bad)})
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert "evil.example.net" in str(caught.value)
    assert_host_only(caught.value, SIGNED, "Signature", "/p", "sig=")
    assert (stream.final_host, stream.redirect_count) == (None, None)


def test_a_signed_loop_does_not_leak_the_query() -> None:
    a, b = f"https://example.org/a?sig={SIGNED}", f"https://example.org/b?sig={SIGNED}"
    stream, _ = chain({a: redir(b), b: redir(a)}, url=a)
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert_host_only(caught.value, SIGNED, "sig=")


@pytest.mark.parametrize("code", [300, 304, 400, 404, 500, 503])
def test_other_status_codes_are_host_only_errors(code: int) -> None:
    stream, fake = chain({START: (code, None, b"body")})
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert str(caught.value) == f"retrieval failed from host example.org: HTTP status {code}"
    assert_host_only(caught.value, SIGNED, "/start")
    assert all(r.closed for r in fake.responses)


def test_a_redirect_without_location_is_an_http_error() -> None:
    stream, _ = chain({START: (301, None, b"")})
    with pytest.raises(FetchError, match="HTTP status 301"):
        next(stream)


def test_a_successful_status_other_than_200_is_refused() -> None:
    stream, fake = chain({START: (204, None, b"")})
    with pytest.raises(FetchError, match="non-200 status 204"):
        next(stream)
    assert all(r.closed for r in fake.responses)


def test_no_authorization_cookie_or_other_header_and_no_body_is_carried_to_a_hop() -> None:
    policy = RedirectPolicy()
    fake = FakeHttps({START: redir("https://example.org/b", 307), "https://example.org/b": ok()})
    opener = build_opener(policy, https_handler=fake)
    request = urllib.request.Request(
        START,
        data=b"secret-body",
        method="POST",
        headers={"Authorization": "Bearer tok", "Cookie": "a=b", "Proxy-Authorization": "x", "X-Custom": "1"},
    )
    response = opener.open(request, timeout=5)
    response.close()
    first, second = fake.requests
    assert first.get_header("Authorization") == "Bearer tok"
    assert second.get_method() == "GET" and second.data is None
    assert second.header_items() == []
    assert not any(k.lower() in {"authorization", "cookie", "proxy-authorization"} for k, _ in second.header_items())


def test_the_stream_sends_no_header_on_any_request() -> None:
    stream, fake = chain({START: redir("https://example.org/b"), "https://example.org/b": ok()})
    list(stream)
    assert [r.header_items() for r in fake.requests] == [[], []]
    assert all(r.get_method() == "GET" and r.data is None for r in fake.requests)


def test_the_default_opener_is_built_from_the_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net",))
    fake = FakeHttps({START: redir("https://cdn.example.net/f"), "https://cdn.example.net/f": ok(b"ok")})
    real_build = fetch_study.build_opener
    seen: list[RedirectPolicy] = []

    def spy(p: RedirectPolicy) -> urllib.request.OpenerDirector:
        seen.append(p)
        return real_build(p, https_handler=fake)

    monkeypatch.setattr(fetch_study, "build_opener", spy)
    stream = default_fetch(START, policy=policy)
    assert b"".join(stream) == b"ok"
    assert seen == [policy] and (stream.final_host, stream.redirect_count) == ("cdn.example.net", 1)


# ------------------------------------------------------------------ the built opener


def test_the_opener_holds_exactly_the_five_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    """urllib registers a ``ProxyHandler`` only when it has a proxy to apply, so one is set here."""
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    opener = build_opener(RedirectPolicy())
    types = [type(h) for h in opener.handlers]
    assert sorted(t.__name__ for t in types) == sorted(
        ["HTTPSHandler", "ProxyHandler", "_PolicyRedirectHandler", "HTTPDefaultErrorHandler", "HTTPErrorProcessor"]
    )
    for banned in ("FTPHandler", "CacheFTPHandler", "FileHandler", "DataHandler", "HTTPHandler", "UnknownHandler",
                   "HTTPCookieProcessor", "HTTPBasicAuthHandler", "HTTPDigestAuthHandler", "ProxyBasicAuthHandler"):
        assert not any(t.__name__ == banned for t in types)
    assert opener.policy_handler in opener.handlers  # type: ignore[attr-defined]
    assert opener.policy_handler.policy == RedirectPolicy()  # type: ignore[attr-defined]


def test_a_fake_https_handler_replaces_only_the_https_handler() -> None:
    fake = FakeHttps({})
    opener = build_opener(RedirectPolicy(), https_handler=fake)
    # Without an environment proxy urllib does not register the ProxyHandler (it has nothing to apply).
    assert len(opener.handlers) == 4 and fake in opener.handlers
    assert not any(isinstance(h, urllib.request.ProxyHandler) for h in opener.handlers)
    assert not any(isinstance(h, urllib.request.HTTPSHandler) for h in opener.handlers)


def test_environment_proxies_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    opener = build_opener(RedirectPolicy())
    proxies = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert len(proxies) == 1 and proxies[0].proxies["https"] == "http://proxy.invalid:3128"


def test_the_module_imports_no_ssl_socket_or_http_client() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not {"ssl", "socket", "http", "http.client"} & imported
    assert {m for m in imported if m.split(".")[0] == "urllib"} <= {"urllib.request", "urllib.error", "urllib.parse"}
    assert {m for m in imported if m.split(".")[0] == "annotation_autopsy"} == {"annotation_autopsy.ingest.study.urltext"}


def test_the_docstring_says_https_only() -> None:
    doc = fetch_study.__doc__ or ""
    assert "Only ``https`` URLs on port 443" in doc and "https`` and ``http``" not in doc


# ------------------------------------------------------------------ the final URL is checked before the first byte


@pytest.mark.parametrize(
    "final",
    [
        "http://example.org/x",
        "https://127.0.0.1/x",
        "https://evil.example.net/x?sig=SIGSECRET1",
        "https://user:pw@example.org/x",
        "https://example.org:8443/x",
        "ftp://example.org/x",
        "",
        5,
        None,
    ],
)
def test_a_hostile_final_url_is_refused_before_the_first_body_byte(final: Any) -> None:
    response = FakeResponse(b"body")
    response.url = final
    opener = FakeOpener(response)
    stream = default_fetch(URL, opener=opener)
    if final is None:
        response.geturl = lambda: None  # type: ignore[method-assign]
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert response.sizes == [] and response.closed
    assert_host_only(caught.value, "pw", SIGNED, "/x", *SECRETS)
    assert (stream.final_host, stream.redirect_count) == (None, None)


def test_a_geturl_that_raises_is_a_host_only_error() -> None:
    response = FakeResponse(b"body", url=URL)

    def boom() -> str:
        raise RuntimeError("secret123 token")

    response.geturl = boom  # type: ignore[method-assign]
    with pytest.raises(FetchError) as caught:
        next(default_fetch(URL, opener=FakeOpener(response)))
    assert response.sizes == [] and response.closed
    assert_host_only(caught.value, *SECRETS)


def test_an_injected_opener_may_end_on_a_listed_host_only_with_a_policy() -> None:
    final = "https://cdn.example.net/f"
    for policy, allowed in ((RedirectPolicy(), False), (RedirectPolicy(allowed_hosts=("cdn.example.net",)), True)):
        response = FakeResponse(b"body", url=final)
        stream = default_fetch(URL, policy=policy, opener=FakeOpener(response))
        if allowed:
            assert b"".join(stream) == b"body" and stream.final_host == "cdn.example.net"
        else:
            with pytest.raises(FetchError):
                next(stream)
            assert response.sizes == []


# ------------------------------------------------------------------ final_host and redirect_count


def test_attributes_are_empty_before_the_first_read_and_readable_after_close() -> None:
    opener = FakeOpener(FakeResponse(b"abc"), redirect_count=3)
    stream = default_fetch(URL, opener=opener)
    assert (stream.final_host, stream.redirect_count) == (None, None)
    next(stream)
    assert (stream.final_host, stream.redirect_count) == ("example.org", 3)
    stream.close()
    stream.close()
    assert (stream.final_host, stream.redirect_count) == ("example.org", 3)


def test_redirect_count_is_none_when_the_opener_does_not_report_one() -> None:
    stream = default_fetch(URL, opener=FakeOpener(FakeResponse(b"x")))
    next(stream)
    assert stream.redirect_count is None and stream.final_host == "example.org"


def test_the_attributes_never_hold_a_path_or_query() -> None:
    stream = default_fetch(URL, opener=FakeOpener(FakeResponse(b"x")))
    next(stream)
    assert stream.final_host == "example.org"
    assert not any(s in str(v) for s in (*SECRETS, "/data") for v in (stream.final_host, stream.redirect_count))


# ------------------------------------------------------------------ the response is always closed


def test_response_closed_after_success() -> None:
    opener, response = opener_for(b"abcdef")
    list(default_fetch(URL, opener=opener, chunk_size=4))
    assert response.closed


def test_response_closed_after_error_mid_stream() -> None:
    """Changed: the ``OSError`` of a read used to pass through with its text."""
    opener, response = opener_for(b"abcdefgh", fail_after=1)
    stream = default_fetch(URL, opener=opener, chunk_size=4)
    assert next(stream) == b"abcd"
    with pytest.raises(FetchError) as caught:
        next(stream)
    assert str(caught.value) == "retrieval failed from host example.org: OSError"
    assert_host_only(caught.value, "connection reset", "secret123")
    assert response.closed
    assert list(stream) == []


def test_response_closed_when_the_stream_is_closed_early() -> None:
    opener, response = opener_for(b"abcdefgh")
    stream = default_fetch(URL, opener=opener, chunk_size=4)
    next(stream)
    assert not response.closed
    stream.close()
    assert response.closed
    with pytest.raises(StopIteration):
        next(stream)


def test_the_response_of_a_real_chain_is_closed_on_an_early_stop() -> None:
    stream, fake = chain({START: redir("/b"), "https://example.org/b": ok(b"x" * 50)}, chunk_size=5)
    assert next(stream) == b"xxxxx"
    assert fake.responses[-1].closed is False
    stream.close()
    assert all(r.closed for r in fake.responses)


def test_response_closed_when_the_status_or_the_final_url_is_refused() -> None:
    opener, response = opener_for(b"x", status=500)
    with pytest.raises(FetchError):
        next(default_fetch(URL, opener=opener))
    assert response.closed


def test_close_is_idempotent_and_silent_when_the_response_close_raises() -> None:
    response = FakeResponse(b"abc", close_raises=True)
    stream = default_fetch(URL, opener=FakeOpener(response))
    next(stream)
    stream.close()
    stream.close()
    assert response.closed
    unopened = default_fetch(URL, opener=FakeOpener(FakeResponse(b"x")))
    unopened.close()
    unopened.close()
    with pytest.raises(StopIteration):
        next(unopened)


def test_a_response_whose_close_raises_does_not_hide_the_read_error() -> None:
    response = FakeResponse(b"abc", fail_after=0, close_raises=True)
    with pytest.raises(FetchError, match="retrieval failed from host example.org: OSError"):
        next(default_fetch(URL, opener=FakeOpener(response)))


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    body=st.binary(min_size=1, max_size=60),
    chunk_size=st.integers(min_value=1, max_value=8),
    stop_after=st.integers(min_value=0, max_value=10),
    fail=st.booleans(),
)
def test_property_a_stream_closes_its_response_on_every_stop(body: bytes, chunk_size: int, stop_after: int, fail: bool) -> None:
    """**Validates: Requirements 4.19**"""
    response = FakeResponse(body, fail_after=stop_after if fail else None)
    stream = default_fetch(URL, opener=FakeOpener(response), chunk_size=chunk_size)
    try:
        for _ in range(stop_after):
            next(stream)
    except (StopIteration, FetchError):
        pass
    stream.close()
    if response.url is not None:  # the opener was called, so the response was opened
        assert response.closed


# ------------------------------------------------------------------ fetch_text


def test_fetch_text_decodes_utf8() -> None:
    opener, _ = opener_for("héllo\n".encode("utf-8"))
    assert fetch_text(URL, opener=opener) == "héllo\n"


def test_fetch_text_decode_error_is_a_host_only_fetch_error() -> None:
    opener, response = opener_for(b"\xff\xfe\xfa")
    with pytest.raises(FetchError) as caught:
        fetch_text(URL, opener=opener)
    assert str(caught.value) == "retrieval failed from host example.org: cannot decode as 'utf-8'"
    assert_host_only(caught.value, *SECRETS, "/data")
    assert response.closed


def test_fetch_text_unknown_encoding_is_a_fetch_error() -> None:
    opener, _ = opener_for(b"abc")
    with pytest.raises(FetchError):
        fetch_text(URL, opener=opener, encoding="no-such-codec")


def test_fetch_text_size_limit_is_host_only_and_closes_the_stream() -> None:
    opener, response = opener_for(b"x" * 10)
    with pytest.raises(FetchError, match="more than 5 bytes") as caught:
        fetch_text(URL, opener=opener, max_bytes=5)
    assert_host_only(caught.value, *SECRETS, "/data")
    assert response.closed
    opener, _ = opener_for(b"x" * 5)
    assert fetch_text(URL, opener=opener, max_bytes=5) == "x" * 5


def test_fetch_text_closes_the_stream_on_a_read_error() -> None:
    opener, response = opener_for(b"abc", fail_after=0)
    with pytest.raises(FetchError):
        fetch_text(URL, opener=opener)
    assert response.closed


def test_fetch_text_follows_the_policy() -> None:
    policy = RedirectPolicy(allowed_hosts=("cdn.example.net",))
    fake = FakeHttps({START: redir("https://cdn.example.net/f"), "https://cdn.example.net/f": ok(b"listing")})
    assert fetch_text(START, policy=policy, opener=build_opener(policy, https_handler=fake)) == "listing"


def test_fetch_text_default_limit_is_four_mebibytes() -> None:
    assert fetch_study.DEFAULT_MAX_TEXT_BYTES == 4 * 1024 * 1024


# ------------------------------------------------------------------ module properties and the guard


def test_importing_the_module_makes_no_network_call(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location("fetch_study_fresh_copy", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # a dataclass looks its module up by name
    spec.loader.exec_module(module)  # the guard would raise AssertionError on any connection
    assert set(module.__all__) == {
        "FetchError", "FetchStream", "RedirectPolicy", "build_opener", "check_https_url",
        "check_redirect", "default_fetch", "fetch_text", "host_matches",
    }


def test_the_guard_is_active_and_stops_the_real_urlopen(request: pytest.FixtureRequest) -> None:
    assert "no_real_network" in request.fixturenames
    with pytest.raises(AssertionError, match="real network use in a test"):
        urllib.request.urlopen("https://example.invalid/x", timeout=1)
    for call in (
        lambda: socket.create_connection(("example.invalid", 443)),
        lambda: socket.getaddrinfo("example.invalid", 443),
        lambda: socket.gethostbyname("example.invalid"),
        lambda: socket.socket().connect(("127.0.0.1", 9)),
        lambda: socket.socket().connect_ex(("127.0.0.1", 9)),
    ):
        with pytest.raises(AssertionError, match="real network use in a test"):
            call()


def test_default_fetch_with_the_real_opener_is_stopped_by_the_guard() -> None:
    """Changed: the guard's ``AssertionError`` is now a host-only ``FetchError`` naming its type."""
    with pytest.raises(FetchError) as caught:
        list(default_fetch("https://example.invalid/x", timeout=1))
    assert str(caught.value) == "retrieval failed from host example.invalid: AssertionError"
    assert_host_only(caught.value, "real network use")


def test_guard_is_an_autouse_fixture_in_the_study_conftest() -> None:
    text = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    assert "@pytest.fixture(autouse=True)\ndef no_real_network" in text
