"""``scrub``, ``safe_text``, ``read_key`` and the header-hiding request record (Requirement 3, criteria 6 and 7; P23)."""

from __future__ import annotations

import json
import urllib.parse

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.model_answers.providers.base import (
    REMOVED,
    HttpRequest,
    KeyNotSet,
    read_key,
    safe_text,
    scrub,
    scrub_object,
)
from tests.model_answers.conftest import key_variable_names
from tests.model_answers.provider_support import CANARY_KEY, CANARY_KEY_ODD

# ---------------------------------------------------------------- scrub


def test_scrub_removes_the_key_wherever_it_is() -> None:
    text = f"before {CANARY_KEY} middle {CANARY_KEY} after"
    assert scrub(text, [CANARY_KEY]) == f"before {REMOVED} middle {REMOVED} after"


def test_scrub_removes_the_json_escaped_and_url_encoded_forms() -> None:
    escaped = json.dumps(CANARY_KEY_ODD)[1:-1]
    quoted = urllib.parse.quote(CANARY_KEY_ODD, safe="")
    plus = urllib.parse.quote_plus(CANARY_KEY_ODD)
    text = f"raw={CANARY_KEY_ODD} json={escaped} url={quoted} form={plus}"
    cleaned = scrub(text, [CANARY_KEY_ODD])
    for form in (CANARY_KEY_ODD, escaped, quoted, plus):
        assert form not in cleaned
    assert cleaned.count(REMOVED) == 4


def test_scrub_ignores_empty_secrets_and_keeps_other_text() -> None:
    assert scrub("plain text", ["", ""]) == "plain text"
    assert scrub("plain text", []) == "plain text"


def test_scrub_removes_several_secrets_and_the_longer_one_first() -> None:
    long_key = "KEY-ABCDEFGH-12345678"
    short_key = "KEY-ABCDEFGH"
    cleaned = scrub(f"a {long_key} b {short_key} c", [short_key, long_key])
    assert long_key not in cleaned and short_key not in cleaned
    assert cleaned == f"a {REMOVED} b {REMOVED} c"


def test_scrub_object_cleans_nested_values_and_keys() -> None:
    document = {"error": {"message": f"bad {CANARY_KEY}", "items": [f"x{CANARY_KEY}", 3, None, True]}, CANARY_KEY: "k"}
    cleaned = scrub_object(document, [CANARY_KEY])
    assert CANARY_KEY not in json.dumps(cleaned)
    assert cleaned["error"]["items"][1:] == [3, None, True]


@given(prefix=st.text(max_size=40), suffix=st.text(max_size=40), body=st.from_regex(r"[A-Z0-9]{8,24}", fullmatch=True))
def test_a_key_never_survives_scrub(prefix: str, suffix: str, body: str) -> None:
    key = "KEY" + body
    cleaned = scrub(prefix + key + suffix, [key])
    assert key not in cleaned


def test_safe_text_scrubs_before_it_cuts() -> None:
    text = "x" * 495 + CANARY_KEY
    cut = safe_text(text, [CANARY_KEY], limit=500)
    assert CANARY_KEY not in cut and CANARY_KEY[:10] not in cut.replace(REMOVED, "")
    assert len(cut) <= 503


def test_safe_text_collapses_white_space_and_adds_a_mark_when_cut() -> None:
    assert safe_text("a\n\n b\t c", []) == "a b c"
    assert safe_text("y" * 600, [], limit=100).endswith("...")


# ---------------------------------------------------------------- read_key


def test_read_key_returns_the_value_of_the_named_variable() -> None:
    assert read_key("SOME_VARIABLE", {"SOME_VARIABLE": CANARY_KEY}) == CANARY_KEY


@pytest.mark.parametrize("environ", [{}, {"SOME_VARIABLE": ""}, {"SOME_VARIABLE": "   "}])
def test_read_key_names_the_variable_and_never_a_value(environ: dict[str, str]) -> None:
    with pytest.raises(KeyNotSet) as caught:
        read_key("SOME_VARIABLE", environ)
    assert caught.value.variable == "SOME_VARIABLE"
    assert str(caught.value) == "environment variable SOME_VARIABLE is not set"


def test_read_key_reads_the_process_environment_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    name = key_variable_names()[0]
    with pytest.raises(KeyNotSet):
        read_key(name)
    monkeypatch.setenv(name, CANARY_KEY)
    assert read_key(name) == CANARY_KEY


def test_the_test_session_has_no_provider_key_in_its_environment() -> None:
    for name in key_variable_names():
        with pytest.raises(KeyNotSet):
            read_key(name)


# ---------------------------------------------------------------- the request record hides its headers


def _request() -> HttpRequest:
    return HttpRequest(
        "https://example.invalid/v1",
        b"{}",
        (("Authorization", f"Bearer {CANARY_KEY}"),),
        connect_timeout_s=5.0,
        read_timeout_s=30.0,
        max_response_bytes=1000,
    )


def test_a_request_shows_no_header_in_repr_or_summary() -> None:
    request = _request()
    assert CANARY_KEY not in repr(request) and "Authorization" not in repr(request)
    summary = request.summary()
    assert CANARY_KEY not in json.dumps(summary)
    assert set(summary) == {"url", "method", "body_bytes", "connect_timeout_s", "read_timeout_s", "max_response_bytes"}
