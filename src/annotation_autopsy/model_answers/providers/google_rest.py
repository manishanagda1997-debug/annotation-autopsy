"""Google adapter: the Gemini ``generateContent`` method over REST. Pure: it builds a request and reads a body.

Facts from the provider documentation, read on 2026-11-27 (see the task report for the page URLs):

* ``POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`` with the header
  ``x-goog-api-key``. The API version in the path is ``v1beta``. Google now calls ``generateContent`` the legacy
  API and recommends the Interactions API; ``generateContent`` stays fully supported, is stateless and is used here.
* Structured output: ``generationConfig.responseFormat.text = {"mimeType": "APPLICATION_JSON", "schema": ...}``.
  The schema is a subset of JSON Schema. The documentation lists ``minLength``, ``maxLength``, ``uniqueItems`` and
  other keywords as not enforced, and says unsupported keywords are ignored. Keywords outside the documented
  list are removed from the copy that is sent and reported in ``schema_keywords_removed``. ``validate_answer``
  stays the judge of every rule that is not enforced.
* ``temperature`` is documented as ignored on Gemini 3.6 and newer, with a warning header and a future 400. It is
  sent only when the Settings set one; otherwise it is left to the model and reported in ``omitted_settings``.
* Gemini 3 models take ``generationConfig.thinkingConfig.thinkingLevel`` (``minimal``, ``low``, ``medium``, ``high``).
  The Flash-Lite models default to ``minimal``. An explicit level is sent so the record states the level used.
* A block arrives as ``promptFeedback.blockReason`` with no candidates, or as a ``finishReason`` such as
  ``SAFETY``. Parts with ``thought: true`` are never read or stored.
* Usage: ``usageMetadata.promptTokenCount``, ``candidatesTokenCount`` and ``thoughtsTokenCount``. Thinking tokens
  are billed as output and are counted apart from the candidate tokens, so ``output_tokens`` is their sum.
* The body has ``modelVersion`` (the only model identifier returned) and ``responseId``. No request ID header is
  documented, so ``responseId`` is used as the request ID.
* A 429 ``RESOURCE_EXHAUSTED`` has the same code for a per-minute limit and a daily quota. The error ``details``
  carry a ``google.rpc.QuotaFailure`` whose violations name the quota (``quotaId``, for example
  ``GenerateRequestsPerMinutePerProjectPerModel-FreeTier``) and a ``google.rpc.RetryInfo`` with ``retryDelay``.
  A 429 is an exhausted quota when a violation names a per-day quota, a rate limit when every violation names a
  per-minute quota and a retry delay is given, and ``unclassified_429`` otherwise, including a 429 with no readable
  details (fail closed).
* The model may be used on the unpaid tier (Requirement 3, criterion 2). The key's Cloud Project then has no
  active billing account, and the unpaid terms apply.
"""

from __future__ import annotations

import re
import urllib.parse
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
    json_bytes,
    local_error,
    malformed,
    mapping_or_none,
    reduce_schema,
    text_or_none,
)

NAME: Final[str] = "google"
ENDPOINT_TEMPLATE: Final[str] = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
API_VERSION: Final[str] = "v1beta"
SCHEMA_KEYWORDS: Final[frozenset[str]] = frozenset(
    {
        "type", "properties", "required", "additionalProperties", "enum", "format", "minimum", "maximum", "items",
        "prefixItems", "minItems", "maxItems", "title", "description",
    }
)
BLOCKING_FINISH: Final[frozenset[str]] = frozenset(
    {
        "SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT", "IMAGE_RECITATION", "PUP_LIMITED_DISABLED", "ESCALATION",
    }
)
CUT_OFF_FINISH: Final[frozenset[str]] = frozenset({"STOP", "MAX_TOKENS", "CONTINUATION"})
QUOTA_FAILURE_TYPE: Final[str] = "type.googleapis.com/google.rpc.QuotaFailure"
RETRY_INFO_TYPE: Final[str] = "type.googleapis.com/google.rpc.RetryInfo"
PER_MINUTE: Final[str] = "PerMinute"
PER_DAY: Final[str] = "PerDay"
_DELAY = re.compile(r"^(\d+(?:\.\d+)?)s$")


THINKING_LEVELS: Final[frozenset[str]] = frozenset({"minimal", "low", "medium", "high"})


def _thinking(setting: str) -> dict[str, Any]:
    """The thinking level of Gemini 3 models (``generationConfig.thinkingConfig.thinkingLevel``)."""
    if setting == PROVIDER_DEFAULT:
        return {}
    if setting in THINKING_LEVELS:
        return {"thinkingConfig": {"thinkingLevel": setting}}
    raise local_error(f"reasoning_setting {setting!r} is not implemented for google")


