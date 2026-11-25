"""The case service: the only module the web routes call (design 7).

``open_case`` obtains the dossier bytes, hashes them, validates them, classifies the decision files and
builds the view model. ``submit_decision`` records a decision through the record flow. The service applies
no investigation or evidence rule of its own. This module imports no UI library.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.app.decision_file import Clock, DecisionRefused, DossierChanged, IdFactory, Recorded, new_decision_id, record_decision, scan_decisions, sha256_of_bytes, summarise, utc_now
from annotation_autopsy.app.import_result import FILE_ROLES, ImportContractError, ImportResult, find_selectable
from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.provider import DossierProvider, ProviderError
from annotation_autopsy.app.viewmodel import Text, fixed
from annotation_autopsy.app.vm_screens import DossierView, ErrorView, ImportView, SelectView, build_changed_dossier_view, build_dossier_view, build_error_view, build_import_view, build_select_view
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes

GuidelineLookup = Callable[[str], Sequence[str] | None]

# Names the web routes need from other modules, offered here so that routes import only the service.
__all__ = ["FILE_ROLES", "CaseView", "DecisionRefused", "ImportContractError", "ProviderFailure", "Recorded", "case_key", "import_view", "is_selectable", "open_case", "parse_case_key", "select_view", "submit_decision"]


@dataclass(frozen=True)
class CaseView:
    view: DossierView
    dossier_id: str
    dossier_sha256: str


@dataclass(frozen=True)
class ProviderFailure:
    message: Text


def file_guideline_lookup(files: dict[str, Path]) -> GuidelineLookup:
    """A lookup that reads the guideline file of a version from a fixed map. Unknown versions give None."""

    def lookup(version: str) -> Sequence[str] | None:
        path = files.get(version)
        if path is None or not path.is_file():
            return None
        return path.read_text(encoding="utf-8").split("\n")

    return lookup


def parse_case_key(text: str) -> tuple[str, str | None]:
    """``task_id`` or ``task_id/annotation_id`` (the form ``SubmissionKey.text`` produces)."""
    task_id, _, annotation_id = text.partition("/")
    return task_id, annotation_id or None


def case_key(task_id: str, annotation_id: str | None) -> str:
    return task_id if annotation_id is None else f"{task_id}/{annotation_id}"


def is_selectable(result: ImportResult, task_id: str, annotation_id: str | None) -> bool:
    """True only for a rejected or disputed submission of the import result (requirement 3.1)."""
    return find_selectable(result, task_id, annotation_id) is not None


def import_view(result: ImportResult, catalogue: Catalogue) -> ImportView:
    return build_import_view(result, catalogue)


def select_view(result: ImportResult, catalogue: Catalogue) -> SelectView:
    return build_select_view(result, catalogue)


def open_case(
    provider: DossierProvider,
    import_result: ImportResult,
    task_id: str,
    annotation_id: str | None,
    decisions_dir: Path,
    catalogue: Catalogue,
    guideline_lookup: GuidelineLookup | None = None,
) -> CaseView | ErrorView | ProviderFailure:
    try:
        data = provider.get_dossier(import_result, task_id, annotation_id)
    except ProviderError as error:
        return ProviderFailure(fixed("error.provider_failed", catalogue, reason=str(error)))
    sha = sha256_of_bytes(data)  # over the exact bytes, before parsing
    result = validate_dossier_bytes(data, guideline_lookup=guideline_lookup)
    if not result.ok or result.dossier is None:
        return build_error_view(result.issues, catalogue)
    summary = summarise(scan_decisions(decisions_dir, result.dossier.dossier_id, sha))
    return CaseView(build_dossier_view(result, summary, catalogue=catalogue), result.dossier.dossier_id, sha)


def submit_decision(
    provider: DossierProvider,
    import_result: ImportResult,
    task_id: str,
    annotation_id: str | None,
    shown_sha256: str,
    decision: str,
    role: str,
    rationale: str | None,
    decisions_dir: Path,
    catalogue: Catalogue,
    *,
    clock: Clock = utc_now,
    id_factory: IdFactory = new_decision_id,
) -> Recorded | ErrorView | DecisionRefused | ProviderFailure:
    try:
        outcome = record_decision(provider, import_result, task_id, annotation_id, shown_sha256, decision, role, rationale, decisions_dir, clock=clock, id_factory=id_factory)
    except ProviderError as error:
        return ProviderFailure(fixed("error.provider_failed", catalogue, reason=str(error)))
    if isinstance(outcome, DossierChanged):
        return build_changed_dossier_view(catalogue)
    return outcome
