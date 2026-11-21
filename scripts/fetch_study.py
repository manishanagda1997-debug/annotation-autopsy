"""The sole network module of the study pipeline (R4.10, R4.15 to R4.19, R15.2, R15.12).

This is the only study module that imports ``urllib.request``. Library code receives a retrieval
function ``Fetch`` (``url -> Iterable[bytes]``) by injection; the scripts build it from
``default_fetch`` and wrap it with the licence-gated wrapper ``make_gated_fetch`` so that it can
reach the URLs of cleared files only. Nothing here is used without that gate.

Tests never run this module against a real URL: they inject a fake opener or build the real
opener with a fake HTTPS handler. No function here makes a request at import time, and the
module holds no global state (only constants). It imports no ``ssl``, ``socket`` or
``http.client``.

Choices:
- Only ``https`` URLs on port 443 are accepted, with no user information, no control character,
  no lone surrogate and no IP-literal host (the rule is ``urltext.https_url_problem``). There is
  no exception mechanism. Refusal happens when ``default_fetch`` is called, BEFORE any
  connection is opened.
- A redirect is followed only to a host equal to the originally requested host or matching a
  pattern of the ``RedirectPolicy`` (exact host or ``*.suffix`` at a label boundary), at most
  ``max_redirects`` (5) times, with a fresh GET request that carries no header, so no
  Authorization, Cookie or other header is copied. The final response URL is checked again
  before the first body byte is read, also for an injected opener.
- The real opener holds exactly five handlers: HTTPS, ``ProxyHandler`` (environment proxies
  are kept), the policy redirect handler, ``HTTPDefaultErrorHandler`` and ``HTTPErrorProcessor``.
  There is no FTP, file, data, plain-HTTP, unknown-scheme, cookie or authentication handler.
  (urllib itself registers the ``ProxyHandler`` in ``opener.handlers`` only when a proxy is
  configured in the environment; the module always passes it to the opener.)
- Bytes are yielded exactly as received: no decompression, no decoding, no re-encoding (R4.7).
- Every ``FetchError`` text names the host only, never a path, query, fragment or user
  information. ``FetchError.safe_message`` holds that text. A foreign exception from ``open`` or
  ``read`` becomes ``retrieval failed from host H: TypeName``; its own text is never used.
- ``FetchStream.close()`` is idempotent and never raises, and every exit of a stream closes the
  response.
"""

from __future__ import annotations

from collections.abc import Iterator
import contextlib
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
from annotation_autopsy.ingest.study.urltext import (  # noqa: E402
    host_matches,
    https_url_problem,
    safe_host,
    validate_host_pattern,
)

__all__ = [
    "FetchError",
    "FetchStream",
    "RedirectPolicy",
    "build_opener",
    "check_https_url",
    "check_redirect",
    "default_fetch",
    "fetch_text",
    "host_matches",
]

DEFAULT_TIMEOUT_SECONDS: float = 60.0
DEFAULT_CHUNK_SIZE: int = 64 * 1024
DEFAULT_MAX_TEXT_BYTES: int = 4 * 1024 * 1024
DEFAULT_MAX_REDIRECTS: int = 5
REDIRECT_CODES: frozenset[int] = frozenset({301, 302, 303, 307, 308})

_HOPS_ATTRIBUTE = "_annotation_autopsy_hops"
_ORIGIN_ATTRIBUTE = "_annotation_autopsy_origin_host"


class FetchError(OSError):
    """A retrieval was refused or failed. The text names the host only, never a path or query."""

    def __init__(self, safe_message: str) -> None:
        super().__init__(safe_message)
        self.safe_message: str = safe_message


@dataclass(frozen=True)
class RedirectPolicy:
    """Which redirect targets are allowed besides the originally requested host (R4.16, R4.17)."""

    allowed_hosts: tuple[str, ...] = ()
    max_redirects: int = DEFAULT_MAX_REDIRECTS

    def __post_init__(self) -> None:
        patterns = self.allowed_hosts
        if isinstance(patterns, str) or not all(isinstance(p, str) for p in patterns):
            raise ValueError("allowed_hosts must be a sequence of host patterns (text)")
        object.__setattr__(self, "allowed_hosts", tuple(validate_host_pattern(p) for p in patterns))
        if type(self.max_redirects) is not int or self.max_redirects < 0:
            raise ValueError("max_redirects must be a non-negative integer")


