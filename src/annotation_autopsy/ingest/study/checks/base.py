"""Result type and status function of the study-dataset checks (Requirement 10). Pure functions.

``status_for`` compares one observed number with every author-reported figure
and never changes a figure or the data.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.docs import AuthorFigure, DatasetRecord

StudyStatus = Literal["pass", "fail", "not_verifiable", "reported_difference"]
STUDY_STATUSES: tuple[str, ...] = ("pass", "fail", "not_verifiable", "reported_difference")
MAX_LIST = 8
MAX_REASON_LENGTH = 400
UNCHECKED_DEFINITION_REASON = (
    "The author figure has no checked definition, so the observed count cannot be compared with it."
)
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]{0,63}")


@dataclass(frozen=True)
class StudyCheckResult:
    name: str
    requirements: tuple[str, ...]
    status: StudyStatus
    expected: JsonValue
    observed: JsonValue
    details: JsonValue
    author_sources: tuple[str, ...]
    reason: str | None = None

    def __post_init__(self) -> None:
        """Central rule: ``not_verifiable`` needs a valid reason, every other status has none."""
        if self.status == "not_verifiable":
            check_reason(self.name, self.reason)
        elif self.reason is not None:
            raise ValueError(f"{self.name}: only a not_verifiable result carries a reason")

    def to_json(self) -> dict[str, JsonValue]:
        data: dict[str, JsonValue] = {
            "name": self.name,
            "requirements": list(self.requirements),
            "status": self.status,
            "expected": self.expected,
            "observed": self.observed,
            "details": self.details,
            "author_sources": list(self.author_sources),
        }
        if self.reason is not None:
            data["reason"] = self.reason
        return data


def check_reason(name: str, reason: object) -> str:
    """The explanation of a ``not_verifiable`` result. Raises ``ValueError`` unless it is a short one-line text."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError(f"{name}: a not_verifiable result needs a non-empty reason")
    if "\n" in reason or "\r" in reason or len(reason) > MAX_REASON_LENGTH:
        raise ValueError(f"{name}: the reason must be one line of at most {MAX_REASON_LENGTH} characters")
    return reason


def resolve_figures(record: DatasetRecord, figure_id: str) -> list[AuthorFigure]:
    """Every author figure of the record with this id, in record order (one per author source)."""
    return [f for f in record.author_figures if f.figure_id == figure_id]


def _is_number(value: JsonValue) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _acknowledged(record: DatasetRecord, figure: AuthorFigure, check_id: str) -> bool:
    """An uncertainty for this figure or check with a recorded date and name."""
    for u in record.uncertainties:
        if u.item in (figure.figure_id, check_id) and u.acknowledged is not None:
            if u.acknowledged.on.strip() and u.acknowledged.by.strip():
                return True
    return False


def _one_status(figure: AuthorFigure, observed: JsonValue, record: DatasetRecord, check_id: str) -> StudyStatus:
    if figure.definition_status == "definition_unchecked":
        return "not_verifiable"
    if _is_number(observed) and observed == figure.value:
        return "pass"
    return "reported_difference" if _acknowledged(record, figure, check_id) else "fail"


def status_for(
    figures: Sequence[AuthorFigure], observed: JsonValue, record: DatasetRecord, check_id: str
) -> list[StudyStatus]:
    """One status per author figure, or ``["not_verifiable"]`` when there is no figure (R10.4, R10.6, R10.8, R10.19)."""
    if not figures:
        return ["not_verifiable"]
    return [_one_status(f, observed, record, check_id) for f in figures]


def is_study_summary_value(value: JsonValue, check: str, allowed_strings: Mapping[str, frozenset[str]]) -> bool:
    """Counts, ranges and fixed-key dicts. A string only if it is listed for this check."""
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return value in allowed_strings.get(check, frozenset())
    if isinstance(value, list):
        return len(value) <= MAX_LIST and all(_is_number(v) for v in value)
    if isinstance(value, dict):
        return all(
            isinstance(k, str) and _KEY.fullmatch(k) is not None and is_study_summary_value(v, check, allowed_strings)
            for k, v in value.items()
        )
    return False
