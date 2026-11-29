"""The run engine: one provider, one dataset, one Task_Type, one Case at a time (Requirements 7, 9 and 10).

The engine is provider-neutral. It works only through the ``Provider`` protocol, an injected ``Transport`` and
the registry that hands it one provider. It names no provider, reads no environment and opens no network
connection. The key value arrives as an argument, goes to the adapter and into a scrub list, and is never
stored.

For every attempt the order is fixed (R10.12): check the cache, reserve in the ledger, write the Rendered_Prompt,
send, validate, map the presented order back, write the raw response and the Run_Record, then write the ledger
line. A crash between two steps loses at most one attempt and leaves a reservation in place. The run stops at
the first budget refusal (R9.7) and at the retry limits (R10.6). A failed attempt of unknown billing stays
reserved at its maximum cost until the owner corrects it.

A limit stop (R10.15) ends the run at once. Its attempt is kept as a Run_Record with error class ``quota``,
``unclassified_429`` or ``rate_limit_paused``, which is the audit record of the stop. A Case whose every attempt is a
limit stop has no model answer and stays open: a later invocation sends it again under the next attempt number. Requests of a provider with a pacing entry in the
plan wait for the per-minute limits first (R10.14).
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.ingest.study.docs import read_document
from annotation_autopsy.model_answers.budget import (
    AttemptKey,
    Bucket,
    BudgetError,
    BudgetRefused,
    Ledger,
    LedgerError,
    bucket_for_attempt,
    estimate_tokens,
    max_cost,
)
from annotation_autopsy.model_answers.cache import CacheKey, find_reusable
from annotation_autopsy.model_answers.case_inputs import CaseInput, CaseInputs
from annotation_autopsy.model_answers.config import (
    LOCAL_PROVIDER,
    RUN_TYPE_DATASET,
    Allowlist,
    Plan,
    PriceRecord,
    Settings,
    template_version_for,
)
from annotation_autopsy.model_answers.context_window import load_prices, price_for, prompt_text
from annotation_autopsy.model_answers.dry_run import run_dry_run
from annotation_autopsy.model_answers.gates import PLAN_PATH, PRICES_PATH, manifest_path
from annotation_autopsy.model_answers.local_model import LOCAL_APPROVED_PATH, load_approved_model
from annotation_autopsy.model_answers.daily_ceiling import (
    EVENTS_FILE,
    RESERVATIONS_FILE,
    DailyCeiling,
    DailyCeilingReached,
    DamagedUsage,
    append_line,
    parse_utc,
    provider_usage,
    refusal_event,
    reported_tokens,
    reservation_line,
)
from annotation_autopsy.model_answers.pacing import Pacer
from annotation_autopsy.model_answers.providers.attempt import AttemptResult, run_attempt, settled_cost
from annotation_autopsy.model_answers.providers.base import (
    CallSpec,
    LIMIT_STOPS,
    ErrorClass,
    Provider,
    Transport,
    estimated_request_tokens,
    scrub,
    scrub_object,
)
from annotation_autopsy.model_answers.records import (
    PROMPTS_FOLDER,
    RESPONSES_FOLDER,
    RUNS_DIR,
    append_record,
    attempt_slug,
    canonical_json,
    new_record,
    read_records,
    records_path,
    rendered_prompt_text,
    run_folder,
    sha256_text,
    write_stage4_tables,
    write_text_file,
)
from annotation_autopsy.model_answers.requests.builders import (
    RequestPayload,
    build_emotion_labels,
    build_pair_judgement,
    build_safety_rating,
    build_survey_answers,
)
from annotation_autopsy.model_answers.requests.render import (
    PromptTemplate,
    RenderedPrompt,
    load_template,
    render_prompt,
    static_slots,
)
from annotation_autopsy.model_answers.retry import RetryPolicy, RunCounters, next_action
from annotation_autopsy.model_answers.run_summary import build_run_summary, write_run_summary
from annotation_autopsy.model_answers.schemas import SCHEMA_VERSION, json_schema, map_presented_to_original, validate_answer

NEW_ATTEMPT_REASON: Final[str] = "new_attempt"
AFTER_LIMIT_REASON: Final[str] = "after_limit_stop"
LIMIT_STOP_CLASSES: Final[frozenset[str]] = frozenset(c.value for c in LIMIT_STOPS)
RunClock = Callable[[], float]
Now = Callable[[], str]
Sleep = Callable[[float], None]


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class RunStop(Exception):
    """The run stops. ``reason`` is ``budget``, ``retry_limit``, ``provider_stopped``, ``limit_stop`` or ``ledger``."""

    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


# ---------------------------------------------------------------- setup


@dataclass(frozen=True)
class RunSetup:
    """Everything one run needs, loaded and checked. It holds no key and no dataset text."""

    root: Path
    provider: str
    dataset_id: str
    task_type: str
    model_id: str
    run_id: str
    plan: Plan
    settings: Settings
    price: PriceRecord
    allowlist: Allowlist
    template: PromptTemplate
    manifest: Mapping[str, Any]
    manifest_sha256: str
    statics: Mapping[str, str]
    run_type: str = RUN_TYPE_DATASET
    # The approved digest of the local model (empty for an external provider). It joins the model ID in the cache key,
    # so a different build under the same tag never reuses a stored answer.
    model_digest: str = ""

    @property
    def folder(self) -> Path:
        return run_folder(self.root, self.run_id, self.run_type)

    @property
    def case_keys(self) -> tuple[str, ...]:
        return tuple(self.manifest["case_keys"])

    @property
    def policy(self) -> RetryPolicy:
        return RetryPolicy.from_plan(self.plan, self.settings)

    @property
    def settings_sha256(self) -> str:
        return sha256_text(canonical_json(self.settings.model_dump(exclude_none=True)))

    @property
    def price_sha256(self) -> str:
        return sha256_text(canonical_json(self.price.model_dump(exclude_none=True)))

    def presented_order(self, case_key: str) -> str | None:
        """``original`` or ``swapped`` for a PrivacyAlign Case, ``None`` for the other Task_Types."""
        if self.task_type != "pair_judgement":
            return None
        return str(self.manifest["presented_order"][case_key])


def run_id_for(root: Path, provider: str, dataset_id: str, task_type: str) -> str:
    """``<provider>-<dataset>-<task>-<counter>``. The latest existing counter continues, none gives 001 (R7.1)."""
    prefix = f"{provider}-{dataset_id}-{task_type}-"
    base = root / RUNS_DIR
    counters = [
        int(p.name[len(prefix) :]) for p in (base.iterdir() if base.is_dir() else []) if p.name.startswith(prefix) and p.name[len(prefix) :].isdigit()
    ]
    return f"{prefix}{max(counters, default=1):03d}"


def check_manifest(manifest: Any, dataset_id: str, task_type: str) -> list[str]:
    """Problems that make a Case_Manifest unusable for this run. The manifest holds IDs only."""
    if not isinstance(manifest, dict):
        return ["the manifest is not a JSON object"]
    problems: list[str] = []
    if manifest.get("dataset_id") != dataset_id or manifest.get("task_type") != task_type:
        problems.append("the manifest is for another dataset or Task_Type")
    keys = manifest.get("case_keys")
    if not isinstance(keys, list) or any(not isinstance(k, str) or not k for k in keys) or len(set(keys)) != len(keys):
        problems.append("case_keys must be a list of distinct, non-empty text")
        return problems
    if task_type == "pair_judgement":
        order = manifest.get("presented_order")
        if not isinstance(order, dict) or any(order.get(k) not in ("original", "swapped") for k in keys):
            problems.append("every Case needs a presented order of original or swapped")
    return problems


def settings_for(plan: Plan, provider: str, task_type: str) -> Settings | None:
    return plan.settings.get(provider, {}).get(task_type)  # type: ignore[call-overload, no-any-return]


# ---------------------------------------------------------------- rendering


def build_payload(allowlist: Allowlist, case_input: CaseInput, task_type: str, presented_order: str | None) -> RequestPayload:
    if task_type == "pair_judgement":
        return build_pair_judgement(allowlist, case_input, presented_order or "original")
    builders = {"safety_rating": build_safety_rating, "emotion_labels": build_emotion_labels, "survey_answers": build_survey_answers}
    return builders[task_type](allowlist, case_input)


def render_case(setup: RunSetup, case_input: CaseInput) -> RenderedPrompt:
    """The Rendered_Prompt of one Case, built only from the Allowlist fields of its Case_Input."""
    payload = build_payload(setup.allowlist, case_input, setup.task_type, setup.presented_order(case_input.case_key))
    return render_prompt(setup.template, payload, setup.allowlist, setup.statics, setup.root)


def cache_key_for(setup: RunSetup, case_input: CaseInput, rendered: RenderedPrompt) -> CacheKey:
    return CacheKey(
        run_type=setup.run_type,
        provider=setup.provider,
        model_id=f"{setup.model_id}@{setup.model_digest}" if setup.model_digest else setup.model_id,
        template_version=setup.template.version,
        prompt_sha256=rendered.prompt_sha256,
        case_input_sha256=case_input.sha256,
        settings_sha256=setup.settings_sha256,
        schema_version=SCHEMA_VERSION,
    )


def maximum_cost(setup: RunSetup, rendered: RenderedPrompt) -> float:
    return max_cost(estimate_tokens(prompt_text(rendered)), setup.settings.max_output_tokens, setup.price)


# ---------------------------------------------------------------- answers


@dataclass(frozen=True)
class Interpretation:
    status: str
    outcome: str
    reason: str
    presented: Any | None
    original: dict[str, Any] | None
    rationale: str | None


def interpret_result(task_type: str, result: AttemptResult, presented_order: str | None) -> Interpretation:
    """Validate the answer and map a presented order back to the original identities. Nothing is repaired."""
    if result.outcome == "error":
        return Interpretation("error", "not_validated", "", None, None, None)
    if result.outcome == "refused":
        return Interpretation("refused", "refused", "the model refused the request", None, None, None)
    try:
        parsed = json.loads(result.answer_text or "")
    except ValueError:
        return Interpretation("invalid", "invalid", "the answer is not valid JSON", None, None, None)
    checked = validate_answer(task_type, parsed)
    if not checked.valid or checked.answer is None:
        return Interpretation("invalid", "invalid", checked.reason, parsed, None, None)
    original = checked.answer
    if task_type == "pair_judgement":
        original = map_presented_to_original(checked.answer, presented_order or "original").original
    return Interpretation("ok", "valid", "", checked.answer, original, checked.answer["rationale"])


# ---------------------------------------------------------------- the engine


@dataclass
class RunTally:
    """Counts of one invocation. No Case_Key and no text."""

    first_attempts: int = 0
    repeat_attempts: int = 0
    retries: int = 0
    reused: int = 0
    resumed_after_limit_stop: int = 0
    skipped_existing: int = 0
    without_input: int = 0
    excluded: int = 0
    stop_reason: str | None = None
    stop_message: str = ""
    statuses: dict[str, int] = field(default_factory=dict)

    def count_status(self, status: str) -> None:
        self.statuses[status] = self.statuses.get(status, 0) + 1


class Engine:
    """Runs the Cases of one manifest. The key value is held privately and is never part of ``repr``."""

    def __init__(
        self,
        setup: RunSetup,
        provider: Provider,
        transport: Transport,
        api_key: str,
        ledger: Ledger,
        case_inputs: CaseInputs,
        *,
        new_attempt_cases: Collection[str] = (),
        only_cases: Collection[str] | None = None,
        counters: RunCounters | None = None,
        clock: RunClock = time.monotonic,
        sleep: Sleep = time.sleep,
        now: Now = utc_now,
        pacer: Pacer | None = None,
    ) -> None:
        self.setup = setup
        self._provider = provider
        self._transport = transport
        self._api_key = api_key
        self._ledger = ledger
        self._inputs = {c.case_key: c for c in case_inputs.cases}
        self._new_attempt_cases = frozenset(new_attempt_cases)
        self._only = None if only_cases is None else frozenset(only_cases)
        self._clock, self._sleep, self._now = clock, sleep, now
        self._folder = setup.folder
        self._records_file = records_path(setup.root, setup.run_id, setup.run_type)
        self.records: list[dict[str, Any]] = read_records(self._records_file)
        self._counters = counters or RunCounters()
        limits = setup.plan.pacing.get(setup.provider)  # type: ignore[call-overload]
        self.pacer = pacer if pacer is not None else (Pacer(limits, clock, sleep) if limits is not None else None)
        ceiling = limits.tokens_per_day_ceiling if limits is not None else None
        self._ceiling = ceiling
        self.daily: DailyCeiling | None = None
        self.tally = RunTally()

    def __repr__(self) -> str:
        return f"Engine(run_id={self.setup.run_id!r})"

    @property
    def counters(self) -> RunCounters:
        """The retry counters of the run. A capability run carries them from one Task_Type to the next."""
        return self._counters

    # -- planning

    def _prior_attempts(self) -> dict[str, int]:
        """Highest attempt number per Case in this run, from the records and from the ledger reservations."""
        prior: dict[str, int] = {}
        for record in self.records:
            prior[record["case_key"]] = max(prior.get(record["case_key"], 0), record["attempt"])
        for key in self._ledger.states():
            if key.run_id == self.setup.run_id:
                prior[key.case_key] = max(prior.get(key.case_key, 0), key.attempt)
        return prior

    def _verifies(self, record: Mapping[str, Any]) -> bool:
        """A stored response is reusable only while its raw response file is present and unchanged."""
        name, digest = record["raw_response_file"], record["raw_response_sha256"]
        if not isinstance(name, str) or not isinstance(digest, str):
            return False
        path = self._folder / name
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest

    def run(self) -> RunTally:
        """Process the Cases of the manifest in order. A stop is recorded in the tally, never raised."""
        try:
            if self._ceiling:
                try:
                    self.daily = DailyCeiling.from_usage(self._ceiling, provider_usage(self.setup.root, self.setup.provider))
                except DamagedUsage as damaged:
                    raise RunStop("ledger", f"local daily token ceiling: {damaged}; the count cannot be trusted, so nothing is sent") from None
            prior = self._prior_attempts()
            for case_key in self.setup.case_keys:
                if self._only is None or case_key in self._only:
                    self._case(case_key, prior.get(case_key, 0))
        except RunStop as stop:
            self.tally.stop_reason, self.tally.stop_message = stop.reason, str(stop)
        except LedgerError as error:
            self.tally.stop_reason, self.tally.stop_message = "ledger", str(error)
        return self.tally

    def _case(self, case_key: str, prior_attempts: int) -> None:
        case_input = self._inputs.get(case_key)
        if case_input is None:
            self.tally.without_input += 1
            return
        rendered = render_case(self.setup, case_input)
        key = cache_key_for(self.setup, case_input, rendered)
        repeat = case_key in self._new_attempt_cases
        if not repeat and find_reusable(self.records, key, case_key, self._verifies) is not None:
            self.tally.reused += 1
            return
        if prior_attempts and not repeat:
            if self._only_limit_stops(case_key):
                self.tally.resumed_after_limit_stop += 1
                self._attempts(case_input, rendered, key, prior_attempts + 1, AFTER_LIMIT_REASON)
                return
            self.tally.skipped_existing += 1
            return
        self._attempts(case_input, rendered, key, prior_attempts + 1, NEW_ATTEMPT_REASON if prior_attempts else None)

    def _only_limit_stops(self, case_key: str) -> bool:
        """True when the Case has attempts and every recorded one is a limit stop, so it has no model answer yet.

        A ledger reservation with no Run_Record (a crash mid-attempt) keeps the Case closed, as before.
        """
        mine = [r for r in self.records if r["case_key"] == case_key]
        recorded = {r["attempt"] for r in mine}
        reserved = {k.attempt for k in self._ledger.states() if k.run_id == self.setup.run_id and k.case_key == case_key}
        return bool(mine) and reserved <= recorded and all(r["error_class"] in LIMIT_STOP_CLASSES for r in mine)

    # -- attempts of one Case

    def _attempts(self, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, attempt: int, reason: str | None) -> None:
        local = 1
        while True:
            self._check_daily_ceiling(case_input, rendered)
            if attempt == 1:
                self.tally.first_attempts += 1
            elif reason in (NEW_ATTEMPT_REASON, AFTER_LIMIT_REASON):
                self.tally.repeat_attempts += 1
            else:
                self.tally.retries += 1
            result, record = self._attempt(case_input, rendered, key, attempt, reason)
            self.tally.count_status(record["status"])
            if result.error_class in LIMIT_STOPS:
                raise RunStop(
                    "limit_stop",
                    f"limit stop ({result.error_class.value}) at Case {case_input.case_key}, attempt {attempt}: {result.safe_message}; the Case stays open for a resume",
                )
            if result.error_class is ErrorClass.OVERSIZE and not result.request_sent:
                # An exclusion (R13.6): the request was too large for num_ctx, was not sent and was never cut.
                # It is no provider failure, so it neither retries nor counts toward the consecutive errors.
                self.tally.excluded += 1
                return
            decision = next_action(
                self.setup.policy,
                self._counters,
                attempt=local,
                outcome="error" if record["status"] == "error" else record["status"],
                error_class=result.error_class if record["status"] == "error" else None,
                retry_after_s=result.retry_after_s,
                no_retry_hint=result.no_retry_hint,
            )
            self._counters = decision.counters
            if decision.action == "stop_provider":
                raise RunStop("provider_stopped", decision.reason)
            if decision.action == "stop_run":
                raise RunStop("retry_limit", decision.reason)
            if decision.action == "stop_limit":
                raise RunStop("limit_stop", decision.reason)
            if decision.action != "retry":
                return
            self._sleep(decision.wait_s)
            attempt, local = attempt + 1, local + 1
            reason = result.error_class.value if result.error_class is not None else "error"

    def _attempt(
        self, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, attempt: int, reason: str | None
    ) -> tuple[AttemptResult, dict[str, Any]]:
        setup = self.setup
        bucket = bucket_for_attempt(attempt)
        cost = maximum_cost(setup, rendered)
        attempt_key = AttemptKey(setup.run_id, case_input.case_key, attempt)
        self._reserve(bucket, attempt_key, cost, case_input, rendered, key, reason)
        slug = attempt_slug(case_input.case_key, attempt)
        prompt_file = write_text_file(self._folder, f"{PROMPTS_FOLDER}/{slug}.json", rendered_prompt_text(rendered.system, rendered.user, rendered.schema))
        call = self._call(rendered)
        if self.pacer is not None:
            self.pacer.wait_before(estimated_request_tokens(call))
        started_at = self._now()
        self._reserve_tokens(case_input.case_key, attempt, started_at, call)
        started = self._clock()
        result = run_attempt(self._provider, self._transport, call, self._api_key)
        if self.pacer is not None and result.request_sent:
            self.pacer.reconcile(result.usage.input_tokens, result.usage.output_tokens)
        result = self._paused_class(result)
        self._settle_tokens(case_input.case_key, attempt, started_at, result)
        elapsed = round((self._clock() - started) * 1000) if result.request_sent else None
        raw_file, raw_sha = self._store_response(result, slug)
        interpretation = interpret_result(setup.task_type, result, setup.presented_order(case_input.case_key))
        record = self._record(
            case_input, rendered, key, attempt, reason, bucket, started_at, elapsed, result, interpretation,
            settled_cost(result, setup.price, cost), prompt_file, raw_file, raw_sha,
        )
        self._write(record)
        self._settle(attempt_key, result, cost)
        return result, record

    def _check_daily_ceiling(self, case_input: CaseInput, rendered: RenderedPrompt) -> None:
        """Stop before sending when the request would pass the local daily token ceiling (R10.14).

        No reservation, Run_Record or ledger line is written; an audit event goes to the Run_Folder.
        """
        if self.daily is None:
            return
        now = self._now()
        try:
            self.daily.check(parse_utc(now), estimated_request_tokens(self._call(rendered)))
        except DailyCeilingReached as reached:
            plan_sha = hashlib.sha256((self.setup.root / PLAN_PATH).read_bytes()).hexdigest() if (self.setup.root / PLAN_PATH).is_file() else ""
            append_line(self._folder / EVENTS_FILE, refusal_event(self.setup.provider, self.setup.run_id, case_input.case_key, now, reached, plan_sha))
            raise RunStop("limit_stop", str(reached)) from None

    def _reserve_tokens(self, case_key: str, attempt: int, started_at: str, call: CallSpec) -> None:
        """Persist the conservative estimate before sending, so a lost answer or a crash never erases it."""
        if self.daily is None:
            return
        estimate = estimated_request_tokens(call)
        key = (self.setup.run_id, case_key, attempt)
        append_line(self._folder / RESERVATIONS_FILE, reservation_line(self.setup.provider, key, started_at, estimate))
        self.daily.set(key, parse_utc(started_at), estimate)

    def _settle_tokens(self, case_key: str, attempt: int, started_at: str, result: AttemptResult) -> None:
        """Reported usage replaces the reservation; a sent request without usage keeps it; an unsent one counts 0."""
        if self.daily is None:
            return
        key = (self.setup.run_id, case_key, attempt)
        tokens = reported_tokens({"input_tokens": result.usage.input_tokens, "output_tokens": result.usage.output_tokens})
        if tokens is not None:
            self.daily.set(key, parse_utc(started_at), tokens)
        elif not result.request_sent:
            self.daily.set(key, parse_utc(started_at), 0)

    def _paused_class(self, result: AttemptResult) -> AttemptResult:
        """A confirmed rate limit whose stated wait is above the cap is recorded as ``rate_limit_paused``: it is never retried early."""
        if result.error_class is ErrorClass.RATE_LIMIT and self.setup.policy.is_limit_stop(result.error_class, result.retry_after_s):
            note = (
                f"cause rate_limit; stop reason retry_after_exceeds_cap: the stated wait of {result.retry_after_s:g} s "
                f"is above the cap of the plan; {result.safe_message}"
            )
            return replace(result, error_class=ErrorClass.RATE_LIMIT_PAUSED, safe_message=note)
        return result

    def _call(self, rendered: RenderedPrompt) -> CallSpec:
        setup = self.setup
        return CallSpec(setup.task_type, setup.model_id, rendered.system, rendered.user, json_schema(setup.task_type), setup.settings)

    def _reserve(
        self, bucket: Bucket, attempt_key: AttemptKey, cost: float, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, reason: str | None
    ) -> None:
        try:
            self._ledger.reserve(bucket, attempt_key, self.setup.provider, cost, self.setup.run_type)
        except BudgetRefused as refusal:
            skipped = self._skipped_record(case_input, rendered, key, attempt_key.attempt, reason, bucket, str(refusal))
            self._write(skipped)
            self.tally.count_status("skipped_budget")
            raise RunStop("budget", str(refusal)) from None
        except (LedgerError, BudgetError) as error:
            raise RunStop("ledger", str(error)) from None

    def _store_response(self, result: AttemptResult, slug: str) -> tuple[str | None, str | None]:
        if result.response_text is None:
            return None, None
        text = scrub(result.response_text, [self._api_key])
        name = write_text_file(self._folder, f"{RESPONSES_FOLDER}/{slug}.txt", text)
        return name, sha256_text(text)

    def _write(self, record: dict[str, Any]) -> None:
        clean = scrub_object(record, [self._api_key])
        append_record(self._records_file, clean)
        self.records.append(clean)

    def _settle(self, attempt_key: AttemptKey, result: AttemptResult, reserved: float) -> None:
        """The ledger line after the Run_Record. An unknown billing state writes nothing and stays reserved."""
        try:
            if result.billing == "not_sent":
                self._ledger.record_unsent_failure(attempt_key)
            elif result.billing in ("known", "usage_missing"):
                self._ledger.record_actual(attempt_key, settled_cost(result, self.setup.price, reserved))
        except (LedgerError, BudgetError) as error:
            raise RunStop("ledger", str(error)) from None

    # -- records

    def _base(self, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, attempt: int, reason: str | None, bucket: Bucket) -> dict[str, Any]:
        setup = self.setup
        return {
            "run_id": setup.run_id, "run_type": setup.run_type, "dataset_id": setup.dataset_id, "task_type": setup.task_type, "case_key": case_input.case_key,
            "attempt": attempt, "retry_reason": reason, "provider": setup.provider, "requested_model_id": setup.model_id,
            "settings": setup.settings.model_dump(exclude_none=True), "settings_sha256": setup.settings_sha256, "template_version": setup.template.version,
            "prompt_sha256": rendered.prompt_sha256, "rendered_prompt_sha256": rendered.prompt_sha256, "schema_version": SCHEMA_VERSION,
            "case_input_sha256": case_input.sha256, "cache_key": key.as_dict(), "cache_key_sha256": key.sha256(),
            "presented_order": setup.presented_order(case_input.case_key), "price_record_sha256": setup.price_sha256, "ledger_bucket": bucket,
        }

    def _skipped_record(
        self, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, attempt: int, reason: str | None, bucket: Bucket, message: str
    ) -> dict[str, Any]:
        empty = dict.fromkeys(
            (
                "returned_model_id", "provider_model_version", "api_version", "requested_at_utc", "rendered_prompt_file",
                "provider_request_id", "client_observed_elapsed_ms", "input_tokens", "output_tokens", "reasoning_tokens",
                "refusal_text", "error_class", "http_status", "finish_reason", "answer_presented", "answer_original", "rationale",
                "raw_response_file", "raw_response_sha256",
            )
        )
        return new_record(
            **self._base(case_input, rendered, key, attempt, reason, bucket), **empty,
            usage_missing=False, cost_usd=0.0, status="skipped_budget", validation_outcome="not_validated", validation_reason="",
            refusal=False, error_message_safe=message, omitted_settings=[], schema_keywords_removed=[],
        )

    def _record(
        self, case_input: CaseInput, rendered: RenderedPrompt, key: CacheKey, attempt: int, reason: str | None, bucket: Bucket,
        started_at: str, elapsed: int | None, result: AttemptResult, interpretation: Interpretation, cost: float,
        prompt_file: str, raw_file: str | None, raw_sha: str | None,
    ) -> dict[str, Any]:
        fields = result.record_fields()
        return new_record(
            **self._base(case_input, rendered, key, attempt, reason, bucket), **fields,
            requested_at_utc=started_at, client_observed_elapsed_ms=elapsed, cost_usd=cost, rendered_prompt_file=prompt_file,
            status=interpretation.status, validation_outcome=interpretation.outcome, validation_reason=interpretation.reason,
            refusal=interpretation.status == "refused", answer_presented=interpretation.presented,
            answer_original=interpretation.original, rationale=interpretation.rationale,
            raw_response_file=raw_file, raw_response_sha256=raw_sha,
        )


# ---------------------------------------------------------------- dry run


def dry_run_report(setup: RunSetup, case_inputs: CaseInputs) -> dict[str, Any]:
    """The Dry_Run of one combination (R9.3). Cases without a Case_Input are left out and counted by the caller."""
    kept = [c.case_key for c in case_inputs.cases if c.case_key in set(setup.case_keys)]
    by_key = {c.case_key: c for c in case_inputs.cases}
    manifest = {"dataset_id": setup.dataset_id, "task_type": setup.task_type, "case_keys": kept}
    return run_dry_run(
        [manifest],
        lambda _dataset, _task, key: render_case(setup, by_key[key]),
        {setup.provider: setup.model_id},  # type: ignore[dict-item]
        [setup.price],
        {(setup.provider, setup.task_type): setup.settings.max_output_tokens},  # type: ignore[dict-item]
    )


# ---------------------------------------------------------------- loading and finishing


class SetupError(Exception):
    """A document of the run is missing or invalid. The text names the problem and holds no dataset text."""


def load_manifest(root: Path, dataset_id: str, task_type: str) -> tuple[dict[str, Any], str]:
    """The committed Case_Manifest (IDs only) and the SHA-256 of its file."""
    path = root / manifest_path(dataset_id, task_type)
    data = path.read_bytes()
    manifest = json.loads(data.decode("utf-8"))
    problems = check_manifest(manifest, dataset_id, task_type)
    if problems:
        raise SetupError(f"manifest {path.name}: {problems[0]}")
    return manifest, hashlib.sha256(data).hexdigest()


def _check_local_settings(provider: str, settings: Settings, price: PriceRecord) -> None:
    """The local provider needs ``num_ctx`` and a zero price (API charge 0). No other provider may set ``num_ctx``."""
    if provider != LOCAL_PROVIDER:
        if settings.num_ctx is not None:
            raise SetupError(f"num_ctx is a Setting of the local provider only, not of {provider}")
        return
    if settings.num_ctx is None:
        raise SetupError("the Settings of the local provider need num_ctx")
    if price.input_usd_per_million_tokens != 0 or price.output_usd_per_million_tokens != 0:
        raise SetupError("the price record of the local provider must be zero")


def _approved_digest(root: Path) -> str:
    """The digest of the approved local model. A missing or empty record leaves no digest; the live gates refuse that run."""
    path = root / LOCAL_APPROVED_PATH
    if not path.is_file():
        return ""
    return load_approved_model(path).digest


def assemble_setup(
    root: Path,
    provider: str,
    dataset_id: str,
    model_id: str,
    allowlist: Allowlist,
    manifest: Mapping[str, Any],
    manifest_sha256: str,
    run_id: str,
    run_type: str = RUN_TYPE_DATASET,
) -> RunSetup:
    """Load the plan, the price and the template, and join them with a checked manifest. No dataset table is read.

    A capability run passes its own manifest of item IDs and the SHA-256 of the item file. Everything else, the
    Settings, the price, the template and the static slots, comes from the same files as for a dataset run.
    """
    task_type = allowlist.task_type
    try:
        plan = read_document(root / PLAN_PATH, Plan)
        settings = settings_for(plan, provider, task_type)
        if settings is None:
            raise SetupError(f"the plan has no Settings, and so no approved output limit, for {provider} and {task_type}")
        price = price_for(load_prices(root / PRICES_PATH), provider, model_id)  # type: ignore[arg-type]
        _check_local_settings(provider, settings, price)
        digest = _approved_digest(root) if provider == LOCAL_PROVIDER else ""
        template = load_template(allowlist, template_version_for(task_type), root)
        statics = static_slots(task_type, root)
    except (ValueError, OSError, BudgetError) as error:
        raise SetupError(str(error)) from error
    return RunSetup(
        root, provider, dataset_id, task_type, model_id, run_id, plan, settings, price, allowlist, template, manifest, manifest_sha256, statics, run_type, digest
    )


def load_setup(root: Path, provider: str, dataset_id: str, model_id: str, allowlist: Allowlist) -> RunSetup:
    """Load the plan, the price, the manifest and the template of one dataset run. No dataset table is read."""
    try:
        manifest, manifest_sha256 = load_manifest(root, dataset_id, allowlist.task_type)
    except (ValueError, OSError) as error:
        raise SetupError(str(error)) from error
    run_id = run_id_for(root, provider, dataset_id, allowlist.task_type)
    return assemble_setup(root, provider, dataset_id, model_id, allowlist, manifest, manifest_sha256, run_id)


@dataclass(frozen=True)
class RunFiles:
    """The files written at the end of a run."""

    evaluation_table: Path
    explanation_table: Path
    summary: Path


def finalize_run(setup: RunSetup, engine: Engine) -> RunFiles:
    """Write the two Stage 4 tables of the dataset and the committed summary of this run."""
    evaluation, explanation = write_stage4_tables(setup.root, setup.dataset_id)
    summary = build_run_summary(
        engine.records,
        run_id=setup.run_id,
        manifest_sha256=setup.manifest_sha256,
        manifest_version=str(setup.manifest.get("manifest_version", "")),
        template_version=setup.template.version,
        cases_in_manifest=len(setup.case_keys),
        cases_reused=engine.tally.reused,
        cases_without_input=engine.tally.without_input,
    )
    return RunFiles(evaluation, explanation, write_run_summary(setup.root, summary))