DEFAULT_POLICY = RedirectPolicy()


# ------------------------------------------------------------------ pure decisions


def check_https_url(url: str) -> urllib.parse.SplitResult:
    """Return the parsed URL, or raise ``FetchError`` with a host-only reason (R4.15)."""
    if not isinstance(url, str):
        raise FetchError("refused: the URL is not a text value")
    problem = https_url_problem(url)
    if problem is not None:
        raise FetchError(f"refused: {problem}")
    return urllib.parse.urlsplit(url)


def check_redirect(origin_host: str, new_url: str, policy: RedirectPolicy) -> urllib.parse.SplitResult:
    """Return the parsed ``new_url`` when a redirect to it is allowed, else raise ``FetchError``.

    The target must pass the https rule and its host must equal ``origin_host`` (the host of the
    originally requested URL, not of the previous hop) or match a pattern of the policy (R4.16).
    """
    if not isinstance(new_url, str):
        raise FetchError("redirect refused: the URL is not a text value")
    problem = https_url_problem(new_url)
    if problem is not None:
        raise FetchError(f"redirect refused: {problem}")
    split = urllib.parse.urlsplit(new_url)
    host = (split.hostname or "").lower()
    if host == origin_host.lower() or any(host_matches(host, p) for p in policy.allowed_hosts):
        return split
    raise FetchError(
        f"redirect refused: host {safe_host(new_url)} is not the requested host and not on the redirect list"
    )


# ------------------------------------------------------------------ the opener


