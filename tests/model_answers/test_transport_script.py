"""``scripts/model_transport.py`` with its one connection call replaced by a fake. No network, no key, no urllib import here.

The script is imported from ``scripts/`` (``pytest.ini`` puts it on the path). Every test replaces ``_open``, the
only function that opens a connection, so nothing leaves the machine.
"""

from __future__ import annotations

import ast
import io
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

import model_transport
from annotation_autopsy.model_answers.providers.base import HttpRequest, HttpResponse, TransportFailure
from tests.model_answers.provider_support import CANARY_KEY

SCRIPT = Path(model_transport.__file__)
URL = "https://api.example.invalid/v1/answer"


class FakeResponse:
    """What ``_open`` returns on a success: ``status``, ``headers``, ``read`` and ``close``."""

    def __init__(self, status: int = 200, body: bytes = b"{}", headers: dict[str, str] | None = None, read_error: Exception | None = None) -> None:
        self.status = status
        self.headers = Message()
        for name, value in {"Content-Type": "application/json", **(headers or {})}.items():
            self.headers[name] = value
        self._body = body
        self._read_error = read_error
        self.read_sizes: list[int] = []
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if self._read_error is not None:
            raise self._read_error
        return self._body if size < 0 else self._body[:size]

    def close(self) -> None:
        self.closed = True


def _request(**changes: Any) -> HttpRequest:
    fields: dict[str, Any] = {
        "url": URL,
        "body": b'{"q":1}',
        "headers": (("Authorization", f"Bearer {CANARY_KEY}"), ("Content-Type", "application/json")),
        "connect_timeout_s": 5.0,
        "read_timeout_s": 30.0,
        "max_response_bytes": 100,
    }
    return HttpRequest(**{**fields, **changes})


class Recorder:
    """A replacement for ``_open`` that records what it was given and returns or raises a scripted outcome."""

    def __init__(self, outcome: object) -> None:
        self.outcome = outcome
        self.calls: list[tuple[Any, float]] = []

    def __call__(self, request: Any, timeout: float) -> Any:
        self.calls.append((request, timeout))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _install(monkeypatch: pytest.MonkeyPatch, outcome: object) -> Recorder:
    recorder = Recorder(outcome)
    monkeypatch.setattr(model_transport, "_open", recorder)
    return recorder


def _http_error(code: int, body: bytes = b'{"error":{}}', headers: dict[str, str] | None = None) -> Any:
    message = Message()
    for name, value in {"Content-Type": "application/json", **(headers or {})}.items():
        message[name] = value
    return model_transport.HTTPError(URL, code, "status text", message, io.BytesIO(body))


# ---------------------------------------------------------------- success path


def test_a_success_returns_status_lower_case_headers_and_the_bytes_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    response = FakeResponse(200, "ünï".encode(), {"X-Request-Id": "abc"})
    recorder = _install(monkeypatch, response)
    result = model_transport.send(_request())
    assert result.status == 200 and result.body == "ünï".encode()
    assert ("x-request-id", "abc") in result.headers and ("content-type", "application/json") in result.headers
    assert all(name == name.lower() for name, _ in result.headers)
    assert response.closed and len(recorder.calls) == 1


def test_the_request_is_a_post_with_the_body_the_headers_and_the_larger_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _install(monkeypatch, FakeResponse())
    model_transport.send(_request(connect_timeout_s=5.0, read_timeout_s=30.0))
    prepared, timeout = recorder.calls[0]
    assert prepared.full_url == URL and prepared.data == b'{"q":1}' and prepared.get_method() == "POST"
    assert dict(prepared.header_items())["Authorization"] == f"Bearer {CANARY_KEY}"
    assert timeout == 30.0
    model_transport.send(_request(connect_timeout_s=50.0, read_timeout_s=30.0))
    assert recorder.calls[1][1] == 50.0


def test_the_body_is_read_with_one_byte_more_than_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    response = FakeResponse(200, b"x" * 100)
    _install(monkeypatch, response)
    assert len(model_transport.send(_request(max_response_bytes=100)).body) == 100
    assert response.read_sizes == [101]


# ---------------------------------------------------------------- non-success statuses are responses


