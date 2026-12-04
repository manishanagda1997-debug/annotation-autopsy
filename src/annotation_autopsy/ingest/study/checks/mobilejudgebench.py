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
    "image_fields": "mobilejudgebench.model_input_image_fields",
}
_REASON_PREFIX = "mobilejudgebench.shortfall_reason."
_ARCHIVE_READ_KEY = "mobilejudgebench_archive_read"
_NOT_AVAILABLE = "No MobileJudgeBench archive-read counts are present in load_checks.json."


def _count(value: object) -> int | None:
    """Accept a non-negative integer count, excluding bool values."""
    if type(value) is int and value >= 0:
        return value
    return None


def _shortfalls_acknowledged(ctx: StudyCheckContext) -> bool:
    """An uncertainty for this check with a recorded date and name (the rule of ``checks.base._acknowledged``)."""
    record = getattr(ctx, "record", None)
    for u in getattr(record, "uncertainties", None) or ():
        if u.item == NAME_MEMBERS_READABLE and u.acknowledged is not None:
            if u.acknowledged.on.strip() and u.acknowledged.by.strip():
                return True
    return False


def _reason_counts(counts: dict[str, object]) -> dict[str, JsonValue]:
    return {
        key[len(_REASON_PREFIX):]: value
        for key, value in sorted(counts.items())
        if key.startswith(_REASON_PREFIX) and _count(value) is not None
    }  # type: ignore[misc]


def _shortfall_list(document: dict[str, object]) -> list[JsonValue]:
    """Shortfall IDs with reasons for the working report details. The Evidence_Summary drops details."""
    section = document.get(_ARCHIVE_READ_KEY)
    items = section.get("shortfalls") if isinstance(section, dict) else None
    if not isinstance(items, list):
        return []
    return [
        {"trajectory_id": item["trajectory_id"], "reason": item["reason"]}
        for item in items
        if isinstance(item, dict) and isinstance(item.get("trajectory_id"), str) and isinstance(item.get("reason"), str)
    ]


def _status(problems: list[str], hard: bool, ctx: StudyCheckContext) -> StudyStatus:
    if not problems:
        return "pass"
    if not hard and _shortfalls_acknowledged(ctx):
        return "reported_difference"
    return "fail"


def check_members_readable(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Compare permitted-member counts recorded by the loader without reopening any archive.

    Shortfalls fail unless the Dataset_Record holds an acknowledged uncertainty for this check, which gives
    ``reported_difference`` (R10.8). An image field in the Model_Input always fails.
    """
    try:
        document = load_checks(ctx)
    except LoadError:
        document = {}
    raw_counts = document.get("counts", {})
    counts = raw_counts if isinstance(raw_counts, dict) else {}
    expected = _count(counts.get(_COUNT_KEYS["expected"]))
    opened = _count(counts.get(_COUNT_KEYS["opened"]))
    shortfalls = _count(counts.get(_COUNT_KEYS["shortfalls"]))
    image_fields = _count(counts.get(_COUNT_KEYS["image_fields"]))
    if expected is None or opened is None or shortfalls is None or image_fields is None:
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
    hard = bool(image_fields)
    if hard:
        problems.append("the Model_Input holds one or more fields with an image reference")
    details: dict[str, JsonValue] = {
        "problems": problems,
        "permitted_members": expected,
        "opened_members": opened,
        "trajectory_shortfalls": shortfalls,
        "model_input_image_fields": image_fields,
        "shortfall_reasons": _reason_counts(counts),
        "shortfalls": _shortfall_list(document),
    }
    return [
        StudyCheckResult(
            NAME_MEMBERS_READABLE,
            REQUIREMENTS_MEMBERS_READABLE,
            _status(problems, hard, ctx),
            {"permitted_members": expected, "trajectory_shortfalls": 0, "model_input_image_fields": 0},
            {"opened_members": opened, "trajectory_shortfalls": shortfalls, "model_input_image_fields": image_fields},
            details,
            (),
        )
    ]


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """Return the MobileJudgeBench checks in report order."""
    return (
        StudyCheckSpec((NAME_MEMBERS_READABLE,), REQUIREMENTS_MEMBERS_READABLE, check_members_readable),
    )
