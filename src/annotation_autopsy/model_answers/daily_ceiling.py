"""A local daily token ceiling for a provider whose daily token limit gives no remaining-tokens header (Requirement 10, criterion 14).

Groq publishes a tokens-per-day limit but documents no header that reports the tokens left for the day, and no reset
time for it. The run therefore keeps its own count and stops before the limit instead of running until the provider
refuses. The count is a rolling 24-hour window: it never allows more than a fixed daily reset would, whatever the
provider's real reset rule is. The limit applies to the provider organisation, so the count is complete only while no
other application or key of that organisation uses the same model (an assumption recorded at gate M6).

Every attempt is one entry, keyed by run, Case and attempt:

* Before a request is sent, a token reservation with its conservative estimate (the whole request plus the full output
  limit) is appended to ``token_reservations.jsonl`` in the Run_Folder and forced to disk.
* When the provider reports both input and output tokens, the Run_Record's count replaces the reservation. Reasoning
  tokens are already inside the output count and are not added again.
* A request that was sent but whose usage is missing (a timeout after sending, a body without usage, or a crash before
  the Run_Record) keeps its reservation. One attempt is never counted twice.

A request that would pass the ceiling is not sent: no reservation, Run_Record or ledger line is written, an audit event is
appended to ``limit_events.jsonl`` in the Run_Folder, and the run stops. The Case keeps no attempt, so the same command,
run once the window has room, sends it.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from annotation_autopsy.model_answers.records import CAPABILITY_RUNS_DIR, RECORDS_FILE, RUNS_DIR

WINDOW: timedelta = timedelta(hours=24)
RESERVATIONS_FILE: str = "token_reservations.jsonl"
EVENTS_FILE: str = "limit_events.jsonl"
TIME_FORMAT: str = "%Y-%m-%dT%H:%M:%S.%fZ"

Key = tuple[str, str, int]


def parse_utc(text: str) -> datetime:
    """A Run_Record time such as ``2026-11-29T06:29:38.813545Z``."""
    return datetime.strptime(text, TIME_FORMAT).replace(tzinfo=UTC)


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def reported_tokens(record: Mapping[str, Any]) -> int | None:
    """Input plus output tokens of a Run_Record, or ``None`` when either count is missing."""
    tokens_in, tokens_out = _count(record.get("input_tokens")), _count(record.get("output_tokens"))
    return None if tokens_in is None or tokens_out is None else tokens_in + tokens_out


def append_line(path: Path, document: Mapping[str, Any]) -> None:
    """Append one JSON line and force it to disk before the caller goes on."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as handle:
        handle.write((json.dumps(document, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


class DamagedUsage(ValueError):
    """A reservation or Run_Record line cannot be read or trusted. The ceiling fails closed: the run does not start."""


def _lines(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (UnicodeDecodeError, ValueError) as exc:
        raise DamagedUsage(f"{path.name} in {path.parent.name} cannot be read ({type(exc).__name__})") from None
    if not all(isinstance(line, dict) for line in lines):
        raise DamagedUsage(f"{path.name} in {path.parent.name} holds a line that is not an object")
    return lines


def _folder_usage(folder: Path, provider: str) -> dict[Key, tuple[datetime, int]]:
    """Reservations first, then every Run_Record with reported usage replaces its reservation."""
    found: dict[Key, tuple[datetime, int]] = {}
    for line in _lines(folder / RESERVATIONS_FILE):
        if line.get("provider") != provider:
            continue
        try:
            estimate = _count(line["estimated_tokens"])
            if estimate is None:
                raise ValueError("estimate")
            found[(str(line["run_id"]), str(line["case_key"]), int(line["attempt"]))] = (parse_utc(line["reserved_at_utc"]), estimate)
        except (KeyError, TypeError, ValueError):
            raise DamagedUsage(f"a token reservation in {folder.name} is incomplete or malformed") from None
    for record in _lines(folder / RECORDS_FILE):
        when = record.get("requested_at_utc")
        if record.get("provider") != provider or not isinstance(when, str):
            continue
        key: Key = (record["run_id"], record["case_key"], int(record["attempt"]))
        tokens = reported_tokens(record)
        if tokens is not None:
            found[key] = (parse_utc(when), tokens)
        elif key not in found:
            found[key] = (parse_utc(when), 0)  # a run without reservations: only reported usage is known
    return found


def provider_usage(root: Path, provider: str) -> dict[Key, tuple[datetime, int]]:
    """Every attempt of ``provider`` in every dataset and capability Run_Folder, keyed by run, Case and attempt."""
    found: dict[Key, tuple[datetime, int]] = {}
    for base in (root / RUNS_DIR, root / CAPABILITY_RUNS_DIR):
        if base.is_dir():
            for folder in sorted(p for p in base.iterdir() if p.is_dir() and p.name.startswith(f"{provider}-")):
                found.update(_folder_usage(folder, provider))
    return found


class DailyCeilingReached(Exception):
    """The next request would pass the local daily ceiling. Nothing was sent."""

    def __init__(self, used: int, estimate: int, ceiling: int) -> None:
        self.used, self.estimate, self.ceiling = used, estimate, ceiling
        super().__init__(
            f"local daily token ceiling: {used} tokens used in the last 24 hours plus an estimated {estimate} for the next "
            f"request would pass the ceiling of {ceiling}; nothing was sent and the Case stays open"
        )


@dataclass
class DailyCeiling:
    """The rolling 24-hour token count of one provider against a local ceiling."""

    ceiling: int
    usage: dict[Key, tuple[datetime, int]] = field(default_factory=dict)

    @classmethod
    def from_usage(cls, ceiling: int, usage: Mapping[Key, tuple[datetime, int]]) -> DailyCeiling:
        return cls(ceiling, dict(usage))

    def used(self, now: datetime) -> int:
        return sum(tokens for when, tokens in self.usage.values() if now - when < WINDOW)

    def check(self, now: datetime, estimate: int) -> None:
        """Raise ``DailyCeilingReached`` when the used tokens plus this estimate would pass the ceiling."""
        used = self.used(now)
        if used + estimate > self.ceiling:
            raise DailyCeilingReached(used, estimate, self.ceiling)

    def set(self, key: Key, when: datetime, tokens: int) -> None:
        """Record or replace the count of one attempt."""
        self.usage[key] = (when, max(tokens, 0))


def reservation_line(provider: str, key: Key, when: str, estimate: int) -> dict[str, Any]:
    return {"provider": provider, "run_id": key[0], "case_key": key[1], "attempt": key[2], "reserved_at_utc": when, "estimated_tokens": estimate}


def refusal_event(provider: str, run_id: str, case_key: str, when: str, refusal: DailyCeilingReached, plan_sha256: str) -> dict[str, Any]:
    return {
        "event": "daily_ceiling_refusal", "provider": provider, "run_id": run_id, "case_key": case_key, "at_utc": when,
        "used_tokens_last_24h": refusal.used, "next_request_estimate": refusal.estimate, "ceiling": refusal.ceiling,
        "remaining_tokens": max(refusal.ceiling - refusal.used, 0), "plan_sha256": plan_sha256,
    }