@pytest.mark.parametrize("code", [301, 302, 400, 401, 429, 500, 529])
def test_an_http_error_status_is_returned_as_a_response(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    _install(monkeypatch, _http_error(code, b'{"error":{"message":"x"}}', {"Retry-After": "7"}))
    result = model_transport.send(_request())
    assert (result.status, result.body) == (code, b'{"error":{"message":"x"}}')
    assert result.header("retry-after") == "7"


def test_an_oversize_error_body_is_a_failure_too(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, _http_error(500, b"e" * 500))
    with pytest.raises(TransportFailure) as caught:
        model_transport.send(_request(max_response_bytes=100))
    assert caught.value.kind == "oversize"


# ---------------------------------------------------------------- failures


@pytest.mark.parametrize(
    ("raised", "kind"),
    [
        (model_transport.URLError(TimeoutError("timed out for " + CANARY_KEY)), "timeout"),
        (model_transport.URLError(ConnectionRefusedError("refused " + URL + CANARY_KEY)), "network"),
        (model_transport.URLError("plain text reason " + CANARY_KEY), "network"),
        (TimeoutError("read timed out " + CANARY_KEY), "timeout"),
        (ConnectionResetError("reset " + CANARY_KEY), "network"),
        (OSError("other " + URL), "network"),
    ],
)
def test_a_connection_failure_becomes_a_transport_failure_with_a_class_name_only(monkeypatch: pytest.MonkeyPatch, raised: BaseException, kind: str) -> None:
    _install(monkeypatch, raised)
    with pytest.raises(TransportFailure) as caught:
        model_transport.send(_request())
    failure = caught.value
    assert failure.kind == kind
    for text in (failure.safe_message, str(failure), repr(failure)):
        assert CANARY_KEY not in text and "example.invalid" not in text
    assert failure.__cause__ is None and failure.__suppress_context__ is True


@pytest.mark.parametrize(("error", "kind"), [(TimeoutError("slow " + CANARY_KEY), "timeout"), (ConnectionResetError("cut " + CANARY_KEY), "network")])
def test_a_failure_while_reading_the_body_is_classified_and_closes_the_response(monkeypatch: pytest.MonkeyPatch, error: Exception, kind: str) -> None:
    response = FakeResponse(read_error=error)
    _install(monkeypatch, response)
    with pytest.raises(TransportFailure) as caught:
        model_transport.send(_request())
    assert caught.value.kind == kind and CANARY_KEY not in caught.value.safe_message
    assert response.closed


# ---------------------------------------------------------------- size bound


def test_a_body_over_the_bound_is_an_oversize_failure_and_nothing_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    response = FakeResponse(200, b"x" * 500)
    _install(monkeypatch, response)
    with pytest.raises(TransportFailure) as caught:
        model_transport.send(_request(max_response_bytes=100))
    assert caught.value.kind == "oversize" and response.closed


def test_an_announced_size_over_the_bound_fails_before_any_byte_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    response = FakeResponse(200, b"{}", {"Content-Length": "101"})
    _install(monkeypatch, response)
    with pytest.raises(TransportFailure) as caught:
        model_transport.send(_request(max_response_bytes=100))
    assert caught.value.kind == "oversize" and response.read_sizes == [] and response.closed


def test_an_announced_size_at_the_bound_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, FakeResponse(200, b"x" * 100, {"Content-Length": "100"}))
    assert len(model_transport.send(_request(max_response_bytes=100)).body) == 100


def test_an_unreadable_content_length_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, FakeResponse(200, b"{}", {"Content-Length": "many"}))
    assert model_transport.send(_request()).body == b"{}"


# ---------------------------------------------------------------- https only, no redirect


@pytest.mark.parametrize("url", ["http://api.example.invalid/x", "file:///etc/passwd", "ftp://host/x", "//host/x", "HTTPS://host/x", ""])
def test_only_lower_case_https_urls_are_sent(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    recorder = _install(monkeypatch, FakeResponse())
    with pytest.raises(ValueError, match="https"):
        model_transport.send(_request(url=url))
    assert recorder.calls == []


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("target", ["https://api.example.invalid/other", "https://elsewhere.invalid/x", "http://elsewhere.invalid/x"])
def test_the_redirect_handler_follows_nothing(code: int, target: str) -> None:
    assert model_transport._NoRedirect().redirect_request(object(), None, code, "Moved", {}, target) is None  # type: ignore[arg-type]


def test_the_opener_has_the_four_fixed_handlers_and_the_proxy_handler_when_a_proxy_is_configured() -> None:
    names = {type(h).__name__ for h in model_transport.build_opener().handlers}
    assert names - {"ProxyHandler"} == {"HTTPDefaultErrorHandler", "HTTPErrorProcessor", "HTTPSHandler", "_NoRedirect"}
    assert {"HTTPHandler", "FileHandler", "FTPHandler", "DataHandler", "HTTPCookieProcessor", "HTTPRedirectHandler"}.isdisjoint(names)

# ---------------------------------------------------------------- the call site and the module's shape


def _tree() -> ast.Module:
    return ast.parse(SCRIPT.read_text(encoding="utf-8"))


def test_the_connection_call_has_no_branching_logic() -> None:
    function = next(n for n in _tree().body if isinstance(n, ast.FunctionDef) and n.name == "_open")
    body = [n for n in function.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert len(body) == 1 and isinstance(body[0], ast.Return)
    assert not [n for n in ast.walk(function) if isinstance(n, ast.If | ast.Try | ast.For | ast.While | ast.IfExp | ast.BoolOp)]


def test_the_module_imports_only_what_it_needs_and_no_low_level_network_module() -> None:
    imported: set[str] = set()
    for node in ast.walk(_tree()):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert imported == {"__future__", "sys", "urllib.error", "urllib.request", "pathlib", "typing", "annotation_autopsy.model_answers.providers.base"}


def test_the_module_never_prints_logs_or_reads_the_environment_or_a_file() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    names = {n.id for n in ast.walk(_tree()) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(_tree()) if isinstance(n, ast.Attribute)}
    assert not {"print", "logging", "environ", "getenv", "write_text", "write_bytes", "read_text", "read_bytes"} & names
    assert "os.environ" not in text and "getenv" not in text

def test_nothing_runs_at_import_time() -> None:
    top_level_calls = [n for n in _tree().body if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)]
    assert top_level_calls == []
