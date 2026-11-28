"""Anthropic adapter: the Messages API over REST. Pure: it builds a request and reads a body.

Facts from the provider documentation, read on 2026-11-27 (see the task report for the page URLs):

* ``POST https://api.anthropic.com/v1/messages`` with the headers ``x-api-key``, ``anthropic-version`` and
  ``content-type``. The current API version is ``2026-10-21``.
* From version ``2026-10-21`` the parameters ``temperature``, ``top_p`` and ``top_k`` are removed and a request
  that sends one gets a 400 on every model. This adapter therefore never sends ``temperature`` and reports it in
  ``omitted_settings``.
* Structured output: ``output_config.format = {"type": "json_schema", "schema": ...}``. Objects need
  ``additionalProperties: false``. Numeric bounds, string lengths, ``uniqueItems``, ``allOf`` with conditions
  and ``$schema`` are not supported, so they are removed from the copy that is sent and reported in
  ``schema_keywords_removed``. Enum values may come back with another capitalisation; ``validate_answer``
  compares exactly and stays the judge.
* ``stop_reason`` is ``refusal`` for a safety refusal (HTTP 200, billed). ``max_tokens`` means a cut-off answer.
* Usage: ``usage.input_tokens`` (plus ``cache_creation_input_tokens`` and ``cache_read_input_tokens``),
  ``usage.output_tokens`` (reasoning included) and ``usage.output_tokens_details.thinking_tokens``.
* The request ID is the response header ``request-id``. Error bodies are ``{"type": "error", "error": {...}}``.
* A 429 with ``error.details.error_code`` of ``enforced_spend_limit_reached`` is a spend cap and does not clear
  by waiting. ``x-should-retry: false`` means the provider says not to retry.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from annotation_autopsy.model_answers.providers.base import (
    PROVIDER_DEFAULT,
    BuiltRequest,
    CallSpec,
    ErrorHints,
    Headers,
    HttpRequest,
    ModelReply,
    Usage,
    check_common_settings,
    check_model_id,
    count_field,
    header_value,
    json_bytes,
    local_error,
    malformed,
    mapping_or_none,
    reduce_schema,
    text_or_none,
)

NAME: Final[str] = "anthropic"
ENDPOINT: Final[str] = "https://api.anthropic.com/v1/messages"
API_VERSION: Final[str] = "2026-10-21"
EFFORTS: Final[frozenset[str]] = frozenset({"low", "medium", "high", "xhigh", "max"})
SCHEMA_KEYWORDS: Final[frozenset[str]] = frozenset(
    {
        "type", "properties", "required", "additionalProperties", "items", "enum", "const", "description", "title",
        "anyOf", "$ref", "$defs", "definitions", "format", "pattern", "default",
    }
)
SPEND_CAP_CODES: Final[frozenset[str]] = frozenset({"enforced_spend_limit_reached"})


def _effort(setting: str) -> dict[str, Any]:
    if setting == PROVIDER_DEFAULT:
        return {}
    if setting in EFFORTS:
        return {"effort": setting}
    raise local_error(f"reasoning_setting {setting!r} is not implemented for anthropic")


class AnthropicAdapter:
    """``Provider`` for the Messages API."""

    name: str = NAME

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        check_common_settings(call)
        settings = call.settings
        schema, removed = reduce_schema(call.schema, SCHEMA_KEYWORDS)
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}, **_effort(settings.reasoning_setting)}
        body: dict[str, Any] = {
            "model": check_model_id(call.model_id),
            "max_tokens": settings.max_output_tokens,
            "system": call.system,
            "messages": [{"role": "user", "content": call.user}],
            "output_config": output_config,
        }
        headers: Headers = (
            ("x-api-key", api_key),
            ("anthropic-version", API_VERSION),
            ("content-type", "application/json"),
            ("accept", "application/json"),
        )
        http = HttpRequest(ENDPOINT, json_bytes(body), headers, settings.connect_timeout_s, settings.read_timeout_s, call.max_response_bytes)
        return BuiltRequest(http, API_VERSION, ("temperature",), removed)

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints:
        error = body.get("error") if body else None
        if not isinstance(error, Mapping):
            return ErrorHints()
        details = error.get("details")
        code = details.get("error_code") if isinstance(details, Mapping) else None
        return ErrorHints(code in SPEND_CAP_CODES, text_or_none(error.get("type")))

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        if body.get("type") != "message":
            raise malformed("the response is not a message")
        content = body.get("content")
        if not isinstance(content, list):
            raise malformed("the response has no content list")
        texts = [b["text"] for b in content if isinstance(b, Mapping) and b.get("type") == "text" and isinstance(b.get("text"), str)]
        stop = text_or_none(body.get("stop_reason"))
        if stop is None:
            raise malformed("the response has no stop_reason")
        if stop in ("tool_use", "pause_turn"):
            raise malformed(f"unexpected stop_reason {stop}")
        common: dict[str, Any] = {
            "returned_model_id": text_or_none(body.get("model")),
            "provider_model_version": None,
            "request_id": header_value(headers, "request-id"),
            "finish_reason": stop,
            "usage": _usage(mapping_or_none(body.get("usage"), "usage")),
        }
        if stop == "refusal":
            details = mapping_or_none(body.get("stop_details"), "stop_details") or {}
            refusal = "".join(texts) or text_or_none(details.get("explanation"))
            return ModelReply("refused", None, refusal, **common)
        if not texts:
            raise malformed("the response has no text block")
        return ModelReply("answered", "".join(texts), None, **common)


def _usage(usage: Mapping[str, Any] | None) -> Usage:
    if usage is None:
        return Usage()
    base = count_field(usage, "input_tokens")
    parts = [count_field(usage, name) for name in ("cache_creation_input_tokens", "cache_read_input_tokens")]
    total_in = None if base is None else base + sum(p or 0 for p in parts)
    details = mapping_or_none(usage.get("output_tokens_details"), "output_tokens_details")
    return Usage(total_in, count_field(usage, "output_tokens"), count_field(details, "thinking_tokens"))
