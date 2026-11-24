"""The ``ImportResult`` contract (design 3.5): what the Import and Select screens read.

The product importer (its own spec) produces exactly this shape. The app never computes a join, a mapping
or a decision class; it reads them from here. This module imports no UI library.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from annotation_autopsy.report.forbidden_keys import demographic_key_paths

FileRole = Literal["records", "sidecar", "guideline", "manifest", "decision_mapping"]
FileStatus = Literal["read", "missing", "rejected"]
QcStatus = Literal["available", "ambiguous", "no_matching_record", "unavailable"]

FILE_ROLES: tuple[str, ...] = ("records", "sidecar", "guideline", "manifest", "decision_mapping")
FILE_STATUSES: tuple[str, ...] = ("read", "missing", "rejected")
DECISION_CLASSES: tuple[str, ...] = ("accepted", "rejected", "disputed")
SELECTABLE_CLASSES: tuple[str, ...] = ("rejected", "disputed")
QC_STATUSES: tuple[str, ...] = ("available", "ambiguous", "no_matching_record", "unavailable")
QC_REASON_CODES: dict[str, str | None] = {
    "available": None,
    "ambiguous": "qc_join_ambiguous",
    "no_matching_record": "qc_no_matching_record",
    "unavailable": "qc_sidecar_missing",
}
GUIDELINE_STATUS_CODES: dict[str, str | None] = {
    "found": None,
    "version_not_found": "guideline_version_not_found",
    "manifest_missing": "guideline_manifest_missing",
}


class ImportContractError(ValueError):
    """An import result breaks the contract of design 3.5."""


@dataclass(frozen=True)
class ImportedFile:
    role: str
    name: str
    status: str
    missing_fields: tuple[str, ...] = ()
    rejected_columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class SidecarStatus:
    status: str  # "available" or "missing"
    reason_code: str | None


@dataclass(frozen=True)
class GuidelineVersionStatus:
    requested_version: str
    status: str
    reason_code: str | None


@dataclass(frozen=True)
class SubmissionKey:
    task_id: str
    annotation_id: str | None

    @property
    def text(self) -> str:
        """A stable key for links: ``task_id`` alone or ``task_id/annotation_id``."""
        return self.task_id if self.annotation_id is None else f"{self.task_id}/{self.annotation_id}"


@dataclass(frozen=True)
class ImportedSubmission:
    task_id: str
    annotation_id: str | None
    reviewer_decision: str | None
    decision_class: str | None
    qc_status: str
    reason_code: str | None
    reviewed_at: str | None
    guideline_version: str | None

    @property
    def key(self) -> SubmissionKey:
        return SubmissionKey(self.task_id, self.annotation_id)


@dataclass(frozen=True)
class UnmappedValue:
    value: str
    row_count: int
    submissions: tuple[SubmissionKey, ...]


@dataclass(frozen=True)
class JoinCounts:
    joined: int
    ambiguous: int
    no_matching_record: int


@dataclass(frozen=True)
class ImportResult:
    files: tuple[ImportedFile, ...]
    sidecar: SidecarStatus
    guideline_versions: tuple[GuidelineVersionStatus, ...]
    submissions: tuple[ImportedSubmission, ...]
    unmapped_values: tuple[UnmappedValue, ...]
    join_counts: JoinCounts

    def __post_init__(self) -> None:
        check_contract(self)


class Importer(Protocol):
    """The importer port. The product importer implements it in its own spec."""

    def run(self, files: dict[str, bytes]) -> ImportResult: ...


# ---------------------------------------------------------------- contract checks


def _fail(message: str) -> None:
    raise ImportContractError(message)


def check_contract(result: ImportResult) -> None:
    """Raise ``ImportContractError`` when ``result`` breaks a rule of design 3.5."""
    for f in result.files:
        if f.role not in FILE_ROLES:
            _fail(f"unknown file role: {f.role}")
        if f.status not in FILE_STATUSES:
            _fail(f"unknown file status: {f.status}")
    if result.sidecar.status not in ("available", "missing"):
        _fail(f"unknown sidecar status: {result.sidecar.status}")
    if (result.sidecar.status == "missing") != (result.sidecar.reason_code == "qc_sidecar_missing"):
        _fail("a missing sidecar carries the reason code qc_sidecar_missing, and only then")
    for g in result.guideline_versions:
        if g.status not in GUIDELINE_STATUS_CODES:
            _fail(f"unknown guideline status: {g.status}")
        if g.reason_code != GUIDELINE_STATUS_CODES[g.status]:
            _fail(f"guideline status {g.status} needs reason code {GUIDELINE_STATUS_CODES[g.status]}")
    unmapped_keys = {key for value in result.unmapped_values for key in value.submissions}
    for s in result.submissions:
        if s.decision_class is not None and s.decision_class not in DECISION_CLASSES:
            _fail(f"decision class outside the three values: {s.decision_class}")
        if s.decision_class is None and s.qc_status == "available" and s.key not in unmapped_keys:
            _fail(f"submission {s.key.text} has no decision class and is not listed as unmapped")
        if s.decision_class is not None and s.key in unmapped_keys:
            _fail(f"submission {s.key.text} is listed as unmapped but has a decision class")
        if s.qc_status not in QC_STATUSES:
            _fail(f"unknown QC status: {s.qc_status}")
        if s.reason_code != QC_REASON_CODES[s.qc_status]:
            _fail(f"QC status {s.qc_status} needs reason code {QC_REASON_CODES[s.qc_status]}")
    for value in result.unmapped_values:
        if value.row_count < 1:
            _fail("an unmapped value has at least one row")


def check_no_demographic_keys(raw: dict[str, Any]) -> None:
    """Rule S8 for the keys of a raw import result (before it becomes an ``ImportResult``)."""
    paths = demographic_key_paths(raw)
    if paths:
        _fail("demographic keys are never accepted: " + ", ".join("/".join(str(p) for p in path) for path in paths))


def import_result_from_dict(raw: dict[str, Any]) -> ImportResult:
    """Build an ``ImportResult`` from plain JSON data, refusing demographic keys and contract breaks."""
    check_no_demographic_keys(raw)
    try:
        return ImportResult(
            files=tuple(
                ImportedFile(f["role"], f["name"], f["status"], tuple(f.get("missing_fields", ())), tuple(f.get("rejected_columns", ())))
                for f in raw["files"]
            ),
            sidecar=SidecarStatus(raw["sidecar"]["status"], raw["sidecar"]["reason_code"]),
            guideline_versions=tuple(GuidelineVersionStatus(g["requested_version"], g["status"], g["reason_code"]) for g in raw["guideline_versions"]),
            submissions=tuple(
                ImportedSubmission(
                    s["task_id"], s["annotation_id"], s["reviewer_decision"], s["decision_class"], s["qc_status"], s["reason_code"], s["reviewed_at"], s["guideline_version"]
                )
                for s in raw["submissions"]
            ),
            unmapped_values=tuple(
                UnmappedValue(u["value"], u["row_count"], tuple(SubmissionKey(k["task_id"], k["annotation_id"]) for k in u["submissions"]))
                for u in raw["unmapped_values"]
            ),
            join_counts=JoinCounts(raw["join_counts"]["joined"], raw["join_counts"]["ambiguous"], raw["join_counts"]["no_matching_record"]),
        )
    except (KeyError, TypeError) as error:
        raise ImportContractError(f"import result is incomplete: {error}") from error


def import_result_to_dict(result: ImportResult) -> dict[str, Any]:
    """Plain JSON data of an ``ImportResult`` (the sample bundle stores this form)."""

    def key(k: SubmissionKey) -> dict[str, Any]:
        return {"task_id": k.task_id, "annotation_id": k.annotation_id}

    return {
        "files": [
            {"role": f.role, "name": f.name, "status": f.status, "missing_fields": list(f.missing_fields), "rejected_columns": list(f.rejected_columns)}
            for f in result.files
        ],
        "sidecar": {"status": result.sidecar.status, "reason_code": result.sidecar.reason_code},
        "guideline_versions": [{"requested_version": g.requested_version, "status": g.status, "reason_code": g.reason_code} for g in result.guideline_versions],
        "submissions": [
            {
                "task_id": s.task_id,
                "annotation_id": s.annotation_id,
                "reviewer_decision": s.reviewer_decision,
                "decision_class": s.decision_class,
                "qc_status": s.qc_status,
                "reason_code": s.reason_code,
                "reviewed_at": s.reviewed_at,
                "guideline_version": s.guideline_version,
            }
            for s in result.submissions
        ],
        "unmapped_values": [{"value": u.value, "row_count": u.row_count, "submissions": [key(k) for k in u.submissions]} for u in result.unmapped_values],
        "join_counts": {"joined": result.join_counts.joined, "ambiguous": result.join_counts.ambiguous, "no_matching_record": result.join_counts.no_matching_record},
    }


# ---------------------------------------------------------------- selection


def selectable_submissions(result: ImportResult) -> tuple[ImportedSubmission, ...]:
    """Submissions the Select screen lists: decision class ``rejected`` or ``disputed`` only."""
    return tuple(s for s in result.submissions if s.decision_class in SELECTABLE_CLASSES)


def needs_mapping(result: ImportResult) -> tuple[ImportedSubmission, ...]:
    """Submissions whose source decision value has no mapping. They are listed apart and never selectable."""
    keys = {key for value in result.unmapped_values for key in value.submissions}
    return tuple(s for s in result.submissions if s.key in keys)


def find_selectable(result: ImportResult, task_id: str, annotation_id: str | None) -> ImportedSubmission | None:
    """The selectable submission with this key, or None. A submission that is not selectable is never returned."""
    return next((s for s in selectable_submissions(result) if s.task_id == task_id and s.annotation_id == annotation_id), None)
