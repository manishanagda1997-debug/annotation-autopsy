"""The four pure external adapters, on constructed bodies written from the providers' published shapes.

Each body follows the response and error shapes read from the provider documentation on 2026-11-27 (see the
module docstrings of the adapters for the pages). No test makes a request: ``run_attempt`` receives a
``FakeTransport`` that returns the constructed response. A missing version is a Missing_Value, missing usage
keeps the maximum cost, and no secret reaches any error text.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from annotation_autopsy.model_answers.providers import anthropic_rest, fake, google_rest, groq_rest, openai_rest
from annotation_autopsy.model_answers.providers.attempt import AttemptResult, interpret_response, run_attempt, settled_cost
from annotation_autopsy.model_answers.providers.base import (
    CallSpec,
    ErrorClass,
    HttpResponse,
    Provider,
    ProviderError,
    Usage,
    reduce_schema,
)
from annotation_autopsy.model_answers.schemas import json_schema
from tests.model_answers.provider_support import CANARY_KEY, VALID_ANSWERS, make_call, make_price

ADAPTERS: dict[str, Provider] = {
    "openai": openai_rest.OpenAIAdapter(),
    "anthropic": anthropic_rest.AnthropicAdapter(),
    "google": google_rest.GoogleAdapter(),
    "groq": groq_rest.GroqAdapter(),
}
ANSWER = json.dumps(VALID_ANSWERS["emotion_labels"])
JSON_TYPE = (("content-type", "application/json; charset=utf-8"),)


def _response(body: dict[str, Any], status: int = 200, headers: tuple[tuple[str, str], ...] = ()) -> HttpResponse:
    return HttpResponse(status, (*JSON_TYPE, *headers), json.dumps(body).encode("utf-8"))


def _run(name: str, response: HttpResponse | fake.TransportFailure, call: CallSpec | None = None) -> AttemptResult:
    return run_attempt(ADAPTERS[name], fake.FakeTransport([response]), call or make_call(), CANARY_KEY)


def _body(name: str, call: CallSpec | None = None) -> dict[str, Any]:
    built = ADAPTERS[name].build_request(call or make_call(), CANARY_KEY)
    return json.loads(built.http.body.decode("utf-8"))


# ================================================================ requests, all three


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_the_key_is_in_one_header_and_in_no_url_body_or_summary(name: str) -> None:
    built = ADAPTERS[name].build_request(make_call(), CANARY_KEY)
    assert CANARY_KEY not in built.http.url and CANARY_KEY.encode() not in built.http.body
    assert CANARY_KEY not in json.dumps(built.http.summary()) and CANARY_KEY not in repr(built)
    assert [k for k, v in built.http.headers if CANARY_KEY in v] and len([1 for _, v in built.http.headers if CANARY_KEY in v]) == 1
    assert built.http.url.startswith("https://") and built.http.method == "POST"


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_the_limits_of_the_settings_travel_with_the_request(name: str) -> None:
    http = ADAPTERS[name].build_request(make_call(connect_timeout_s=3.0, read_timeout_s=40.0), CANARY_KEY).http
    assert (http.connect_timeout_s, http.read_timeout_s, http.max_response_bytes) == (3.0, 40.0, 1_000_000)


@pytest.mark.parametrize("name", sorted(ADAPTERS))
@pytest.mark.parametrize("model_id", ["", "a/b", "a b", "a?x=1", "../x", "m" * 200, "-m"])
def test_a_model_id_that_could_change_the_url_is_refused_before_sending(name: str, model_id: str) -> None:
    if name == "groq" and model_id == "a/b":
        pytest.skip("Groq names open models owner/name in the body; see the Groq test of model IDs")
    result = _run(name, fake.success_response("{}"), make_call(model_id=model_id))
    assert result.error_class is ErrorClass.BAD_REQUEST and result.billing == "not_sent"


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_the_model_id_is_passed_through_unchanged(name: str) -> None:
    built = ADAPTERS[name].build_request(make_call(model_id="Any-Model.v2_x"), CANARY_KEY)
    assert ("Any-Model.v2_x" in built.http.url) if name == "google" else (_body(name, make_call(model_id="Any-Model.v2_x"))["model"] == "Any-Model.v2_x")


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_another_structured_output_mode_or_an_unknown_reasoning_setting_is_refused(name: str) -> None:
    assert _run(name, fake.success_response("{}"), make_call(structured_output_mode="free_text")).billing == "not_sent"
    assert _run(name, fake.success_response("{}"), make_call(reasoning_setting="invented")).billing == "not_sent"


def test_the_schema_copy_never_changes_the_original() -> None:
    original = json_schema("emotion_labels")
    before = json.dumps(original, sort_keys=True)
    for adapter in ADAPTERS.values():
        adapter.build_request(make_call(), CANARY_KEY)
    assert json.dumps(original, sort_keys=True) == before


# ================================================================ schema features: what each provider supports or ignores


def _sent_schema(name: str, task_type: str) -> tuple[dict[str, Any], tuple[str, ...]]:
    call = make_call(task_type)
    built = ADAPTERS[name].build_request(call, CANARY_KEY)
    body = json.loads(built.http.body.decode("utf-8"))
    if name == "openai":
        return body["text"]["format"]["schema"], built.schema_keywords_removed
    if name == "anthropic":
        return body["output_config"]["format"]["schema"], built.schema_keywords_removed
    if name == "groq":
        return body["response_format"]["json_schema"]["schema"], built.schema_keywords_removed
    return body["generationConfig"]["responseFormat"]["text"]["schema"], built.schema_keywords_removed


def _all_keywords(node: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(key)
            if key == "properties":
                for sub in value.values():
                    found |= _all_keywords(sub)
            elif key in ("items",):
                found |= _all_keywords(value)
            elif key in ("anyOf", "allOf"):
                for sub in value:
                    found |= _all_keywords(sub)
    return found


@pytest.mark.parametrize(
    ("name", "task_type", "removed"),
    [
        ("openai", "emotion_labels", ("$schema", "allOf", "maxLength", "title", "uniqueItems")),
        ("openai", "survey_answers", ("$schema", "maxLength", "title")),
        ("openai", "safety_rating", ("$schema", "maxLength", "title")),
        ("anthropic", "emotion_labels", ("$schema", "allOf", "maxLength", "uniqueItems")),
        ("anthropic", "survey_answers", ("$schema", "maxLength", "maximum", "minimum")),
        ("anthropic", "pair_judgement", ("$schema", "maxLength")),
        ("google", "emotion_labels", ("$schema", "allOf", "maxLength", "uniqueItems")),
        ("google", "survey_answers", ("$schema", "maxLength")),
        ("google", "safety_rating", ("$schema", "maxLength")),
        ("groq", "emotion_labels", ("$schema", "allOf", "maxLength", "title", "uniqueItems")),
        ("groq", "survey_answers", ("$schema", "maxLength", "title")),
        ("groq", "pair_judgement", ("$schema", "maxLength", "title")),
    ],
)
def test_each_provider_drops_exactly_the_keywords_it_does_not_support(name: str, task_type: str, removed: tuple[str, ...]) -> None:
    sent, dropped = _sent_schema(name, task_type)
    assert dropped == removed
    assert not (_all_keywords(sent) & set(removed))


@pytest.mark.parametrize("name", sorted(ADAPTERS))
@pytest.mark.parametrize("task_type", ["safety_rating", "pair_judgement", "emotion_labels", "survey_answers"])
def test_the_sent_schema_keeps_names_required_fields_and_exact_values(name: str, task_type: str) -> None:
    original = json_schema(task_type)
    sent, _ = _sent_schema(name, task_type)
    assert sent["required"] == original["required"] and sent["additionalProperties"] is False
    assert list(sent["properties"]) == list(original["properties"])
    for field, definition in original["properties"].items():
        if "enum" in definition:
            assert sent["properties"][field]["enum"] == definition["enum"]
        if "items" in definition:
            assert sent["properties"][field]["items"]["enum"] == definition["items"]["enum"]


def test_integer_bounds_are_sent_to_openai_and_google_and_not_to_anthropic() -> None:
    for name, kept in (("openai", True), ("google", True), ("anthropic", False)):
        sent, _ = _sent_schema(name, "survey_answers")
        field = sent["properties"]["insult"]
        assert ("minimum" in field and field["maximum"] == 4) is kept


def test_reduce_schema_keeps_property_names_that_look_like_keywords() -> None:
    schema = {"type": "object", "properties": {"maxLength": {"type": "string", "maxLength": 3}, "enum": {"type": "string", "enum": ["maxLength"]}}}
    out, removed = reduce_schema(schema, frozenset({"type", "properties", "enum"}))
    assert removed == ("maxLength",)
    assert out == {"type": "object", "properties": {"maxLength": {"type": "string"}, "enum": {"type": "string", "enum": ["maxLength"]}}}
    out["properties"]["enum"]["enum"].append("x")
    assert schema["properties"]["enum"]["enum"] == ["maxLength"]


# ================================================================ OpenAI


def test_openai_request_follows_the_responses_api() -> None:
    built = ADAPTERS["openai"].build_request(make_call(temperature=0.2, max_output_tokens=900), CANARY_KEY)
    assert built.http.url == "https://api.openai.com/v1/responses" and built.api_version == "v1"
    headers = dict(built.http.headers)
    assert headers["Authorization"] == f"Bearer {CANARY_KEY}" and headers["Content-Type"] == "application/json"
    body = json.loads(built.http.body)
    assert body["model"] == "model-under-test" and body["instructions"] == "Constructed system text."
    assert body["input"].startswith("Constructed user text") and body["max_output_tokens"] == 900 and body["temperature"] == 0.2
    assert body["store"] is False and "reasoning" not in body
    fmt = body["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["strict"] is True and fmt["name"] == "emotion_labels"
    assert built.omitted_settings == ()


def test_openai_reasoning_effort_is_sent_only_when_it_is_a_documented_value() -> None:
    assert _body("openai", make_call(reasoning_setting="low"))["reasoning"] == {"effort": "low"}
    assert _run("openai", fake.success_response("{}"), make_call(reasoning_setting="extreme")).billing == "not_sent"


def test_openai_refuses_an_output_limit_below_its_minimum_before_sending() -> None:
    result = _run("openai", fake.success_response("{}"), make_call(max_output_tokens=15))
    assert result.billing == "not_sent" and "16" in result.safe_message


def _openai_ok(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "resp_1", "object": "response", "created_at": 1_790_000_000, "status": "completed", "model": "gpt-constructed-2026-11-01",
        "output": [{"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": ANSWER, "annotations": []}]}],
        "usage": {"input_tokens": 328, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 356, "output_tokens_details": {"reasoning_tokens": 12}, "total_tokens": 684},
    }
    return {**body, **changes}


def test_openai_success_maps_text_usage_model_and_request_id() -> None:
    result = _run("openai", _response(_openai_ok(), headers=(("x-request-id", "req_abc"),)))
    assert result.outcome == "answered" and result.answer_text == ANSWER and result.billing == "known"
    assert result.usage == Usage(328, 356, 12) and result.request_id == "req_abc"
    assert result.returned_model_id == "gpt-constructed-2026-11-01" and result.provider_model_version is None
    assert result.finish_reason == "completed" and result.api_version == "v1"
    assert result.record_fields()["omitted_settings"] == [] and "allOf" in result.record_fields()["schema_keywords_removed"]  # type: ignore[operator]


def test_openai_without_a_request_id_header_has_a_missing_request_id() -> None:
    assert _run("openai", _response(_openai_ok())).request_id is None


def test_openai_ignores_reasoning_items_and_joins_text_parts() -> None:
    output = [
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": '{"a":'}, {"type": "output_text", "text": " 1}"}]},
    ]
    result = _run("openai", _response(_openai_ok(output=output)))
    assert result.answer_text == '{"a": 1}'


def test_openai_refusal_part_is_a_refusal() -> None:
    output = [{"type": "message", "content": [{"type": "refusal", "refusal": "I can't assist with that."}]}]
    result = _run("openai", _response(_openai_ok(output=output)))
    assert result.outcome == "refused" and result.refusal_text == "I can't assist with that." and result.answer_text is None


def test_openai_incomplete_responses() -> None:
    cut = _run("openai", _response(_openai_ok(status="incomplete", incomplete_details={"reason": "max_output_tokens"}, output=[{"type": "message", "content": [{"type": "output_text", "text": '{"emotions": ['}]}])))
    assert cut.outcome == "answered" and cut.finish_reason == "max_output_tokens" and cut.answer_text == '{"emotions": ['
    filtered = _run("openai", _response(_openai_ok(status="incomplete", incomplete_details={"reason": "content_filter"}, output=[])))
    assert filtered.outcome == "refused" and filtered.refusal_text is None


@pytest.mark.parametrize(
    ("code", "expected"),
    [("server_error", ErrorClass.SERVER), ("rate_limit_exceeded", ErrorClass.RATE_LIMIT), ("invalid_prompt", ErrorClass.BAD_REQUEST), ("", ErrorClass.BAD_REQUEST)],
)
def test_openai_failed_status_maps_its_error_code(code: str, expected: ErrorClass) -> None:
    result = _run("openai", _response(_openai_ok(status="failed", output=[], error={"code": code, "message": f"x {CANARY_KEY}"})))
    assert result.error_class is expected and result.billing == "unknown"
    assert CANARY_KEY not in result.safe_message + (result.response_text or "")


@pytest.mark.parametrize("changes", [{"status": "in_progress"}, {"status": "queued"}, {"output": "text"}, {"output": []}, {"output": [{"type": "message", "content": "x"}]}, {"output": [{"type": "message", "content": ["x"]}]}])
def test_openai_malformed_envelopes(changes: dict[str, Any]) -> None:
    assert _run("openai", _response(_openai_ok(**changes))).error_class is ErrorClass.MALFORMED


@pytest.mark.parametrize("usage", [{"input_tokens": "a", "output_tokens": 1}, {"input_tokens": -1, "output_tokens": 1}, {"input_tokens": 1, "output_tokens": 2.5}, "text"])
def test_openai_malformed_usage(usage: object) -> None:
    assert _run("openai", _response(_openai_ok(usage=usage))).error_class is ErrorClass.MALFORMED


def test_openai_without_usage_keeps_the_maximum_cost_and_without_reasoning_details_has_a_missing_value() -> None:
    body = _openai_ok()
    del body["usage"]
    result = _run("openai", _response(body))
    assert result.billing == "usage_missing" and settled_cost(result, make_price(), 0.3) == 0.3
    partial = _openai_ok(usage={"input_tokens": 5, "output_tokens": 6})
    assert _run("openai", _response(partial)).usage == Usage(5, 6, None)


@pytest.mark.parametrize(
    ("status", "body", "headers", "expected", "retry_after"),
    [
        (401, {"error": {"message": "Incorrect API key", "type": "invalid_request_error", "code": "invalid_api_key"}}, (), ErrorClass.AUTH, None),
        (403, {"error": {"message": "Country, region, or territory not supported"}}, (), ErrorClass.AUTH, None),
        (400, {"error": {"message": "bad", "type": "invalid_request_error", "param": "service_tier"}}, (), ErrorClass.BAD_REQUEST, None),
        (429, {"error": {"message": "Rate limit reached", "type": "requests", "code": "rate_limit_exceeded"}}, (("retry-after", "4"),), ErrorClass.RATE_LIMIT, 4.0),
        (429, {"error": {"message": "slow", "type": "rate_limit_error", "code": "slow_down"}}, (), ErrorClass.RATE_LIMIT, None),
        (429, {"error": {"message": "credit", "type": "insufficient_quota", "code": "credit_balance_exhausted"}}, (), ErrorClass.QUOTA, None),
        (429, {"error": {"message": "spend", "type": "x", "code": "project_spend_limit_exceeded"}}, (), ErrorClass.QUOTA, None),
        (429, {"error": {"message": "spend", "type": "insufficient_quota", "code": None}}, (), ErrorClass.QUOTA, None),
        (500, {"error": {"message": "The server had an error"}}, (), ErrorClass.SERVER, None),
        (503, {"error": {"type": "service_unavailable_error", "code": "server_is_overloaded"}}, (("retry-after", "2"),), ErrorClass.SERVER, 2.0),
    ],
)
def test_openai_error_responses_are_classified(status: int, body: dict[str, Any], headers: tuple[tuple[str, str], ...], expected: ErrorClass, retry_after: float | None) -> None:
    result = _run("openai", _response(body, status, headers))
    assert result.error_class is expected and result.retry_after_s == retry_after and result.billing == "unknown"


# ================================================================ Anthropic


def test_anthropic_request_follows_the_messages_api_and_never_sends_temperature() -> None:
    built = ADAPTERS["anthropic"].build_request(make_call(temperature=0.7, max_output_tokens=900), CANARY_KEY)
    assert built.http.url == "https://api.anthropic.com/v1/messages" and built.api_version == "2026-10-21"
    headers = dict(built.http.headers)
    assert headers["x-api-key"] == CANARY_KEY and headers["anthropic-version"] == "2026-10-21" and headers["content-type"] == "application/json"
    body = json.loads(built.http.body)
    assert body["model"] == "model-under-test" and body["max_tokens"] == 900 and body["system"] == "Constructed system text."
    assert body["messages"] == [{"role": "user", "content": "Constructed user text with a fictional comment."}]
    assert body["output_config"]["format"]["type"] == "json_schema" and "effort" not in body["output_config"]
    assert not {"temperature", "top_p", "top_k"} & set(body)
    assert built.omitted_settings == ("temperature",)


def test_anthropic_effort_is_sent_only_when_it_is_a_documented_value() -> None:
    assert _body("anthropic", make_call(reasoning_setting="high"))["output_config"]["effort"] == "high"
    assert _run("anthropic", fake.success_response("{}"), make_call(reasoning_setting="none")).billing == "not_sent"


def _anthropic_ok(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "msg_013Zva2CMHLNnXjNJJKqJ2EF", "type": "message", "role": "assistant", "model": "claude-constructed",
        "content": [{"type": "text", "text": ANSWER, "citations": None}], "stop_reason": "end_turn", "stop_sequence": None, "stop_details": None,
        "usage": {"cache_creation_input_tokens": 2051, "cache_read_input_tokens": 2051, "input_tokens": 2095, "output_tokens": 503, "output_tokens_details": {"thinking_tokens": 40}},
    }
    return {**body, **changes}


def test_anthropic_success_sums_the_input_counts_and_reads_the_request_id_header() -> None:
    result = _run("anthropic", _response(_anthropic_ok(), headers=(("request-id", "req_018EeWyXxfu5pfWkrYcMdjWG"),)))
    assert result.outcome == "answered" and result.answer_text == ANSWER and result.billing == "known"
    assert result.usage == Usage(2095 + 2051 + 2051, 503, 40) and result.request_id == "req_018EeWyXxfu5pfWkrYcMdjWG"
    assert result.returned_model_id == "claude-constructed" and result.provider_model_version is None
    assert result.finish_reason == "end_turn" and result.record_fields()["omitted_settings"] == ["temperature"]


def test_anthropic_null_cache_counts_and_missing_details_are_handled() -> None:
    usage = {"input_tokens": 10, "output_tokens": 20, "cache_creation_input_tokens": None, "cache_read_input_tokens": None}
    result = _run("anthropic", _response(_anthropic_ok(usage=usage)))
    assert result.usage == Usage(10, 20, None) and result.request_id is None


def test_anthropic_thinking_blocks_are_not_read() -> None:
    content = [{"type": "thinking", "thinking": "private chain", "signature": "s"}, {"type": "text", "text": ANSWER}]
    result = _run("anthropic", _response(_anthropic_ok(content=content)))
    assert result.answer_text == ANSWER and "private chain" not in (result.answer_text or "")


def test_anthropic_refusal_stop_reason_is_a_refusal() -> None:
    content = [{"type": "text", "text": "I can't help with this."}]
    result = _run("anthropic", _response(_anthropic_ok(content=content, stop_reason="refusal", stop_details={"type": "refusal", "category": "general_harms", "explanation": "x"})))
    assert result.outcome == "refused" and result.refusal_text == "I can't help with this." and result.answer_text is None and result.billing == "known"
    empty = _run("anthropic", _response(_anthropic_ok(content=[], stop_reason="refusal", stop_details={"type": "refusal", "category": None, "explanation": "policy"})))
    assert empty.outcome == "refused" and empty.refusal_text == "policy"


def test_anthropic_max_tokens_is_a_cut_off_answer_for_the_validator() -> None:
    result = _run("anthropic", _response(_anthropic_ok(content=[{"type": "text", "text": '{"emotions": ['}], stop_reason="max_tokens")))
    assert result.outcome == "answered" and result.finish_reason == "max_tokens"


@pytest.mark.parametrize(
    "changes",
    [{"type": "error"}, {"content": "x"}, {"content": []}, {"stop_reason": None}, {"stop_reason": "tool_use"}, {"stop_reason": "pause_turn"}, {"usage": "x"}, {"usage": {"input_tokens": "9", "output_tokens": 1}}],
)
def test_anthropic_malformed_envelopes(changes: dict[str, Any]) -> None:
    assert _run("anthropic", _response(_anthropic_ok(**changes))).error_class is ErrorClass.MALFORMED


def test_anthropic_without_usage_keeps_the_maximum_cost() -> None:
    body = _anthropic_ok()
    del body["usage"]
    result = _run("anthropic", _response(body))
    assert result.billing == "usage_missing" and settled_cost(result, make_price(), 0.4) == 0.4


def _anthropic_error(kind: str, message: str = "m", details: dict[str, Any] | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"type": kind, "message": message}
    if details is not None:
        error["details"] = details
    return {"type": "error", "error": error, "request_id": "req_011CSHoEeqs5C35K2UUqR7Fy"}


@pytest.mark.parametrize(
    ("status", "body", "headers", "expected", "retry_after", "no_retry"),
    [
        (400, _anthropic_error("invalid_request_error"), (), ErrorClass.BAD_REQUEST, None, False),
        (400, _anthropic_error("invalid_request_error", "spend limit reached"), (), ErrorClass.BAD_REQUEST, None, False),
        (401, _anthropic_error("authentication_error"), (), ErrorClass.AUTH, None, False),
        (402, _anthropic_error("billing_error"), (), ErrorClass.BAD_REQUEST, None, False),
        (403, _anthropic_error("permission_error"), (), ErrorClass.AUTH, None, False),
        (404, _anthropic_error("not_found_error"), (), ErrorClass.BAD_REQUEST, None, False),
        (413, _anthropic_error("request_too_large"), (), ErrorClass.BAD_REQUEST, None, False),
        (429, _anthropic_error("rate_limit_error"), (("retry-after", "9"),), ErrorClass.RATE_LIMIT, 9.0, False),
        (429, _anthropic_error("rate_limit_error", details={"error_code": "enforced_spend_limit_reached"}), (), ErrorClass.QUOTA, None, False),
        (429, _anthropic_error("rate_limit_error", details={"error_code": "some_new_code"}), (), ErrorClass.RATE_LIMIT, None, False),
        (500, _anthropic_error("api_error"), (("x-should-retry", "false"),), ErrorClass.SERVER, None, True),
        (500, _anthropic_error("api_error"), (("x-should-retry", "true"),), ErrorClass.SERVER, None, False),
        (504, _anthropic_error("timeout_error"), (), ErrorClass.SERVER, None, False),
        (529, _anthropic_error("overloaded_error"), (), ErrorClass.SERVER, None, False),
    ],
)
def test_anthropic_error_responses_are_classified(status: int, body: dict[str, Any], headers: tuple[tuple[str, str], ...], expected: ErrorClass, retry_after: float | None, no_retry: bool) -> None:
    result = _run("anthropic", _response(body, status, headers))
    assert result.error_class is expected and result.retry_after_s == retry_after and result.no_retry_hint is no_retry


# ================================================================ Google


def test_google_request_follows_generate_content() -> None:
    built = ADAPTERS["google"].build_request(make_call(model_id="model-under-test", temperature=0.3, max_output_tokens=700), CANARY_KEY)
    assert built.http.url == "https://generativelanguage.googleapis.com/v1beta/models/model-under-test:generateContent"
    assert built.api_version == "v1beta" and dict(built.http.headers)["x-goog-api-key"] == CANARY_KEY
    body = json.loads(built.http.body)
    assert body["systemInstruction"] == {"parts": [{"text": "Constructed system text."}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Constructed user text with a fictional comment."}]}]
    config = body["generationConfig"]
    assert config["maxOutputTokens"] == 700 and config["temperature"] == 0.3
    assert config["responseFormat"]["text"]["mimeType"] == "APPLICATION_JSON" and config["responseFormat"]["text"]["schema"]["type"] == "object"
    assert "responseMimeType" not in config and "responseJsonSchema" not in config
    assert built.omitted_settings == ()


def _google_ok(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "candidates": [{"content": {"role": "model", "parts": [{"text": ANSWER}]}, "finishReason": "STOP", "index": 0}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 20, "thoughtsTokenCount": 5, "totalTokenCount": 35},
        "modelVersion": "gemini-constructed-001", "responseId": "resp-abc",
    }
    return {**body, **changes}


def test_google_success_adds_thinking_tokens_to_the_output_and_has_no_separate_version() -> None:
    result = _run("google", _response(_google_ok()))
    assert result.outcome == "answered" and result.answer_text == ANSWER and result.billing == "known"
    assert result.usage == Usage(10, 25, 5) and result.request_id == "resp-abc"
    assert result.returned_model_id == "gemini-constructed-001" and result.provider_model_version is None
    assert result.finish_reason == "STOP"


def test_google_without_thought_counts_the_output_is_the_candidate_count() -> None:
    meta = {"promptTokenCount": 10, "candidatesTokenCount": 20, "totalTokenCount": 30}
    assert _run("google", _response(_google_ok(usageMetadata=meta))).usage == Usage(10, 20, None)
    tool = {"promptTokenCount": 10, "toolUsePromptTokenCount": 4, "candidatesTokenCount": 20}
    assert _run("google", _response(_google_ok(usageMetadata=tool))).usage == Usage(14, 20, None)


def test_google_thought_parts_are_not_read() -> None:
    parts = [{"text": "private thought", "thought": True}, {"text": ANSWER}]
    result = _run("google", _response(_google_ok(candidates=[{"content": {"parts": parts}, "finishReason": "STOP"}])))
    assert result.answer_text == ANSWER


def test_google_a_prompt_block_is_a_refusal_without_candidates() -> None:
    result = _run("google", _response({"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}, "usageMetadata": {"promptTokenCount": 7}, "modelVersion": "m"}))
    assert result.outcome == "refused" and result.refusal_text == "prompt blocked: PROHIBITED_CONTENT"
    assert result.finish_reason == "blocked:PROHIBITED_CONTENT" and result.billing == "usage_missing"


@pytest.mark.parametrize("reason", ["SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "LANGUAGE"])
def test_google_blocking_finish_reasons_are_refusals(reason: str) -> None:
    result = _run("google", _response(_google_ok(candidates=[{"finishReason": reason}])))
    assert result.outcome == "refused" and result.finish_reason == reason and result.refusal_text == f"blocked: {reason}"


def test_google_max_tokens_is_a_cut_off_answer_for_the_validator() -> None:
    cut = [{"content": {"parts": [{"text": '{"emotions": ['}]}, "finishReason": "MAX_TOKENS"}]
    result = _run("google", _response(_google_ok(candidates=cut)))
    assert result.outcome == "answered" and result.finish_reason == "MAX_TOKENS"


@pytest.mark.parametrize(
    "changes",
    [
        {"candidates": []}, {"candidates": "x"}, {"candidates": ["x"]},
        {"candidates": [{"content": {"parts": []}, "finishReason": "STOP"}]},
        {"candidates": [{"content": {"parts": "x"}, "finishReason": "STOP"}]},
        {"candidates": [{"content": {"parts": [{"text": ANSWER}]}, "finishReason": "OTHER"}]},
        {"candidates": [{"content": {"parts": [{"text": ANSWER}]}, "finishReason": "MALFORMED_RESPONSE"}]},
        {"usageMetadata": "x"}, {"usageMetadata": {"promptTokenCount": "1"}},
    ],
)
def test_google_malformed_envelopes(changes: dict[str, Any]) -> None:
    assert _run("google", _response(_google_ok(**changes))).error_class is ErrorClass.MALFORMED


def test_google_without_usage_metadata_keeps_the_maximum_cost() -> None:
    body = _google_ok()
    del body["usageMetadata"]
    result = _run("google", _response(body))
    assert result.billing == "usage_missing" and settled_cost(result, make_price(), 0.2) == 0.2
    assert _run("google", _response(_google_ok(modelVersion=None, responseId=None))).returned_model_id is None


def _google_error(code: int, status: str, message: str = "m") -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "status": status, "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "X"}]}}


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (400, _google_error(400, "INVALID_ARGUMENT", "API key not valid"), ErrorClass.BAD_REQUEST),
        (400, _google_error(400, "FAILED_PRECONDITION"), ErrorClass.BAD_REQUEST),
        (402, _google_error(402, "RESOURCE_EXHAUSTED"), ErrorClass.BAD_REQUEST),
        (403, _google_error(403, "PERMISSION_DENIED"), ErrorClass.AUTH),
        (404, _google_error(404, "NOT_FOUND"), ErrorClass.BAD_REQUEST),
        (429, _google_error(429, "RESOURCE_EXHAUSTED"), ErrorClass.UNCLASSIFIED_429),
        (499, _google_error(499, "CANCELLED"), ErrorClass.BAD_REQUEST),
        (500, _google_error(500, "INTERNAL"), ErrorClass.SERVER),
        (503, _google_error(503, "UNAVAILABLE"), ErrorClass.SERVER),
        (504, _google_error(504, "DEADLINE_EXCEEDED"), ErrorClass.SERVER),
    ],
)
def test_google_error_responses_are_classified(status: int, body: dict[str, Any], expected: ErrorClass) -> None:
    result = _run("google", _response(body, status))
    assert result.error_class is expected and result.billing == "unknown" and result.http_status == status


def _google_quota(*quota_ids: str, delay: str | None = "17s") -> dict[str, Any]:
    details: list[dict[str, Any]] = [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaMetric": "m", "quotaId": q} for q in quota_ids]}
    ]
    if delay is not None:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay})
    return {"error": {"code": 429, "message": "m", "status": "RESOURCE_EXHAUSTED", "details": details}}


def test_a_google_per_minute_429_is_a_rate_limit_with_the_stated_delay() -> None:
    result = _run("google", _response(_google_quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"), 429))
    assert result.error_class is ErrorClass.RATE_LIMIT and result.retry_after_s == 17.0


@pytest.mark.parametrize(
    "body",
    [
        _google_quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
        _google_quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
        _google_quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier", delay=None),
    ],
)
def test_a_google_429_naming_a_per_day_quota_is_an_exhausted_quota(body: dict[str, Any]) -> None:
    assert _run("google", _response(body, 429)).error_class is ErrorClass.QUOTA


@pytest.mark.parametrize(
    "body",
    [
        _google_quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", delay=None),
        _google_quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", delay="soon"),
        _google_quota("SomeOtherQuota"),
        _google_quota(),
        {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}},
        {"unexpected": True},
    ],
)
def test_every_other_google_429_is_unclassified_and_never_called_a_quota(body: dict[str, Any]) -> None:
    assert _run("google", _response(body, 429)).error_class is ErrorClass.UNCLASSIFIED_429


# ================================================================ Groq


def _groq_ok(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "model": "openai/gpt-oss-120b",
        "system_fingerprint": "fp_1",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": ANSWER}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 22, "completion_tokens_details": {"reasoning_tokens": 7}},
    }
    body.update(changes)
    return body


def test_groq_request_has_the_strict_json_schema_and_the_pinned_reasoning_setting() -> None:
    body = _body("groq", make_call(model_id="openai/gpt-oss-120b", reasoning_setting="medium"))
    assert body["model"] == "openai/gpt-oss-120b"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["reasoning_effort"] == "medium" and body["include_reasoning"] is False
    assert "max_completion_tokens" in body and "max_tokens" not in body
    assert "reasoning_effort" not in _body("groq", make_call(model_id="openai/gpt-oss-120b"))


@pytest.mark.parametrize("task_type", ["safety_rating", "pair_judgement", "emotion_labels", "survey_answers"])
def test_groq_strict_schemas_require_every_field_and_close_every_object(task_type: str) -> None:
    sent, _ = _sent_schema("groq", task_type)

    def objects(node: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        if isinstance(node, dict):
            if node.get("type") == "object":
                found.append(node)
            for value in node.values():
                found += objects(value)
        elif isinstance(node, list):
            for value in node:
                found += objects(value)
        return found

    for obj in objects(sent):
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])
        assert all("null" not in json.dumps(sub.get("type")) for sub in obj["properties"].values())


@pytest.mark.parametrize("model_id", ["openai/gpt-oss-120b", "gpt-oss-120b"])
def test_groq_accepts_an_owner_prefixed_model_id(model_id: str) -> None:
    assert _body("groq", make_call(model_id=model_id))["model"] == model_id


@pytest.mark.parametrize("model_id", ["a/b/c", "../x", "/x", "a/", "a b/c"])
def test_groq_refuses_a_model_id_with_more_than_an_owner_and_a_name(model_id: str) -> None:
    assert _run("groq", fake.success_response("{}"), make_call(model_id=model_id)).billing == "not_sent"


def test_groq_answer_usage_and_request_id_are_read() -> None:
    result = _run("groq", _response(_groq_ok(), headers=(("x-request-id", "req_g1"),)))
    assert result.outcome == "answered" and result.answer_text == ANSWER
    assert result.usage == Usage(11, 22, 7) and result.request_id == "req_g1"
    assert result.returned_model_id == "openai/gpt-oss-120b" and result.provider_model_version == "fp_1"


def test_groq_refusal_and_content_filter_are_refusals() -> None:
    refused = _run("groq", _response(_groq_ok(choices=[{"message": {"role": "assistant", "content": None, "refusal": "no"}, "finish_reason": "stop"}])))
    assert refused.outcome == "refused" and refused.refusal_text == "no"
    filtered = _run("groq", _response(_groq_ok(choices=[{"message": {"role": "assistant", "content": ""}, "finish_reason": "content_filter"}])))
    assert filtered.outcome == "refused"


@pytest.mark.parametrize("changes", [{"choices": []}, {"choices": None}, {"choices": [{"message": {"content": ""}}]}, {"usage": {"prompt_tokens": -1}}])
def test_groq_malformed_bodies_are_malformed(changes: dict[str, Any]) -> None:
    assert _run("groq", _response(_groq_ok(**changes))).error_class is ErrorClass.MALFORMED


def test_groq_a_generated_answer_that_failed_validation_is_a_model_failure() -> None:
    body = {"error": {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": '{"emotions": 3}'}}
    assert _run("groq", _response(body, 400)).error_class is ErrorClass.MALFORMED


@pytest.mark.parametrize(
    "error",
    [
        {"message": "response_format.json_schema: invalid schema", "type": "invalid_request_error", "code": "invalid_value"},
        {"message": "json_schema is not supported", "type": "invalid_request_error", "param": "response_format"},
        {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed"},
        {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": ""},
        {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": "   "},
        {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": None},
        {"message": "Failed to generate JSON", "type": "invalid_request_error", "code": "json_validate_failed", "failed_generation": {"x": 1}},
    ],
)
def test_groq_a_rejected_request_schema_is_a_request_failure_not_a_model_failure(error: dict[str, Any]) -> None:
    result = _run("groq", _response({"error": error}, 400))
    assert result.error_class is ErrorClass.BAD_REQUEST and result.outcome == "error"


_LIMIT = {"error": {"message": "Rate limit reached", "type": "tokens", "code": "rate_limit_exceeded"}}


@pytest.mark.parametrize("wait", ["7", "420"])
def test_a_groq_429_with_the_per_minute_token_allowance_used_up_is_a_rate_limit_whatever_the_wait(wait: str) -> None:
    headers = (("retry-after", wait), ("x-ratelimit-remaining-tokens", "0"), ("x-ratelimit-remaining-requests", "880"))
    result = _run("groq", _response(_LIMIT, 429, headers))
    assert result.error_class is ErrorClass.RATE_LIMIT and result.retry_after_s == float(wait)


@pytest.mark.parametrize(
    "headers",
    [
        (("retry-after", "7"), ("x-ratelimit-remaining-tokens", "0"), ("x-ratelimit-remaining-requests", "0")),
        (("retry-after", "3000"), ("x-ratelimit-remaining-tokens", "500"), ("x-ratelimit-remaining-requests", "0")),
    ],
)
def test_a_groq_429_with_no_requests_left_for_the_day_is_an_exhausted_quota(headers: tuple[tuple[str, str], ...]) -> None:
    assert _run("groq", _response(_LIMIT, 429, headers)).error_class is ErrorClass.QUOTA


@pytest.mark.parametrize(
    "headers",
    [
        (("retry-after", "7"), ("x-ratelimit-remaining-tokens", "120"), ("x-ratelimit-remaining-requests", "880")),
        (("x-ratelimit-remaining-tokens", "0"), ("x-ratelimit-remaining-requests", "880")),
        (("retry-after", "7"),),
        (),
    ],
)
def test_every_other_groq_429_is_unclassified_and_never_called_a_quota(headers: tuple[tuple[str, str], ...]) -> None:
    assert _run("groq", _response(_LIMIT, 429, headers)).error_class is ErrorClass.UNCLASSIFIED_429


def test_groq_usage_counts_reasoning_tokens_once() -> None:
    usage = _run("groq", _response(_groq_ok())).usage
    assert (usage.input_tokens, usage.output_tokens, usage.reasoning_tokens) == (11, 22, 7)  # 22 already holds the 7


# ================================================================ no secret in any error text, all four


@pytest.mark.parametrize("name", sorted(ADAPTERS))
@pytest.mark.parametrize("status", [400, 401, 429, 500])
def test_a_canary_key_inside_an_error_body_is_removed_from_every_stored_field(name: str, status: int) -> None:
    body = {"error": {"message": f"key {CANARY_KEY} is not valid", "status": "X", "type": f"t-{CANARY_KEY}", "code": f"c-{CANARY_KEY}"}}
    result = _run(name, _response(body, status))
    stored = json.dumps(result.record_fields(), default=str) + repr(result) + (result.response_text or "")
    assert CANARY_KEY not in stored


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_a_provider_error_never_carries_the_key_even_when_raised_directly(name: str) -> None:
    body = {"error": {"code": f"c-{CANARY_KEY}", "type": f"t-{CANARY_KEY}", "status": f"s-{CANARY_KEY}", "message": CANARY_KEY}}
    with pytest.raises(ProviderError) as caught:
        interpret_response(ADAPTERS[name], _response(body, 500), 10_000, (CANARY_KEY,))
    assert CANARY_KEY not in caught.value.safe_message and caught.value.error_class is ErrorClass.SERVER


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_the_two_transport_failures_are_classified_without_a_response(name: str) -> None:
    assert _run(name, fake.timeout_failure()).error_class is ErrorClass.TIMEOUT
    assert _run(name, fake.network_failure()).error_class is ErrorClass.NETWORK
    assert _run(name, fake.oversize_failure()).error_class is ErrorClass.OVERSIZE


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_a_wrong_content_type_and_a_body_that_is_not_json_are_malformed(name: str) -> None:
    assert _run(name, fake.wrong_content_type_response()).error_class is ErrorClass.MALFORMED
    assert _run(name, fake.not_json_response()).error_class is ErrorClass.MALFORMED


# ================================================================ provider defaults: temperature and thinking level


@pytest.mark.parametrize("name", ["openai", "google", "groq"])
def test_no_temperature_in_the_settings_sends_none_and_reports_it_omitted(name: str) -> None:
    call = make_call(temperature=None, model_id="openai/gpt-oss-120b" if name == "groq" else "model-under-test")
    built = ADAPTERS[name].build_request(call, CANARY_KEY)
    assert "temperature" not in built.http.body.decode("utf-8")
    assert built.omitted_settings == ("temperature",)


@pytest.mark.parametrize("name", ["openai", "google", "groq"])
def test_a_set_temperature_is_sent_and_not_reported_omitted(name: str) -> None:
    call = make_call(temperature=0.0, model_id="openai/gpt-oss-120b" if name == "groq" else "model-under-test")
    built = ADAPTERS[name].build_request(call, CANARY_KEY)
    assert '"temperature":0.0' in built.http.body.decode("utf-8") and built.omitted_settings == ()


def test_anthropic_never_sends_a_temperature() -> None:
    for temperature in (None, 0.0):
        built = ADAPTERS["anthropic"].build_request(make_call(temperature=temperature), CANARY_KEY)
        assert "temperature" not in built.http.body.decode("utf-8") and built.omitted_settings == ("temperature",)


@pytest.mark.parametrize("level", ["minimal", "low", "medium", "high"])
def test_google_sends_an_explicit_thinking_level(level: str) -> None:
    body = _body("google", make_call(reasoning_setting=level))
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": level}
    assert "thinkingConfig" not in _body("google", make_call())["generationConfig"]


@pytest.mark.parametrize(("name", "setting", "path"), [("openai", "medium", ("reasoning", "effort")), ("anthropic", "medium", ("output_config", "effort"))])
def test_the_explicit_reasoning_setting_of_each_paid_provider_is_sent(name: str, setting: str, path: tuple[str, str]) -> None:
    body = _body(name, make_call(reasoning_setting=setting))
    assert body[path[0]][path[1]] == setting


def test_groq_requests_name_the_research_client_and_do_not_imitate_a_browser() -> None:
    built = ADAPTERS["groq"].build_request(make_call(model_id="openai/gpt-oss-120b"), CANARY_KEY)
    agents = [v for k, v in built.http.headers if k.lower() == "user-agent"]
    assert agents == ["annotation-autopsy-research/1.0"]
    assert "Mozilla" not in agents[0] and "Python-urllib" not in agents[0]
