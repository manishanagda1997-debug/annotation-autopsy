"""Classified decision files, as the decision file reader hands them to the view model (design 5.7).

These are plain immutable records. The reader (``decision_file``) fills them; the view model only reads
them. This module imports no UI library.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DecisionRecord:
    """One valid decision file that matches the dossier on screen (same ``dossier_id`` and same hash)."""

    decision_id: str
    file_name: str
    decision: str
    recorded_at: str
    decided_by_role: str
    rationale: str | None


@dataclass(frozen=True)
class CurrentDecision:
    """The current decision. ``tied`` lists every file with the latest ``recorded_at`` and the same decision."""

    record: DecisionRecord
    tied: tuple[DecisionRecord, ...] = ()


@dataclass(frozen=True)
class AmbiguousDecision:
    """Several files share the latest ``recorded_at`` and hold different decisions. No decision is chosen."""

    recorded_at: str
    tied: tuple[DecisionRecord, ...]


@dataclass(frozen=True)
class NotApplyingEntry:
    """A valid file with this dossier's ID but another dossier hash. Kept, listed, never used."""

    decision_id: str
    file_name: str
    recorded_at: str


@dataclass(frozen=True)
class InvalidEntry:
    """A file that failed its own validation (rules DS1 to DS8). Listed with a plain reason, never used."""

    file_name: str
    reason: str
    rule_codes: tuple[str, ...]


@dataclass(frozen=True)
class DecisionSummary:
    """Everything the human decision panel shows. ``current`` is None when no decision applies or when it is ambiguous."""

    current: CurrentDecision | None = None
    ambiguous: AmbiguousDecision | None = None
    history: tuple[DecisionRecord, ...] = ()
    not_applying: tuple[NotApplyingEntry, ...] = ()
    invalid: tuple[InvalidEntry, ...] = ()

    def __post_init__(self) -> None:
        if self.current is not None and self.ambiguous is not None:
            raise ValueError("a decision summary cannot hold a current decision and an ambiguous one at the same time")

    @property
    def state(self) -> str:
        """``none``, ``current`` or ``ambiguous``."""
        if self.current is not None:
            return "current"
        if self.ambiguous is not None:
            return "ambiguous"
        return "none"


EMPTY_SUMMARY = DecisionSummary()
