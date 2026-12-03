"""MobileJudgeBench validation checks for the text-and-accessibility route."""

from __future__ import annotations

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import LoadError, load_checks

NAME_MEMBERS_READABLE = "mobilejudgebench.members_readable"
REQUIREMENTS_MEMBERS_READABLE: tuple[str, ...] = ("23.14", "23.17", "10.1")
_COUNT_KEYS = {
    "expected": "mobilejudgebench.permitted_members.expected",
    "opened": "mobilejudgebench.permitted_members.opened",
    "shortfalls": "mobilejudgebench.trajectory_shortfalls",
}
_NOT_AVAILABLE = "No MobileJudgeBench archive-read counts are present in load_checks.json."


def _count(value: object) -> int | None:
    """Accept a non-negative integer count, excluding bool values."""
    if type(value) is int and value >= 0:
        return value
    return None


def check_members_readable(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Compare permitted-member counts recorded by the loader without reopening any archive."""
    try:
        document = load_checks(ctx)
    except LoadError:
        document = {}
    raw_counts = document.get("counts", {})
    counts = raw_counts if isinstance(raw_counts, dict) else {}
    expected = _count(counts.get(_COUNT_KEYS["expected"]))
    opened = _count(counts.get(_COUNT_KEYS["opened"]))
    shortfalls = _count(counts.get(_COUNT_KEYS["shortfalls"]))
    if expected is None or opened is None or shortfalls is None:
        result = StudyCheckResult(
            NAME_MEMBERS_READABLE,
            REQUIREMENTS_MEMBERS_READABLE,
            "not_verifiable",
            None,
            None,
            {"counts_present": False},
            (),
            _NOT_AVAILABLE,
        )
        return [result]

    problems: list[str] = []
    if opened != expected:
        problems.append("the number of opened members differs from the permitted-member count")
    if shortfalls:
        problems.append("one or more sampled trajectories has an unreadable or incomplete permitted member")
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {
        "problems": problems,
        "permitted_members": expected,
        "opened_members": opened,
        "trajectory_shortfalls": shortfalls,
    }
    return [
        StudyCheckResult(
            NAME_MEMBERS_READABLE,
            REQUIREMENTS_MEMBERS_READABLE,
            status,
            {"permitted_members": expected, "trajectory_shortfalls": 0},
            {"opened_members": opened, "trajectory_shortfalls": shortfalls},
            details,
            (),
        )
    ]


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """Return the MobileJudgeBench checks in report order."""
    return (
        StudyCheckSpec((NAME_MEMBERS_READABLE,), REQUIREMENTS_MEMBERS_READABLE, check_members_readable),
    )