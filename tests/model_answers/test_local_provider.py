"""The local provider of task 8.6 (Requirement 13, Requirement 3 criterion 9). Fake transport only.

No download, no live endpoint, no real model and no ``--live`` run against a server: every request goes to a
``FakeTransport``, the connection calls of ``scripts/model_transport.py`` are replaced by recorders, and the
environment given to the run script fails the test on any access.
"""

from __future__ import annotations

import ast
import csv
import io
import json
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import model_transport
import run_model_answers
from annotation_autopsy.model_answers import gates
from annotation_autopsy.model_answers import local_model as lm
from annotation_autopsy.model_answers import provider_terms as pt
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.budget import Ledger
from annotation_autopsy.model_answers.config import LOCAL_PROVIDER, Plan, ProviderEntry, Settings
from annotation_autopsy.model_answers.gates import APPROVALS_DIR, LEDGER_PATH
from annotation_autopsy.model_answers.providers import ollama_rest
from annotation_autopsy.model_answers.providers.attempt import run_attempt
from annotation_autopsy.model_answers.providers.base import (
    LOCAL_ENDPOINT,
    CallSpec,
    ErrorClass,
    HttpRequest,
    HttpResponse,
    ProviderError,
)
from annotation_autopsy.model_answers.providers.fake import FakeTransport, http_error
from annotation_autopsy.model_answers.providers.registry import default_registry
from annotation_autopsy.model_answers.records import read_records
from annotation_autopsy.model_answers.schemas import json_schema
from tests.model_answers import local_support as ls
from tests.model_answers import run_support as rs
from tests.model_answers.provider_support import make_call, make_settings

EXTERNAL = ("anthropic", "google", "groq", "openai")


@pytest.fixture(autouse=True)
def _no_real_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise AssertionError("the real transport must never be loaded in a test")

    monkeypatch.setattr(run_model_answers, "_real_transport", fail)


def local_call(**changes: Any) -> CallSpec:
    return make_call("emotion_labels", model_id=ls.MODEL, num_ctx=ls.NUM_CTX, **changes)


def body_of(request: HttpRequest) -> dict[str, Any]:
    return json.loads(request.body.decode("utf-8"))


def local_records(root: Path) -> list[dict[str, Any]]:
    return read_records(root / ls.RECORDS)


# ---------------------------------------------------------------- the fixed endpoint


def test_the_endpoint_is_one_constant_with_the_exact_text() -> None:
    assert LOCAL_ENDPOINT == "http://127.0.0.1:11434/api/chat" == ollama_rest.ENDPOINT


def test_no_setting_plan_field_or_option_can_change_the_endpoint() -> None:
    words = ("url", "endpoint", "host", "port", "address", "base")
    for model in (Settings, Plan):
        assert [name for name in model.model_fields if any(w in name.lower() for w in words)] == []
    options = [opt for action in run_model_answers._parser()._actions for opt in action.option_strings]
    assert [opt for opt in options if any(w in opt for w in words)] == []


