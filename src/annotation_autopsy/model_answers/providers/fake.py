"""FakeProvider and FakeTransport: the only provider and transport that tests and dry runs may use.

The FakeProvider speaks a small invented JSON format. The FakeTransport returns scripted responses and
failures in order, records every request, and fails loudly when a request has no scripted answer, so a test
cannot make an unplanned request. Neither touches the network, the environment or a file.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final

from annotation_autopsy.model_answers.providers.base import (
    BuiltRequest,
    CallSpec,
    ErrorHints,
    Headers,
    HttpRequest,
    HttpResponse,
    ModelReply,
    TransportFailure,
    Usage,
    check_common_settings,
    count_field,
    header_value,
    json_bytes,
    malformed,
    mapping_or_none,
    text_or_none,
)

NAME: Final[str] = "fake"
FAKE_URL: Final[str] = "https://fake-provider.invalid/v1/answer"
FAKE_VERSION: Final[str] = "fake-1"
JSON_HEADERS: Final[Headers] = (("content-type", "application/json"),)

Step = HttpResponse | TransportFailure | Callable[[HttpRequest], HttpResponse | TransportFailure]


class FakeProvider:
    """A ``Provider`` for the invented format. The key goes in one header, never in the body."""

    name: str = NAME

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        check_common_settings(call)
        body = {"model": call.model_id, "system": call.system, "user": call.user, "task_type": call.task_type}
        headers: Headers = (("X-Fake-Key", api_key), ("Content-Type", "application/json"))
        http = HttpRequest(
            FAKE_URL, json_bytes(body), headers, call.settings.connect_timeout_s, call.settings.read_timeout_s, call.max_response_bytes
        )
        return BuiltRequest(http, FAKE_VERSION, (), ())

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints:
        error = body.get("error") if body else None
        if not isinstance(error, Mapping):
            return ErrorHints()
        return ErrorHints(bool(error.get("quota")), text_or_none(error.get("code")))

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        usage_object = mapping_or_none(body.get("usage"), "usage")
        usage = (
            Usage()
            if usage_object is None
            else Usage(count_field(usage_object, "input"), count_field(usage_object, "output"), count_field(usage_object, "reasoning"))
        )
        common: dict[str, Any] = {
            "returned_model_id": text_or_none(body.get("model")),
            "provider_model_version": text_or_none(body.get("version")),
            "request_id": header_value(headers, "x-fake-request-id") or text_or_none(body.get("id")),
            "finish_reason": text_or_none(body.get("finish")),
            "usage": usage,
        }
        if isinstance(body.get("refusal"), str):
            return ModelReply("refused", None, body["refusal"], **common)
        if not isinstance(body.get("answer"), str):
            raise malformed("the response has no answer text")
        return ModelReply("answered", body["answer"], None, **common)


class FakeTransport:
    """Returns scripted steps in order. A step is a response, a ``TransportFailure`` or a function of the request."""

    def __init__(self, script: Iterable[Step] = ()) -> None:
        self._script: list[Step] = list(script)
        self.requests: list[HttpRequest] = []

    def push(self, *steps: Step) -> None:
        self._script.extend(steps)

    @property
    def remaining(self) -> int:
        return len(self._script)

    def __call__(self, request: HttpRequest, /) -> HttpResponse:
        self.requests.append(request)
        if not self._script:
            raise AssertionError("FakeTransport received a request that has no scripted response")
        step = self._script.pop(0)
        outcome = step(request) if callable(step) else step
        if isinstance(outcome, TransportFailure):
            raise outcome
        return outcome


# ---------------------------------------------------------------- scripted scenarios


def success_response(
    answer: Mapping[str, Any] | str,
    *,
    usage: tuple[int, int, int | None] | None = (100, 20, None),
    model: str | None = "fake-model-1",
    version: str | None = None,
    request_id: str | None = "fake-req-1",
    finish: str | None = "stop",
) -> HttpResponse:
    """A model answer. ``answer`` is the text, or a mapping that is sent as JSON text. ``usage=None`` omits usage."""
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    body: dict[str, Any] = {"answer": text, "model": model, "version": version, "id": request_id, "finish": finish}
    if usage is not None:
        body["usage"] = {"input": usage[0], "output": usage[1], **({"reasoning": usage[2]} if usage[2] is not None else {})}
    return HttpResponse(200, JSON_HEADERS, json.dumps(body).encode("utf-8"))


def refusal_response(text: str = "I cannot help with that.", *, usage: tuple[int, int, int | None] | None = (100, 12, None)) -> HttpResponse:
    body: dict[str, Any] = {"refusal": text, "model": "fake-model-1", "id": "fake-req-1"}
    if usage is not None:
        body["usage"] = {"input": usage[0], "output": usage[1]}
    return HttpResponse(200, JSON_HEADERS, json.dumps(body).encode("utf-8"))


def http_error(
    status: int, *, quota: bool = False, retry_after: str | None = None, extra_headers: Headers = (), message: str = "error"
) -> HttpResponse:
    body = {"error": {"code": f"e{status}", "quota": quota, "message": message}}
    headers: Headers = (*JSON_HEADERS, *(() if retry_after is None else (("retry-after", retry_after),)), *extra_headers)
    return HttpResponse(status, headers, json.dumps(body).encode("utf-8"))


def timeout_failure(text: str = "the request timed out") -> TransportFailure:
    return TransportFailure("timeout", text)


def network_failure(text: str = "the connection failed") -> TransportFailure:
    return TransportFailure("network", text)


def oversize_failure(text: str = "the response is larger than the bound") -> TransportFailure:
    return TransportFailure("oversize", text)


def oversize_response(size: int) -> HttpResponse:
    """A valid-looking success whose body is larger than ``size`` bytes."""
    return HttpResponse(200, JSON_HEADERS, b'{"answer":"' + b"x" * size + b'"}')


def not_json_response() -> HttpResponse:
    return HttpResponse(200, JSON_HEADERS, b"<html>gateway page</html>")


def wrong_content_type_response() -> HttpResponse:
    return HttpResponse(200, (("content-type", "text/html"),), b'{"answer":"{}"}')


def envelope_missing_response() -> HttpResponse:
    """A JSON object without an answer and without a refusal."""
    return HttpResponse(200, JSON_HEADERS, b'{"model":"fake-model-1"}')
