"""Study Evidence_Summary builder and publish gate (R10.12 to R10.18, R22.3, R25.9). Pure functions.

Input is the list of ``StudyCheckResult`` of a run, the ``StudyIdentity`` and the
Dataset_Record. This module never reads the gitignored working report written by
``checks/catalogue.py``; the Evidence_Summary is built from the in-memory results only.
Per check it copies name, requirements, status, expected, observed and author sources;
``details`` is always dropped. A value that is not a summary value raises ``EvidenceError``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.evidence import EvidenceError, dirty_paths
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, check_reason, is_study_summary_value
from annotation_autopsy.ingest.study.docs import DatasetRecord
from annotation_autopsy.ingest.study.identity import StudyIdentity
from annotation_autopsy.ingest.study.paths import check_dataset_id

EVIDENCE_DIR = "results/study_datasets_validation"
HELPSTEER3_LABEL = "released subset selected by the authors"
PRIVACYALIGN_GOLD_WORDING = "gold according to the authors' definition"
REQUIRED_LABEL_PARTS: Mapping[str, str] = {
    "helpsteer3": HELPSTEER3_LABEL,
    "privacyalign": PRIVACYALIGN_GOLD_WORDING,
}
MAX_LABEL_LENGTH = 200
_HEX40 = re.compile(r"[0-9a-f]{40}")
_NAME = re.compile(r"[a-z][a-z0-9_.]*")

__all__ = [
    "EVIDENCE_DIR",
    "EvidenceError",
    "build_study_evidence",
    "can_publish_study",
    "dirty_paths",
    "evidence_files",
    "render_study_markdown",
]


def evidence_files(dataset_id: str) -> tuple[str, str]:
    """Repository-relative POSIX paths of the JSON and Markdown Evidence_Summary."""
    check_dataset_id(dataset_id)
    stem = f"{EVIDENCE_DIR}/{dataset_id}_validation_evidence"
    return f"{stem}.json", f"{stem}.md"


def can_publish_study(
    results: Sequence[StudyCheckResult],
    identity: StudyIdentity | None,
    input_issues: Sequence[str],
    dirty: Sequence[str],
) -> list[str]:
    """One refusal reason per violated condition. An empty list means publish."""
    reasons: list[str] = []
    failed = [r.name for r in results if r.status == "fail"]
    if failed:
        reasons.append("checks failed: " + ", ".join(failed))
    if input_issues:
        reasons.append("the input is not the verified Raw_Files: " + "; ".join(input_issues))
    if dirty:
        reasons.append(
            "tracked files have uncommitted changes, so the project revision cannot be identified exactly: "
            + ", ".join(dirty)
        )
    if identity is None or not _HEX40.fullmatch(identity.project_revision):
        reasons.append("the project revision could not be read as a full 40-character commit hash")
    return reasons


def _check_labels(record: DatasetRecord) -> list[str]:
    labels = list(record.required_output_labels)
    for label in labels:
        if len(label) > MAX_LABEL_LENGTH or "\n" in label or "\r" in label:
            raise EvidenceError("a required output label is not a short single line")
    needed = REQUIRED_LABEL_PARTS.get(record.dataset_id)
    if needed is not None and not any(needed in label for label in labels):
        raise EvidenceError(f"{record.dataset_id}: required_output_labels lacks the wording {needed!r}")
    return labels


def _check_entry(r: StudyCheckResult, allowed: Mapping[str, frozenset[str]]) -> dict[str, JsonValue]:
    if not _NAME.fullmatch(r.name):
        raise EvidenceError(f"{r.name!r}: not a valid check name")
    for label, value in (("expected", r.expected), ("observed", r.observed)):
        if not is_study_summary_value(value, r.name, allowed):
            raise EvidenceError(f"{r.name}: {label} is not a summary value")
    entry: dict[str, JsonValue] = {
        "name": r.name,
        "requirements": list(r.requirements),
        "status": r.status,
        "expected": r.expected,
        "observed": r.observed,
        "author_sources": list(r.author_sources),
    }
    if r.status == "not_verifiable":
        try:
            entry["reason"] = check_reason(r.name, r.reason)
        except ValueError as exc:
            raise EvidenceError(str(exc)) from exc
    return entry


def build_study_evidence(
    results: Sequence[StudyCheckResult],
    identity: StudyIdentity,
    record: DatasetRecord,
    allowed_strings: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, JsonValue]:
    """Build the Evidence_Summary. Raises ``EvidenceError`` on a failed check or a non-summary value."""
    failed = [r.name for r in results if r.status == "fail"]
    if failed:
        raise EvidenceError("a failing run is never published: " + ", ".join(failed))
    if identity.dataset_id != record.dataset_id:
        raise EvidenceError("the identity and the Dataset_Record name different datasets")
    labels = _check_labels(record)
    checks = [_check_entry(r, allowed_strings or {}) for r in results]
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in ("pass", "reported_difference", "not_verifiable")}
    return {
        "schema_version": 1,
        "dataset_id": identity.dataset_id,
        "revision": identity.revision,
        "raw_files": [{"name": f.path, "size": f.size, "sha256": f.sha256} for f in identity.files],
        "required_output_labels": list(labels),
        "validated_at_utc": identity.validated_at_utc,
        "project_revision": identity.project_revision,
        "summary": {"total": len(checks), **counts, "fail": 0},
        "reported_differences": [c["name"] for c in checks if c["status"] == "reported_difference"],
        "not_verifiable": [c["name"] for c in checks if c["status"] == "not_verifiable"],
        "checks": checks,
    }


def _md(value: JsonValue) -> str:
    return json.dumps(value).replace("|", "\\|")


def _md_rows(evidence: Mapping[str, JsonValue]) -> list[str]:
    rows = ["| Check | Status | Requirements | Expected | Observed | Author sources |", "|---|---|---|---|---|---|"]
    for c in evidence["checks"]:  # type: ignore[union-attr]
        rows.append(
            f"| {c['name']} | {c['status']} | {', '.join(c['requirements'])} | {_md(c['expected'])} "
            f"| {_md(c['observed'])} | {_md(c['author_sources'])} |"
        )
    return rows


def _md_not_verifiable(evidence: Mapping[str, JsonValue]) -> list[str]:
    """The list of names, then each not_verifiable check with its own reason. A missing reason is refused."""
    names = evidence["not_verifiable"]
    if not names:
        return [f"Not verifiable: {_md(names)}"]
    reasons = {c["name"]: c.get("reason") for c in evidence["checks"]}  # type: ignore[union-attr]
    lines = ["Not verifiable:", ""]
    for name in names:  # type: ignore[union-attr]
        try:
            lines.append(f"- {name}: {check_reason(name, reasons.get(name))}")
        except ValueError as exc:
            raise EvidenceError(str(exc)) from exc
    return lines


def render_study_markdown(evidence: Mapping[str, JsonValue]) -> str:
    s = evidence["summary"]
    assert isinstance(s, dict)
    lines = [
        f"# {evidence['dataset_id']} validation evidence",
        "",
        "No check failed. Counts and summary values only.",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| Dataset revision | `{evidence['revision']}` |",
        f"| Validated at (UTC) | {evidence['validated_at_utc']} |",
        f"| Project revision | `{evidence['project_revision']}` |",
        "",
        "## Raw files",
        "",
        "| Name | Size (bytes) | SHA-256 |",
        "|---|---|---|",
    ]
    for f in evidence["raw_files"]:  # type: ignore[union-attr]
        lines.append(f"| {f['name']} | {f['size']} | `{f['sha256']}` |")
    lines += ["", "## Labels", ""]
    lines += [f"- {label}" for label in evidence["required_output_labels"]]  # type: ignore[union-attr]
    lines += [
        "",
        f"{s['total']} checks: {s['pass']} pass, {s['reported_difference']} reported difference, "
        f"{s['not_verifiable']} not verifiable, {s['fail']} fail.",
        "",
        f"Reported differences: {_md(evidence['reported_differences'])}",
        "",
        *_md_not_verifiable(evidence),
        "",
    ]
    return "\n".join(lines + _md_rows(evidence)) + "\n"