class _PolicyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Applies the redirect policy; the follow-up request is a fresh GET with no header."""

    def __init__(self, policy: RedirectPolicy) -> None:
        self.policy = policy
        self.count = 0
        self.last_host: str | None = None

    def reset(self) -> None:
        self.count = 0
        self.last_host = None

    def redirect_request(  # type: ignore[override]
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        if code not in REDIRECT_CODES:
            return None
        previous_hops = getattr(req, _HOPS_ATTRIBUTE, None)
        if previous_hops is None:
            previous_hops = 0
            self.reset()
        origin = getattr(req, _ORIGIN_ATTRIBUTE, None) or safe_host(req.full_url)
        hops = previous_hops + 1
        try:
            if hops > self.policy.max_redirects:
                raise FetchError(
                    f"redirect refused: more than {self.policy.max_redirects} redirects (host {safe_host(newurl)})"
                )
            check_redirect(origin, newurl, self.policy)
        except FetchError:
            _close_quietly(fp)
            raise
        new = urllib.request.Request(newurl, method="GET")
        setattr(new, _HOPS_ATTRIBUTE, hops)
        setattr(new, _ORIGIN_ATTRIBUTE, origin)
        self.count = hops
        self.last_host = safe_host(newurl)
        return new


def build_opener(
    policy: RedirectPolicy, *, https_handler: urllib.request.BaseHandler | None = None
) -> urllib.request.OpenerDirector:
    """An opener with exactly five handlers (R4.16). ``https_handler`` exists for tests.

    ``HTTPSHandler()`` is built without a context, so the default verifying context is used.
    The policy redirect handler is reachable as ``opener.policy_handler``.
    """
    opener = urllib.request.OpenerDirector()
    policy_handler = _PolicyRedirectHandler(policy)
    handlers = (
        https_handler if https_handler is not None else urllib.request.HTTPSHandler(),
        urllib.request.ProxyHandler(),
        policy_handler,
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    )
    for handler in handlers:
        opener.add_handler(handler)
    opener.policy_handler = policy_handler  # type: ignore[attr-defined]
    return opener


# ------------------------------------------------------------------ the stream


def _close_quietly(obj: object) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        with contextlib.suppress(Exception):
            close()


def _redirect_count(opener: object) -> int | None:
    handler = getattr(opener, "policy_handler", None)
    count = getattr(handler, "count", None) if handler is not None else getattr(opener, "redirect_count", None)
    return count if type(count) is int else None


class FetchStream:
    """Iterator of the unchanged response bytes. The connection opens on the first ``next()``.

    ``final_host`` (host only) and ``redirect_count`` are set once the response is open and its
    final URL has passed the checks; both stay readable after ``close()``. Every exit closes
    the response.
    """

    def __init__(
        self,
        url: str,
        policy: RedirectPolicy,
        opener: Any | None,
        timeout: float,
        chunk_size: int,
    ) -> None:
        self._url = url
        self._origin_host = (urllib.parse.urlsplit(url).hostname or "").lower()
        self._host = safe_host(url)
        self._policy = policy
        self._opener = opener
        self._timeout = timeout
        self._chunk_size = chunk_size
        self._response: Any | None = None
        self._closed = False
        self.final_host: str | None = None
        self.redirect_count: int | None = None

    def __iter__(self) -> FetchStream:
        return self

    def close(self) -> None:
        """Close the response. Idempotent; never raises."""
        self._closed = True
        response, self._response = self._response, None
        if response is not None:
            _close_quietly(response)

    def __next__(self) -> bytes:
        if self._closed:
            raise StopIteration
        failure: str | None = None
        chunk = b""
        try:
            chunk = self._advance()
        except FetchError:
            self.close()
            raise
        except Exception as exc:  # noqa: BLE001 - every foreign exception becomes a host-only text
            failure = self._failure_text(exc)
        except BaseException:
            self.close()
            raise
        if failure is not None:
            self.close()
            raise FetchError(failure)
        if not chunk:
            self.close()
            raise StopIteration
        return chunk

    def _failure_text(self, exc: Exception) -> str:
        if isinstance(exc, urllib.error.HTTPError):
            detail = f"HTTP status {ascii(exc.code)}"
            _close_quietly(exc)
        else:
            detail = type(exc).__name__
        return f"retrieval failed from host {self._host}: {detail}"

    def _advance(self) -> bytes:
        if self._response is None:
            self._open()
        data = self._response.read(self._chunk_size)  # type: ignore[union-attr]
        if not isinstance(data, (bytes, bytearray)):
            raise FetchError(f"retrieval failed from host {self._host}: the response gave a non-bytes chunk")
        return bytes(data)

    def _open(self) -> None:
        opener = self._opener if self._opener is not None else build_opener(self._policy)
        reset = getattr(getattr(opener, "policy_handler", None), "reset", None)
        if callable(reset):
            reset()
        response = opener.open(self._url, timeout=self._timeout)
        if response is None:
            raise FetchError(f"refused: no handler accepted the URL (host {self._host})")
        self._response = response
        status = getattr(response, "status", None)
        if status != 200:
            raise FetchError(f"retrieval failed from host {self._host}: non-200 status {ascii(status)}")
        final_url = response.geturl()
        check_redirect(self._origin_host, final_url, self._policy)  # also runs the https rule
        self.final_host = safe_host(final_url)
        self.redirect_count = _redirect_count(opener)


def default_fetch(
    url: str,
    *,
    policy: RedirectPolicy = DEFAULT_POLICY,
    opener: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> FetchStream:
    """Return a stream of the response body of ``url`` in chunks of at most ``chunk_size``.

    The URL is checked now (a refusal opens no connection); the connection is opened on the
    first ``next()``. ``opener`` is an object with ``open(url, timeout=...)`` that returns a
    response with ``geturl()``, ``status``, ``read(n)`` and ``close()``; None builds the real
    opener of ``policy``. The injected opener bypasses the per-hop policy, but its final URL is
    checked too.
    """
    if type(chunk_size) is not int or chunk_size < 1:
        raise ValueError("chunk_size must be a positive integer")
    check_https_url(url)
    return FetchStream(url, policy, opener, timeout, chunk_size)


def fetch_text(
    url: str,
    *,
    policy: RedirectPolicy = DEFAULT_POLICY,
    opener: Any | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    encoding: str = "utf-8",
    max_bytes: int = DEFAULT_MAX_TEXT_BYTES,
) -> str:
    """Read a small listing or checksum file and decode it strictly. The stream is always closed."""
    stream = default_fetch(url, policy=policy, opener=opener, timeout=timeout)
    host = safe_host(url)
    data = bytearray()
    too_long = False
    try:
        for chunk in stream:
            data += chunk
            if len(data) > max_bytes:
                too_long = True
                break
    finally:
        stream.close()
    if too_long:
        raise FetchError(f"retrieval failed from host {host}: more than {max_bytes} bytes")
    failure: str | None = None
    text = ""
    try:
        text = bytes(data).decode(encoding, errors="strict")
    except (UnicodeError, LookupError):
        failure = f"retrieval failed from host {host}: cannot decode as {ascii(encoding)}"
    if failure is not None:
        raise FetchError(failure)
    return text
