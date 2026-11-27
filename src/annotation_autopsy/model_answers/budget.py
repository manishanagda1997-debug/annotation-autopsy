"""Token estimate, maximum cost, the Budget_Ledger and ``may_send`` (Requirement 9, criteria 1 to 3 and 5 to 7).

No network and no table access. The ledger is one append-only JSON-lines file. Every line is checked on
every read, and a corrupt line (a broken write, a gap in ``seq``, an unknown kind) stops the run with a
``LedgerError``. The spent amount of an attempt is its latest ``actual`` or ``correction`` line, or, if it
has none, its ``reserve`` line at the maximum cost. An attempt whose billing state is unknown therefore
stays reserved at its maximum until a ``correction`` replaces it. A bucket never lends to the other.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from annotation_autopsy.model_answers.config import (
    CONTINGENCY_RESERVE_USD,
    HARD_CAP_USD,
    PLANNED_BUDGET_USD,
    RUN_TYPE_DATASET,
    RUN_TYPES,
    PriceRecord,
)

Bucket = Literal["planned", "contingency"]
Kind = Literal["reserve", "actual", "correction"]

PLANNED: Final[Bucket] = "planned"
CONTINGENCY: Final[Bucket] = "contingency"
BUCKETS: Final[tuple[Bucket, ...]] = (PLANNED, CONTINGENCY)
KINDS: Final[tuple[str, ...]] = ("reserve", "actual", "correction")
BUCKET_LIMITS: Final[dict[Bucket, float]] = {PLANNED: PLANNED_BUDGET_USD, CONTINGENCY: CONTINGENCY_RESERVE_USD}

# Conservative offline estimate: every two UTF-8 bytes count as one token, the sum is multiplied by the
# safety factor, and a fixed overhead covers message framing. Common English text needs about one token
# per four bytes, so the estimate is about two and a half times the usual count.
BYTES_PER_TOKEN: Final[float] = 2.0
SAFETY_FACTOR: Final[float] = 1.25
FRAMING_OVERHEAD_TOKENS: Final[int] = 64
ESTIMATE_METHOD: Final[dict[str, object]] = {
    "method": "utf8-bytes-bound-v1",
    "bytes_per_token": BYTES_PER_TOKEN,
    "safety_factor": SAFETY_FACTOR,
    "framing_overhead_tokens": FRAMING_OVERHEAD_TOKENS,
}

_ROUND_DIGITS: Final[int] = 9
_LEDGER_FIELDS: Final[frozenset[str]] = frozenset(
    {"seq", "kind", "bucket", "run_id", "run_type", "case_key", "attempt", "provider", "at_utc"}
)


class BudgetError(Exception):
    """A budget input is not usable (a missing price, a negative number)."""


class LedgerError(BudgetError):
    """The ledger holds a corrupt line, or a new line would break its rules. The run stops."""


class BudgetRefused(BudgetError):
    """An attempt would exceed its bucket or the Hard_Cap. The run stops (R9.7)."""


def estimate_tokens(text: str) -> int:
    """An upper-bound estimate of the input tokens of ``text`` (R9.3)."""
    size = len(text.encode("utf-8"))
    return math.ceil(size / BYTES_PER_TOKEN * SAFETY_FACTOR) + FRAMING_OVERHEAD_TOKENS


def max_cost(est_input_tokens: int, max_output_tokens: int, price: PriceRecord) -> float:
    """``input tokens x input price + maximum output tokens x output price``, in US dollars (R9.3)."""
    if est_input_tokens < 0 or max_output_tokens < 0:
        raise BudgetError("a token count is negative")
    return (
        est_input_tokens * price.input_usd_per_million_tokens + max_output_tokens * price.output_usd_per_million_tokens
    ) / 1_000_000


def bucket_for_attempt(attempt: int) -> Bucket:
    """The first attempt is charged to the planned bucket, a retry or repeat to the contingency bucket (R9.2)."""
    if attempt < 1:
        raise BudgetError("an attempt number starts at 1")
    return PLANNED if attempt == 1 else CONTINGENCY


def _rounded(value: float) -> float:
    return round(value, _ROUND_DIGITS)


def within_hard_cap(total_used: float, cost: float, hard_cap: float = HARD_CAP_USD) -> bool:
    """True when the total spent and reserved amount plus ``cost`` stays within the Hard_Cap (R9.1)."""
    return _rounded(total_used + cost) <= hard_cap


@dataclass(frozen=True)
class AttemptKey:
    run_id: str
    case_key: str
    attempt: int


@dataclass(frozen=True)
class AttemptState:
    """The latest state of one attempt: its bucket, its charged amount and whether billing is still unknown."""

    key: AttemptKey
    bucket: Bucket
    provider: str
    charged_usd: float
    unresolved: bool
    run_type: str = RUN_TYPE_DATASET


@dataclass(frozen=True)
class Usage:
    planned_usd: float
    contingency_usd: float

    @property
    def total_usd(self) -> float:
        return math.fsum((self.planned_usd, self.contingency_usd))

    def of(self, bucket: Bucket) -> float:
        return self.planned_usd if bucket == PLANNED else self.contingency_usd


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def may_send(
    usage: Usage,
    bucket: Bucket,
    cost: float,
    *,
    limits: dict[Bucket, float] | None = None,
    hard_cap: float = HARD_CAP_USD,
) -> Decision:
    """Decide whether an attempt of maximum cost ``cost`` may be sent (R9.6, design "Budget algorithm")."""
    if bucket not in BUCKETS:
        raise BudgetError(f"unknown bucket {bucket!r}")
    if not math.isfinite(cost) or cost < 0:
        raise BudgetError("the maximum cost must be a finite number of at least zero")
    limit = (limits or BUCKET_LIMITS)[bucket]
    if _rounded(usage.of(bucket) + cost) > limit:
        return Decision(False, f"the {bucket} bucket limit of {limit:.2f} US dollars would be exceeded")
    if not within_hard_cap(usage.total_usd, cost, hard_cap):
        return Decision(False, f"the Hard_Cap of {hard_cap:.2f} US dollars would be exceeded")
    return Decision(True, "within the bucket limit and the Hard_Cap")


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        raise LedgerError(f"{name} must be a finite number of at least zero")
    return float(value)


def _cost_field(kind: str) -> str:
    return "max_cost_usd" if kind == "reserve" else "cost_usd"


def _check_line(line: dict[str, Any], expected_seq: int) -> None:
    kind = line.get("kind")
    if kind not in KINDS:
        raise LedgerError(f"line {expected_seq}: unknown kind")
    if set(line) != _LEDGER_FIELDS | {_cost_field(kind)}:
        raise LedgerError(f"line {expected_seq}: the fields are not those of a {kind} line")
    if line["seq"] != expected_seq or isinstance(line["seq"], bool):
        raise LedgerError(f"line {expected_seq}: seq is not consecutive")
    if line["bucket"] not in BUCKETS:
        raise LedgerError(f"line {expected_seq}: unknown bucket")
    if line["run_type"] not in RUN_TYPES:
        raise LedgerError(f"line {expected_seq}: unknown run type")
    for name in ("run_id", "case_key", "provider", "at_utc"):
        if not isinstance(line[name], str) or not line[name]:
            raise LedgerError(f"line {expected_seq}: {name} must be text")
    if isinstance(line["attempt"], bool) or not isinstance(line["attempt"], int) or line["attempt"] < 1:
        raise LedgerError(f"line {expected_seq}: attempt must be a whole number from 1")
    _number(line[_cost_field(kind)], f"line {expected_seq}: {_cost_field(kind)}")


def _fold(lines: Iterable[dict[str, Any]]) -> dict[AttemptKey, AttemptState]:
    states: dict[AttemptKey, AttemptState] = {}
    for line in lines:
        key = AttemptKey(line["run_id"], line["case_key"], line["attempt"])
        if line["kind"] == "reserve":
            if key in states:
                raise LedgerError(f"line {line['seq']}: the attempt already has a reservation")
            states[key] = AttemptState(key, line["bucket"], line["provider"], float(line["max_cost_usd"]), True, line["run_type"])
            continue
        earlier = states.get(key)
        if earlier is None:
            raise LedgerError(f"line {line['seq']}: {line['kind']} without a reservation")
        if earlier.bucket != line["bucket"] or earlier.provider != line["provider"] or earlier.run_type != line["run_type"]:
            raise LedgerError(f"line {line['seq']}: bucket, provider or run type differs from the reservation")
        states[key] = AttemptState(key, earlier.bucket, earlier.provider, float(line["cost_usd"]), False, earlier.run_type)
    return states


class Ledger:
    """The append-only Budget_Ledger (design "Budget_Ledger line"). Each call reads the whole file first."""

    def __init__(self, path: Path, *, clock: Callable[[], str] = _utc_now) -> None:
        self.path = path
        self._clock = clock

    def read_lines(self) -> list[dict[str, Any]]:
        """Every line, checked. A missing file is an empty ledger. Any corrupt line raises ``LedgerError``."""
        if not self.path.exists():
            return []
        raw = self.path.read_bytes()
        if not raw:
            return []
        if not raw.endswith(b"\n"):
            raise LedgerError("the last line is incomplete (an interrupted write)")
        lines: list[dict[str, Any]] = []
        for number, chunk in enumerate(raw.split(b"\n")[:-1], start=1):
            try:
                line = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise LedgerError(f"line {number} is not valid JSON") from exc
            if not isinstance(line, dict):
                raise LedgerError(f"line {number} is not an object")
            _check_line(line, number)
            lines.append(line)
        _fold(lines)
        return lines

    def states(self) -> dict[AttemptKey, AttemptState]:
        return _fold(self.read_lines())

    def usage(self) -> Usage:
        """Spent and reserved amount per bucket."""
        states = self.states().values()
        return Usage(
            math.fsum(s.charged_usd for s in states if s.bucket == PLANNED),
            math.fsum(s.charged_usd for s in states if s.bucket == CONTINGENCY),
        )

    def unresolved(self) -> list[AttemptState]:
        """Attempts whose billing state is unknown. Each stays reserved at its maximum cost (R9.6)."""
        return [s for s in self.states().values() if s.unresolved]

    def may_send(self, bucket: Bucket, cost: float) -> Decision:
        return may_send(self.usage(), bucket, cost)

    def _append(
        self, kind: Kind, bucket: Bucket, key: AttemptKey, provider: str, amount: float, run_type: str = RUN_TYPE_DATASET
    ) -> dict[str, Any]:
        lines = self.read_lines()
        line: dict[str, Any] = {
            "seq": len(lines) + 1,
            "kind": kind,
            "bucket": bucket,
            "run_id": key.run_id,
            "run_type": run_type,
            "case_key": key.case_key,
            "attempt": key.attempt,
            "provider": provider,
            _cost_field(kind): amount,
            "at_utc": self._clock(),
        }
        _check_line(line, len(lines) + 1)
        _fold([*lines, line])
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
        with self.path.open("ab") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return line

    def reserve(
        self, bucket: Bucket, key: AttemptKey, provider: str, cost: float, run_type: str = RUN_TYPE_DATASET
    ) -> dict[str, Any]:
        """Check ``may_send`` and record the reservation before the attempt. Raises ``BudgetRefused`` if refused.

        ``run_type`` is written on the line. Every later line of the attempt carries the type of its reservation.
        """
        decision = self.may_send(bucket, cost)
        if not decision.allowed:
            raise BudgetRefused(decision.reason)
        return self._append("reserve", bucket, key, provider, cost, run_type)

    def record_actual(self, key: AttemptKey, cost: float) -> dict[str, Any]:
        """Record the known cost after the attempt."""
        return self._append_for("actual", key, cost)

    def record_correction(self, key: AttemptKey, cost: float) -> dict[str, Any]:
        """Replace an unknown or earlier value with a known one."""
        return self._append_for("correction", key, cost)

    def record_unsent_failure(self, key: AttemptKey) -> dict[str, Any]:
        """A failure before the request left the machine is the only case that may cost zero (R9.6)."""
        return self._append_for("actual", key, 0.0)

    def _append_for(self, kind: Kind, key: AttemptKey, cost: float) -> dict[str, Any]:
        state = self.states().get(key)
        if state is None:
            raise LedgerError("the attempt has no reservation")
        return self._append(kind, state.bucket, key, state.provider, _number(cost, "cost"), state.run_type)
