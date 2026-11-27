"""Local adapter: the Ollama ``/api/chat`` endpoint on this computer only. Pure: it builds a request and reads a body.

Requirement 13. The identity of the answers is ``ollama_local``, never one of the three external providers.

* The endpoint is the constant ``LOCAL_ENDPOINT`` of ``base.py``. Nothing reads it from an environment variable, a plan
  field or an option, and a request never holds a key: a non-empty key value is refused before anything is built.
* Request body: ``model``, ``messages`` (system, then user), ``format`` (the Output_Schema as a JSON schema),
  ``stream`` false, and ``options`` with ``num_ctx``, ``temperature`` and ``num_predict`` (the output limit of the plan).
* ``num_ctx`` is set in every request (R13.6). A request whose estimated total, the system text, the user text and
  the Output_Schema plus the output limit, is larger than ``num_ctx`` is refused before it is built, as ``oversize``
  with ``request_sent`` false. The text is never cut.
* Response (stream false): ``message.content`` holds the answer, ``done`` is true, ``done_reason`` is the finish
  reason, ``prompt_eval_count`` and ``eval_count`` are the input and output token counts, and ``total_duration`` is
  the processing time in nanoseconds. A count that is absent stays a Missing_Value. The charge is always zero:
  the price record of the run is zero.
* An error status carries ``{"error": "text"}``. No status of this endpoint means an exhausted quota.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any, Final

from annotation_autopsy.model_answers.budget import estimate_tokens
from annotation_autopsy.model_answers.providers.base import (
    LOCAL_ENDPOINT,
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
    count_field,
    json_bytes,
    local_error,
    malformed,
    mapping_or_none,
    text_or_none,
)

NAME: Final[str] = "ollama_local"
ENDPOINT: Final[str] = LOCAL_ENDPOINT
API_VERSION: Final[str] = "api/chat"
NANOSECONDS_PER_MILLISECOND: Final[int] = 1_000_000

_MODEL_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def estimated_total_tokens(call: CallSpec) -> int:
    """Conservative estimate of the whole request: system, user and Output_Schema text, plus the output limit."""
    text = "\n".join((call.system, call.user, json.dumps(call.schema, ensure_ascii=False, sort_keys=True)))
    return estimate_tokens(text) + call.settings.max_output_tokens


def _num_ctx(call: CallSpec) -> int:
    num_ctx = call.settings.num_ctx
    if num_ctx is None:
        raise local_error("num_ctx must be set in the Settings of the local provider")
    total = estimated_total_tokens(call)
    if total > num_ctx:
        raise ProviderError(
            ErrorClass.OVERSIZE,
            f"excluded: the estimated {total} tokens are more than num_ctx {num_ctx}; the request was not sent and was not cut",
            request_sent=False,
        )
    return num_ctx


class OllamaAdapter:
    """``Provider`` for ``/api/chat``. ``local`` tells the run script that no key is read for it."""

    name: str = NAME
    local: bool = True

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest:
        if api_key:
            raise local_error("the local provider takes no key")
        check_common_settings(call)
        if not _MODEL_TAG.fullmatch(call.model_id):
            raise local_error("the model tag has characters that are not allowed")
        num_ctx = _num_ctx(call)
        settings = call.settings
        body: dict[str, Any] = {
            "model": call.model_id,
            "messages": [{"role": "system", "content": call.system}, {"role": "user", "content": call.user}],
            "format": json.loads(json.dumps(call.schema)),
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": settings.temperature, "num_predict": settings.max_output_tokens},
        }
        headers: Headers = (("Content-Type", "application/json"), ("Accept", "application/json"))
        http = HttpRequest(ENDPOINT, json_bytes(body), headers, settings.connect_timeout_s, settings.read_timeout_s, call.max_response_bytes)
        return BuiltRequest(http, API_VERSION, (), ())

    def error_hints(self, body: Mapping[str, Any] | None) -> ErrorHints:
        error = body.get("error") if body else None
        if isinstance(error, Mapping):
            return ErrorHints(False, text_or_none(error.get("message")))
        return ErrorHints(False, text_or_none(error))

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply:
        if body.get("done") is not True:
            raise malformed("the response is not marked done")
        message = mapping_or_none(body.get("message"), "message")
        content = message.get("content") if message else None
        if not isinstance(content, str) or not content:
            raise malformed("the response has no text content")
        duration = count_field(body, "total_duration")
        return ModelReply(
            "answered",
            content,
            None,
            text_or_none(body.get("model")),
            None,
            None,
            text_or_none(body.get("done_reason")),
            Usage(count_field(body, "prompt_eval_count"), count_field(body, "eval_count"), None),
            None if duration is None else round(duration / NANOSECONDS_PER_MILLISECOND),
        )
