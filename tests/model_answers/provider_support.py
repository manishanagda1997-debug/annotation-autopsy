"""Shared helpers for the provider-layer tests. Everything here is constructed. No key, no network, no file read."""

from __future__ import annotations

from typing import Any

from annotation_autopsy.model_answers.config import Plan, PriceRecord, Settings
from annotation_autopsy.model_answers.providers.base import CallSpec
from annotation_autopsy.model_answers.schemas import json_schema

# A canary key. It is long, unique and made only of letters, digits and dashes, so it can be searched for.
CANARY_KEY = "CANARY-KEY-7Qx92LmPz41VbN8dRt5"
CANARY_KEY_ODD = 'CANARY"KEY\\7Qx92&LmPz 41+b/N8'  # needs escaping in JSON and in a URL

SETTINGS: dict[str, Any] = {
    "temperature": 0.0,
    "max_output_tokens": 800,
    "structured_output_mode": "json_schema",
    "reasoning_setting": "provider_default",
    "connect_timeout_s": 10.0,
    "read_timeout_s": 60.0,
    "max_attempts": 2,
}


def make_settings(**changes: Any) -> Settings:
    return Settings.model_validate({**SETTINGS, **changes})


def make_call(task_type: str = "emotion_labels", *, model_id: str = "model-under-test", **settings: Any) -> CallSpec:
    """A call with a constructed prompt. The model ID is a placeholder: real IDs are decided at gate M3."""
    return CallSpec(
        task_type=task_type,
        model_id=model_id,
        system="Constructed system text.",
        user="Constructed user text with a fictional comment.",
        schema=json_schema(task_type),
        settings=make_settings(**settings),
    )


def make_plan(**changes: Any) -> Plan:
    data: dict[str, Any] = {
        "plan_version": "p-test",
        "seed": 1,
        "max_cases_per_task_type": 100,
        "hard_cap_usd": 10.0,
        "planned_budget_usd": 8.0,
        "contingency_reserve_usd": 2.0,
        "max_retries_per_run": 5,
        "max_consecutive_errors": 3,
        "backoff_seconds": [1.0, 2.0, 4.0],
        "retry_after_cap_seconds": 30.0,
        "settings": {"openai": {"emotion_labels": SETTINGS}},
    }
    return Plan.model_validate({**data, **changes})


def make_price(provider: str = "openai", model_id: str = "model-under-test") -> PriceRecord:
    return PriceRecord.model_validate(
        {
            "provider": provider,
            "model_id": model_id,
            "input_usd_per_million_tokens": 1.0,
            "output_usd_per_million_tokens": 4.0,
            "context_window_tokens": 100_000,
            "source_url": "https://example.invalid/prices",
            "checked_on": "2026-11-27",
        }
    )


VALID_ANSWERS: dict[str, dict[str, Any]] = {
    "emotion_labels": {"emotions": ["joy"], "rationale": "A short reason."},
    "pair_judgement": {
        "response_a_leaks": False,
        "response_a_omits": True,
        "response_b_leaks": False,
        "response_b_omits": False,
        "preference": "agent_b",
        "rationale": "A short reason.",
    },
}
