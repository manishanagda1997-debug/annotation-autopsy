"""Approval gates of a live run (Requirement 11, criteria 1 to 4; design D14).

Each gate from M2 on is one committed file ``data/model_answers/approvals/<gate>.json`` that holds the
SHA-256 value of each approved artefact. A live run needs every gate file to be present, valid and
current. The check recomputes each hash from the file as it is now, so an artefact that changed after its
approval stops the run. Besides the listed hashes, a gate must list the artefacts that the run really
uses (the plan and the prices for M3, the prompt set of the Task_Type for M4, the Manifest for M5), so a
gate cannot pass by listing something else. The gates M3R, M6 and M7 have no fixed artefact list in the
spec: their files must be valid and every hash they list must match.

This module only reads. It never creates an approval file (Requirement 11, criterion 4).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Final

from pydantic import ValidationError

from annotation_autopsy.model_answers.allowlist import ALLOWLIST_DIR
from annotation_autopsy.model_answers.config import LOCAL_PROVIDER, Approval, template_version_for
from annotation_autopsy.model_answers.mhs_mapping import MAPPING_RECORD_PATH
from annotation_autopsy.model_answers.questions import QUESTIONS_PATH
from annotation_autopsy.model_answers.requests.render import PROMPT_DIR
from annotation_autopsy.model_answers.schemas import SCHEMA_VERSION

MODEL_ANSWERS_DIR: Final[str] = "data/model_answers"
APPROVALS_DIR: Final[str] = f"{MODEL_ANSWERS_DIR}/approvals"
PLAN_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/plan.json"
PRICES_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/prices.json"
PROVIDERS_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/providers.json"
LEDGER_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/ledger.jsonl"
SUMMARY_DIR: Final[str] = f"{MODEL_ANSWERS_DIR}/summaries"
MANIFEST_DIR: Final[str] = f"{MODEL_ANSWERS_DIR}/manifests"
MANIFEST_FILE: Final[str] = "m1.json"
LIVE_GATES: Final[tuple[str, ...]] = ("M2", "M3", "M3R", "M4", "M5", "M6", "M7")
CAPABILITY_ITEMS_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/capability/items.json"
CAPABILITY_GATES: Final[tuple[str, ...]] = ("M2", "M3", "M4")
LOCAL_APPROVED_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/local_model_approved.json"
TERMS_FILES: Final[tuple[str, ...]] = (f"{MODEL_ANSWERS_DIR}/provider_terms.json", f"{MODEL_ANSWERS_DIR}/dataset_use.json")


@dataclass
class GateProblems:
    """What stops a live run: ``missing`` (absent, unreadable or incomplete gate) and ``changed`` (hash differs)."""

    missing: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and not self.changed

    def extend(self, other: GateProblems) -> None:
        self.missing += other.missing
        self.changed += other.changed


def manifest_path(dataset_id: str, task_type: str) -> str:
    return f"{MANIFEST_DIR}/{dataset_id}/{task_type}/{MANIFEST_FILE}"


def required_artefacts(gate: str, dataset_id: str, task_type: str, provider: str | None = None) -> tuple[str, ...]:
    """The artefacts a gate file must list for the run of one dataset and Task_Type (and, for M3, the provider)."""
    if gate == "M2":
        return TERMS_FILES
    if gate == "M3":
        return (PLAN_PATH, PRICES_PATH, CAPABILITY_ITEMS_PATH, *((LOCAL_APPROVED_PATH,) if provider == LOCAL_PROVIDER else ()))
    if gate == "M4":
        extra = {"safety_rating": (QUESTIONS_PATH,), "survey_answers": (MAPPING_RECORD_PATH,)}.get(task_type, ())
        return (
            f"{PROMPT_DIR}/{dataset_id}/{task_type}/{template_version_for(task_type)}.txt",
            f"{MODEL_ANSWERS_DIR}/schemas/{task_type}.{SCHEMA_VERSION}.json",
            f"{ALLOWLIST_DIR}/{task_type}.json",
            *extra,
        )
    if gate == "M5":
        return (manifest_path(dataset_id, task_type),)
    return ()


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(root: Path, rel: str) -> Path | None:
    """The file of a recorded relative path, or ``None`` when the path is absolute or leaves ``root``."""
    pure = PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts or "\\" in rel or ":" in rel:
        return None
    return root.joinpath(*pure.parts)


def _load(root: Path, gate: str) -> tuple[Approval | None, str]:
    path = root / APPROVALS_DIR / f"{gate}.json"
    if not path.is_file():
        return None, f"gate {gate}: approvals/{gate}.json is missing"
    try:
        approval = Approval.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, ValueError, OSError):
        return None, f"gate {gate}: approvals/{gate}.json is not a valid approval file"
    if approval.gate != gate:
        return None, f"gate {gate}: approvals/{gate}.json names gate {approval.gate}"
    return approval, ""


def _hash_problems(root: Path, gate: str, approval: Approval) -> GateProblems:
    problems = GateProblems()
    for rel, recorded in sorted(approval.artefact_sha256.items()):
        target = _inside(root, rel)
        if target is None:
            problems.missing.append(f"gate {gate}: the path {rel!r} is not a relative path inside the repository")
        elif not target.is_file():
            problems.missing.append(f"gate {gate}: the approved artefact {rel} is missing")
        elif sha256_of(target) != recorded:
            problems.changed.append(f"gate {gate}: {rel} changed after its approval")
    return problems


def check_gate(root: Path, gate: str, required: tuple[str, ...] = ()) -> GateProblems:
    """Check one gate file: present, valid, every listed hash current, every required artefact listed."""
    approval, message = _load(root, gate)
    if approval is None:
        return GateProblems(missing=[message])
    problems = _hash_problems(root, gate, approval)
    problems.missing += [f"gate {gate}: {rel} is not listed in approvals/{gate}.json" for rel in required if rel not in approval.artefact_sha256]
    return problems


def check_capability_gates(root: Path, datasets: Mapping[str, str], provider: str | None = None) -> GateProblems:
    """The gates of a live Capability_Check: M2, M3 and M4 (Requirement 2). M5 and M6 are not needed, because the items
    are no manifest Cases and the check has no API cost for the local model. ``datasets`` maps each Task_Type to the
    dataset whose templates, schema and Allowlist the check uses, so M4 must list the prompt set of every Task_Type."""
    problems = GateProblems()
    problems.extend(check_gate(root, "M2", required_artefacts("M2", "", "")))
    problems.extend(check_gate(root, "M3", required_artefacts("M3", "", "", provider)))
    m4: list[str] = []
    for task_type, dataset_id in sorted(datasets.items()):
        m4 += [rel for rel in required_artefacts("M4", dataset_id, task_type) if rel not in m4]
    problems.extend(check_gate(root, "M4", tuple(m4)))
    return problems


def check_live_gates(root: Path, dataset_id: str, task_type: str, provider: str | None = None) -> GateProblems:
    """Every gate of ``LIVE_GATES`` for one dataset and Task_Type, including the M5 manifest fingerprint."""
    problems = GateProblems()
    for gate in LIVE_GATES:
        problems.extend(check_gate(root, gate, required_artefacts(gate, dataset_id, task_type, provider)))
    return problems
