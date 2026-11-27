"""Provider terms, per-combination dataset use and the refusal checks (Requirement 3, criteria 1 to 3 and 8).

Two committed files hold the owner's decisions of gate M2:

* ``data/model_answers/provider_terms.json``: one record per provider (R3.1).
* ``data/model_answers/dataset_use.json``: one record per dataset and provider combination (R3.8).

Both are committed as templates with every decision field empty. The owner fills them at gate M2.
This module never fills a decision, never reads the web and makes no network call. It only checks.

A combination may receive dataset text only when ``refusal_reasons`` returns an empty list. Each of these
alone gives a refusal: a missing or unreadable file, a file whose hash differs from ``approvals/M2.json``
(the fingerprint), a missing provider record, a missing combination record, an empty or ``refused``
decision, incomplete evidence, terms that are not approved or do not exclude training, and a Google
record that does not state the paid tier (R3.2).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.config import LOCAL_PROVIDER, Approval, ProviderName

DATASET_IDS: Final[tuple[str, ...]] = ("dices350", "goemotions", "measuring_hate_speech", "privacyalign")
PROVIDERS: Final[tuple[str, ...]] = ("anthropic", "google", "openai")
COMBINATIONS: Final[tuple[tuple[str, str], ...]] = tuple((d, p) for d in DATASET_IDS for p in PROVIDERS)
# The four local-only combinations (R3.9). They are separate from the twelve external ones.
LOCAL_COMBINATIONS: Final[tuple[tuple[str, str], ...]] = tuple((d, LOCAL_PROVIDER) for d in DATASET_IDS)
LOCAL_NOTE_DATASETS: Final[tuple[str, ...]] = ("goemotions", "measuring_hate_speech")
LOCAL_BASIS_TEXT: Final[str] = "52(1)(a)(i)"

MODEL_ANSWERS_DIR: Final[str] = "data/model_answers"
TERMS_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/provider_terms.json"
DATASET_USE_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/dataset_use.json"
APPROVAL_PATH: Final[str] = f"{MODEL_ANSWERS_DIR}/approvals/M2.json"
FILE_VERSION: Final[str] = "1"

TERMS_ITEMS: Final[tuple[str, ...]] = (
    "access_tier",
    "paid_tier_terms",
    "training_on_submitted_data",
    "retention",
    "abuse_monitoring",
    "human_review",
    "deletion",
)
USE_FINDINGS: Final[tuple[str, ...]] = (
    "licence_applies",
    "text_publicly_released",
    "paid_tier_excludes_training",
    "provider_terms_reviewed",
)
LOCAL_FINDINGS: Final[tuple[str, ...]] = (
    "processed_only_locally",
    "fixed_local_endpoint",
    "text_field_only",
    "no_committed_text",
    "research_use_only",
    "licence_scope_limited",
)
_FORBIDDEN_CLAIM = re.compile(r"anonymi[sz]ed|legally cleared", re.IGNORECASE)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
Decision = Literal["", "approved", "refused"]
YesNo = Literal["", "yes", "no"]


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Finding(_Doc):
    """One item of evidence: the value, the evidence text, where it comes from and when it was checked."""

    value: str = ""
    evidence: str = ""
    source: str = ""
    checked_on: str = ""

    @field_validator("checked_on")
    @classmethod
    def _date_or_empty(cls, value: str) -> str:
        if value and not _DATE.fullmatch(value):
            raise ValueError("checked_on must be empty or a date written YYYY-MM-DD")
        return value

    def complete(self) -> bool:
        """True when the value, the evidence, the source and the date are all filled."""
        return all((self.value.strip(), self.evidence.strip(), self.source.strip(), self.checked_on))


class RightsIssues(_Doc):
    """R3.8, item 5: every unresolved rights issue, and whether one could materially affect the use."""

    issues: list[str] = []
    material: YesNo = ""
    evidence: str = ""
    source: str = ""
    checked_on: str = ""

    @field_validator("checked_on")
    @classmethod
    def _date_or_empty(cls, value: str) -> str:
        if value and not _DATE.fullmatch(value):
            raise ValueError("checked_on must be empty or a date written YYYY-MM-DD")
        return value


class ProviderTermsRecord(_Doc):
    """R3.1: the paid-tier terms of one provider. ``decision`` is the owner's approval of these terms."""

    provider: ProviderName
    decision: Decision = ""
    decided_on: str = ""
    access_tier: Finding = Finding()
    paid_tier_terms: Finding = Finding()
    training_on_submitted_data: Finding = Finding()
    retention: Finding = Finding()
    abuse_monitoring: Finding = Finding()
    human_review: Finding = Finding()
    deletion: Finding = Finding()


