"""Model runs for the rubric evaluation through the Stage 4 layer (Requirements 6 and 7).

One call per Item and attempt goes through ``run_attempt`` with an injected provider and transport,
the Stage 4 ledger (reserve before, actual after) and a cache keyed on the model ID, the complete
prompt, the Guideline hash, the Item hash and the generation settings. Before each reservation the
runner refuses a call that would take the study past its 3-dollar ceiling or leave less than 4
dollars of the project cap for Stage 9. Every attempt is kept as its own record; the second never
overwrites the first. Raw records go to the git-ignored run folder; the committed summary holds
counts, categories, costs and times only.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.model_answers.budget import AttemptKey, Ledger, bucket_for_attempt, estimate_tokens, max_cost
from annotation_autopsy.model_answers.config import HARD_CAP_USD, PriceRecord, Settings
from annotation_autopsy.model_answers.providers.attempt import AttemptResult, run_attempt, settled_cost
from annotation_autopsy.model_answers.providers.base import STRUCTURED_MODE, CallSpec, ErrorClass, Provider, Transport
from annotation_autopsy.rubric_eval.items import Item, render_item
from annotation_autopsy.rubric_eval.protocol import SYSTEM_TEXT, ModelEntry, ModelProtocol, answer_schema, user_text, validate_answer

STUDY_CEILING_USD = 3.0
STAGE9_RESERVE_USD = 4.0
RUN_PREFIX = "rubric-"
TASK_TYPE = "rubric_evaluation"
LIMIT_STOPS = frozenset({ErrorClass.QUOTA.value, ErrorClass.UNCLASSIFIED_429.value, ErrorClass.RATE_LIMIT_PAUSED.value})
RATE_LIMIT_MIN_WAIT_S = 30.0
RATE_LIMIT_MAX_WAIT_S = 300.0


class RunRefused(Exception):
    """A gate refuses the run or the next call."""


def run_id(entry: ModelEntry) -> str:
    return f"{RUN_PREFIX}{entry.name}-r1"


def settings_for(entry: ModelEntry) -> Settings:
    return Settings(temperature=entry.temperature, max_output_tokens=entry.max_output_tokens,
                    structured_output_mode=STRUCTURED_MODE, reasoning_setting=entry.reasoning_setting,
                    connect_timeout_s=20.0, read_timeout_s=180.0, max_attempts=2)


def price_for(entry: ModelEntry) -> PriceRecord:
    return PriceRecord(provider=entry.provider, model_id=entry.model_id,
                       input_usd_per_million_tokens=entry.input_usd_per_million_tokens,
                       output_usd_per_million_tokens=entry.output_usd_per_million_tokens,
                       context_window_tokens=1_000_000, source_url=entry.price_source_url, checked_on=entry.price_checked_on)


def item_sha256(item: Item) -> str:
    return hashlib.sha256(json.dumps(item.model_dump(mode="json"), sort_keys=True).encode("utf-8")).hexdigest()


def cache_key(entry: ModelEntry, system: str, user: str, guideline_sha: str, item: Item) -> str:
    parts = {"model_id": entry.model_id, "provider": entry.provider, "system": system, "user": user,
             "guideline_sha256": guideline_sha, "item_sha256": item_sha256(item),
             "settings": settings_for(entry).model_dump(mode="json"), "endpoint": entry.endpoint, "api_version": entry.api_version}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def call_max_cost(entry: ModelEntry, system: str, user: str) -> float:
    tokens = estimate_tokens("\n".join((system, user, json.dumps(answer_schema(), sort_keys=True))))
    return max_cost(tokens, entry.max_output_tokens, price_for(entry))


def estimate(entry: ModelEntry, items: Sequence[Item], guideline: str) -> dict[str, float]:
    """Expected and maximum spend for one model: one attempt per Item expected, two per Item at most."""
    per_item = [call_max_cost(entry, SYSTEM_TEXT, user_text(guideline, render_item(item))) for item in items]
    one = math.fsum(per_item)
    return {"one_attempt_usd": _round_up(one), "maximum_usd": _round_up(2 * one)}


def _round_up(usd: float) -> float:
    """Six decimal places, rounded up, so a shown estimate never understates the spend."""
    return math.ceil(usd * 1_000_000 - 1e-9) / 1_000_000


def study_spent(ledger: Ledger) -> float:
    return math.fsum(s.charged_usd for s in ledger.states().values() if s.key.run_id.startswith(RUN_PREFIX))


def gate_problem(ledger: Ledger, cost: float) -> str | None:
    if study_spent(ledger) + cost > STUDY_CEILING_USD + 1e-9:
        return f"the study ceiling of {STUDY_CEILING_USD:.2f} US dollars would be exceeded"
    if ledger.usage().total_usd + cost > HARD_CAP_USD - STAGE9_RESERVE_USD + 1e-9:
        return f"less than {STAGE9_RESERVE_USD:.2f} US dollars of the project cap would remain for Stage 9"
    return None


def classify(result: AttemptResult) -> tuple[dict[str, Any] | None, str | None]:
    if result.outcome == "refused":
        return None, "refusal"
    if result.outcome == "error":
        return None, "provider_timeout" if result.error_class == ErrorClass.TIMEOUT else "non_evaluation"
    return validate_answer(result.answer_text, result.finish_reason)


@dataclass(frozen=True)
class RunContext:
    entry: ModelEntry
    protocol: ModelProtocol
    guideline: str
    provider: Provider
    transport: Transport
    api_key: str
    ledger: Ledger
    run_folder: Path
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


def _attempt(ctx: RunContext, item: Item, attempt: int, system: str, user: str) -> dict[str, Any]:
    key_sha = cache_key(ctx.entry, system, user, ctx.protocol.guideline_sha256, item)
    cached = ctx.run_folder / "cache" / f"{key_sha}.json"
    base = {"run_id": run_id(ctx.entry), "item_id": item.item_id, "attempt": attempt, "model_id": ctx.entry.model_id,
            "cache_key": key_sha, "system_sha256": hashlib.sha256(system.encode()).hexdigest(),
            "user_sha256": hashlib.sha256(user.encode()).hexdigest()}
    if cached.exists():
        stored = json.loads(cached.read_text(encoding="utf-8"))
        return {**base, **{k: stored[k] for k in ("answer", "category", "request_ms", "answer_text")}, "from_cache": True, "cost_usd": 0.0}
    cost = call_max_cost(ctx.entry, system, user)
    problem = gate_problem(ctx.ledger, cost)
    if problem:
        raise RunRefused(problem)
    ledger_key = AttemptKey(run_id(ctx.entry), item.item_id, attempt)
    ctx.ledger.reserve(bucket_for_attempt(attempt), ledger_key, ctx.entry.provider, cost)
    call = CallSpec(task_type=TASK_TYPE, model_id=ctx.entry.model_id, system=system, user=user, schema=answer_schema(),
                    settings=settings_for(ctx.entry))
    started = ctx.clock()
    result = run_attempt(ctx.provider, ctx.transport, call, ctx.api_key)
    request_ms = int(round((ctx.clock() - started) * 1000))
    if result.request_sent:
        charged = settled_cost(result, price_for(ctx.entry), cost)
        ctx.ledger.record_actual(ledger_key, charged)
    else:
        charged = 0.0
        ctx.ledger.record_unsent_failure(ledger_key)
    answer, category = classify(result)
    request = {"system": system, "user": user, "schema": answer_schema(), "settings": ctx.entry.model_dump(mode="json")}
    request_json = json.dumps(request, sort_keys=True, ensure_ascii=False)
    record = {**base, "answer": answer, "category": category, "request_ms": request_ms, "answer_text": result.answer_text,
              "request": request, "request_sha256": hashlib.sha256(request_json.encode("utf-8")).hexdigest(),
              "response_text": result.response_text,
              "response_sha256": None if result.response_text is None else hashlib.sha256(result.response_text.encode("utf-8")).hexdigest(),
              "http_status": result.http_status, "request_sent": result.request_sent, "retry_after_s": result.retry_after_s,
              "from_cache": False, "cost_usd": charged, "error_class": result.error_class.value if result.error_class else None,
              "finish_reason": result.finish_reason, "returned_model_id": result.returned_model_id, "api_version": result.api_version,
              "input_tokens": result.usage.input_tokens, "output_tokens": result.usage.output_tokens}
    if answer is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(cached, (json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
    return record


def _interrupted(ctx: RunContext, item: Item, attempt: int, reserved_usd: float) -> dict[str, Any]:
    """An attempt reserved in the ledger whose result was never stored, because the run stopped during the call.

    Whether the provider answered or charged is unknown, so the reservation stays charged in the ledger and the
    attempt counts as a failed one; the retry rule then applies as usual.
    """
    return {"run_id": run_id(ctx.entry), "item_id": item.item_id, "attempt": attempt, "model_id": ctx.entry.model_id,
            "answer": None, "category": "non_evaluation", "error_class": "interrupted", "request_ms": None,
            "answer_text": None, "from_cache": False, "cost_usd": reserved_usd}


def run_model(ctx: RunContext, items: Sequence[Item]) -> dict[str, Any]:
    """Run every Item, at most two attempts each, and write the attempt records and the run summary."""
    records: list[dict[str, Any]] = []
    for item in items:
        system, user = SYSTEM_TEXT, user_text(ctx.guideline, render_item(item))
        for attempt in (1, 2):
            path = ctx.run_folder / "attempts" / f"{item.item_id}-attempt{attempt}.json"
            if path.exists():
                # A run stopped earlier continues: a stored attempt is reused and never overwritten.
                record = json.loads(path.read_text(encoding="utf-8"))
            else:
                if ctx.entry.pause_s and any(not r["from_cache"] for r in records):
                    ctx.sleep(ctx.entry.pause_s)
                open_state = ctx.ledger.states().get(AttemptKey(run_id(ctx.entry), item.item_id, attempt))
                record = (_interrupted(ctx, item, attempt, open_state.charged_usd) if open_state and open_state.unresolved
                          else _attempt(ctx, item, attempt, system, user))
                path.parent.mkdir(parents=True, exist_ok=True)
                write_bytes_atomic(path, (json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
            records.append(record)
            if record["answer"] is not None:
                break
            error_class = record.get("error_class")
            if error_class in LIMIT_STOPS and not record.get("from_cache"):
                raise RunRefused(f"limit stop ({error_class}) at {item.item_id} attempt {attempt}; the same command continues "
                                 "after the provider's reset, reusing every stored attempt")
            if error_class == ErrorClass.RATE_LIMIT.value and attempt == 1 and not record.get("from_cache"):
                # A 429 is retried only after the provider's stated Retry-After. A missing or invalid value, or one above
                # the cap, stops the run instead, so the retry never comes earlier than the provider allows.
                stated = record.get("retry_after_s")
                if not isinstance(stated, (int, float)) or stated < 0 or stated > RATE_LIMIT_MAX_WAIT_S:
                    raise RunRefused(f"rate limit at {item.item_id} without a usable Retry-After of at most "
                                     f"{RATE_LIMIT_MAX_WAIT_S:g} seconds; the same command continues later, reusing every stored attempt")
                ctx.sleep(max(float(stated), RATE_LIMIT_MIN_WAIT_S, ctx.entry.pause_s))
    return summarise(ctx.entry, records, [item.item_id for item in items])


def summarise(entry: ModelEntry, records: Sequence[dict[str, Any]], item_ids: Sequence[str]) -> dict[str, Any]:
    """Counts, categories, cost and request times only. No model text."""
    final = {r["item_id"]: r for r in records}
    valid = [i for i in item_ids if final.get(i, {}).get("answer") is not None]
    categories = Counter(r["category"] for r in records if r["category"] is not None)
    return {"run_id": run_id(entry), "provider": entry.provider, "model_id": entry.model_id, "expected_items": len(item_ids),
            "valid_items": len(valid), "invalid_items": sorted(set(item_ids) - set(valid)),
            "attempts": len(records), "retries": sum(1 for r in records if r["attempt"] == 2),
            "failure_categories": dict(sorted(categories.items())),
            "provider_errors": dict(sorted(Counter(r.get("error_class") for r in records if r.get("error_class")).items())), "from_cache": sum(1 for r in records if r["from_cache"]),
            "cost_usd": round(math.fsum(r["cost_usd"] for r in records), 6),
            "request_ms": {r["item_id"]: r["request_ms"] for r in records if r["answer"] is not None}}


def amended_final(records: Sequence[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None, dict[str, Any] | None, bool]:
    """Re-check the stored attempts of one Item under the current validation (Amendment A2), without a new call.

    Returns the answer of the first attempt that passes, or None with the category of the last attempt; the record used;
    and whether the result differs from the stored classification. No stored record or answer text is changed.
    """
    ordered = sorted(records, key=lambda r: r["attempt"])
    for record in ordered:
        text = record.get("answer_text")
        answer, category = validate_answer(text, record.get("finish_reason")) if text is not None else (None, record.get("category"))
        if record.get("error_class") or record.get("category") in {"refusal", "provider_timeout", "non_evaluation"}:
            answer, category = None, record.get("category")
        if answer is not None:
            return answer, None, record, record.get("answer") is None
    last = ordered[-1] if ordered else None
    if last is None:
        return None, "not run", None, False
    return None, str(last.get("category") or "invalid"), last, False
