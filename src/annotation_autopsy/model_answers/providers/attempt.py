"""One provider attempt: build, send once through the injected transport, read, classify.

``run_attempt`` sends at most one request and never retries (the policy in ``retry.py`` decides that, and only
the run script acts on it). It never raises for a provider or transport failure: it returns an
``AttemptResult`` that carries the class and the billing state, so the caller can write the Run_Record and the
ledger line before the next attempt (Requirement 10, criterion 12).

Billing state of a result:

* ``known``: a response was received, parsed and holds usage; cost comes from the usage and the price record.
* ``usage_missing``: a response was received and holds no usage; the cost stays at the reserved maximum.
* ``unknown``: the request left the machine and no model answer came back; the reservation stays at its maximum.
* ``not_sent``: the request was refused locally; the only case that may cost zero.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from annotation_autopsy.model_answers.config import PriceRecord
from annotation_autopsy.model_answers.providers.base import (
    BuiltRequest,
    CallSpec,
    ErrorClass,
    HttpResponse,
    ModelReply,
    Provider,
    ProviderError,
    Transport,
    TransportFailure,
    Usage,
    malformed,
    safe_text,
    scrub,
)
from annotation_autopsy.model_answers.retry import classify_error

Billing = Literal["known", "usage_missing", "unknown", "not_sent"]
JSON_TYPE = "application/json"


@dataclass(frozen=True)
class AttemptResult:
    """The result of one attempt, in the fields of the Run_Record. ``None`` is a Missing_Value."""

    outcome: Literal["answered", "refused", "error"]
    error_class: ErrorClass | None
    billing: Billing
    request_sent: bool
    http_status: int | None
    answer_text: str | None
    refusal_text: str | None
    returned_model_id: str | None
    provider_model_version: str | None
    request_id: str | None
    finish_reason: str | None
    usage: Usage
    retry_after_s: float | None
    no_retry_hint: bool
    safe_message: str
    response_text: str | None
    api_version: str | None
    omitted_settings: tuple[str, ...]
    schema_keywords_removed: tuple[str, ...]
    processing_ms: int | None = None

    @property
    def usage_missing(self) -> bool:
        return self.billing == "usage_missing"

    def record_fields(self) -> dict[str, object]:
        """The provider-side columns of a Run_Record. The raw response is stored separately, scrubbed."""
        return {
            "error_class": self.error_class.value if self.error_class else None,
            "error_message_safe": self.safe_message or None,
            "http_status": self.http_status,
            "provider_request_id": self.request_id,
            "returned_model_id": self.returned_model_id,
            "provider_model_version": self.provider_model_version,
            "finish_reason": self.finish_reason,
            "input_tokens": self.usage.input_tokens,
            "output_tokens": self.usage.output_tokens,
            "reasoning_tokens": self.usage.reasoning_tokens,
            "usage_missing": self.usage_missing,
            "refusal_text": self.refusal_text,
            "api_version": self.api_version,
            "omitted_settings": list(self.omitted_settings),
            "schema_keywords_removed": list(self.schema_keywords_removed),
        }


def settled_cost(result: AttemptResult, price: PriceRecord, reserved_max_usd: float) -> float:
    """The cost to record after an attempt: from usage when known, else the reserved maximum.

    A request that was never sent costs zero. An unknown billing state, or usage that is missing, stays at the
    reserved maximum (Requirement 9, criterion 6; Requirement 10, criterion 7). A known cost above the reserve
    is recorded as it is, because the ledger must show what was really charged.
    """
    if result.billing == "not_sent":
        return 0.0
    tokens_in, tokens_out = result.usage.input_tokens, result.usage.output_tokens
    if result.billing != "known" or tokens_in is None or tokens_out is None:
        return reserved_max_usd
    return (
        tokens_in * price.input_usd_per_million_tokens + tokens_out * price.output_usd_per_million_tokens
    ) / 1_000_000


def _error_result(
    error: ProviderError, built: BuiltRequest | None, secrets: Iterable[str], response_text: str | None = None
) -> AttemptResult:
    billing: Billing = "unknown" if error.request_sent else "not_sent"
    return AttemptResult(
        outcome="error",
        error_class=error.error_class,
        billing=billing,
        request_sent=error.request_sent,
        http_status=error.http_status,
        answer_text=None,
        refusal_text=None,
        returned_model_id=None,
        provider_model_version=None,
        request_id=error.request_id,
        finish_reason=None,
        usage=Usage(),
        retry_after_s=error.retry_after_s,
        no_retry_hint=error.no_retry_hint,
        safe_message=safe_text(error.safe_message, secrets),
        response_text=response_text,
        api_version=built.api_version if built else None,
        omitted_settings=built.omitted_settings if built else (),
        schema_keywords_removed=built.schema_keywords_removed if built else (),
    )


def _decode_json(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _headers(response: HttpResponse) -> dict[str, str]:
    return {k.lower(): v for k, v in response.headers}


def _http_error(provider: Provider, response: HttpResponse, secrets: Iterable[str]) -> ProviderError:
    parsed = _decode_json(response.body)
    hints = provider.error_hints(parsed if isinstance(parsed, Mapping) else None, response.headers)
    verdict = classify_error(
        status=response.status,
        quota_exhausted=hints.quota_exhausted,
        headers=_headers(response),
        body_retry_after_s=hints.retry_after_s,
        model_output_failed=hints.model_output_failed,
        unclassified_429=hints.unclassified_429,
    )
    message = f"HTTP {response.status}" + (f": {hints.message}" if hints.message else "")
    return ProviderError(
        verdict.error_class,
        safe_text(message, secrets),
        http_status=response.status,
        retry_after_s=verdict.retry_after_s,
        no_retry_hint=verdict.no_retry_hint,
    )


def interpret_response(
    provider: Provider, response: HttpResponse, max_response_bytes: int, secrets: Iterable[str] = ()
) -> ModelReply:
    """Check a response step by step and return the reply, or raise ``ProviderError`` (Requirement 10, criterion 4).

    The steps are: size, HTTP status, content type, valid JSON, a JSON object, then the provider envelope. The
    Output_Schema is checked later, by ``validate_answer``.
    """
    if len(response.body) > max_response_bytes:
        raise ProviderError(ErrorClass.OVERSIZE, f"the response is larger than {max_response_bytes} bytes", http_status=response.status)
    if not 200 <= response.status < 300:
        raise _http_error(provider, response, secrets)
    content_type = (response.header("content-type") or "").split(";")[0].strip().lower()
    if content_type != JSON_TYPE:
        raise malformed("the content type is not application/json", http_status=response.status)
    document = _decode_json(response.body)
    if not isinstance(document, Mapping):
        raise malformed("the body is not a JSON object", http_status=response.status)
    return provider.parse_body(document, response.headers)


def _clean(value: str | None, secrets: Iterable[str]) -> str | None:
    return None if value is None else scrub(value, secrets)


def _clean_reply(reply: ModelReply, secrets: Iterable[str]) -> ModelReply:
    """Every text that came from the provider passes through ``scrub`` before it is stored (R3.7)."""
    held = tuple(secrets)
    return replace(
        reply,
        answer_text=_clean(reply.answer_text, held),
        refusal_text=_clean(reply.refusal_text, held),
        returned_model_id=_clean(reply.returned_model_id, held),
        provider_model_version=_clean(reply.provider_model_version, held),
        request_id=_clean(reply.request_id, held),
        finish_reason=_clean(reply.finish_reason, held),
    )


def _reply_result(reply: ModelReply, built: BuiltRequest, status: int, text: str | None) -> AttemptResult:
    billing: Billing = "usage_missing" if reply.usage.missing else "known"
    return AttemptResult(
        outcome=reply.outcome,
        error_class=ErrorClass.REFUSAL if reply.outcome == "refused" else None,
        billing=billing,
        request_sent=True,
        http_status=status,
        answer_text=reply.answer_text,
        refusal_text=reply.refusal_text,
        returned_model_id=reply.returned_model_id,
        provider_model_version=reply.provider_model_version,
        request_id=reply.request_id,
        finish_reason=reply.finish_reason,
        usage=reply.usage,
        retry_after_s=None,
        no_retry_hint=False,
        safe_message="",
        response_text=text,
        api_version=built.api_version,
        omitted_settings=built.omitted_settings,
        schema_keywords_removed=built.schema_keywords_removed,
        processing_ms=reply.processing_ms,
    )


def run_attempt(provider: Provider, transport: Transport, call: CallSpec, api_key: str) -> AttemptResult:
    """Send one request through ``transport`` and return what came back. No retry, no ledger, no file."""
    secrets = (api_key,)
    try:
        built = provider.build_request(call, api_key)
    except ProviderError as error:
        return _error_result(error, None, secrets)
    try:
        response = transport(built.http)
    except TransportFailure as failure:
        verdict = classify_error(failure=failure.kind)
        error = ProviderError(verdict.error_class, safe_text(failure.safe_message, secrets))
        return _error_result(error, built, secrets)
    within_bound = len(response.body) <= call.max_response_bytes
    text = scrub(response.body.decode("utf-8", errors="replace"), secrets) if within_bound else None
    try:
        reply = interpret_response(provider, response, call.max_response_bytes, secrets)
    except ProviderError as error:
        return _error_result(error, built, secrets, response_text=text)
    return _reply_result(_clean_reply(reply, secrets), built, response.status, text)
