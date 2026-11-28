"""OpenAI adapter: the Responses API over REST. Pure: it builds a request and reads a body.

Facts from the provider documentation, read on 2026-11-27 (see the task report for the page URLs):

* ``POST https://api.openai.com/v1/responses``. The key goes in an ``Authorization: Bearer`` header. The REST API
  version is ``v1``; there is no version request header (the response header ``openai-version`` shows 2020-10-01).
* Structured output: ``text.format = {"type": "json_schema", "name", "schema", "strict": true}``. In strict mode
  every property must be listed in ``required`` and every object needs ``additionalProperties: false``.
* Supported keywords are a subset. ``allOf``, ``not`` and ``if/then/else`` are refused by the API, and a string
  length, ``uniqueItems`` and ``$schema`` are not on the list of supported properties. They are removed from the
  copy that is sent and reported in ``schema_keywords_removed``. ``validate_answer`` judges every rule dropped here.
* A refusal arrives as an output content part of type ``refusal``. A response may also have ``status`` of
  ``incomplete`` or ``failed``.
* ``store`` defaults to true and keeps a response for at least 30 days, so every request sends ``store: false``.
* Usage: ``usage.input_tokens``, ``usage.output_tokens`` (reasoning tokens included) and
  ``usage.output_tokens_details.reasoning_tokens``.
* The request ID is the response header ``x-request-id``.
* Billing and quota 429 codes (``credit_balance_exhausted``, spend and usage limits) do not clear by waiting.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from annotation_autopsy.model_answers.providers.base import (
    PROVIDER_DEFAULT,
    BuiltRequest,
    CallSpec,
    ErrorClass,
    ErrorHints,
    Headers,
    HttpRequest,
    ModelReply,
    ProviderError,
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

NAME: Final[str] = "openai"
ENDPOINT: Final[str] = "https://api.openai.com/v1/responses"
API_VERSION: Final[str] = "v1"
MIN_OUTPUT_TOKENS: Final[int] = 16
EFFORTS: Final[frozenset[str]] = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})
SCHEMA_KEYWORDS: Final[frozenset[str]] = frozenset(
    {
        "type", "properties", "required", "additionalProperties", "items", "enum", "description", "anyOf",
        "$defs", "$ref", "pattern", "format", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "multipleOf", "minItems", "maxItems",
    }
)
QUOTA_CODES: Final[frozenset[str]] = frozenset(
    {
        "credit_balance_exhausted", "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
        "organization_usage_limit_exceeded", "insufficient_quota",
    }
)
FAILED_CODES: Final[dict[str, ErrorClass]] = {
    "server_error": ErrorClass.SERVER,
    "rate_limit_exceeded": ErrorClass.RATE_LIMIT,
}


def _reasoning(setting: str) -> dict[str, Any]:
    if setting == PROVIDER_DEFAULT:
        return {}
    if setting in EFFORTS:
        return {"reasoning": {"effort": setting}}
    raise local_error(f"reasoning_setting {setting!r} is not implemented for openai")


class OpenAIAdapter:
    """``Provider`` for the Responses API."""

    name: str = NAME

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        check_common_settings(call)
        settings = call.settings
        if settings.max_output_tokens < MIN_OUTPUT_TOKENS:
            raise local_error(f"max_output_tokens must be at least {MIN_OUTPUT_TOKENS} for openai")
        schema, removed = reduce_schema(call.schema, SCHEMA_KEYWORDS)
        body: dict[str, Any] = {
            "model": check_model_id(call.model_id),
            "instructions": call.system,
            "input": call.user,
            "max_output_tokens": settings.max_output_tokens,
            **({} if settings.temperature is None else {"temperature": settings.temperature}),
            "store": False,
            "text": {"format": {"type": "json_schema", "name": call.task_type, "schema": schema, "strict": True}},
            **_reasoning(settings.reasoning_setting),
        }
        headers: Headers = (
            ("Authorization", f"Bearer {api_key}"),
            ("Content-Type", "application/json"),
            ("Accept", "application/json"),
        )
        http = HttpRequest(ENDPOINT, json_bytes(body), headers, settings.connect_timeout_s, settings.read_timeout_s, call.max_response_bytes)
        omitted = ("temperature",) if settings.temperature is None else ()
        return BuiltRequest(http, API_VERSION, omitted, removed)

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints:
        error = body.get("error") if body else None
        if not isinstance(error, Mapping):
            return ErrorHints()
        quota = error.get("code") in QUOTA_CODES or error.get("type") == "insufficient_quota"
        return ErrorHints(bool(quota), text_or_none(error.get("code")) or text_or_none(error.get("type")))

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        status = body.get("status")
        if status == "failed":
            error = mapping_or_none(body.get("error"), "error") or {}
            code = str(error.get("code", ""))
            raise ProviderError(FAILED_CODES.get(code, ErrorClass.BAD_REQUEST), f"the response failed ({code or 'no code'})", http_status=200)
        if status not in (None, "completed", "incomplete"):
            raise malformed(f"unexpected response status {status!r}")
        output = body.get("output")
        if not isinstance(output, list):
            raise malformed("the response has no output list")
        texts, refusals = _collect(output)
        details = mapping_or_none(body.get("incomplete_details"), "incomplete_details") or {}
        reason = text_or_none(details.get("reason"))
        finish = reason or (status if isinstance(status, str) else None)
        usage = _usage(mapping_or_none(body.get("usage"), "usage"))
        common: dict[str, Any] = {
            "returned_model_id": text_or_none(body.get("model")),
            "provider_model_version": None,
            "request_id": header_value(headers, "x-request-id"),
            "finish_reason": finish,
            "usage": usage,
        }
        if refusals or reason == "content_filter":
            return ModelReply("refused", None, "\n".join(refusals) or None, **common)
        if not texts:
            raise malformed("the response has no text content")
        return ModelReply("answered", "".join(texts), None, **common)


def _collect(output: list[Any]) -> tuple[list[str], list[str]]:
    texts: list[str] = []
    refusals: list[str] = []
    for item in output:
        if not isinstance(item, Mapping) or item.get("type") != "message":
            continue
        content = item.get("content")
        if not isinstance(content, list):
            raise malformed("a message has no content list")
        for part in content:
            if not isinstance(part, Mapping):
                raise malformed("a content part is not an object")
            if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                texts.append(part["text"])
            elif part.get("type") == "refusal" and isinstance(part.get("refusal"), str):
                refusals.append(part["refusal"])
    return texts, refusals


def _usage(usage: Mapping[str, Any] | None) -> Usage:
    if usage is None:
        return Usage()
    details = mapping_or_none(usage.get("output_tokens_details"), "output_tokens_details")
    return Usage(count_field(usage, "input_tokens"), count_field(usage, "output_tokens"), count_field(details, "reasoning_tokens"))