class GoogleAdapter:
    """``Provider`` for ``generateContent``."""

    name: str = NAME

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        check_common_settings(call)
        settings = call.settings
        thinking = _thinking(settings.reasoning_setting)
        schema, removed = reduce_schema(call.schema, SCHEMA_KEYWORDS)
        generation: dict[str, Any] = {
            "maxOutputTokens": settings.max_output_tokens,
            **({} if settings.temperature is None else {"temperature": settings.temperature}),
            "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}},
            **thinking,
        }
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": call.system}]},
            "contents": [{"role": "user", "parts": [{"text": call.user}]}],
            "generationConfig": generation,
        }
        url = ENDPOINT_TEMPLATE.format(model=urllib.parse.quote(check_model_id(call.model_id), safe=""))
        headers: Headers = (
            ("x-goog-api-key", api_key),
            ("Content-Type", "application/json"),
            ("Accept", "application/json"),
        )
        http = HttpRequest(url, json_bytes(body), headers, settings.connect_timeout_s, settings.read_timeout_s, call.max_response_bytes)
        omitted = ("temperature",) if settings.temperature is None else ()
        return BuiltRequest(http, API_VERSION, omitted, removed)

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints:
        error = body.get("error") if body else None
        if not isinstance(error, Mapping):
            return ErrorHints(unclassified_429=True)
        quota_ids, delay = _quota_details(error.get("details"))
        status = text_or_none(error.get("status"))
        if any(PER_DAY in q for q in quota_ids):
            return ErrorHints(quota_exhausted=True, message=status)
        if quota_ids and all(PER_MINUTE in q for q in quota_ids) and delay is not None:
            return ErrorHints(message=status, retry_after_s=delay)
        return ErrorHints(message=status, unclassified_429=True)

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        usage = _usage(mapping_or_none(body.get("usageMetadata"), "usageMetadata"))
        common: dict[str, Any] = {
            "returned_model_id": text_or_none(body.get("modelVersion")),
            "provider_model_version": None,
            "request_id": text_or_none(body.get("responseId")),
            "usage": usage,
        }
        candidates = body.get("candidates")
        if not candidates:
            feedback = mapping_or_none(body.get("promptFeedback"), "promptFeedback") or {}
            reason = text_or_none(feedback.get("blockReason"))
            if reason is None:
                raise malformed("the response has no candidate and no block reason")
            return ModelReply("refused", None, f"prompt blocked: {reason}", finish_reason=f"blocked:{reason}", **common)
        if not isinstance(candidates, list) or not isinstance(candidates[0], Mapping):
            raise malformed("the candidates are not a list of objects")
        candidate = candidates[0]
        finish = text_or_none(candidate.get("finishReason"))
        text = _candidate_text(candidate)
        if finish in BLOCKING_FINISH:
            return ModelReply("refused", None, text or f"blocked: {finish}", finish_reason=finish, **common)
        if finish is not None and finish not in CUT_OFF_FINISH:
            raise malformed(f"unexpected finishReason {finish}")
        if not text:
            raise malformed("the candidate has no text part")
        return ModelReply("answered", text, None, finish_reason=finish, **common)


def _candidate_text(candidate: Mapping[str, Any]) -> str:
    content = mapping_or_none(candidate.get("content"), "content") or {}
    parts = content.get("parts")
    if parts is None:
        return ""
    if not isinstance(parts, list):
        raise malformed("the content parts are not a list")
    pieces = [p["text"] for p in parts if isinstance(p, Mapping) and not p.get("thought") and isinstance(p.get("text"), str)]
    return "".join(pieces)


def _usage(meta: Mapping[str, Any] | None) -> Usage:
    if meta is None:
        return Usage()
    prompt = count_field(meta, "promptTokenCount")
    tool_prompt = count_field(meta, "toolUsePromptTokenCount")
    candidates = count_field(meta, "candidatesTokenCount")
    thoughts = count_field(meta, "thoughtsTokenCount")
    total_in = None if prompt is None else prompt + (tool_prompt or 0)
    total_out = None if candidates is None else candidates + (thoughts or 0)
    return Usage(total_in, total_out, thoughts)


def _quota_details(details: object) -> tuple[list[str], float | None]:
    """The quota IDs of every violation and the retry delay in seconds, read from the error details."""
    quota_ids: list[str] = []
    delay: float | None = None
    if not isinstance(details, list):
        return quota_ids, delay
    for item in details:
        if not isinstance(item, Mapping):
            continue
        if item.get("@type") == QUOTA_FAILURE_TYPE and isinstance(item.get("violations"), list):
            for violation in item["violations"]:
                quota_id = violation.get("quotaId") if isinstance(violation, Mapping) else None
                quota_ids.append(quota_id if isinstance(quota_id, str) else "")
        elif item.get("@type") == RETRY_INFO_TYPE and isinstance(item.get("retryDelay"), str):
            match = _DELAY.fullmatch(item["retryDelay"].strip())
            delay = float(match.group(1)) if match else None
    return quota_ids, delay