class ProviderTermsFile(_Doc):
    version: str
    providers: list[ProviderTermsRecord]


class LocalStatements(_Doc):
    """R3.9: what a local-only record states. Each item is a Finding whose value is ``yes`` once the owner confirms it.

    ``processed_only_locally``: the text is processed only on the owner's computer and goes to no external provider.
    ``fixed_local_endpoint``: the server is reached only at ``http://127.0.0.1:11434`` with its cloud features off.
    ``text_field_only``: only the Allowlist fields of the Task_Type, as released (for GoEmotions and Measuring Hate
    Speech, the ``text`` field), with no user name, ID, subreddit, platform, label or score.
    ``no_committed_text``: no dataset text is written to a committed path.
    ``research_use_only``: a research evaluation in this project, not reused in paid client work.
    ``licence_scope_limited``: the dataset licence does not address the rights of the people who wrote the text.
    ``dataset_text_note``: for GoEmotions the ``[NAME]`` masking of the authors, for Measuring Hate Speech their
    description of lightly processed comments with no additional redaction.
    The legal basis of R3.9 is the ``legal_basis`` item of the record.
    """

    processed_only_locally: Finding = Finding()
    fixed_local_endpoint: Finding = Finding()
    text_field_only: Finding = Finding()
    no_committed_text: Finding = Finding()
    research_use_only: Finding = Finding()
    licence_scope_limited: Finding = Finding()
    dataset_text_note: Finding = Finding()


class DatasetUseRecord(_Doc):
    """R3.8: the owner's decision for one dataset and provider combination. A local record also holds ``local_processing``."""

    dataset_id: str
    provider: ProviderName
    licence_applies: Finding = Finding()
    text_publicly_released: Finding = Finding()
    paid_tier_excludes_training: Finding = Finding()
    provider_terms_reviewed: Finding = Finding()
    unresolved_rights: RightsIssues = RightsIssues()
    legal_basis: Finding = Finding()
    decision: Decision = ""
    decided_on: str = ""
    local_processing: LocalStatements | None = None


class DatasetUseFile(_Doc):
    version: str
    records: list[DatasetUseRecord]


class CombinationRefused(Exception):
    """A combination may not receive dataset text. ``reasons`` lists every cause. The run script exits with 3."""

    def __init__(self, dataset_id: str, provider: str, reasons: list[str]) -> None:
        self.dataset_id = dataset_id
        self.provider = provider
        self.reasons = list(reasons)
        super().__init__(f"combination {dataset_id} + {provider} refused: " + "; ".join(self.reasons))


# ---------------------------------------------------------------- templates


def empty_provider_terms() -> ProviderTermsFile:
    """The committed template: one record per provider, every item and decision empty."""
    return ProviderTermsFile(version=FILE_VERSION, providers=[ProviderTermsRecord(provider=p) for p in PROVIDERS])  # type: ignore[arg-type]


def empty_dataset_use() -> DatasetUseFile:
    """The committed template: one record per combination (twelve), every decision empty."""
    records = [DatasetUseRecord(dataset_id=d, provider=p) for d, p in COMBINATIONS]  # type: ignore[arg-type]
    return DatasetUseFile(version=FILE_VERSION, records=records)


