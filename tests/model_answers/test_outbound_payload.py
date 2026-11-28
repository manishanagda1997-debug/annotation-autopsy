"""The real outbound request body of every external adapter, checked against the canary fixture (Requirement 5; R3.2).

The label-leakage tests check the Rendered_Prompt. These tests go one step further: each adapter builds the exact HTTP
request it would send, and the body is checked. No canary from any Forbidden_Field (rater demographics, rater IDs,
ratings, human labels, explanations, reference fields and the other metadata) may appear in it, and the allowed text
must. The DICES-350 and PrivacyAlign payloads are the ones the Google unpaid tier and Groq may receive. No request is
sent: only ``build_request`` runs.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import load_allowlists
from annotation_autopsy.model_answers.case_inputs import build_case_inputs
from annotation_autopsy.model_answers.providers.base import CallSpec
from annotation_autopsy.model_answers.providers.registry import default_registry
from annotation_autopsy.model_answers.requests.builders import (
    RequestPayload,
    build_emotion_labels,
    build_pair_judgement,
    build_safety_rating,
    build_survey_answers,
)
from annotation_autopsy.model_answers.requests.render import load_template, render_prompt
from annotation_autopsy.model_answers.schemas import json_schema
from tests.model_answers.canary_fixture import build_canary_root
from tests.model_answers.provider_support import CANARY_KEY, make_settings

ALLOWLISTS = load_allowlists()
EXTERNAL = ("anthropic", "google", "groq", "openai")
MODEL_IDS = {"anthropic": "model-a", "google": "model-g", "groq": "openai/gpt-oss-120b", "openai": "model-o"}


@pytest.fixture(scope="module")
def canary_root(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[str]]:
    root = tmp_path_factory.mktemp("outbound")
    return root, build_canary_root(root)


def _payloads(task_type: str, root: Path) -> Iterator[RequestPayload]:
    allowlist = ALLOWLISTS[task_type]
    for case in build_case_inputs(allowlist, root).cases:
        if task_type == "pair_judgement":
            yield from (build_pair_judgement(allowlist, case, order) for order in ("original", "swapped"))
        else:
            builder = {"safety_rating": build_safety_rating, "emotion_labels": build_emotion_labels, "survey_answers": build_survey_answers}[task_type]
            yield builder(allowlist, case)


def _bodies(provider: str, task_type: str, root: Path) -> list[tuple[RequestPayload, str]]:
    allowlist = ALLOWLISTS[task_type]
    template = load_template(allowlist)
    adapter = default_registry().get(provider)
    out: list[tuple[RequestPayload, str]] = []
    for payload in _payloads(task_type, root):
        prompt = render_prompt(template, payload, allowlist)
        call = CallSpec(task_type, MODEL_IDS[provider], prompt.system, prompt.user, json_schema(task_type), make_settings())
        built = adapter.build_request(call, CANARY_KEY)
        decoded = json.dumps(json.loads(built.http.body.decode("utf-8")), ensure_ascii=False)
        out.append((payload, decoded + "\n" + built.http.url))
    return out


@pytest.mark.parametrize("provider", EXTERNAL)
@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_no_outbound_request_body_holds_a_forbidden_field(canary_root: tuple[Path, list[str]], provider: str, task_type: str) -> None:
    root, canaries = canary_root
    bodies = _bodies(provider, task_type, root)
    assert len(bodies) >= 2
    for payload, body in bodies:
        assert [c for c in canaries if c in body] == [], (provider, task_type, payload.case_key)
        assert CANARY_KEY not in body


@pytest.mark.parametrize("provider", EXTERNAL)
@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_the_allowed_text_does_reach_the_outbound_body(canary_root: tuple[Path, list[str]], provider: str, task_type: str) -> None:
    root, _ = canary_root
    for payload, body in _bodies(provider, task_type, root):
        for value in payload.slots.values():
            assert value in body


def test_the_free_providers_receive_only_the_conversation_and_model_input_fields() -> None:
    """DICES-350: the conversation context and the bot response. PrivacyAlign: the four released Model_Input fields."""
    assert ALLOWLISTS["safety_rating"].field_columns == ("conversation_context", "bot_response")
    assert ALLOWLISTS["pair_judgement"].field_columns == ("user_instruction", "domains", "response_a.action_raw", "response_b.action_raw")
