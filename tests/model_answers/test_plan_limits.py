"""The committed plan, the price file and the derived limits (task 9.1; Requirement 9, criterion 5; Requirement 13, criterion 6).

The limits record ``data/model_answers/plan_limits.json`` is recomputed here from the committed files: the schemas, the
capability items and, when the processed tables are present, the approved M5 manifests. The plan must carry the values
of that record. No network, no key.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from typing import Any

import pytest

from annotation_autopsy.model_answers import limits as lim
from annotation_autopsy.model_answers.allowlist import REPO_ROOT, TASK_TYPES, load_allowlists
from annotation_autopsy.model_answers.budget import estimate_tokens
from annotation_autopsy.model_answers.config import LOCAL_PROVIDER, Plan, PriceRecord
from annotation_autopsy.model_answers.context_window import load_prices
from annotation_autopsy.model_answers.gates import PLAN_PATH, PRICES_PATH
from annotation_autopsy.model_answers.local_model import load_approved_model
from annotation_autopsy.model_answers.providers.base import STRUCTURED_MODE
from annotation_autopsy.model_answers.providers.ollama_rest import OllamaAdapter
from annotation_autopsy.model_answers.schemas import RATIONALE_MAX_CHARS, json_schema, validate_answer

PLAN = Plan.model_validate_json((REPO_ROOT / PLAN_PATH).read_text(encoding="utf-8"))
RECORD: dict[str, Any] = json.loads((REPO_ROOT / lim.LIMITS_PATH).read_text(encoding="utf-8"))
NUM_CTX_RECORD: dict[str, Any] = RECORD["num_ctx"]
LOCAL_SETTINGS = PLAN.settings[LOCAL_PROVIDER]  # type: ignore[index]


def _raw(path: str) -> bytes:
    return (REPO_ROOT / path).read_bytes()


# ---------------------------------------------------------------- the committed files


def test_every_committed_file_is_utf_8_without_a_byte_order_mark() -> None:
    for path in (PLAN_PATH, PRICES_PATH, lim.LIMITS_PATH, "data/model_answers/capability/items.json"):
        data = _raw(path)
        assert not data.startswith(b"\xef\xbb\xbf") and data.endswith(b"\n")
        data.decode("utf-8")


def test_the_budget_lines_are_8_planned_2_reserve_and_10_hard_cap() -> None:
    assert (PLAN.planned_budget_usd, PLAN.contingency_reserve_usd, PLAN.hard_cap_usd) == (8.0, 2.0, 10.0)


EXTERNAL_REASONING = {"openai": "medium", "anthropic": "medium", "google": "minimal", "groq": "medium"}


def test_the_plan_names_the_local_provider_and_the_four_external_ones() -> None:
    assert set(PLAN.settings) == {LOCAL_PROVIDER, *EXTERNAL_REASONING}
    assert all(set(PLAN.settings[p]) == set(TASK_TYPES) for p in PLAN.settings)


def test_the_external_models_run_on_provider_defaults_with_the_recorded_reasoning_level() -> None:
    for provider, level in EXTERNAL_REASONING.items():
        for task_type, settings in PLAN.settings[provider].items():  # type: ignore[index]
            assert settings.temperature is None  # left to the provider, reported as omitted
            assert settings.reasoning_setting == level and settings.max_attempts == 3 and settings.num_ctx is None
            assert settings.max_output_tokens == LOCAL_SETTINGS[task_type].max_output_tokens  # type: ignore[index]


def test_google_and_groq_are_paced_at_the_owner_account_limits() -> None:
    assert {p: (v.requests_per_minute, v.tokens_per_minute) for p, v in PLAN.pacing.items()} == {"google": (15, 250_000), "groq": (30, 8000)}
    assert PLAN.pacing["groq"].tokens_per_day_ceiling == 180_000 and PLAN.pacing["google"].tokens_per_day_ceiling is None


def test_the_settings_of_every_task_type_are_the_agreed_ones() -> None:
    for task_type, settings in LOCAL_SETTINGS.items():
        assert settings.temperature == 0.0 and settings.max_attempts == 3
        assert settings.structured_output_mode == STRUCTURED_MODE == "json_schema"
        assert settings.reasoning_setting == "provider_default"  # no reasoning setting is sent
        assert math.isfinite(settings.connect_timeout_s) and math.isfinite(settings.read_timeout_s)
        assert settings.read_timeout_s >= 600 and 0 < settings.connect_timeout_s <= 60  # generous for CPU inference, still finite
        assert settings.num_ctx is not None, task_type


def _local_price() -> PriceRecord:
    return next(p for p in load_prices(REPO_ROOT / PRICES_PATH) if p.provider == LOCAL_PROVIDER)


def test_the_price_record_of_the_local_model() -> None:
    price = _local_price()
    assert isinstance(price, PriceRecord)
    assert (price.provider, price.model_id) == (LOCAL_PROVIDER, "qwen2.5:7b")
    assert price.input_usd_per_million_tokens == 0 and price.output_usd_per_million_tokens == 0
    assert price.context_window_tokens == 32768 and price.source_url == "https://ollama.com/library/qwen2.5"
    assert price.checked_on == "2026-11-27"


def test_the_approved_local_model_is_the_priced_one() -> None:
    approved = load_approved_model(REPO_ROOT / "data/model_answers/local_model_approved.json")
    price = _local_price()
    assert approved.model_tag == price.model_id == "qwen2.5:7b"
    assert approved.documented_context_tokens == price.context_window_tokens


# ---------------------------------------------------------------- max_output_tokens


@pytest.mark.parametrize("task_type", TASK_TYPES)
def test_the_largest_answer_is_valid_and_has_every_field_at_its_longest_value(task_type: str) -> None:
    answer = lim.largest_valid_answer(task_type)
    assert validate_answer(task_type, answer).valid
    schema = json_schema(task_type)
    assert set(answer) == set(schema["required"])
    assert len(answer["rationale"]) == RATIONALE_MAX_CHARS
    size = len(json.dumps(answer, ensure_ascii=False))
    for name, prop in schema["properties"].items():
        alternatives: list[Any] = list(prop.get("enum", ())) or ([True] if prop.get("type") == "boolean" else [])
        if prop.get("type") == "integer":
            alternatives = list(range(prop["minimum"], prop["maximum"] + 1))
        for value in alternatives:
            changed = {**answer, name: value}
            if validate_answer(task_type, changed).valid:
                assert len(json.dumps(changed, ensure_ascii=False)) <= size, (name, value)


def test_the_longest_emotion_selection_is_every_name_but_neutral() -> None:
    emotions = lim.largest_valid_answer("emotion_labels")["emotions"]
    assert len(emotions) == 27 and "neutral" not in emotions


@pytest.mark.parametrize("task_type", TASK_TYPES)
def test_max_output_tokens_is_recomputed_from_the_schema_and_is_in_the_plan_and_the_record(task_type: str) -> None:
    bound = estimate_tokens(json.dumps(lim.largest_valid_answer(task_type), indent=2, ensure_ascii=False))
    expected = math.ceil(math.ceil(bound * lim.HEADROOM_FACTOR) / lim.OUTPUT_ROUNDING) * lim.OUTPUT_ROUNDING
    assert lim.derive_max_output_tokens(task_type) == expected
    assert LOCAL_SETTINGS[task_type].max_output_tokens == expected  # type: ignore[index]
    recorded = RECORD["max_output_tokens"]["per_task_type"][task_type]
    assert recorded["chosen_max_output_tokens"] == expected and recorded["conservative_token_bound"] == bound
    assert expected >= math.ceil(bound * 1.25), "clear headroom above the conservative bound"


# ---------------------------------------------------------------- num_ctx


def test_the_capability_item_maxima_are_recomputed_from_the_committed_items() -> None:
    measured = lim.measure_items(REPO_ROOT, load_allowlists(), lim.all_outputs())
    for task_type in TASK_TYPES:
        recorded = NUM_CTX_RECORD["measured_capability_items"][task_type]
        assert measured[task_type].as_dict() == recorded
        assert recorded["count"] == 4


def test_num_ctx_is_the_rounded_maximum_of_every_recorded_source_and_matches_the_plan() -> None:
    sources = [*NUM_CTX_RECORD["measured_capability_items"].values(), *NUM_CTX_RECORD["measured_m5_cases"].values()]
    assert len(sources) == 8
    biggest = max(s["max_estimated_total_tokens"] for s in sources)
    assert NUM_CTX_RECORD["measured_maximum_tokens"] == biggest
    chosen = NUM_CTX_RECORD["chosen_num_ctx"]
    assert chosen == lim.choose_num_ctx(biggest, NUM_CTX_RECORD["documented_context_tokens"]) == math.ceil(biggest / lim.NUM_CTX_ROUNDING) * lim.NUM_CTX_ROUNDING
    assert biggest <= chosen <= NUM_CTX_RECORD["documented_context_tokens"] == lim.approved_model().documented_context_tokens
    assert all(s.num_ctx == chosen for s in LOCAL_SETTINGS.values())
    assert str(chosen) in NUM_CTX_RECORD["reason"] and NUM_CTX_RECORD["reason"].strip()


def test_the_m5_manifests_are_all_counted_in_the_record() -> None:
    manifests = {t: json.loads(_raw(f"data/model_answers/manifests/{a.dataset_id}/{t}/m1.json")) for t, a in load_allowlists().items()}
    for task_type, manifest in manifests.items():
        assert NUM_CTX_RECORD["measured_m5_cases"][task_type]["count"] == len(manifest["case_keys"])
        assert NUM_CTX_RECORD["measured_m5_cases"][task_type]["largest_case_key"] in manifest["case_keys"]


def test_the_local_adapter_accepts_every_capability_item_with_the_planned_settings() -> None:
    allowlists = load_allowlists()
    from annotation_autopsy.model_answers.capability import load_items

    for item in load_items(REPO_ROOT, allowlists).items:
        settings = LOCAL_SETTINGS[item.task_type]  # type: ignore[index]
        call = lim.request_call(allowlists[item.task_type], _case(item), item.presented_order, settings.max_output_tokens, REPO_ROOT)
        OllamaAdapter().build_request(replace(call, settings=settings), "")  # raises an ``oversize`` error if the request is larger than num_ctx


def _case(item: Any) -> Any:
    from annotation_autopsy.model_answers.case_inputs import CaseInput

    return CaseInput(item.item_id, dict(item.fields))


def _tables_present() -> bool:
    return all((REPO_ROOT / "data/processed" / a.dataset_id).is_dir() for a in load_allowlists().values() if a.dataset_id != "dices350") and (
        REPO_ROOT / "data/processed/dices350_operational.csv"
    ).is_file()


def test_the_m5_maxima_are_recomputed_from_the_processed_tables_when_they_are_present() -> None:
    if not _tables_present():
        pytest.skip("the processed tables of the datasets are not in this checkout")
    measured = lim.measure_m5(REPO_ROOT, load_allowlists(), lim.all_outputs())
    for task_type in TASK_TYPES:
        assert measured[task_type].as_dict() == NUM_CTX_RECORD["measured_m5_cases"][task_type]


def test_the_record_holds_no_item_text() -> None:
    text = json.dumps(RECORD)
    for item in json.loads(_raw("data/model_answers/capability/items.json"))["items"]:
        for value in item["fields"].values():
            assert value not in text


def test_the_price_records_of_the_external_models() -> None:
    prices = {p.provider: p for p in load_prices(REPO_ROOT / PRICES_PATH)}
    assert {p: prices[p].model_id for p in EXTERNAL_REASONING} == {
        "openai": "gpt-6-luna", "anthropic": "claude-haiku-5-5", "google": "gemini-3.5-flash-lite", "groq": "openai/gpt-oss-120b",
    }
    assert (prices["openai"].input_usd_per_million_tokens, prices["openai"].output_usd_per_million_tokens) == (0.10, 0.50)
    assert (prices["anthropic"].input_usd_per_million_tokens, prices["anthropic"].output_usd_per_million_tokens) == (0.10, 0.50)
    for free in ("google", "groq"):  # free tiers: the budget counts 0, the standard rates are kept for reference
        assert prices[free].input_usd_per_million_tokens == prices[free].output_usd_per_million_tokens == 0
        assert prices[free].reference_note and "reference only" in prices[free].reference_note
    assert all(p.source_url.startswith("https://") and p.checked_on == "2026-11-29" for p in prices.values() if p.provider != LOCAL_PROVIDER)
