"""Validator of the decision file format (design 5.7): rules DS1 to DS8.

``validate_decision_bytes`` takes the exact bytes of one decision file. A refused file carries no
parsed decision. Every decision file error leads to error view E6. This module imports no UI library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from annotation_autopsy.report.decision_format import APP_MINOR, FORMAT_ID, MAX_DECISION_BYTES, SUPPORTED_MAJORS, DecisionFile
from annotation_autopsy.report.dossier_format import classify_version
from annotation_autopsy.report.forbidden_keys import KeyPath, demographic_key_paths
from annotation_autopsy.report.validation_common import ErrorKind, Issue, load_json_object, map_model_errors, plain_path, prune, sort_issues

__all__ = ["DecisionValidationResult", "validate_decision_bytes"]

E6 = "E6"


@dataclass(frozen=True)
class DecisionValidationResult:
    """Outcome of validating one decision file. ``decision`` is set only when no error was found."""

    decision: DecisionFile | None
    issues: tuple[Issue, ...]
    notices: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)


def _refuse(*issues: Issue) -> DecisionValidationResult:
    return DecisionValidationResult(None, sort_issues(issues))


def _ds_code(kind: ErrorKind, path: KeyPath) -> str:
    if kind == "timestamp":
        return "DS5"
    if kind == "pattern" and path and path[-1] == "dossier_sha256":
        return "DS6"
    if kind == "unknown_key":
        return "DS8"
    return "DS4"


def validate_decision_bytes(data: bytes, *, app_minor: int = APP_MINOR) -> DecisionValidationResult:
    """Validate the exact bytes of a decision file."""
    obj, issue = load_json_object(data, MAX_DECISION_BYTES, "DS1", E6, "decision file")
    if issue is not None or obj is None:
        return _refuse(*(i for i in (issue,) if i is not None))
    if obj.get("format_id") != FORMAT_ID:
        return _refuse(Issue("DS2", ("format_id",), "This file is not a decision file: its format_id is missing or wrong.", "error", E6))
    version = obj.get("decision_format_version")
    version_class = classify_version(version, SUPPORTED_MAJORS, app_minor)
    if version_class in {"missing", "malformed"}:
        return _refuse(Issue("DS3", ("decision_format_version",), "The decision file format version is missing or not written as MAJOR.MINOR, for example 1.0.", "error", E6))
    if version_class == "unsupported_major":
        supported = ", ".join(f"{major}.x" for major in SUPPORTED_MAJORS)
        return _refuse(Issue("DS3", ("decision_format_version",), f"Version found: {version}. This app reads decision files of version {supported}.", "error", E6))
    newer_minor = version_class == "newer_minor"

    issues: list[Issue] = []
    flagged: set[KeyPath] = set()
    for path in demographic_key_paths(obj):
        flagged.add(path)
        issues.append(Issue("DS7", path, f"{plain_path(path)}: the format has no field of this kind and the key is refused.", "error", E6))

    model, model_issues, unknown = _parse(obj, flagged)
    issues.extend(model_issues)
    if newer_minor:
        if not model_issues and not flagged and unknown:
            model, model_issues, unknown = _parse(prune(obj, unknown), flagged)
            issues.extend(model_issues)
    else:
        issues.extend(Issue("DS8", path, f"{plain_path(path)}: this key is not part of the format.", "error", E6) for path in unknown)

    notices = ("N1",) if newer_minor else ()
    ordered = sort_issues(issues)
    ok = not any(i.severity == "error" for i in ordered)
    return DecisionValidationResult(model if ok else None, ordered, notices)


def _parse(obj: dict[str, Any], flagged: set[KeyPath]) -> tuple[DecisionFile | None, list[Issue], list[KeyPath]]:
    try:
        return DecisionFile.model_validate(obj), [], []
    except ValidationError as exc:
        issues, unknown = map_model_errors(exc, classify=_ds_code, error_view=E6, card_tags=frozenset(), flagged=flagged)
        return None, issues, unknown
