"""Per-call records, per-case records and the Run_Record (Requirements 6.6, 8.1 and 13). Nothing is ever overwritten."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.fileio import write_bytes_atomic


class RecordExists(RuntimeError):
    """A record of an earlier run would be overwritten."""


def write_new(path: Path, data: Any) -> None:
    """Write JSON to a path that must not exist yet."""
    if path.exists():
        raise RecordExists(f"{path.name} already exists and is never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))


@dataclass
class CaseRecord:
    case_key: str
    path: str  # judgement, override, engine_failure, guideline_not_found, reviewer_record_unavailable
    outcome: str
    outcome_basis: str
    deciding_clauses: list[str]
    attempts: int
    failed_checks: list[list[str]]
    first_attempt_passed: bool
    engine_failure: bool
    fixed_basis: str | None = None
    model_values: dict[str, Any] = field(default_factory=dict)
    missing_cited_rules: list[str] = field(default_factory=list)
    cited_rules: list[str] = field(default_factory=list)  # deciding and other relevant rules of the final Judgement
    quotes: list[dict[str, str]] = field(default_factory=list)  # rule and exact text of each quote of the final Judgement
    calls: int = 0
    cache_hits: int = 0
    transport_retries: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    output_limit_hits: int = 0
    cost_usd: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunRecord:
    run_id: str
    mode: str
    configuration: str
    configuration_sha256: str
    commit: str | None
    input_sha256: str
    case_ids: list[str]
    price_sha256: str = ""
    complete: bool = False
    outcome_counts: dict[str, int] = field(default_factory=dict)
    engine_failures: int = 0
    first_attempt_passes: int = 0
    calls: int = 0
    cache_hits: int = 0
    transport_retries: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    output_limit_hits: int = 0
    cost_usd: float = 0.0
    elapsed_s: float = 0.0
    stopped_reason: str | None = None

    def add(self, case: CaseRecord) -> None:
        self.outcome_counts[case.outcome] = self.outcome_counts.get(case.outcome, 0) + 1
        self.engine_failures += case.engine_failure
        self.first_attempt_passes += case.first_attempt_passed
        for name in ("calls", "cache_hits", "transport_retries", "input_tokens", "output_tokens", "output_limit_hits"):
            setattr(self, name, getattr(self, name) + getattr(case, name))
        self.cost_usd = round(self.cost_usd + case.cost_usd, 6)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)