def empty_local_records() -> list[DatasetUseRecord]:
    """The four local-only records (R3.9): every decision and every statement empty."""
    return [DatasetUseRecord(dataset_id=d, provider=p, local_processing=LocalStatements()) for d, p in LOCAL_COMBINATIONS]  # type: ignore[arg-type]


def template_text(document: BaseModel) -> str:
    """Canonical file text: two-space indent, UTF-8 characters kept, final newline, no byte-order mark."""
    return json.dumps(document.model_dump(), indent=2, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- loading


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_terms(path: Path) -> ProviderTermsFile:
    return ProviderTermsFile.model_validate_json(path.read_text(encoding="utf-8"))


def load_dataset_use(path: Path) -> DatasetUseFile:
    return DatasetUseFile.model_validate_json(path.read_text(encoding="utf-8"))


def _problem_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
    return type(exc).__name__


# ---------------------------------------------------------------- checks


def approval_reasons(root: Path = REPO_ROOT) -> list[str]:
    """Reasons the M2 approval does not cover the two committed files (missing file, wrong fingerprint)."""
    approval_file = root / APPROVAL_PATH
    if not approval_file.is_file():
        return ["gate M2: approvals/M2.json is missing"]
    try:
        approval = Approval.model_validate_json(approval_file.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return [f"gate M2: approvals/M2.json cannot be read ({_problem_text(exc)})"]
    if approval.gate != "M2":
        return ["gate M2: approvals/M2.json names another gate"]
    reasons: list[str] = []
    for rel in (TERMS_PATH, DATASET_USE_PATH):
        path = root / rel
        recorded = approval.artefact_sha256.get(rel)
        if recorded is None:
            reasons.append(f"gate M2: {rel} is not listed in approvals/M2.json")
        elif not path.is_file():
            reasons.append(f"gate M2: {rel} is missing")
        elif sha256_file(path) != recorded:
            reasons.append(f"gate M2: the fingerprint of {rel} differs from approvals/M2.json")
    return reasons


def terms_reasons(terms: ProviderTermsFile, provider: str) -> list[str]:
    """Reasons the terms of ``provider`` are not approved (R3.1, R3.2, R3.8 item 3)."""
    records = [r for r in terms.providers if r.provider == provider]
    if len(records) != 1:
        return [f"provider_terms.json has {len(records)} records for {provider}, one is needed"]
    record = records[0]
    reasons: list[str] = []
    for name in TERMS_ITEMS:
        item: Finding = getattr(record, name)
        if not item.complete():
            reasons.append(f"provider terms for {provider}: item {name} is not complete")
        elif not item.source.startswith("https://"):
            reasons.append(f"provider terms for {provider}: the source of {name} is not an https URL")
    if record.training_on_submitted_data.value.strip().lower() != "no":
        reasons.append(f"provider terms for {provider}: use of submitted data for training is not stated as no")
    if provider == "google" and record.access_tier.value.strip().lower() != "paid":
        reasons.append("provider terms for google: the paid tier is not stated (R3.2)")
    if record.decision != "approved" or not record.decided_on:
        reasons.append(f"provider terms for {provider}: the decision is not approved")
    return reasons


def _record_reasons(record: DatasetUseRecord) -> list[str]:
    reasons: list[str] = []
    if record.decision == "refused":
        return ["the owner refused this combination"]
    if record.decision != "approved" or not _DATE.fullmatch(record.decided_on):
        return ["the decision is empty or has no date"]
    for name in USE_FINDINGS:
        item: Finding = getattr(record, name)
        if not item.complete():
            reasons.append(f"item {name} is not complete")
        elif item.value.strip().lower() != "yes":
            reasons.append(f"item {name} is not yes")
    rights = record.unresolved_rights
    if rights.material not in ("yes", "no") or not (rights.evidence.strip() and rights.source.strip() and rights.checked_on):
        reasons.append("item unresolved_rights is not complete")
    elif rights.material == "yes" and not record.legal_basis.complete():
        reasons.append("an unresolved material rights issue has no documented legal basis or permission (R3.8)")
    if rights.material == "no" and rights.issues:
        reasons.append("issues are listed but none is marked material, so the entry contradicts itself")
    return reasons


def dataset_use_reasons(use: DatasetUseFile, dataset_id: str, provider: str) -> list[str]:
    """Reasons the combination has no valid ``approved`` record (R3.8)."""
    records = [r for r in use.records if r.dataset_id == dataset_id and r.provider == provider]
    if len(records) != 1:
        return [f"dataset_use.json has {len(records)} records for {dataset_id} + {provider}, one is needed"]
    return _record_reasons(records[0])


def _statement_reason(name: str, item: Finding, *, need_yes: bool = True) -> list[str]:
    if not item.complete():
        return [f"item {name} is not complete"]
    if need_yes and item.value.strip().lower() != "yes":
        return [f"item {name} is not yes"]
    return []


def _local_text_reasons(record: DatasetUseRecord, statements: LocalStatements) -> list[str]:
    """Wording that R3.9 forbids: the text is not called anonymised and the use is not called legally cleared."""
    items: list[Finding] = [getattr(statements, n) for n in (*LOCAL_FINDINGS, "dataset_text_note")]
    items += [record.text_publicly_released, record.legal_basis]
    if any(_FORBIDDEN_CLAIM.search(f"{i.value} {i.evidence}") for i in items):
        return ["a statement calls the text anonymised or the use legally cleared, which R3.9 forbids"]
    return []


def _local_rights_reasons(record: DatasetUseRecord) -> list[str]:
    rights = record.unresolved_rights
    if rights.material not in ("yes", "no") or not (rights.evidence.strip() and rights.source.strip() and rights.checked_on):
        return ["item unresolved_rights is not complete"]
    return []


def _local_basis_reasons(record: DatasetUseRecord) -> list[str]:
    reasons = _statement_reason("legal_basis", record.legal_basis, need_yes=False)
    if not reasons and LOCAL_BASIS_TEXT not in record.legal_basis.evidence:
        reasons.append(f"item legal_basis does not name Section {LOCAL_BASIS_TEXT} of the Indian Copyright Act, 1957")
    return reasons


def _local_record_reasons(record: DatasetUseRecord) -> list[str]:
    """Reasons a local-only record does not approve the use (R3.9). The statements stay the owner's."""
    if record.decision == "refused":
        return ["the owner refused this combination"]
    if record.decision != "approved" or not _DATE.fullmatch(record.decided_on):
        return ["the decision is empty or has no date"]
    statements = record.local_processing
    if statements is None:
        return ["item local_processing is missing"]
    reasons: list[str] = []
    for name in LOCAL_FINDINGS:
        reasons += _statement_reason(name, getattr(statements, name))
    reasons += _statement_reason("text_publicly_released", record.text_publicly_released)
    if record.dataset_id in LOCAL_NOTE_DATASETS:
        reasons += _statement_reason("dataset_text_note", statements.dataset_text_note, need_yes=False)
    reasons += _local_rights_reasons(record) + _local_basis_reasons(record)
    return reasons + _local_text_reasons(record, statements)


def local_dataset_use_reasons(use: DatasetUseFile, dataset_id: str) -> list[str]:
    """Reasons the dataset has no valid ``approved`` local-only record (R3.9)."""
    records = [r for r in use.records if r.dataset_id == dataset_id and r.provider == LOCAL_PROVIDER]
    if len(records) != 1:
        return [f"dataset_use.json has {len(records)} records for {dataset_id} + {LOCAL_PROVIDER}, one is needed"]
    return _local_record_reasons(records[0])


def local_refusal_reasons(dataset_id: str, root: Path = REPO_ROOT) -> list[str]:
    """Every reason dataset text of ``dataset_id`` may not go to the local model. Empty means approved."""
    if (dataset_id, LOCAL_PROVIDER) not in LOCAL_COMBINATIONS:
        return [f"{dataset_id} + {LOCAL_PROVIDER} is not one of the four local combinations"]
    reasons = approval_reasons(root)
    try:
        use = load_dataset_use(root / DATASET_USE_PATH)
    except (ValueError, OSError) as exc:
        reasons.append(f"dataset_use.json cannot be read ({_problem_text(exc)})")
    else:
        reasons += local_dataset_use_reasons(use, dataset_id)
    return reasons


def refusal_reasons(dataset_id: str, provider: str, root: Path = REPO_ROOT) -> list[str]:
    """Every reason dataset text of ``dataset_id`` may not go to ``provider``. Empty means approved."""
    if (dataset_id, provider) not in COMBINATIONS:
        return [f"{dataset_id} + {provider} is not one of the twelve combinations"]
    reasons = approval_reasons(root)
    try:
        terms = load_terms(root / TERMS_PATH)
    except (ValueError, OSError) as exc:
        reasons.append(f"provider_terms.json cannot be read ({_problem_text(exc)})")
    else:
        reasons += terms_reasons(terms, provider)
    try:
        use = load_dataset_use(root / DATASET_USE_PATH)
    except (ValueError, OSError) as exc:
        reasons.append(f"dataset_use.json cannot be read ({_problem_text(exc)})")
    else:
        reasons += dataset_use_reasons(use, dataset_id, provider)
    return reasons


def require_combination_approved(
    dataset_id: str,
    provider: str,
    root: Path = REPO_ROOT,
    *,
    licence_check: Callable[[str, Path], object] | None = None,
) -> None:
    """Raise ``CombinationRefused`` unless the combination is approved and its dataset licence is confirmed (R3.3)."""
    reasons = refusal_reasons(dataset_id, provider, root) + _licence_reasons(dataset_id, root, licence_check)
    if reasons:
        raise CombinationRefused(dataset_id, provider, reasons)


def require_local_combination_approved(
    dataset_id: str,
    root: Path = REPO_ROOT,
    *,
    licence_check: Callable[[str, Path], object] | None = None,
) -> None:
    """Raise ``CombinationRefused`` unless the dataset has an approved local-only record and a confirmed licence."""
    reasons = local_refusal_reasons(dataset_id, root) + _licence_reasons(dataset_id, root, licence_check)
    if reasons:
        raise CombinationRefused(dataset_id, LOCAL_PROVIDER, reasons)


def _licence_reasons(dataset_id: str, root: Path, licence_check: Callable[[str, Path], object] | None) -> list[str]:
    if licence_check is None:
        from annotation_autopsy.model_answers.licence_check import LicenceNotConfirmed, check_dataset_licence

        def licence_check(dataset: str, base: Path) -> object:
            try:
                return check_dataset_licence(dataset, base)
            except LicenceNotConfirmed as exc:
                raise ValueError(str(exc)) from exc

    try:
        licence_check(dataset_id, root)
    except ValueError as exc:
        return [f"licence: {exc}"]
    return []


def require_terms_approved(provider: str, root: Path = REPO_ROOT) -> None:
    """Raise ``CombinationRefused`` unless the provider terms are approved and fingerprinted (no dataset needed)."""
    reasons = approval_reasons(root)
    try:
        reasons += terms_reasons(load_terms(root / TERMS_PATH), provider)
    except (ValueError, OSError) as exc:
        reasons.append(f"provider_terms.json cannot be read ({_problem_text(exc)})")
    if reasons:
        raise CombinationRefused("(constructed items)", provider, reasons)


__all__ = [
    "COMBINATIONS",
    "CombinationRefused",
    "DatasetUseFile",
    "DatasetUseRecord",
    "Finding",
    "LOCAL_COMBINATIONS",
    "LocalStatements",
    "ProviderTermsFile",
    "ProviderTermsRecord",
    "RightsIssues",
    "empty_dataset_use",
    "empty_local_records",
    "empty_provider_terms",
    "local_refusal_reasons",
    "refusal_reasons",
    "require_combination_approved",
    "require_local_combination_approved",
    "require_terms_approved",
    "template_text",
]
