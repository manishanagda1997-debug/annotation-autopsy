"""FakeProvider, FakeTransport and ``run_attempt`` on every scripted scenario (Requirement 10, criteria 4, 5, 7 and 9).

One attempt sends exactly one request. No scenario here retries, and a canary key never reaches a result.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from annotation_autopsy.model_answers.providers import fake
from annotation_autopsy.model_answers.providers.attempt import AttemptResult, interpret_response, run_attempt, settled_cost
from annotation_autopsy.model_answers.providers.base import (
    ErrorClass,
    HttpRequest,
    HttpResponse,
    ProviderError,
    TransportFailure,
    Usage,
)
from annotation_autopsy.model_answers.schemas import validate_answer
from tests.model_answers.provider_support import CANARY_KEY, VALID_ANSWERS, make_call, make_price

PROVIDER = fake.FakeProvider()


def _attempt(*steps: fake.Step, **settings: object) -> tuple[AttemptResult, fake.FakeTransport]:
    transport = fake.FakeTransport(steps)
    return run_attempt(PROVIDER, transport, make_call(**settings), CANARY_KEY), transport


def _everything_stored(result: AttemptResult) -> str:
    return json.dumps(result.record_fields(), default=str) + repr(result) + (result.response_text or "") + result.safe_message


# ---------------------------------------------------------------- FakeTransport


def test_the_fake_transport_returns_steps_in_order_and_records_requests() -> None:
    transport = fake.FakeTransport([fake.success_response("{}"), fake.http_error(500)])
    request = HttpRequest("https://fake-provider.invalid/x", b"{}", (), 1.0, 1.0, 100)
    assert transport(request).status == 200
    assert transport(request).status == 500
    assert transport.requests == [request, request] and transport.remaining == 0


def test_the_fake_transport_fails_loudly_on_an_unplanned_request() -> None:
    transport = fake.FakeTransport()
    with pytest.raises(AssertionError, match="no scripted response"):
        transport(HttpRequest("https://fake-provider.invalid/x", b"{}", (), 1.0, 1.0, 100))


def test_the_fake_transport_raises_a_scripted_failure_and_runs_a_scripted_function() -> None:
    transport = fake.FakeTransport([fake.timeout_failure(), lambda request: fake.success_response(str(len(request.body)))])
    request = HttpRequest("https://fake-provider.invalid/x", b"abcd", (), 1.0, 1.0, 100)
    with pytest.raises(TransportFailure) as caught:
        transport(request)
    assert caught.value.kind == "timeout"
    assert json.loads(transport(request).body)["answer"] == "4"


# ---------------------------------------------------------------- the FakeProvider request


def test_the_key_is_only_in_a_header_and_never_in_the_body_or_the_summary() -> None:
    built = PROVIDER.build_request(make_call(), CANARY_KEY)
    assert CANARY_KEY.encode() not in built.http.body
    assert CANARY_KEY not in json.dumps(built.http.summary()) and CANARY_KEY not in repr(built)
    assert dict(built.http.headers)["X-Fake-Key"] == CANARY_KEY


def test_another_structured_output_mode_is_refused_before_anything_is_sent() -> None:
    result, transport = _attempt(structured_output_mode="free_text")
    assert result.outcome == "error" and result.error_class is ErrorClass.BAD_REQUEST
    assert result.billing == "not_sent" and result.request_sent is False
    assert transport.requests == []


# ---------------------------------------------------------------- answered, with usage present and absent


def test_a_success_maps_into_the_record_fields() -> None:
    answer = VALID_ANSWERS["emotion_labels"]
    result, transport = _attempt(fake.success_response(answer, usage=(120, 30, 10), model="m-1", version="v-9", request_id="r-5"))
    assert len(transport.requests) == 1
    assert result.outcome == "answered" and result.error_class is None and result.billing == "known"
    assert json.loads(result.answer_text or "") == answer
    assert validate_answer("emotion_labels", json.loads(result.answer_text or "")).valid
    fields = result.record_fields()
    assert fields["returned_model_id"] == "m-1" and fields["provider_model_version"] == "v-9"
    assert fields["provider_request_id"] == "r-5" and fields["finish_reason"] == "stop"
    assert (fields["input_tokens"], fields["output_tokens"], fields["reasoning_tokens"]) == (120, 30, 10)
    assert fields["usage_missing"] is False and fields["error_class"] is None and fields["http_status"] == 200


def test_a_missing_version_and_a_missing_request_id_are_missing_values() -> None:
    result, _ = _attempt(fake.success_response("{}", version=None, request_id=None, model=None))
    fields = result.record_fields()
    assert fields["provider_model_version"] is None and fields["provider_request_id"] is None and fields["returned_model_id"] is None


def test_usage_absent_is_usage_missing_and_keeps_the_reserved_maximum() -> None:
    result, _ = _attempt(fake.success_response("{}", usage=None))
    assert result.outcome == "answered" and result.billing == "usage_missing" and result.usage_missing
    assert result.record_fields()["usage_missing"] is True
    assert settled_cost(result, make_price(), reserved_max_usd=0.5) == 0.5


def test_a_known_cost_comes_from_the_usage_and_the_price_even_above_the_reserve() -> None:
    result, _ = _attempt(fake.success_response("{}", usage=(1_000_000, 500_000, None)))
    assert settled_cost(result, make_price(), reserved_max_usd=0.01) == pytest.approx(1.0 + 2.0)


def test_an_answer_that_is_not_valid_json_is_still_an_answer_for_the_validator() -> None:
    result, _ = _attempt(fake.success_response("not json at all"))
    assert result.outcome == "answered" and result.error_class is None
    assert not validate_answer("emotion_labels", {"emotions": ["joy"], "rationale": 5}).valid


def test_a_wrong_value_in_the_answer_is_left_for_validate_answer_and_is_not_repaired() -> None:
    result, _ = _attempt(fake.success_response({"emotions": ["Joy"], "rationale": "x"}))
    assert result.outcome == "answered"
    assert json.loads(result.answer_text or "")["emotions"] == ["Joy"]
    assert not validate_answer("emotion_labels", json.loads(result.answer_text or "")).valid


# ---------------------------------------------------------------- refusal


def test_a_refusal_is_recorded_with_its_text_and_cost_is_known() -> None:
    result, transport = _attempt(fake.refusal_response("I cannot help with that."))
    assert len(transport.requests) == 1
    assert result.outcome == "refused" and result.error_class is ErrorClass.REFUSAL
    assert result.answer_text is None and result.refusal_text == "I cannot help with that."
    assert result.billing == "known"
    assert result.record_fields()["refusal_text"] == "I cannot help with that."


# ---------------------------------------------------------------- every error class, once


@pytest.mark.parametrize(
    ("step", "expected", "retry_after"),
    [
        (fake.http_error(401), ErrorClass.AUTH, None),
        (fake.http_error(403), ErrorClass.AUTH, None),
        (fake.http_error(400), ErrorClass.BAD_REQUEST, None),
        (fake.http_error(404), ErrorClass.BAD_REQUEST, None),
        (fake.http_error(429), ErrorClass.RATE_LIMIT, None),
        (fake.http_error(429, retry_after="12"), ErrorClass.RATE_LIMIT, 12.0),
        (fake.http_error(429, quota=True), ErrorClass.BAD_REQUEST, None),
        (fake.http_error(500), ErrorClass.SERVER, None),
        (fake.http_error(503, retry_after="3"), ErrorClass.SERVER, 3.0),
        (fake.timeout_failure(), ErrorClass.TIMEOUT, None),
        (fake.network_failure(), ErrorClass.NETWORK, None),
        (fake.oversize_failure(), ErrorClass.OVERSIZE, None),
        (fake.oversize_response(5_000), ErrorClass.OVERSIZE, None),
        (fake.not_json_response(), ErrorClass.MALFORMED, None),
        (fake.wrong_content_type_response(), ErrorClass.MALFORMED, None),
        (fake.envelope_missing_response(), ErrorClass.MALFORMED, None),
        (HttpResponse(200, fake.JSON_HEADERS, b"[1, 2]"), ErrorClass.MALFORMED, None),
        (HttpResponse(200, fake.JSON_HEADERS, b'{"answer": "x", "usage": {"input": "many", "output": 3}}'), ErrorClass.MALFORMED, None),
        (HttpResponse(200, fake.JSON_HEADERS, b'{"answer": "x", "usage": {"input": -1, "output": 3}}'), ErrorClass.MALFORMED, None),
        (HttpResponse(200, fake.JSON_HEADERS, b'{"answer": "x", "usage": {"input": true, "output": 3}}'), ErrorClass.MALFORMED, None),
        (HttpResponse(200, fake.JSON_HEADERS, b"\xff\xfe"), ErrorClass.MALFORMED, None),
        (HttpResponse(302, (("location", "https://elsewhere.invalid/"),), b""), ErrorClass.BAD_REQUEST, None),
    ],
)
def test_every_failure_has_one_class_one_request_and_a_reserved_billing_state(
    step: fake.Step, expected: ErrorClass, retry_after: float | None
) -> None:
    result, transport = _small_attempt(step)
    assert len(transport.requests) == 1  # never a second request inside one attempt
    assert result.outcome == "error" and result.error_class is expected
    assert result.billing == "unknown" and result.request_sent is True
    assert result.retry_after_s == retry_after
    assert result.answer_text is None and result.usage == Usage()
    assert settled_cost(result, make_price(), reserved_max_usd=0.25) == 0.25


def _small_attempt(step: fake.Step) -> tuple[AttemptResult, fake.FakeTransport]:
    call = replace(make_call(), max_response_bytes=1_000)
    transport = fake.FakeTransport([step])
    return run_attempt(PROVIDER, transport, call, CANARY_KEY), transport


def test_the_provider_hint_not_to_retry_is_carried_in_the_result() -> None:
    step = fake.http_error(500, extra_headers=(("x-should-retry", "false"),))
    result, _ = _small_attempt(step)
    assert result.error_class is ErrorClass.SERVER and result.no_retry_hint is True


def test_an_oversize_body_is_not_kept() -> None:
    result, _ = _small_attempt(fake.oversize_response(5_000))
    assert result.error_class is ErrorClass.OVERSIZE and result.response_text is None


def test_a_request_that_was_not_sent_may_cost_zero_and_nothing_else_may() -> None:
    result, _ = _attempt(structured_output_mode="free_text")
    assert settled_cost(result, make_price(), reserved_max_usd=0.25) == 0.0


# ---------------------------------------------------------------- the canary key never reaches a result


@pytest.mark.parametrize(
    "step",
    [
        fake.http_error(500, message=f"upstream said {CANARY_KEY}"),
        fake.http_error(401, message=f"bad key {CANARY_KEY}"),
        fake.timeout_failure(f"timed out talking with {CANARY_KEY}"),
        fake.network_failure(f"cannot reach host using {CANARY_KEY}"),
        HttpResponse(200, fake.JSON_HEADERS, f"not json {CANARY_KEY}".encode()),
        fake.success_response({"emotions": ["joy"], "rationale": f"echo {CANARY_KEY}"}),
        fake.refusal_response(f"refused {CANARY_KEY}"),
    ],
)
def test_a_canary_key_inside_a_response_or_a_failure_text_is_removed_from_every_stored_field(step: fake.Step) -> None:
    result, transport = _attempt(step)
    stored = _everything_stored(result)
    assert CANARY_KEY not in stored.replace("[removed]", "")
    assert CANARY_KEY in dict(transport.requests[0].headers).values()  # the key travelled only in the header


def test_the_key_text_of_an_exception_message_is_removed_too() -> None:
    error = ProviderError(ErrorClass.SERVER, f"failed with {CANARY_KEY}")
    result = run_attempt(_RaisingProvider(error), fake.FakeTransport(), make_call(), CANARY_KEY)
    assert CANARY_KEY not in _everything_stored(result)
    assert result.error_class is ErrorClass.SERVER and result.billing == "not_sent"


class _RaisingProvider(fake.FakeProvider):
    def __init__(self, error: ProviderError) -> None:
        self._error = error

    def build_request(self, call, api_key):  # type: ignore[no-untyped-def]
        raise ProviderError(self._error.error_class, self._error.safe_message, request_sent=False)


def test_interpret_response_checks_the_steps_in_order() -> None:
    with pytest.raises(ProviderError) as caught:
        interpret_response(PROVIDER, fake.http_error(500), 1_000)
    assert caught.value.error_class is ErrorClass.SERVER and caught.value.http_status == 500
    reply = interpret_response(PROVIDER, fake.success_response("{}"), 1_000)
    assert reply.outcome == "answered" and reply.usage == Usage(100, 20, None)
