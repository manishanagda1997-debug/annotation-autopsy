"""Groq adapter: the OpenAI-compatible Chat Completions API of GroqCloud over REST. Pure: it builds a request and reads a body.

Facts from the provider documentation, read on 2026-11-29:

* ``POST https://api.groq.com/openai/v1/chat/completions``. The key goes in an ``Authorization: Bearer`` header.
  The API version in the path is ``v1``.
* Structured output: ``response_format = {"type": "json_schema", "json_schema": {"name", "schema", "strict": true}}``.
  ``openai/gpt-oss-120b`` is listed for strict mode (constrained decoding). Strict mode needs every property in
  ``required`` and ``additionalProperties: false`` on every object. Keywords outside the supported subset are removed
  from the copy that is sent and reported in ``schema_keywords_removed``. ``validate_answer`` judges every rule
  dropped here. The project schemas have no nullable field.
* ``reasoning_effort`` takes ``low``, ``medium`` or ``high`` for the gpt-oss models, with ``medium`` as the default.
  ``include_reasoning: false`` keeps the reasoning text out of the response, so it is never stored. It is sent
  only with an explicit reasoning effort, because it cannot be combined with ``reasoning_format``.
* The output limit is ``max_completion_tokens``. Usage: ``usage.prompt_tokens``, ``usage.completion_tokens``
  and ``usage.completion_tokens_details.reasoning_tokens``.
* The request ID is the response header ``x-request-id``.
* A 400 with code ``json_validate_failed`` and a non-empty ``failed_generation`` text reports that the generated output failed
  validation: a model failure (``malformed``). Any other 400, including a request schema the provider rejects, is a
  request or configuration failure (``bad_request``), which stops the provider and never counts as a model answer.
* Rate limits: ``retry-after`` (seconds) is set only on a 429. ``x-ratelimit-remaining-requests`` refers to requests
  per day and ``x-ratelimit-remaining-tokens`` to tokens per minute. No header is documented for the daily token
  limit or for requests per minute, and no 429 body format is documented. A 429 is an exhausted daily quota when no
  requests are left for the day; a confirmed per-minute token limit when the per-minute token allowance is used up and
  a ``retry-after`` is given (a wait above the cap of the plan pauses the run); and ``unclassified_429`` otherwise,
  which includes a requests-per-minute or daily-token limit (fail closed).
* GroqCloud sits behind Cloudflare, which refuses the default ``Python-urllib`` client signature with a 403
  (Cloudflare error 1010, ``browser_signature_banned``) before the API sees the request. Every request therefore sends
  a ``User-Agent`` that names this project's research client honestly; it does not imitate a browser.
* ``usage.completion_tokens`` already holds the reasoning tokens. Pacing counts input plus completion tokens once;
  ``reasoning_tokens`` is recorded and never added a second time.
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
from annotation_autopsy.model_answers.retry import parse_retry_after

NAME: Final[str] = "groq"
ENDPOINT: Final[str] = "https://api.groq.com/openai/v1/chat/completions"
USER_AGENT: Final[str] = "annotation-autopsy-research/1.0"
API_VERSION: Final[str] = "v1"
MIN_OUTPUT_TOKENS: Final[int] = 16
EFFORTS: Final[frozenset[str]] = frozenset({"low", "medium", "high"})
SCHEMA_KEYWORDS: Final[frozenset[str]] = frozenset(
    {
        "type", "properties", "required", "additionalProperties", "items", "enum", "description", "anyOf",
        "$defs", "$ref", "pattern", "format", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "multipleOf", "minItems", "maxItems",
    }
)
MODEL_OUTPUT_CODES: Final[frozenset[str]] = frozenset({"json_validate_failed"})
GENERATION_FIELD: Final[str] = "failed_generation"
REFUSAL_FINISH: Final[frozenset[str]] = frozenset({"content_filter"})


def _reasoning(setting: str) -> dict[str, Any]:
    if setting == PROVIDER_DEFAULT:
        return {}
    if setting in EFFORTS:
        return {"reasoning_effort": setting, "include_reasoning": False}
    raise local_error(f"reasoning_setting {setting!r} is not implemented for groq")


def _whole_number(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    return int(value.strip())


def limit_hints(headers: Headers) -> ErrorHints:
    """What the documented headers of a 429 confirm: an exhausted daily request quota, a per-minute token limit, or nothing."""
    wait = parse_retry_after(header_value(headers, "retry-after"))
    tokens_left = _whole_number(header_value(headers, "x-ratelimit-remaining-tokens"))
    requests_left = _whole_number(header_value(headers, "x-ratelimit-remaining-requests"))
    if requests_left == 0:
        return ErrorHints(quota_exhausted=True)
    if tokens_left == 0 and wait is not None:
        return ErrorHints(retry_after_s=wait)
    return ErrorHints(unclassified_429=True)


class GroqAdapter:
    """``Provider`` for GroqCloud Chat Completions."""

    name: str = NAME

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        check_common_settings(call)
        settings = call.settings
        if settings.max_output_tokens < MIN_OUTPUT_TOKENS:
            raise local_error(f"max_output_tokens must be at least {MIN_OUTPUT_TOKENS} for groq")
        schema, removed = reduce_schema(call.schema, SCHEMA_KEYWORDS)
        body: dict[str, Any] = {
            "model": _model_id(call.model_id),
            "messages": [{"role": "system", "content": call.system}, {"role": "user", "content": call.user}],
            "max_completion_tokens": settings.max_output_tokens,
            **({} if settings.temperature is None else {"temperature": settings.temperature}),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": call.task_type, "schema": schema, "strict": True},
            },
            **_reasoning(settings.reasoning_setting),
        }
        headers: Headers = (
            ("Authorization", f"Bearer {api_key}"),
            ("Content-Type", "application/json"),
            ("Accept", "application/json"),
            ("User-Agent", USER_AGENT),
        )
        http = HttpRequest(ENDPOINT, json_bytes(body), headers, settings.connect_timeout_s, settings.read_timeout_s, call.max_response_bytes)
        omitted = ("temperature",) if settings.temperature is None else ()
        return BuiltRequest(http, API_VERSION, omitted, removed)

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints:
        error = body.get("error") if body else None
        error = error if isinstance(error, Mapping) else {}
        code = text_or_none(error.get("code"))
        limits = limit_hints(headers)
        return ErrorHints(
            quota_exhausted=limits.quota_exhausted,
            message=code or text_or_none(error.get("type")),
            retry_after_s=limits.retry_after_s,
            model_output_failed=code in MODEL_OUTPUT_CODES and _has_generation(error.get(GENERATION_FIELD)),
            unclassified_429=limits.unclassified_429,
        )

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
            raise malformed("the response has no choice")
        choice = choices[0]
        message = mapping_or_none(choice.get("message"), "message") or {}
        finish = text_or_none(choice.get("finish_reason"))
        common: dict[str, Any] = {
            "returned_model_id": text_or_none(body.get("model")),
            "provider_model_version": text_or_none(body.get("system_fingerprint")),
            "request_id": header_value(headers, "x-request-id") or text_or_none(body.get("id")),
            "finish_reason": finish,
            "usage": _usage(mapping_or_none(body.get("usage"), "usage")),
        }
        refusal = text_or_none(message.get("refusal"))
        if refusal or finish in REFUSAL_FINISH:
            return ModelReply("refused", None, refusal, **common)
        content = message.get("content")
        if not isinstance(content, str) or not content:
            raise malformed("the message has no text content")
        return ModelReply("answered", content, None, **common)


def _has_generation(value: object) -> bool:
    """True only for a non-empty text: the generated answer that failed validation."""
    return isinstance(value, str) and bool(value.strip())


def _model_id(model_id: str) -> str:
    """Groq names open models with an owner prefix (``openai/gpt-oss-120b``). The model ID goes in the body, not a path."""
    owner, slash, name = model_id.partition("/")
    if slash:
        check_model_id(owner)
        check_model_id(name)
        return model_id
    return check_model_id(model_id)


def _usage(usage: Mapping[str, Any] | None) -> Usage:
    if usage is None:
        return Usage()
    details = mapping_or_none(usage.get("completion_tokens_details"), "completion_tokens_details")
    return Usage(count_field(usage, "prompt_tokens"), count_field(usage, "completion_tokens"), count_field(details, "reasoning_tokens"))
