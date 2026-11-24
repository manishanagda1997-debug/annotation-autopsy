"""Decision file format, version 1.0 (design 5.7).

A decision file records a person's decision about the reviewer's decision on one submission. It is
linked to one dossier by ``dossier_id`` and the SHA-256 of the dossier file's exact bytes. This module
imports no UI library.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import StringConstraints

from annotation_autopsy.report.dossier_format import Identifier, Provenance, ShortText, StrictModel, Text, Timestamp, Version

FORMAT_ID = "annotation-autopsy-decision"
FIRST_VERSION = "1.0"
SUPPORTED_MAJORS: tuple[str, ...] = ("1",)
APP_MINOR = 0
MAX_DECISION_BYTES = 256 * 1024

DECISIONS: tuple[str, ...] = (
    "uphold_reviewer_decision",
    "overturn_reviewer_decision",
    "need_more_information",
    "refer_for_second_review",
)
ROLES: tuple[str, ...] = ("qa_lead", "project_manager", "reviewer", "other")

LOWERCASE_HEX64_PATTERN = r"^[0-9a-f]{64}$"
LowercaseHex64 = Annotated[str, StringConstraints(pattern=LOWERCASE_HEX64_PATTERN)]

DecisionValue = Literal["uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review"]
RoleValue = Literal["qa_lead", "project_manager", "reviewer", "other"]


class DecisionFile(StrictModel):
    format_id: Literal["annotation-autopsy-decision"]
    decision_format_version: Version
    decision_id: Identifier
    dossier_id: Identifier
    dossier_sha256: LowercaseHex64
    decision: DecisionValue
    recorded_at: Timestamp
    decided_by_role: RoleValue
    rationale: Text | None
    data_provenance: Provenance
    app_version: ShortText | None = None


def decision_json_schema() -> dict[str, Any]:
    """JSON Schema of the decision file format, generated from the model."""
    return DecisionFile.model_json_schema()
