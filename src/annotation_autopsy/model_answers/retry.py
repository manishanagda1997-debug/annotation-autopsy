"""Error classification and the retry policy (Requirement 10, criteria 5 and 6; design "Retry policy").

Both are pure functions. ``classify_error`` maps an HTTP status or a transport failure to an ``ErrorClass``.
``next_action`` decides what happens after one attempt, from the limits of the plan and the counters of the run.

Rules that never bend:

* A response that was received and read as a model answer (valid, invalid or refused) is never retried.
* Only ``timeout``, ``network``, ``rate_limit`` and ``server`` are retried, and only inside the limits.
* ``auth`` and ``bad_request`` stop the provider.
* A limit stop (``quota``, ``unclassified_429``, or a confirmed rate limit whose wait is above the cap of the plan)
  stops the run at once and is never retried early. The Case stays open, so a later resume continues from it.
* A retry is a new attempt. This module does not touch the ledger: the earlier attempt stays reserved.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Final, Literal

from annotation_autopsy.model_answers.config import Plan, Settings
from annotation_autopsy.model_answers.providers.base import LIMIT_STOPS, RETRYABLE, STOPS_PROVIDER, ErrorClass

Action = Literal["next_case", "retry", "stop_provider", "stop_run", "stop_limit"]
Outcome = Literal["ok", "invalid", "refused", "error"]

AUTH_STATUSES: Final[frozenset[int]] = frozenset({401, 403})
RATE_LIMIT_STATUS: Final[int] = 429
TRANSPORT_FAILURES: Final[frozenset[str]] = frozenset({"timeout", "network", "oversize"})


@dataclass(frozen=True)
class Classification:
    """The class of a failed attempt, the wait the provider asked for and whether it said not to retry."""

    error_class: ErrorClass
    retry_after_s: float | None = None
    no_retry_hint: bool = False


def parse_retry_after(value: str | None) -> float | None:
    """``Retry-After`` as seconds. A date, a negative number or anything unreadable gives ``None``."""
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def classify_error(
    *,
    status: int | None = None,
    failure: str | None = None,
    quota_exhausted: bool = False,
    headers: Mapping[str, str] | None = None,
    local: bool = False,
    body_retry_after_s: float | None = None,
    model_output_failed: bool = False,
    unclassified_429: bool = False,
) -> Classification:
    """Closed classification of a failed attempt (design "Retry policy").

    ``local`` is a failure before the request left the machine. ``failure`` is a transport failure kind
    (``timeout``, ``network`` or ``oversize``). Otherwise ``status`` is the HTTP status of a response that is
    not a success. A 429 is ``quota`` when the adapter confirms an exhausted quota, ``unclassified_429`` when documented
    fields cannot classify it, and ``rate_limit`` otherwise. The first two stop the run and leave the Case open. A rejection
    of the model's own output (``model_output_failed``) is ``malformed``. ``body_retry_after_s`` is a wait stated in
    the error body, used when no ``Retry-After`` header is sent.
    """
    lowered = {k.lower(): v for k, v in (headers or {}).items()}
    retry_after = parse_retry_after(lowered.get("retry-after"))
    if retry_after is None:
        retry_after = body_retry_after_s
    no_retry = lowered.get("x-should-retry", "").strip().lower() == "false"
    if local:
        return Classification(ErrorClass.BAD_REQUEST)
    if failure is not None:
        if failure not in TRANSPORT_FAILURES:
            raise ValueError(f"unknown failure kind: {failure}")
        return Classification(ErrorClass(failure), retry_after, no_retry)
    if status is None or isinstance(status, bool) or not 100 <= status <= 599:
        return Classification(ErrorClass.MALFORMED)
    if 200 <= status < 300:
        raise ValueError("a success status is not an error")
    if status in AUTH_STATUSES:
        return Classification(ErrorClass.AUTH, retry_after, no_retry)
    if status == RATE_LIMIT_STATUS:
        if quota_exhausted:
            kind = ErrorClass.QUOTA
        elif unclassified_429:
            kind = ErrorClass.UNCLASSIFIED_429
        else:
            kind = ErrorClass.RATE_LIMIT
        return Classification(kind, retry_after, no_retry)
    if model_output_failed:
        return Classification(ErrorClass.MALFORMED, retry_after, no_retry)
    if status >= 500:
        return Classification(ErrorClass.SERVER, retry_after, no_retry)
    return Classification(ErrorClass.BAD_REQUEST, retry_after, no_retry)


@dataclass(frozen=True)
class RetryPolicy:
    """The limits of the plan. ``max_attempts`` counts the first attempt of a Case."""

    max_attempts: int
    max_retries_per_run: int
    max_consecutive_errors: int
    backoff_seconds: tuple[float, ...]
    retry_after_cap_seconds: float

    def __post_init__(self) -> None:
        if self.max_attempts < 1 or self.max_retries_per_run < 0 or self.max_consecutive_errors < 1:
            raise ValueError("retry limits are out of range")
        if not self.backoff_seconds or any(s < 0 or not math.isfinite(s) for s in self.backoff_seconds):
            raise ValueError("the backoff schedule needs at least one finite number of at least zero")
        if self.retry_after_cap_seconds < 0 or not math.isfinite(self.retry_after_cap_seconds):
            raise ValueError("the Retry-After cap must be a finite number of at least zero")

    @classmethod
    def from_plan(cls, plan: Plan, settings: Settings) -> RetryPolicy:
        return cls(
            max_attempts=settings.max_attempts,
            max_retries_per_run=plan.max_retries_per_run,
            max_consecutive_errors=plan.max_consecutive_errors,
            backoff_seconds=tuple(plan.backoff_seconds),
            retry_after_cap_seconds=plan.retry_after_cap_seconds,
        )

    def is_limit_stop(self, error_class: ErrorClass | None, retry_after_s: float | None) -> bool:
        """True for a limit stop: a class of ``LIMIT_STOPS``, or a confirmed rate limit whose stated wait is above the cap.

        A wait above the cap is never cut short: the run pauses and the Case is resumed after the reset.
        """
        if error_class in LIMIT_STOPS:
            return True
        return error_class is ErrorClass.RATE_LIMIT and retry_after_s is not None and retry_after_s > self.retry_after_cap_seconds

    def backoff_for(self, attempt: int) -> float:
        """The fixed wait before the attempt that follows attempt number ``attempt`` (the last step repeats)."""
        return self.backoff_seconds[min(attempt - 1, len(self.backoff_seconds) - 1)]


@dataclass(frozen=True)
class RunCounters:
    """The two counters of a run. ``consecutive_errors`` returns to zero after any received response."""

    retries_used: int = 0
    consecutive_errors: int = 0


@dataclass(frozen=True)
class RetryDecision:
    action: Action
    wait_s: float
    reason: str
    counters: RunCounters


def _decision(action: Action, reason: str, counters: RunCounters, wait_s: float = 0.0) -> RetryDecision:
    return RetryDecision(action, wait_s, reason, counters)


def next_action(
    policy: RetryPolicy,
    counters: RunCounters,
    *,
    attempt: int,
    outcome: Outcome,
    error_class: ErrorClass | None = None,
    retry_after_s: float | None = None,
    no_retry_hint: bool = False,
) -> RetryDecision:
    """What to do after attempt number ``attempt`` of a Case.

    ``outcome`` is ``ok``, ``invalid`` or ``refused`` for a response that was received and read as a model answer,
    and ``error`` for every other result. A received answer never leads to ``retry``.
    """
    if attempt < 1:
        raise ValueError("an attempt number starts at 1")
    if outcome != "error":
        return _decision("next_case", f"a model answer was received ({outcome}); it is never retried", replace(counters, consecutive_errors=0))
    if error_class is None:
        raise ValueError("an error outcome needs an error class")
    if policy.is_limit_stop(error_class, retry_after_s):
        kind = error_class.value if error_class in LIMIT_STOPS else "rate_limit_paused: the stated wait is above the cap of the plan"
        return _decision("stop_limit", f"limit stop ({kind}); the run stops and the Case stays open for a resume", counters)
    after = replace(counters, consecutive_errors=counters.consecutive_errors + 1)
    if error_class in STOPS_PROVIDER:
        return _decision("stop_provider", f"{error_class.value} stops the provider", after)
    limit_hit = after.consecutive_errors >= policy.max_consecutive_errors
    if error_class not in RETRYABLE or no_retry_hint:
        why = f"{error_class.value} is not retried" if error_class not in RETRYABLE else "the provider said not to retry"
        if limit_hit:
            return _decision("stop_run", "max_consecutive_errors reached", after)
        return _decision("next_case", why, after)
    if limit_hit:
        return _decision("stop_run", "max_consecutive_errors reached", after)
    if attempt >= policy.max_attempts:
        return _decision("next_case", "max_attempts reached for this Case", after)
    if counters.retries_used >= policy.max_retries_per_run:
        return _decision("stop_run", "max_retries_per_run reached", after)
    wait = policy.backoff_for(attempt)
    if retry_after_s is not None:
        if retry_after_s > policy.retry_after_cap_seconds:
            return _decision("stop_run", "Retry-After is above the cap of the plan", after)
        wait = max(wait, retry_after_s)
    return _decision("retry", f"{error_class.value}: retry after the backoff", replace(after, retries_used=counters.retries_used + 1), wait)
