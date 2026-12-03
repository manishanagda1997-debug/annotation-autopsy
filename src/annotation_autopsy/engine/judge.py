"""The judgement step (Requirements 5, 6.4 to 6.6 and 8): calls through the Stage 4 adapters, ledger and price records,
a content cache keyed on every effective setting, at most two judgement attempts, Stage 4-style transport retries, and
the budget gates of Requirement 8.5.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from annotation_autopsy.engine.config import Configuration
from annotation_autopsy.engine.guideline import Guideline
from annotation_autopsy.engine.inputs import InvestigationInput
from annotation_autopsy.engine.prompt import PROMPT_VERSION, SYSTEM_TEXT, judgement_schema, retry_text, user_text
from annotation_autopsy.engine.records import CaseRecord, write_new
from annotation_autopsy.engine.relations import Relations
from annotation_autopsy.engine.validate import Checked, check_judgement
from annotation_autopsy.model_answers.budget import AttemptKey, BudgetError, Ledger, bucket_for_attempt, estimate_tokens, max_cost
from annotation_autopsy.model_answers.config import HARD_CAP_USD, PriceRecord, Settings
from annotation_autopsy.model_answers.providers.attempt import run_attempt, settled_cost
from annotation_autopsy.model_answers.providers.base import STRUCTURED_MODE, CallSpec, ErrorClass, Provider, Transport

STAGE9_ALLOCATION_USD = 4.0
HELDOUT_RESERVE_USD = 2.85  # fixed budget policy: 40 held-out cases at most 2.71 plus 5 percent
DEV_SPEND_CAP_USD = round(STAGE9_ALLOCATION_USD - HELDOUT_RESERVE_USD, 2)  # 1.15
ENGINE_RUN_PREFIXES = ("dev-", "heldout-", "app_import-")
RETRYABLE = frozenset({ErrorClass.SERVER, ErrorClass.TIMEOUT, ErrorClass.NETWORK, ErrorClass.RATE_LIMIT})
LIMIT_STOPS = frozenset({ErrorClass.QUOTA, ErrorClass.UNCLASSIFIED_429, ErrorClass.RATE_LIMIT_PAUSED})
WAIT_CAP_S = 300.0
TASK_TYPE = "engine_judgement"
# Finish reasons that mean the output limit ended the answer (OpenAI, Anthropic, Google, Groq and Ollama spellings).
CUT_OFF_REASONS = frozenset({"max_output_tokens", "max_tokens", "MAX_TOKENS", "length"})


class RunStopped(RuntimeError):
    """A budget gate, a limit stop or a provider wait that cannot be met stops the run; written results are kept."""


@dataclass
class EngineContext:
    configuration_name: str
    configuration: Configuration
    configuration_sha256: str
    provider: Provider
    transport: Transport
    api_key: str
    ledger: Ledger
    price: PriceRecord
    run_id: str
    cache_folder: Path
    calls_folder: Path
    guideline: Guideline
    relations: Relations
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    stats: dict[str, int] = field(default_factory=dict)
    spend_cap_usd: float | None = None  # dev runs: reconciled engine spend may never pass this


def settings_for(c: Configuration) -> Settings:
    return Settings(temperature=c.temperature, max_output_tokens=c.max_output_tokens, structured_output_mode=STRUCTURED_MODE,
                    reasoning_setting=c.reasoning_setting, connect_timeout_s=20.0, read_timeout_s=180.0,
                    max_attempts=c.transport_attempt_limit, num_ctx=c.num_ctx)


def call_for(ctx: EngineContext, user: str) -> CallSpec:
    return CallSpec(task_type=TASK_TYPE, model_id=ctx.configuration.model_id, system=SYSTEM_TEXT, user=user,
                    schema=judgement_schema(), settings=settings_for(ctx.configuration))


RETRY_NAMES_ALLOWANCE_TOKENS = 256  # room for the failed check names of a retry message


def context_problem(configuration: Configuration, users: Sequence[tuple[str, Sequence[str]]], guideline: Guideline) -> str | None:
    """For a configuration with ``num_ctx``: the largest possible retry request plus the full output allowance must fit.

    Each item is a first-attempt user text and its candidate IDs. The retry adds the retry message with every candidate clause
    and an allowance for the failed check names; the estimate is the Stage 4 conservative one. Checked before any folder exists.
    """
    if configuration.num_ctx is None:
        return None
    schema = json.dumps(judgement_schema(), sort_keys=True, ensure_ascii=False)
    worst = 0
    for user, ids in users:
        retry = f"{user}\n\n{retry_text([], ids, guideline)}"
        worst = max(worst, estimate_tokens("\n".join((SYSTEM_TEXT, retry, schema))) + RETRY_NAMES_ALLOWANCE_TOKENS)
    total = worst + configuration.max_output_tokens
    if total > configuration.num_ctx:
        return f"the largest retry request needs about {total} tokens with the output allowance, more than num_ctx {configuration.num_ctx}"
    return None


def cache_key(ctx: EngineContext, call: CallSpec) -> str:
    """Provider, model, prompt version and the canonical request with every effective setting (Requirement 8.4)."""
    request = {"provider": ctx.configuration.provider, "model_id": call.model_id, "prompt_version": PROMPT_VERSION,
               "system": call.system, "user": call.user, "schema": call.schema, "settings": call.settings.model_dump(mode="json")}
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def max_request_cost(ctx_configuration: Configuration, price: PriceRecord, call: CallSpec) -> float:
    text = "\n".join((call.system, call.user, json.dumps(call.schema, sort_keys=True, ensure_ascii=False)))
    return max_cost(estimate_tokens(text), ctx_configuration.max_output_tokens, price)


def _cached(ctx: EngineContext, key: str) -> dict[str, Any] | None:
    path = ctx.cache_folder / f"{key}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def cache_validity(ctx: EngineContext, key: str) -> bool | None:
    """True when the cached response for this exact key passed every Post_Judgement_Check; None when not checked or absent."""
    path = ctx.cache_folder / f"{key}.checked.json"
    return json.loads(path.read_text(encoding="utf-8"))["passed"] if path.exists() else None


def engine_spent(ledger: Ledger) -> float:
    return math.fsum(s.charged_usd for s in ledger.states().values() if s.key.run_id.startswith(ENGINE_RUN_PREFIXES))


def cap_problem(ctx: EngineContext, cost: float, transport_attempt: int) -> str | None:
    """Before every billable call of a dev run: reconciled engine spend plus this call's maximum, counting every transport
    attempt still allowed for it, must stay within the dev cap, so the held-out reserve is never touched."""
    if ctx.spend_cap_usd is None:
        return None
    remaining = ctx.configuration.transport_attempt_limit - transport_attempt + 1
    if engine_spent(ctx.ledger) + cost * remaining > ctx.spend_cap_usd + 1e-9:
        return f"the dev spending cap of {ctx.spend_cap_usd:.2f} US dollars would be passed; the held-out reserve stays untouched"
    return None


def gate_problem(ledger: Ledger, maximum: float) -> str | None:
    """Requirement 8.5: within the protected Stage 9 allocation and within the project cap."""
    if engine_spent(ledger) + maximum > STAGE9_ALLOCATION_USD + 1e-9:
        return f"the maximum would pass the protected Stage 9 allocation of {STAGE9_ALLOCATION_USD:.2f} US dollars"
    if ledger.usage().total_usd + maximum > HARD_CAP_USD + 1e-9:
        return f"the maximum would pass the project cap of {HARD_CAP_USD:.2f} US dollars"
    return None


def remaining_requests(first_attempt_valid: bool | None) -> int:
    """Requests still possible for one case: none after a valid cached first attempt, the retry after a failed one, else two."""
    if first_attempt_valid is True:
        return 0
    return 1 if first_attempt_valid is False else 2


def maximum_spend(configuration: Configuration, price: PriceRecord, per_case: Sequence[tuple[CallSpec, bool | None]]) -> float:
    """Σ over every billable request still possible: transport attempt limit × maximum request cost (Requirement 8.5)."""
    return math.fsum(remaining_requests(valid) * configuration.transport_attempt_limit * max_request_cost(configuration, price, call)
                     for call, valid in per_case)


def _one_judgement_attempt(ctx: EngineContext, item: InvestigationInput, call: CallSpec, judgement_attempt: int,
                           rec: CaseRecord) -> tuple[str | None, str | None, str]:
    """One judgement attempt with its transport attempts. Returns (answer text, failure name, cache key)."""
    key = cache_key(ctx, call)
    hit = _cached(ctx, key)
    if hit is not None:
        rec.cache_hits += 1
        return hit["answer_text"], None, key
    for transport_attempt in range(1, ctx.configuration.transport_attempt_limit + 1):
        cost = max_request_cost(ctx.configuration, ctx.price, call)
        problem = gate_problem(ctx.ledger, cost) or cap_problem(ctx, cost, transport_attempt)
        if problem:
            raise RunStopped(problem)
        ledger_key = AttemptKey(ctx.run_id, item.case_key, judgement_attempt * 10 + transport_attempt)
        try:
            ctx.ledger.reserve(bucket_for_attempt(judgement_attempt), ledger_key, ctx.configuration.provider, cost)
        except BudgetError as error:
            raise RunStopped(f"budget refused: {error}") from None
        started = ctx.clock()
        result = run_attempt(ctx.provider, ctx.transport, call, ctx.api_key)
        if result.request_sent:
            charged = settled_cost(result, ctx.price, cost)
            ctx.ledger.record_actual(ledger_key, charged)
        else:
            charged = 0.0
            ctx.ledger.record_unsent_failure(ledger_key)
        rec.calls += 1
        rec.cost_usd = round(rec.cost_usd + charged, 6)
        rec.input_tokens += result.usage.input_tokens or 0
        rec.output_tokens += result.usage.output_tokens or 0
        record = {"run_id": ctx.run_id, "case_key": item.case_key, "judgement_attempt": judgement_attempt,
                  "transport_attempt": transport_attempt, "provider": ctx.configuration.provider, "model_id": call.model_id,
                  "returned_model_id": result.returned_model_id, "model_version": result.provider_model_version,
                  "prompt_version": PROMPT_VERSION, "settings": call.settings.model_dump(mode="json"), "system": call.system,
                  "user": call.user, "response_text": result.response_text, "answer_text": result.answer_text,
                  "error_class": result.error_class.value if result.error_class else None, "http_status": result.http_status,
                  "input_tokens": result.usage.input_tokens, "output_tokens": result.usage.output_tokens, "cost_usd": charged,
                  "finish_reason": result.finish_reason, "output_limit_reached": result.finish_reason in CUT_OFF_REASONS,
                  "elapsed_ms": int(round((ctx.clock() - started) * 1000)), "timestamp": ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "cache_key": key, "from_cache": False}
        write_new(ctx.calls_folder / f"{item.case_key.replace('/', '_')}-j{judgement_attempt}-t{transport_attempt}.json", record)
        if result.finish_reason in CUT_OFF_REASONS:
            rec.output_limit_hits += 1  # a cut-off answer is never cached, repaired or shortened; it fails this attempt
            return None, "output_limit", key
        if result.outcome == "answered" and result.answer_text is not None:
            write_new(ctx.cache_folder / f"{key}.json", {"cache_key": key, "answer_text": result.answer_text})
            return result.answer_text, None, key
        if result.error_class in LIMIT_STOPS:
            raise RunStopped(f"limit stop ({result.error_class.value}) at {item.case_key}; the run can continue after the reset")
        if result.error_class not in RETRYABLE or transport_attempt == ctx.configuration.transport_attempt_limit:
            return None, f"provider_{result.error_class.value if result.error_class else 'no_answer'}", key
        rec.transport_retries += 1
        if result.error_class == ErrorClass.RATE_LIMIT:
            wait = result.retry_after_s
            if wait is None or wait < 0 or wait > WAIT_CAP_S:
                raise RunStopped(f"a provider wait at {item.case_key} cannot be met within {WAIT_CAP_S:g} seconds")
            ctx.sleep(wait)
    return None, "provider_no_answer", key  # pragma: no cover - the loop always returns


def judge_case(ctx: EngineContext, item: InvestigationInput, candidate_ids: Sequence[str], rec: CaseRecord) -> Checked | None:
    """At most two judgement attempts. Returns the passing check result, or None for an Engine_Failure."""
    users = [user_text(item.judgement_view(), candidate_ids, ctx.guideline)]
    for judgement_attempt in (1, 2):
        call = call_for(ctx, users[-1])
        text, failure, key = _one_judgement_attempt(ctx, item, call, judgement_attempt, rec)
        rec.attempts = judgement_attempt
        if failure is not None:
            rec.failed_checks.append([failure])
            checked = None
        else:
            checked = check_judgement(text or "", item, set(candidate_ids), ctx.guideline, ctx.relations)
            marker = ctx.cache_folder / f"{key}.checked.json"
            if not marker.exists():
                write_new(marker, {"cache_key": key, "passed": checked.passed})
            if checked.passed:
                rec.first_attempt_passed = judgement_attempt == 1
                return checked
            rec.failed_checks.append(list(checked.failed))
        users.append(f"{users[0]}\n\n{retry_text(rec.failed_checks[-1], candidate_ids, ctx.guideline)}")
    return None
