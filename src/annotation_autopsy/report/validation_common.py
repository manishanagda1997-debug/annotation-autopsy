"""Shared pieces of the dossier and decision file validators: issues, plain paths, byte loading, error mapping.

This module imports no UI library.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from annotation_autopsy.report.forbidden_keys import KeyPath

Severity = Literal["error", "warning"]

RULE_ORDER: tuple[str, ...] = (
    *(f"S{n}" for n in range(1, 10)),
    *(f"C{n}" for n in range(1, 20)),
    *(f"W{n}" for n in range(1, 4)),
    *(f"DS{n}" for n in range(1, 9)),
)
_RANK = {code: rank for rank, code in enumerate(RULE_ORDER)}


@dataclass(frozen=True)
class Issue:
    """One finding of a validator. ``error_view`` names the error view (E1 to E6) that an error leads to."""

    code: str
    path: KeyPath
    message: str
    severity: Severity = "error"
    error_view: str | None = None

    @property
    def plain_path(self) -> str:
        return plain_path(self.path)


def plain_path(path: KeyPath) -> str:
    """A path in plain words, for example ``system_assessment, provisional_outcome`` or ``evidence_cards, item 1, detail``."""
    if not path:
        return "the file"
    return ", ".join(f"item {part + 1}" if isinstance(part, int) else part for part in path)


def sort_issues(issues: Sequence[Issue]) -> tuple[Issue, ...]:
    """Rule order first. The sort is stable, so issues of one rule keep the order in which they were found."""
    return tuple(sorted(issues, key=lambda issue: _RANK.get(issue.code, len(_RANK))))


# ---------------------------------------------------------------- loading bytes


def load_json_object(
    data: bytes, limit: int, code: str, error_view: str, subject: str
) -> tuple[dict[str, Any] | None, Issue | None]:
    """Parse ``data`` as one UTF-8 JSON object, or return the issue for rule ``code``."""

    def refuse(message: str) -> tuple[None, Issue]:
        return None, Issue(code, (), message, "error", error_view)

    if len(data) > limit:
        return refuse(f"The {subject} is larger than the limit of {limit // 1024} KiB.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return refuse(f"The {subject} is not valid UTF-8 text.")
    try:
        parsed = json.loads(text)
    except ValueError:
        return refuse(f"The {subject} is not valid JSON.")
    if not isinstance(parsed, dict):
        return refuse(f"The {subject} is JSON but not a single object.")
    return parsed, None


# ---------------------------------------------------------------- mapping model errors

ErrorKind = Literal["missing", "unknown_key", "type", "value", "length_range", "pattern", "timestamp"]
Classifier = Callable[[ErrorKind, KeyPath], str]

_LENGTH_RANGE_TYPES = {"string_too_long", "string_too_short", "greater_than_equal", "less_than_equal", "too_long", "too_short"}
_TYPE_WORDS = {
    "string_type": "text",
    "int_type": "a whole number",
    "int_parsing": "a whole number",
    "float_type": "a number",
    "bool_type": "true or false",
    "list_type": "a list",
    "dict_type": "an object",
    "model_type": "an object",
    "model_attributes_type": "an object",
}
_HINTS = {
    "provisional_outcome": "Expected one of the four outcomes.",
    "action": "Expected one of the five suggested next steps.",
    "decision_class": "Expected accepted, rejected or disputed.",
    "reason_category": "Expected time_related, not_time_related or null.",
    "decision": "Expected one of the four decisions.",
    "decided_by_role": "Expected QA lead, Project manager, Reviewer or Other.",
}
_UNION_TAGS = {"int", "float"}


def clean_loc(loc: Sequence[str | int], tags: frozenset[str]) -> KeyPath:
    """Drop the tags that pydantic adds for union members, so a path reads like the document."""
    parts = list(loc)
    if len(parts) >= 3 and parts[0] == "evidence_cards" and isinstance(parts[1], int) and parts[2] in tags:
        del parts[2]
    while parts and parts[-1] in _UNION_TAGS and isinstance(parts[-1], str):
        parts.pop()
    return tuple(parts)


def error_kind(error: dict[str, Any]) -> ErrorKind:
    kind = error["type"]
    if kind == "missing":
        return "missing"
    if kind == "extra_forbidden":
        return "unknown_key"
    if kind == "value_error":
        message = str(error.get("msg", ""))
        if "timestamp_" in message:
            return "timestamp"
        if "range_order" in message:
            return "length_range"
        return "value"
    if kind in _LENGTH_RANGE_TYPES:
        return "length_range"
    if kind == "string_pattern_mismatch":
        return "pattern"
    if kind in {"literal_error", "union_tag_invalid", "enum"}:
        return "value"
    return "type"


def plain_message(error: dict[str, Any], path: KeyPath, kind: ErrorKind) -> str:
    """A plain sentence for one model error. Long or free values are never echoed."""
    where = plain_path(path)
    field = str(path[-1]) if path else ""
    if kind == "missing":
        return f"{where}: missing. {_HINTS.get(field, 'This field is required.')}".strip()
    if kind == "unknown_key":
        return f"{where}: this key is not part of the format."
    if kind == "timestamp":
        return f"{where}: must be a real UTC date and time such as 2026-01-15T10:00:00Z."
    if kind == "pattern":
        return f"{where}: does not have the required form."
    if kind == "length_range":
        ctx = error.get("ctx") or {}
        if "range_order" in str(error.get("msg", "")):
            return f"{where}: line_end must not be smaller than line_start."
        if "max_length" in ctx:
            return f"{where}: longer than the limit of {ctx['max_length']} characters."
        if "ge" in ctx:
            return f"{where}: must be at least {ctx['ge']}."
        if "min_length" in ctx:
            return f"{where}: must not be empty."
        return f"{where}: outside the allowed range."
    if kind == "value":
        expected = (error.get("ctx") or {}).get("expected")
        allowed = f" Expected {expected}." if expected else f" {_HINTS.get(field, '')}".rstrip()
        return f"{where}: value not allowed.{allowed}"
    wanted = _TYPE_WORDS.get(error["type"], "a different type")
    return f"{where}: wrong type. Expected {wanted}."


def map_model_errors(
    exc: ValidationError,
    *,
    classify: Classifier,
    error_view: str,
    card_tags: frozenset[str],
    flagged: set[KeyPath],
) -> tuple[list[Issue], list[KeyPath]]:
    """Issues for the model errors, plus the paths of unknown keys.

    The caller decides what to do with unknown keys: at the app's own minor version each one is an
    issue, at a newer minor version each one is dropped. ``flagged`` holds paths that other rules have
    already reported (demographic keys, ``human_decision``). They are not reported twice.
    """
    issues: list[Issue] = []
    unknown: list[KeyPath] = []
    seen: set[tuple[str, KeyPath]] = set()
    for error in exc.errors():
        path = clean_loc(error["loc"], card_tags)
        kind = error_kind(error)
        if kind == "unknown_key":
            if path not in flagged:
                unknown.append(path)
            continue
        code = classify(kind, path)
        if (code, path) in seen:
            continue
        seen.add((code, path))
        issues.append(Issue(code, path, plain_message(error, path, kind), "error", error_view))
    return issues, unknown


def prune(data: dict[str, Any], paths: Sequence[KeyPath]) -> dict[str, Any]:
    """A deep copy of ``data`` without the keys at ``paths``."""
    result = copy.deepcopy(data)
    for path in paths:
        parent: Any = result
        for key in path[:-1]:
            try:
                parent = parent[key]
            except (KeyError, IndexError, TypeError):
                break
        else:
            if isinstance(parent, dict):
                parent.pop(path[-1], None)
    return result
