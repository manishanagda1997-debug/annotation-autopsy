"""Committed engine Configurations and price records, and the local context size (synthetic values only)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from annotation_autopsy.engine.config import CONFIGURATIONS_PATH, ENGINE_PRICES_PATH, Configuration, parse_configurations
from annotation_autopsy.engine.judge import settings_for
from annotation_autopsy.engine.prompt import PROMPT_VERSION
from annotation_autopsy.model_answers.config import PriceRecord

ROOT = Path(__file__).resolve().parents[2]
BASE = {"model_id": "m", "prompt_version": "p1", "temperature": 0.0, "max_output_tokens": 100, "reasoning_setting": "provider_default",
        "bm25_top_k": 4, "judgement_attempt_limit": 2, "transport_attempt_limit": 2}


def test_num_ctx_required_for_local_only() -> None:
    assert Configuration(provider="ollama_local", num_ctx=4096, **BASE).num_ctx == 4096
    assert Configuration(provider="openai", **BASE).num_ctx is None
    with pytest.raises(ValidationError):
        Configuration(provider="ollama_local", **BASE)
    with pytest.raises(ValidationError):
        Configuration(provider="openai", num_ctx=4096, **BASE)
    with pytest.raises(ValidationError):
        Configuration(provider="ollama_local", num_ctx=0, **BASE)


def test_settings_carry_num_ctx() -> None:
    assert settings_for(Configuration(provider="ollama_local", num_ctx=4096, **BASE)).num_ctx == 4096
    assert settings_for(Configuration(provider="openai", **BASE)).num_ctx is None


def test_committed_configurations_and_prices() -> None:
    loaded = parse_configurations((ROOT / CONFIGURATIONS_PATH).read_bytes())
    prices = [PriceRecord.model_validate(p) for p in json.loads((ROOT / ENGINE_PRICES_PATH).read_text(encoding="utf-8"))["prices"]]
    for name in ("external", "local"):
        c = loaded.get(name)
        assert c.prompt_version == PROMPT_VERSION
        found = [p for p in prices if p.provider == c.provider and p.model_id == c.model_id]
        assert len(found) == 1, name
        assert c.max_output_tokens < found[0].context_window_tokens
    local = loaded.get("local")
    assert local.provider == "ollama_local" and local.model_id == "qwen2.5:7b" and local.num_ctx is not None
    assert loaded.get("external").provider != "ollama_local"
