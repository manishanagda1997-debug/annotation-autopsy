"""Model validation tests with synthetic documents."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.model_answers.config import (
    Allowlist,
    Approval,
    Plan,
    PriceRecord,
    ProviderEntry,
    ProvidersFile,
    ProviderTerms,
    Settings,
)

SETTINGS: dict[str, Any] = {
    "temperature": 0.0,
    "max_output_tokens": 500,
    "structured_output_mode": "json_schema",
    "reasoning_setting": "minimal",
    "connect_timeout_s": 10.0,
    "read_timeout_s": 60.0,
    "max_attempts": 2,
}


def _plan(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "plan_version": "p1",
        "seed": 1,
        "max_cases_per_task_type": 100,
        "hard_cap_usd": 10.0,
        "planned_budget_usd": 8.0,
        "contingency_reserve_usd": 2.0,
        "max_retries_per_run": 5,
        "max_consecutive_errors": 3,
        "backoff_seconds": [1.0, 2.0],
        "retry_after_cap_seconds": 30.0,
        "settings": {"openai": {"emotion_labels": SETTINGS}},
    }
    data.update(changes)
    return data


def _allowlist(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "dataset_id": "goemotions",
        "task_type": "emotion_labels",
        "version": "v1",
        "description": "text",
        "source_kind": "study_mapping",
        "mapping_path": "m.md",
        "table_path": "t.csv",
        "grain": "task",
        "key_column": "task_id",
        "key_source_column": "id",
        "key_target": "shared.task_id",
        "table_key_column": "task_id",
        "fields": [{"column": "text", "source_column": "text", "target": "model_input.text"}],
    }
    data.update(changes)
    return data


def test_valid_plan_and_settings() -> None:
    plan = Plan.model_validate(_plan())
    assert plan.settings["openai"]["emotion_labels"] == Settings.model_validate(SETTINGS)


@pytest.mark.parametrize(
    "changes",
    [
        {"hard_cap_usd": 11.0, "planned_budget_usd": 8.8, "contingency_reserve_usd": 2.2},
        {"contingency_reserve_usd": 3.0},
        {"planned_budget_usd": 7.0},
        {"surprise": 1},
        {"backoff_seconds": []},
        {"settings": {"other": {}}},
    ],
)
def test_invalid_plan_is_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Plan.model_validate(_plan(**changes))


def test_settings_reject_zero_output_limit_and_unknown_field() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({**SETTINGS, "max_output_tokens": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({**SETTINGS, "extra": 1})


def test_price_and_terms_models() -> None:
    PriceRecord.model_validate(
        {
            "provider": "openai",
            "model_id": "m",
            "input_usd_per_million_tokens": 0.1,
            "output_usd_per_million_tokens": 0.4,
            "context_window_tokens": 1000,
            "source_url": "https://example.test/p",
            "checked_on": "2026-01-01",
        }
    )
    with pytest.raises(ValidationError):
        PriceRecord.model_validate({"provider": "openai", "model_id": "m"})
    terms = {
        "provider": "google",
        "access_tier": "paid",
        "paid_tier": True,
        "trains_on_submitted_data": False,
        "retention": "r",
        "abuse_monitoring": "a",
        "human_review": "h",
        "deletion": "d",
        "source_url": "https://example.test/t",
        "checked_on": "2026-01-01",
    }
    ProviderTerms.model_validate(terms)
    with pytest.raises(ValidationError):
        ProviderTerms.model_validate({**terms, "checked_on": "yesterday"})


@pytest.mark.parametrize("value", ["sk-abcdefghijklmnopqrstuvwxyz", "lowercase_name", "AIzaSyAbcdefghijklmnop", "A", ""])
def test_provider_entry_rejects_key_values_and_bad_names(value: str) -> None:
    with pytest.raises(ValidationError):
        ProviderEntry(provider="openai", key_env=value)


def test_providers_file_rejects_duplicates() -> None:
    entry = {"provider": "openai", "key_env": "SOME_VAR"}
    with pytest.raises(ValidationError):
        ProvidersFile.model_validate({"providers": [entry, entry]})
    with pytest.raises(ValidationError):
        ProvidersFile.model_validate({"providers": [entry, {"provider": "google", "key_env": "SOME_VAR"}]})
    with pytest.raises(ValidationError):
        ProvidersFile.model_validate({"providers": [], "extra": 1})


def test_approval_needs_sha256_values() -> None:
    Approval.model_validate({"gate": "M4", "approved_on": "2026-01-01", "artefact_sha256": {"a": "0" * 64}})
    with pytest.raises(ValidationError):
        Approval.model_validate({"gate": "M4", "approved_on": "2026-01-01", "artefact_sha256": {"a": "xyz"}})
    with pytest.raises(ValidationError):
        Approval.model_validate({"gate": "M1", "approved_on": "2026-01-01", "artefact_sha256": {"a": "0" * 64}})


def test_allowlist_shape_rules() -> None:
    Allowlist.model_validate(_allowlist())
    bad: list[dict[str, Any]] = [
        _allowlist(fields=[]),
        _allowlist(fields=[{"column": "task_id", "source_column": "id", "target": "model_input.x"}]),
        _allowlist(grain="record", table_key_column="original_record_id"),
        _allowlist(shared_table_path="s.csv"),
        _allowlist(extra=1),
    ]
    for data in bad:
        with pytest.raises(ValidationError):
            Allowlist.model_validate(data)
    duplicate = {"column": "text", "source_column": "text", "target": "model_input.text"}
    with pytest.raises(ValidationError):
        Allowlist.model_validate(_allowlist(fields=[duplicate, duplicate]))
