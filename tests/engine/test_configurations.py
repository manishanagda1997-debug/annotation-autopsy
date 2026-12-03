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


def test_context_problem_checks_the_largest_retry_with_the_output_allowance() -> None:
    from annotation_autopsy.engine.judge import RETRY_NAMES_ALLOWANCE_TOKENS, context_problem
    from tests.engine.test_checks import G
    ids = sorted(G.clauses)[:2]
    users = [("short synthetic user text", ids), ("a longer synthetic user text " * 40, ids)]
    local = dict(BASE, max_output_tokens=500)
    assert context_problem(Configuration(provider="openai", **local), users, G) is None
    assert context_problem(Configuration(provider="ollama_local", num_ctx=100_000, **local), users, G) is None
    tight = context_problem(Configuration(provider="ollama_local", num_ctx=500 + RETRY_NAMES_ALLOWANCE_TOKENS, **local), users, G)
    assert tight is not None and "num_ctx" in tight


def test_a_local_run_that_cannot_fit_is_refused_before_any_folder_exists(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from annotation_autopsy.engine.judge import RunStopped
    from annotation_autopsy.engine.modes import DEV_INPUT, Mode, RunPaths
    from annotation_autopsy.engine.run import RunDeps, run_engine
    from annotation_autopsy.model_answers.budget import Ledger
    from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport
    from tests.engine.test_dossier_run import synthetic_repo
    from tests.engine.test_judge import price
    from tests.engine.test_modes_inputs import CONFIG, FakeGit
    root = synthetic_repo(tmp_path)
    config = json.loads(json.dumps(CONFIG))
    config["configurations"]["local"]["num_ctx"] = 64
    (root / CONFIGURATIONS_PATH).write_text(json.dumps(config))
    transport = FakeTransport([])
    deps = RunDeps(git=FakeGit(), provider=FakeProvider(), transport=transport, api_key="synthetic-key-123", ledger=Ledger(tmp_path / "l.jsonl"),
                   price=price(), now=lambda: datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc))
    with pytest.raises(RunStopped, match="num_ctx"):
        run_engine(Mode.DEV, root, RunPaths(root / DEV_INPUT, tmp_path / "out", tmp_path / "cache", tmp_path / "records"), "local", deps,
                   lambda _: None)
    assert not (tmp_path / "out").exists() and not (tmp_path / "records").exists()


def test_the_run_record_carries_the_price_file_hash(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from annotation_autopsy.engine.modes import DEV_INPUT, Mode, RunPaths
    from annotation_autopsy.engine.run import RunDeps, run_engine
    from annotation_autopsy.model_answers.budget import Ledger
    from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, success_response
    from tests.engine.test_checks import j, quote
    from tests.engine.test_dossier_run import synthetic_repo
    from tests.engine.test_judge import price
    from tests.engine.test_modes_inputs import FakeGit
    root = synthetic_repo(tmp_path)
    good = success_response(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")]))
    deps = RunDeps(git=FakeGit(), provider=FakeProvider(), transport=FakeTransport([good] * 6), api_key="synthetic-key-123",
                   ledger=Ledger(tmp_path / "l.jsonl"), price=price(), now=lambda: datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc),
                   price_sha256="c" * 64)
    run = run_engine(Mode.DEV, root, RunPaths(root / DEV_INPUT, tmp_path / "out", tmp_path / "cache", tmp_path / "records"), "external",
                     deps, lambda _: None)
    record = json.loads((tmp_path / "records" / run.run_id / "run_record.json").read_text())
    assert record["price_sha256"] == "c" * 64


def _price(model: str) -> dict:
    return {"provider": "openai", "model_id": model, "input_usd_per_million_tokens": 1.0, "output_usd_per_million_tokens": 5.0,
            "context_window_tokens": 100000, "source_url": "https://example.com/pricing", "checked_on": "2026-12-03"}


@pytest.mark.parametrize("content", [None, b"not json", b'{"prices": {}}', json.dumps({"prices": [_price("m"), _price("m")]}).encode(),
                                     json.dumps({"prices": [_price("other")]}).encode(),
                                     json.dumps({"prices": [{**_price("m"), "input_usd_per_million_tokens": -1}]}).encode()])
def test_engine_price_refuses_a_missing_malformed_or_ambiguous_price_file(tmp_path: Path, content: bytes | None) -> None:
    import run_engine as script
    if content is not None:
        (tmp_path / ENGINE_PRICES_PATH).parent.mkdir(parents=True)
        (tmp_path / ENGINE_PRICES_PATH).write_bytes(content)
    with pytest.raises(script.PriceRefused):
        script.engine_price(tmp_path, Configuration(provider="openai", **BASE))


def test_engine_price_returns_the_one_record_and_the_file_hash(tmp_path: Path) -> None:
    import hashlib

    import run_engine as script
    raw = json.dumps({"prices": [_price("m"), _price("other")]}).encode()
    (tmp_path / ENGINE_PRICES_PATH).parent.mkdir(parents=True)
    (tmp_path / ENGINE_PRICES_PATH).write_bytes(raw)
    record, digest = script.engine_price(tmp_path, Configuration(provider="openai", **BASE))
    assert record.model_id == "m" and digest == hashlib.sha256(raw).hexdigest()