def test_the_adapter_reads_no_environment_and_no_file() -> None:
    names = {n.id for n in ast.walk(ast.parse(Path(ollama_rest.__file__).read_text(encoding="utf-8"))) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(ast.parse(Path(ollama_rest.__file__).read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
    assert not {"os", "environ", "getenv", "open", "read_text", "read_bytes", "read_key"} & names


def test_plain_http_text_exists_only_as_the_endpoint_constant() -> None:
    starts: list[str] = []
    for folder in ("src", "scripts"):
        for path in (REPO_ROOT / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if any(isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("http://") for n in ast.walk(tree)):
                starts.append(path.relative_to(REPO_ROOT).as_posix())
    assert starts == ["src/annotation_autopsy/model_answers/providers/base.py"]


def test_only_the_transport_script_builds_a_plain_http_handler() -> None:
    users = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for folder in ("src", "scripts")
        for p in (REPO_ROOT / folder).rglob("*.py")
        if "HTTPHandler" in {n.attr for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
    )
    assert users == ["scripts/model_transport.py"]


# ---------------------------------------------------------------- the adapter: constructed /api/chat bodies


def test_the_chat_body_has_exactly_the_fields_of_the_api() -> None:
    call = local_call(temperature=0.0)
    built = ollama_rest.OllamaAdapter().build_request(call, "")
    body = body_of(built.http)
    assert built.http.url == LOCAL_ENDPOINT and built.http.method == "POST"
    assert set(body) == {"model", "messages", "format", "stream", "options"}
    assert body["model"] == ls.MODEL and body["stream"] is False
    assert body["format"] == json_schema("emotion_labels")
    assert body["messages"] == [{"role": "system", "content": call.system}, {"role": "user", "content": call.user}]
    assert body["options"] == {"num_ctx": ls.NUM_CTX, "temperature": 0.0, "num_predict": call.settings.max_output_tokens}
    assert built.api_version == "api/chat" and built.omitted_settings == () and built.schema_keywords_removed == ()


def test_the_temperature_of_the_settings_is_sent() -> None:
    body = body_of(ollama_rest.OllamaAdapter().build_request(local_call(temperature=0.7), "").http)
    assert body["options"]["temperature"] == 0.7


def test_the_request_has_no_authorization_header_and_the_limits_of_the_settings() -> None:
    http = ollama_rest.OllamaAdapter().build_request(local_call(), "").http
    assert {name.lower() for name, _ in http.headers} == {"content-type", "accept"}
    assert (http.connect_timeout_s, http.read_timeout_s) == (10.0, 60.0)


def test_a_key_value_is_refused_before_anything_is_built() -> None:
    with pytest.raises(ProviderError) as caught:
        ollama_rest.OllamaAdapter().build_request(local_call(), "some-value")
    assert caught.value.request_sent is False and caught.value.error_class is ErrorClass.BAD_REQUEST


def test_num_ctx_is_required_in_the_settings() -> None:
    call = make_call("emotion_labels", model_id=ls.MODEL)
    with pytest.raises(ProviderError) as caught:
        ollama_rest.OllamaAdapter().build_request(call, "")
    assert caught.value.request_sent is False and "num_ctx" in caught.value.safe_message


@pytest.mark.parametrize("model_id", ["llama3.2:3b", "library/llama3.2:3b", "m_1-x.y"])
def test_a_model_tag_with_a_colon_is_accepted(model_id: str) -> None:
    body = body_of(ollama_rest.OllamaAdapter().build_request(make_call("emotion_labels", model_id=model_id, num_ctx=ls.NUM_CTX), "").http)
    assert body["model"] == model_id


@pytest.mark.parametrize("model_id", ["", "bad id", "x\ny", "-x", "a;b", "a" * 200])
def test_a_model_tag_with_other_characters_is_refused(model_id: str) -> None:
    with pytest.raises(ProviderError):
        ollama_rest.OllamaAdapter().build_request(make_call("emotion_labels", model_id=model_id, num_ctx=ls.NUM_CTX), "")


# ---------------------------------------------------------------- the adapter: responses


def test_usage_comes_from_the_two_counts_and_the_duration_is_read() -> None:
    transport = FakeTransport([ls.chat_response(rs.EMOTION_ANSWER, prompt_eval_count=321, eval_count=45, total_duration=2_500_000_000)])
    result = run_attempt(ollama_rest.OllamaAdapter(), transport, local_call(), "")
    assert result.outcome == "answered" and result.billing == "known" and result.request_sent
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.reasoning_tokens) == (321, 45, None)
    assert result.processing_ms == 2500 and result.finish_reason == "stop" and result.returned_model_id == ls.MODEL
    assert json.loads(result.answer_text or "") == rs.EMOTION_ANSWER
    assert transport.requests[0].url == LOCAL_ENDPOINT


def test_a_missing_count_is_a_missing_value_and_never_a_guess() -> None:
    transport = FakeTransport([ls.chat_response(rs.EMOTION_ANSWER, prompt_eval_count=None, total_duration=None)])
    result = run_attempt(ollama_rest.OllamaAdapter(), transport, local_call(), "")
    assert result.usage.input_tokens is None and result.usage.output_tokens == 30 and result.usage_missing
    assert result.processing_ms is None


@pytest.mark.parametrize("field", ["prompt_eval_count", "eval_count", "total_duration"])
@pytest.mark.parametrize("value", [-1, 1.5, "7", True])
def test_a_count_that_is_not_a_whole_number_is_malformed(field: str, value: object) -> None:
    body = json.loads(ls.chat_response(rs.EMOTION_ANSWER).body)
    body[field] = value
    response = HttpResponse(200, (("content-type", "application/json"),), json.dumps(body).encode())
    result = run_attempt(ollama_rest.OllamaAdapter(), FakeTransport([response]), local_call(), "")
    assert result.outcome == "error" and result.error_class is ErrorClass.MALFORMED


def test_a_response_that_is_not_done_or_has_no_text_is_malformed() -> None:
    for response in (ls.chat_response(rs.EMOTION_ANSWER, done=False), ls.chat_response("")):
        result = run_attempt(ollama_rest.OllamaAdapter(), FakeTransport([response]), local_call(), "")
        assert result.error_class is ErrorClass.MALFORMED


@pytest.mark.parametrize(("status", "expected"), [(400, ErrorClass.BAD_REQUEST), (404, ErrorClass.BAD_REQUEST), (500, ErrorClass.SERVER), (503, ErrorClass.SERVER)])
def test_an_error_status_is_classified_and_the_error_text_is_kept(status: int, expected: ErrorClass) -> None:
    body = json.dumps({"error": "model not found"}).encode()
    response = HttpResponse(status, (("content-type", "application/json"),), body)
    result = run_attempt(ollama_rest.OllamaAdapter(), FakeTransport([response]), local_call(), "")
    assert result.error_class is expected and "model not found" in result.safe_message


def test_no_status_of_the_local_endpoint_means_an_exhausted_quota() -> None:
    result = run_attempt(ollama_rest.OllamaAdapter(), FakeTransport([http_error(429, quota=True)]), local_call(), "")
    assert result.error_class is ErrorClass.RATE_LIMIT


# ---------------------------------------------------------------- the num_ctx oversize refusal


def test_a_request_that_exactly_fits_num_ctx_is_built_and_one_more_token_is_refused() -> None:
    total = ollama_rest.estimated_total_tokens(local_call())
    fits = make_call("emotion_labels", model_id=ls.MODEL, num_ctx=total)
    assert body_of(ollama_rest.OllamaAdapter().build_request(fits, "").http)["options"]["num_ctx"] == total
    too_small = make_call("emotion_labels", model_id=ls.MODEL, num_ctx=total - 1)
    with pytest.raises(ProviderError) as caught:
        ollama_rest.OllamaAdapter().build_request(too_small, "")
    assert caught.value.error_class is ErrorClass.OVERSIZE and caught.value.request_sent is False
    assert "not sent" in caught.value.safe_message and "not cut" in caught.value.safe_message


def test_an_oversized_request_is_never_sent_and_never_truncated() -> None:
    call = make_call("emotion_labels", model_id=ls.MODEL, num_ctx=300)
    transport = FakeTransport()
    result = run_attempt(ollama_rest.OllamaAdapter(), transport, call, "")
    assert transport.requests == []
    assert result.outcome == "error" and result.error_class is ErrorClass.OVERSIZE
    assert result.request_sent is False and result.billing == "not_sent"


def test_a_request_that_fits_carries_the_whole_text_to_the_end() -> None:
    tail = "END-OF-THE-USER-TEXT"
    call = CallSpec("emotion_labels", ls.MODEL, "system text", "user text " * 50 + tail, json_schema("emotion_labels"), make_settings(num_ctx=ls.NUM_CTX))
    body = body_of(ollama_rest.OllamaAdapter().build_request(call, "").http)
    assert body["messages"][1]["content"].endswith(tail)


# ---------------------------------------------------------------- the registry and the identity


def test_the_registry_holds_the_local_adapter_under_its_own_name() -> None:
    registry = default_registry()
    adapter = registry.get(LOCAL_PROVIDER)
    assert adapter.name == LOCAL_PROVIDER == "ollama_local" and getattr(adapter, "local", False) is True
    assert LOCAL_PROVIDER not in EXTERNAL
    assert [getattr(registry.get(n), "local", False) for n in EXTERNAL] == [False, False, False, False]


def test_the_local_provider_has_no_entry_in_providers_json_and_cannot_be_given_one() -> None:
    document = json.loads((REPO_ROOT / "data/model_answers/providers.json").read_text(encoding="utf-8"))
    assert sorted(e["provider"] for e in document["providers"]) == list(EXTERNAL)
    with pytest.raises(ValidationError):
        ProviderEntry(provider="ollama_local", key_env="SOME_VARIABLE")


# ---------------------------------------------------------------- the transport: the one permitted endpoint


def _request(url: str = LOCAL_ENDPOINT, headers: tuple[tuple[str, str], ...] = (("Content-Type", "application/json"),)) -> HttpRequest:
    return HttpRequest(url, b'{"q":1}', headers, 5.0, 30.0, 1000)


class Reply:
    """A scripted success of a connection call: ``status``, ``headers``, ``read`` and ``close``."""

    def __init__(self, body: bytes = b"{}") -> None:
        self.status = 200
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]

    def close(self) -> None:
        return None


class Recorder:
    def __init__(self, outcome: object = None) -> None:
        self.outcome = outcome
        self.calls: list[tuple[Any, float]] = []

    def __call__(self, request: Any, timeout: float) -> Any:
        self.calls.append((request, timeout))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def _install(monkeypatch: pytest.MonkeyPatch, outcome: object) -> tuple[Recorder, Recorder]:
    local, secure = Recorder(outcome), Recorder(AssertionError("the https connection call must not be used"))
    monkeypatch.setattr(model_transport, "_open_local", local)
    monkeypatch.setattr(model_transport, "_open", secure)
    return local, secure


def test_the_exact_endpoint_is_accepted_over_plain_http(monkeypatch: pytest.MonkeyPatch) -> None:
    local, secure = _install(monkeypatch, Reply(b'{"done":true}'))
    result = model_transport.send(_request())
    assert result.status == 200 and result.body == b'{"done":true}'
    prepared, timeout = local.calls[0]
    assert prepared.full_url == "http://127.0.0.1:11434/api/chat" and prepared.get_method() == "POST" and timeout == 30.0
    assert len(local.calls) == 1 and secure.calls == []


REFUSED_URLS = {
    "localhost": "http://localhost:11434/api/chat",
    "all interfaces": "http://0.0.0.0:11434/api/chat",
    "another loopback address": "http://127.0.0.2:11434/api/chat",
    "a trailing dot in the address": "http://127.0.0.1.:11434/api/chat",
    "ipv6 loopback": "http://[::1]:11434/api/chat",
    "another port": "http://127.0.0.1:11435/api/chat",
    "no port": "http://127.0.0.1/api/chat",
    "another path": "http://127.0.0.1:11434/api/generate",
    "a longer path": "http://127.0.0.1:11434/api/chat/extra",
    "a trailing slash": "http://127.0.0.1:11434/api/chat/",
    "the root path": "http://127.0.0.1:11434/",
    "a dot segment": "http://127.0.0.1:11434/api/../api/chat",
    "an external host": "http://example.invalid/api/chat",
    "an external address": "http://93.184.216.34:11434/api/chat",
    "user credentials": "http://user:secret@127.0.0.1:11434/api/chat",
    "a user name only": "http://user@127.0.0.1:11434/api/chat",
    "a query string": "http://127.0.0.1:11434/api/chat?x=1",
    "an empty query string": "http://127.0.0.1:11434/api/chat?",
    "a fragment": "http://127.0.0.1:11434/api/chat#part",
    "upper case scheme": "HTTP://127.0.0.1:11434/api/chat",
    "a leading space": " http://127.0.0.1:11434/api/chat",
    "a trailing space": "http://127.0.0.1:11434/api/chat ",
    "another scheme": "ftp://127.0.0.1:11434/api/chat",
    "a file": "file:///api/chat",
    "no scheme": "127.0.0.1:11434/api/chat",
    "empty": "",
}


@pytest.mark.parametrize("url", REFUSED_URLS.values(), ids=REFUSED_URLS.keys())
def test_every_other_plain_http_or_local_url_form_is_refused_before_any_connection(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    local, secure = _install(monkeypatch, Reply())
    with pytest.raises(ValueError, match="https"):
        model_transport.send(_request(url))
    assert local.calls == [] and secure.calls == []


@pytest.mark.parametrize("header", ["Authorization", "authorization", "AUTHORIZATION"])
def test_a_request_to_the_local_endpoint_may_not_carry_an_authorization_header(monkeypatch: pytest.MonkeyPatch, header: str) -> None:
    local, secure = _install(monkeypatch, Reply())
    with pytest.raises(ValueError, match="authorization"):
        model_transport.send(_request(headers=((header, "x"),)))
    assert local.calls == [] and secure.calls == []


def test_https_urls_still_use_the_https_connection_call_and_the_old_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    secure, local = Recorder(Reply()), Recorder(AssertionError("the local connection call must not be used"))
    monkeypatch.setattr(model_transport, "_open", secure)
    monkeypatch.setattr(model_transport, "_open_local", local)
    assert model_transport.send(_request("https://api.example.invalid/v1/x")).status == 200
    assert len(secure.calls) == 1 and local.calls == []


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_from_the_local_endpoint_is_not_followed_and_ends_the_attempt(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    headers = Message()
    headers["Location"] = "http://127.0.0.1:11434/elsewhere"
    redirect = model_transport.HTTPError(LOCAL_ENDPOINT, code, "Moved", headers, io.BytesIO(b""))
    local, secure = _install(monkeypatch, redirect)
    result = run_attempt(ollama_rest.OllamaAdapter(), model_transport.send, local_call(), "")
    assert len(local.calls) == 1 and secure.calls == []
    assert result.outcome == "error" and result.http_status == code and result.error_class is ErrorClass.BAD_REQUEST


@pytest.mark.parametrize("target", [LOCAL_ENDPOINT, "http://127.0.0.1:11434/other", "https://elsewhere.invalid/x", "http://elsewhere.invalid/x"])
def test_the_redirect_handler_of_the_local_opener_follows_nothing(target: str) -> None:
    handlers = [h for h in model_transport.build_local_opener().handlers if type(h).__name__ == "_NoRedirect"]
    assert len(handlers) == 1
    assert handlers[0].redirect_request(object(), None, 307, "Moved", {}, target) is None


def test_the_local_opener_has_the_fixed_handlers_no_https_handler_and_no_proxy_handler() -> None:
    # The empty ProxyHandler has no ``*_open`` method, so the opener does not keep it: no proxy can act.
    names = sorted(type(h).__name__ for h in model_transport.build_local_opener().handlers)
    assert names == ["HTTPDefaultErrorHandler", "HTTPErrorProcessor", "HTTPHandler", "_NoRedirect"]


@pytest.mark.parametrize("variable", ["http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY", "no_proxy"])
def test_proxy_settings_of_the_environment_are_ignored_for_the_local_endpoint(monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv(variable, "http://proxy.invalid:3128")
    local = [h for h in model_transport.build_local_opener().handlers if type(h).__name__ == "ProxyHandler"]
    assert local == []
    if variable.lower() != "no_proxy":  # the external opener does read it, which shows the variable was visible
        external = [h for h in model_transport.build_opener().handlers if type(h).__name__ == "ProxyHandler"]
        assert external[0].proxies  # type: ignore[attr-defined]


def test_the_local_connection_call_has_no_branching_logic() -> None:
    tree = ast.parse(Path(model_transport.__file__).read_text(encoding="utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_open_local")
    body = [n for n in function.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert len(body) == 1 and isinstance(body[0], ast.Return)
    assert not [n for n in ast.walk(function) if isinstance(n, ast.If | ast.Try | ast.For | ast.While | ast.IfExp | ast.BoolOp)]


# ---------------------------------------------------------------- local_model.json


def _local_root(tmp_path: Path, approved: dict[str, Any] | None = None, **changes: Any) -> Path:
    ls.write_local_model(tmp_path, **changes)
    ls.write_approved(tmp_path, **(approved or {}))
    return tmp_path


def test_a_complete_record_for_today_is_allowed(tmp_path: Path) -> None:
    assert lm.local_model_reasons(_local_root(tmp_path), ls.MODEL, ls.TODAY) == []
    lm.require_local_model(tmp_path, ls.MODEL, ls.TODAY)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    assert lm.local_model_reasons(tmp_path, ls.MODEL, ls.TODAY) == ["local_model.json is missing", "local_model_approved.json is missing"]
    ls.write_approved(tmp_path)
    assert lm.local_model_reasons(tmp_path, ls.MODEL, ls.TODAY) == ["local_model.json is missing"]
    (tmp_path / lm.LOCAL_APPROVED_PATH).unlink()
    ls.write_local_model(tmp_path)
    assert lm.local_model_reasons(tmp_path, ls.MODEL, ls.TODAY) == ["local_model_approved.json is missing"]
    with pytest.raises(lm.LocalModelRefused):
        lm.require_local_model(tmp_path, ls.MODEL, ls.TODAY)


@pytest.mark.parametrize("content", ["not json", "[]", '{"extra": 1}', '{"num_ctx": "big"}'])
def test_an_unreadable_or_invalid_file_is_refused(tmp_path: Path, content: str) -> None:
    ls.write_approved(tmp_path)
    (tmp_path / lm.LOCAL_MODEL_PATH).write_text(content, encoding="utf-8")
    assert lm.local_model_reasons(tmp_path, ls.MODEL, ls.TODAY) == ["local_model.json cannot be read"]
    ls.write_local_model(tmp_path)
    (tmp_path / lm.LOCAL_APPROVED_PATH).write_text(content, encoding="utf-8")
    assert lm.local_model_reasons(tmp_path, ls.MODEL, ls.TODAY) == ["local_model_approved.json cannot be read"]


def _session(**changes: str) -> dict[str, Any]:
    return {"session": {**ls.local_model_document()["session"], **changes}}


SESSION_FAILURES: dict[str, dict[str, Any]] = {
    "yesterday": _session(recorded_on="2026-11-26"),
    "tomorrow": _session(recorded_on="2026-11-28"),
    "no date": _session(recorded_on=""),
    "a date in other words": _session(recorded_on="27 November 2026"),
    "no log line": _session(cloud_disabled_log_line=""),
    "cloud enabled": _session(cloud_disabled_log_line="msg=Ollama cloud disabled: false"),
    "other log text": _session(cloud_disabled_log_line="server started"),
    "no address": _session(listening_address=""),
    "all interfaces": _session(listening_address="0.0.0.0:11434"),
    "localhost": _session(listening_address="localhost:11434"),
    "another port": _session(listening_address="127.0.0.1:11435"),
    "a longer port": _session(listening_address="127.0.0.1:114340"),
    "another loopback address": _session(listening_address="127.0.0.2:11434"),
    "a longer address": _session(listening_address="1127.0.0.1:11434"),
}


@pytest.mark.parametrize("changes", SESSION_FAILURES.values(), ids=SESSION_FAILURES.keys())
def test_a_session_that_is_stale_or_lacks_the_log_line_or_the_binding_is_refused(tmp_path: Path, changes: dict[str, Any]) -> None:
    assert lm.local_model_reasons(_local_root(tmp_path, **changes), ls.MODEL, ls.TODAY) != []


def test_the_log_line_may_carry_a_time_stamp_and_the_address_may_carry_text(tmp_path: Path) -> None:
    changes = _session(listening_address="Listening on 127.0.0.1:11434 (version 0.0.0)")
    assert lm.local_model_reasons(_local_root(tmp_path, **changes), ls.MODEL, ls.TODAY) == []


def test_a_wrong_digest_is_refused(tmp_path: Path) -> None:
    reasons = lm.local_model_reasons(_local_root(tmp_path, digest=ls.DIGEST[:-1] + "2"), ls.MODEL, ls.TODAY)
    assert any("digest" in r for r in reasons)


def test_a_wrong_tag_in_the_record_or_in_the_run_is_refused(tmp_path: Path) -> None:
    assert any("tag" in r for r in lm.local_model_reasons(_local_root(tmp_path, model_tag="llama3.2:1b"), ls.MODEL, ls.TODAY))
    assert any("tag" in r for r in lm.local_model_reasons(_local_root(tmp_path), "llama3.2:1b", ls.TODAY))


APPROVED_INCOMPLETE = [
    {"model_tag": ""},
    {"digest": ""},
    {"model_tag": " ", "digest": " "},
    {"documented_context_tokens": None},
    {"documented_context_tokens": 0},
]


@pytest.mark.parametrize("approved", APPROVED_INCOMPLETE)
def test_an_approved_model_record_without_a_tag_a_digest_or_a_context_length_is_refused(tmp_path: Path, approved: dict[str, Any]) -> None:
    reasons = lm.local_model_reasons(_local_root(tmp_path, approved), ls.MODEL, ls.TODAY)
    assert any("approved model record" in r for r in reasons)


def test_a_session_digest_or_tag_that_differs_from_the_approved_file_is_refused(tmp_path: Path) -> None:
    assert any("digest" in r for r in lm.local_model_reasons(_local_root(tmp_path, {"digest": ls.DIGEST[:-1] + "9"}), ls.MODEL, ls.TODAY))
    assert any("recorded model tag" in r for r in lm.local_model_reasons(_local_root(tmp_path, {"model_tag": "llama3.2:1b"}), "llama3.2:1b", ls.TODAY))


def test_the_approved_file_no_longer_lives_in_the_session_record() -> None:
    assert "approved_model" not in lm.LocalModelRecord.model_fields
    assert lm.LOCAL_APPROVED_PATH == "data/model_answers/local_model_approved.json" == gates.LOCAL_APPROVED_PATH


def test_num_ctx_equal_to_the_session_and_within_the_documented_length_is_allowed(tmp_path: Path) -> None:
    root = _local_root(tmp_path)
    assert lm.num_ctx_reasons(root, ls.NUM_CTX) == []
    ls.write_local_model(root, num_ctx=ls.DOCUMENTED_CONTEXT)
    assert lm.num_ctx_reasons(root, ls.DOCUMENTED_CONTEXT) == []


def test_num_ctx_above_the_documented_context_length_is_refused(tmp_path: Path) -> None:
    root = _local_root(tmp_path)
    ls.write_local_model(root, num_ctx=ls.DOCUMENTED_CONTEXT + 1)
    reasons = lm.num_ctx_reasons(root, ls.DOCUMENTED_CONTEXT + 1)
    assert any("documented context length" in r for r in reasons)


def test_num_ctx_that_differs_from_the_session_record_is_refused(tmp_path: Path) -> None:
    root = _local_root(tmp_path)
    assert any("differs from the num_ctx of the session record" in r for r in lm.num_ctx_reasons(root, ls.NUM_CTX + 1))
    ls.write_local_model(root, num_ctx=None)
    assert lm.num_ctx_reasons(root, ls.NUM_CTX) != []


def test_a_missing_plan_num_ctx_is_refused(tmp_path: Path) -> None:
    assert lm.num_ctx_reasons(_local_root(tmp_path), None) == ["the plan has no num_ctx"]


def test_the_committed_records_are_valid_and_describe_the_approved_model() -> None:
    raw = (REPO_ROOT / lm.LOCAL_MODEL_PATH).read_bytes()
    approved_raw = (REPO_ROOT / lm.LOCAL_APPROVED_PATH).read_bytes()
    for data in (raw, approved_raw):
        assert not data.startswith(b"\xef\xbb\xbf") and data.endswith(b"\n") and b"\r" not in data
    record = lm.load_local_model(REPO_ROOT / lm.LOCAL_MODEL_PATH)
    approved = lm.load_approved_model(REPO_ROOT / lm.LOCAL_APPROVED_PATH)
    assert raw.decode("utf-8") == lm.template_text(record)
    assert approved_raw.decode("utf-8") == lm.template_text(approved)
    assert approved.model_tag == "qwen2.5:7b"
    assert len(approved.digest) == 64 and all(c in "0123456789abcdef" for c in approved.digest)
    assert approved.documented_context_tokens and approved.parameter_size and approved.quantisation
    model = (record.model_tag, record.digest, record.parameter_size, record.quantisation)
    assert model == (approved.model_tag, approved.digest, approved.parameter_size, approved.quantisation)
    assert record.num_ctx in (None, json.loads((REPO_ROOT / "data/model_answers/plan_limits.json").read_text(encoding="utf-8"))["num_ctx"]["chosen_num_ctx"])
    assert lm.local_model_reasons(REPO_ROOT, approved.model_tag, "2000-01-02") != []  # a session record is valid on its own date only


# ---------------------------------------------------------------- local dataset_use.json records


def _records(tmp_path: Path, edit: Callable[[dict[str, Any]], None] | None = None, dataset: str = "goemotions") -> list[str]:
    record = ls.local_use_record(dataset)
    if edit:
        edit(record)
    path = tmp_path / "use.json"
    rs.write_json(path, {"version": "1", "records": [record]})
    return pt.local_dataset_use_reasons(pt.load_dataset_use(path), dataset)


def test_the_committed_file_holds_four_approved_local_records() -> None:
    use = pt.load_dataset_use(REPO_ROOT / pt.DATASET_USE_PATH)
    local = [r for r in use.records if r.provider == LOCAL_PROVIDER]
    assert [(r.dataset_id, r.provider) for r in local] == list(pt.LOCAL_COMBINATIONS) and len(local) == 4
    for record in local:
        assert (record.decision, record.decided_on) == ("approved", "2026-11-27")
        assert pt.local_dataset_use_reasons(use, record.dataset_id) == []
        assert pt.LOCAL_BASIS_TEXT in record.legal_basis.evidence
    assert len([r for r in use.records if r.provider != LOCAL_PROVIDER]) == 16


def test_the_four_local_records_are_approved_under_the_recorded_gate_m2() -> None:
    for dataset_id, _ in pt.LOCAL_COMBINATIONS:
        assert pt.local_refusal_reasons(dataset_id, REPO_ROOT) == []


def test_a_local_approval_still_needs_the_same_day_session_record() -> None:
    assert lm.local_model_reasons(REPO_ROOT, "qwen2.5:7b", "2000-01-02") != []


def test_the_sixteen_external_combinations_hold_no_local_provider() -> None:
    assert len(pt.COMBINATIONS) == 16 and all(p != LOCAL_PROVIDER for _, p in pt.COMBINATIONS)
    assert pt.refusal_reasons("goemotions", LOCAL_PROVIDER, REPO_ROOT)[0].endswith("is not one of the sixteen combinations")


@pytest.mark.parametrize("dataset", pt.DATASET_IDS)
def test_a_complete_approved_local_record_has_no_refusal_reason(tmp_path: Path, dataset: str) -> None:
    assert _records(tmp_path, dataset=dataset) == []


def test_the_dataset_text_note_is_needed_only_for_the_two_datasets_that_name_one(tmp_path: Path) -> None:
    def drop(record: dict[str, Any]) -> None:
        record["local_processing"]["dataset_text_note"] = {"value": "", "evidence": "", "source": "", "checked_on": ""}

    assert _records(tmp_path, drop, "dices350") == [] and _records(tmp_path, drop, "privacyalign") == []
    assert _records(tmp_path, drop, "goemotions") != [] and _records(tmp_path, drop, "measuring_hate_speech") != []


def _empty(name: str) -> Callable[[dict[str, Any]], None]:
    return lambda record: record["local_processing"].__setitem__(name, {"value": "", "evidence": "", "source": "", "checked_on": ""})


def _no(name: str) -> Callable[[dict[str, Any]], None]:
    return lambda record: record["local_processing"][name].__setitem__("value", "no")


LOCAL_RECORD_FAILURES: dict[str, Callable[[dict[str, Any]], None]] = {
    "no statements": lambda r: r.__setitem__("local_processing", None),
    "public release is no": lambda r: r["text_publicly_released"].__setitem__("value", "no"),
    "public release is empty": lambda r: r.__setitem__("text_publicly_released", {"value": "", "evidence": "", "source": "", "checked_on": ""}),
    "basis names no section": lambda r: r["legal_basis"].__setitem__("evidence", "fair dealing for research"),
    "basis is empty": lambda r: r.__setitem__("legal_basis", {"value": "", "evidence": "", "source": "", "checked_on": ""}),
    "rights are empty": lambda r: r.__setitem__("unresolved_rights", {"issues": [], "material": "", "evidence": "", "source": "", "checked_on": ""}),
    "refused": lambda r: r.__setitem__("decision", "refused"),
    "empty decision": lambda r: r.__setitem__("decision", ""),
    "no decision date": lambda r: r.__setitem__("decided_on", ""),
    "text called anonymised": lambda r: r["local_processing"]["text_field_only"].__setitem__("evidence", "the text is anonymised"),
    "text called anonymized": lambda r: r["local_processing"]["text_field_only"].__setitem__("evidence", "text anonymized by the authors"),
    "use called legally cleared": lambda r: r["legal_basis"].__setitem__("evidence", BASIS_WITH_CLAIM),
    "note without a value": _empty("dataset_text_note"),
    **{f"{name} is empty": _empty(name) for name in pt.LOCAL_FINDINGS},
    **{f"{name} is no": _no(name) for name in pt.LOCAL_FINDINGS},
}
BASIS_WITH_CLAIM = ls.BASIS + " The use is legally cleared."


@pytest.mark.parametrize("edit", LOCAL_RECORD_FAILURES.values(), ids=LOCAL_RECORD_FAILURES.keys())
def test_a_local_record_that_breaks_a_statement_is_refused(tmp_path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    assert _records(tmp_path, edit) != []


def test_a_missing_or_duplicate_local_record_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "use.json"
    rs.write_json(path, {"version": "1", "records": []})
    assert "0 records" in pt.local_dataset_use_reasons(pt.load_dataset_use(path), "goemotions")[0]
    record = ls.local_use_record("goemotions")
    rs.write_json(path, {"version": "1", "records": [record, record]})
    assert "2 records" in pt.local_dataset_use_reasons(pt.load_dataset_use(path), "goemotions")[0]


def test_an_approved_external_record_does_not_approve_the_local_use(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_use(root, replace=lambda _: [])
    rs.approve(root, "M2", ls.DATASET, ls.TASK)
    assert pt.refusal_reasons(ls.DATASET, "openai", root) == []
    assert any("0 records" in r for r in pt.local_refusal_reasons(ls.DATASET, root))


def test_an_unknown_dataset_is_refused_for_the_local_use() -> None:
    assert pt.local_refusal_reasons("judgmentbench", REPO_ROOT)[0].endswith("is not one of the four local combinations")


# ---------------------------------------------------------------- the run script with the fake local provider


def test_the_run_script_runs_a_fake_local_provider_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    transport = FakeTransport([ls.chat_response(rs.EMOTION_ANSWER), ls.chat_response(rs.EMOTION_ANSWER, prompt_eval_count=77, eval_count=12)])
    assert ls.run_local(root, transport, "--live") == 0
    assert len(transport.requests) == 2 and {r.url for r in transport.requests} == {LOCAL_ENDPOINT}
    assert all(not any(name.lower() == "authorization" for name, _ in r.headers) for r in transport.requests)
    rows = local_records(root)
    assert [r["status"] for r in rows] == ["ok", "ok"] and len(rows) == 2
    assert {r["provider"] for r in rows} == {LOCAL_PROVIDER} and {r["requested_model_id"] for r in rows} == {ls.MODEL}
    assert [r["cost_usd"] for r in rows] == [0.0, 0.0]
    assert [(r["input_tokens"], r["output_tokens"]) for r in rows] == [(120, 30), (77, 12)]
    assert [r["client_observed_elapsed_ms"] for r in rows] == [250, 250]
    assert all(r["settings"]["num_ctx"] == ls.NUM_CTX and r["usage_missing"] is False for r in rows)
    assert all(r["run_id"] == ls.RUN_ID and r["ledger_bucket"] == "planned" for r in rows)
    lines = Ledger(root / LEDGER_PATH).read_lines()
    assert {line["provider"] for line in lines} == {LOCAL_PROVIDER}
    assert [line["cost_usd"] for line in lines if line["kind"] == "actual"] == [0.0, 0.0]
    assert Ledger(root / LEDGER_PATH).usage().total_usd == 0.0
    assert "LIVE run" in capsys.readouterr().out


def test_a_local_answer_is_never_labelled_as_an_external_provider(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path)
    transport = FakeTransport([ls.chat_response(rs.EMOTION_ANSWER), ls.chat_response(rs.EMOTION_ANSWER)])
    assert ls.run_local(root, transport, "--live") == 0
    table = root / "data/processed" / ls.DATASET / "model_answers_evaluation.csv"
    rows = list(csv.DictReader(io.StringIO(table.read_text(encoding="utf-8"))))
    assert {row["provider"] for row in rows} == {LOCAL_PROVIDER}
    for text in (table.read_text(encoding="utf-8"), (root / ls.RECORDS).read_text(encoding="utf-8"), (root / LEDGER_PATH).read_text(encoding="utf-8")):
        assert not [name for name in EXTERNAL if f'"{name}"' in text or f",{name}," in text]
    assert not [p for p in (root / "data/processed/model_runs").iterdir() if p.name.split("-")[0] in EXTERNAL]


def test_no_key_is_read_asked_for_or_required_for_the_local_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_: object) -> str:
        raise AssertionError("a key was read")

    monkeypatch.setattr(run_model_answers, "_read_key", forbidden)
    root = ls.build_local_root(tmp_path)
    transport = FakeTransport([ls.chat_response(rs.EMOTION_ANSWER), ls.chat_response(rs.EMOTION_ANSWER)])
    # The environment of the run is a mapping that fails on any access, so even a look at it would fail the test.
    assert ls.run_local(root, transport, "--live", environ=ls.KeyTripwire()) == 0
    assert len(transport.requests) == 2


def test_a_dry_run_of_the_local_provider_sends_nothing_and_needs_no_session_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    (root / lm.LOCAL_MODEL_PATH).unlink()
    transport = FakeTransport()
    assert ls.run_local(root, transport) == 0
    assert transport.requests == [] and "DRY RUN" in capsys.readouterr().out
    assert not (root / "data/processed/model_runs").exists()


def _refused(root: Path, capsys: pytest.CaptureFixture[str], expected: int = run_model_answers.EXIT_REFUSED) -> str:
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live") == expected
    assert transport.requests == []
    assert not (root / "data/processed/model_runs").exists() and not (root / LEDGER_PATH).exists()
    return capsys.readouterr().err


def test_a_missing_local_model_file_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    (root / lm.LOCAL_MODEL_PATH).unlink()
    assert "local_model.json is missing" in _refused(root, capsys)


@pytest.mark.parametrize("changes", SESSION_FAILURES.values(), ids=SESSION_FAILURES.keys())
def test_a_stale_session_or_a_missing_log_line_or_binding_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], changes: dict[str, Any]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, **changes)
    assert _refused(root, capsys) != ""


def test_a_wrong_digest_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, digest=ls.DIGEST[:-1] + "2")
    assert "digest" in _refused(root, capsys)


def test_a_wrong_tag_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live", model="llama3.2:1b") == run_model_answers.EXIT_REFUSED
    assert transport.requests == [] and "tag" in capsys.readouterr().err


def test_a_missing_local_dataset_approval_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_use(root, replace=lambda _: [])
    rs.approve(root, "M2", ls.DATASET, ls.TASK)
    assert "0 records" in _refused(root, capsys)


@pytest.mark.parametrize("decision", ["", "refused"])
def test_a_local_record_without_an_approved_decision_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], decision: str) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_use(root, replace=lambda records: [ls.local_use_record(r["dataset_id"], decision) for r in records])
    rs.approve(root, "M2", ls.DATASET, ls.TASK)
    assert _refused(root, capsys) != ""


def test_a_changed_dataset_use_file_after_its_approval_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_use(root, replace=lambda _: [])
    assert _refused(root, capsys, run_model_answers.EXIT_CHANGED) != ""


def test_a_missing_capability_approval_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    (root / APPROVALS_DIR / "M3R.json").unlink()
    assert "M3R" in _refused(root, capsys)


def test_a_missing_manifest_approval_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    (root / APPROVALS_DIR / "M5.json").unlink()
    assert "M5" in _refused(root, capsys)


def test_an_unconfirmed_licence_refuses_the_local_run_too(tmp_path: Path) -> None:
    import run_model_answers as script

    root = ls.build_local_root(tmp_path)

    def refuse(*_: object) -> None:
        raise ValueError("licence entry not confirmed")

    transport = FakeTransport()
    code = script.main(
        ["--provider", ls.PROVIDER, "--dataset-id", ls.DATASET, "--model-id", ls.MODEL, "--root", str(root), "--live"],
        registry=ls.local_registry(), transport=transport, environ=ls.KeyTripwire(), licence_check=refuse,
        clock=rs.Clock(), sleep=rs.Sleeper(), now=rs.fixed_now,
    )
    assert code == script.EXIT_REFUSED and transport.requests == []


def test_the_settings_of_the_local_provider_need_num_ctx(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path, num_ctx=None)
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live") == run_model_answers.EXIT_INVALID and transport.requests == []


def test_the_price_record_of_the_local_provider_must_be_zero(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path, price=0.5)
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live") == run_model_answers.EXIT_INVALID and transport.requests == []


def test_an_external_provider_may_not_set_num_ctx(tmp_path: Path) -> None:
    root = rs.build_run_root(tmp_path, approved=False)
    plan = rs.plan_document()
    plan["settings"]["openai"]["emotion_labels"]["num_ctx"] = 4096
    rs.write_json(root / "data/model_answers/plan.json", plan)
    rs.approve_all(root, "goemotions", "emotion_labels")
    transport = rs.fake_transport()
    assert rs.run_script(root, "emotion_labels", transport, "--live") == run_model_answers.EXIT_INVALID and transport.requests == []


def test_an_oversized_request_is_excluded_not_sent_not_cut_and_costs_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path, num_ctx=600)
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live") == 0
    assert transport.requests == []
    rows = local_records(root)
    assert len(rows) == 2
    for row in rows:
        assert (row["status"], row["error_class"], row["cost_usd"], row["http_status"]) == ("error", "oversize", 0.0, None)
        assert row["input_tokens"] is None and row["client_observed_elapsed_ms"] is None and row["raw_response_file"] is None
        assert "not sent" in row["error_message_safe"] and "not cut" in row["error_message_safe"]
        assert row["settings"]["num_ctx"] == 600
    assert [line["cost_usd"] for line in Ledger(root / LEDGER_PATH).read_lines() if line["kind"] == "actual"] == [0.0, 0.0]
    out = capsys.readouterr().out
    assert "excluded as too long for num_ctx (not sent, not cut): 2" in out and "stopped: no" in out


def test_one_oversized_case_does_not_stop_the_run_or_count_as_a_provider_failure(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path)
    plan = rs.plan_document(max_consecutive_errors=1)
    plan["settings"][LOCAL_PROVIDER] = {t: {**rs.SETTINGS, "num_ctx": 600} for t in rs.DATASET}
    rs.write_json(root / "data/model_answers/plan.json", plan)
    ls.write_local_model(root, num_ctx=600)
    rs.approve_all(root, ls.DATASET, ls.TASK)
    ls.approve_m3(root)
    assert ls.run_local(root, FakeTransport(), "--live") == 0
    assert len(local_records(root)) == 2


# ---------------------------------------------------------------- the approved model file and num_ctx at the run script


def test_the_m3_gate_for_the_local_provider_lists_the_approved_model_file(tmp_path: Path) -> None:
    assert gates.required_artefacts("M3", ls.DATASET, ls.TASK, ls.PROVIDER) == (gates.PLAN_PATH, gates.PRICES_PATH, gates.CAPABILITY_ITEMS_PATH, lm.LOCAL_APPROVED_PATH)
    assert gates.required_artefacts("M3", ls.DATASET, ls.TASK) == (gates.PLAN_PATH, gates.PRICES_PATH, gates.CAPABILITY_ITEMS_PATH)
    assert gates.required_artefacts("M3", ls.DATASET, ls.TASK, "openai") == (gates.PLAN_PATH, gates.PRICES_PATH, gates.CAPABILITY_ITEMS_PATH)
    root = ls.build_local_root(tmp_path)
    assert gates.check_live_gates(root, ls.DATASET, ls.TASK, ls.PROVIDER).ok


def test_a_changed_approved_model_file_stops_the_live_run_with_exit_4(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_approved(root, digest=ls.DIGEST[:-1] + "9")
    ls.write_local_model(root, digest=ls.DIGEST[:-1] + "9")  # the session agrees with the new file, the gate does not
    err = _refused(root, capsys, run_model_answers.EXIT_CHANGED)
    assert "local_model_approved.json changed after its approval" in err


def test_an_m3_approval_that_does_not_list_the_approved_model_file_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    rs.approve(root, "M3", ls.DATASET, ls.TASK)  # plan and prices only
    assert "local_model_approved.json is not listed" in _refused(root, capsys)


def test_a_missing_approved_model_file_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    (root / lm.LOCAL_APPROVED_PATH).unlink()
    assert "the approved artefact data/model_answers/local_model_approved.json is missing" in _refused(root, capsys)


def test_a_session_digest_that_differs_from_the_approved_file_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, digest=ls.DIGEST[:-1] + "2")
    assert "digest differs from the approved model record" in _refused(root, capsys)


def test_a_session_tag_that_differs_from_the_approved_file_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, model_tag="llama3.2:1b")
    assert "recorded model tag differs" in _refused(root, capsys)


def test_a_plan_num_ctx_above_the_documented_context_length_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_approved(root, documented_context_tokens=ls.NUM_CTX - 1)
    ls.approve_m3(root)
    assert "documented context length" in _refused(root, capsys)


def test_a_plan_num_ctx_that_differs_from_the_session_record_refuses_the_live_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, num_ctx=ls.NUM_CTX // 2)
    assert "differs from the num_ctx of the session record" in _refused(root, capsys)


def test_a_dry_run_does_not_need_the_session_record_or_the_num_ctx_match(tmp_path: Path) -> None:
    root = ls.build_local_root(tmp_path)
    ls.write_local_model(root, num_ctx=1)
    assert ls.run_local(root, FakeTransport()) == 0