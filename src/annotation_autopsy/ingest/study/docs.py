"""Committed study-dataset documents: models, JSON writer and reader (design C1, C2, Data Models).

Every model is frozen, rejects unknown fields and validates in strict mode, so a seed
that is a bool, a float or a string is refused. JSON files are written with sorted keys,
2-space indent, LF, UTF-8 without BOM and a trailing newline, through an atomic write.
This module checks the shape of one document only. Cross-document checks (for example
entry and top-level Pin_File revision equality) belong to later tasks.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.paths import check_dataset_id, check_plan_version
from annotation_autopsy.ingest.study.urltext import validate_host_pattern

GROUP_LEVEL_STATEMENT: str = "No usable individual worker IDs are available in the collected source files."
SNAPSHOT_MANIFEST_FORMAT: str = "snapshot-manifest-v1"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Seed = Annotated[int, Field(strict=True)]
IdClassification = Literal["pseudonymous", "non_identifying", "other", "unknown"]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
UtcTime = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
FileName = Annotated[str, StringConstraints(min_length=1, pattern=r"^[^/\\]+$")]
ExclusionReason = Literal["androidarena_no_licence", "trajectory_not_listed", "ui_elements_not_listed"]


class _Doc(BaseModel):
    """Base of every document model."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


# ---------------------------------------------------------------- Dataset_Record


class LicenceEntry(_Doc):
    entry_id: Text
    licence_id: Text
    covers: Annotated[list[Text], Field(min_length=1)]
    source_url: Text | None
    checked_on: Text | None
    recorded_by: Text | None
    recorded_on: Text | None
    attribution: Text | None
    status: Literal["confirmed", "unconfirmed", "blocked"]
    permits_redistribution: bool | None = None
    """None means unknown. It never defaults to True or False. Committing worker IDs needs an explicit True (R14.13)."""


class SourcedValue(_Doc):
    value: Text
    source: Text


class CollectionPeriod(_Doc):
    """``value`` is None when the authors do not give a period; otherwise a source is required."""

    value: Text | None
    author_source: Text | None

    @model_validator(mode="after")
    def _source_for_value(self) -> CollectionPeriod:
        if self.value is not None and self.author_source is None:
            raise ValueError("collection period value needs an author_source")
        return self


class InstructionSource(_Doc):
    source: Text
    parts_taken: Text


class Instructions(_Doc):
    kind: Literal["original", "reconstructed"]
    summary: Text
    author_source: Text | None
    location: Text | None
    sources: list[InstructionSource]

    @model_validator(mode="after")
    def _kind_rules(self) -> Instructions:
        if self.kind == "reconstructed" and not self.sources:
            raise ValueError("reconstructed instructions need a non-empty source list")
        if self.kind == "original" and self.location is None:
            raise ValueError("original instructions need a location")
        return self


class Annotators(_Doc):
    description: Text
    reported_count: Annotated[int, Field(strict=True, ge=0)] | None
    author_source: Text


class Acknowledgement(_Doc):
    on: Text
    by: Text


class Uncertainty(_Doc):
    id: Text
    item: Text
    text: Text
    acknowledged: Acknowledgement | None


class AuthorFigure(_Doc):
    figure_id: Text
    value: int | float
    unit: Text
    version: Text
    author_source: Text
    definition_status: Literal["checked", "definition_unchecked"]


class HumanReasons(_Doc):
    state: Literal["exist", "do_not_exist", "unconfirmed"]
    author_source: Text


class OwnerApproval(_Doc):
    by: Text
    date: Text
    acknowledges_ids_not_anonymous: bool | None = None
    """R18.9: the approval says pseudonymous worker IDs are not anonymous. None means not recorded, which counts as no."""
    acknowledges_stable_ids_link_records: bool | None = None
    """R18.9: the approval says stable worker IDs can link the records of one person. None means not recorded, which counts as no."""


class WorkerIdBasis(_Doc):
    author_source: Text
    location: Text
    id_classification: IdClassification = "unknown"
    """How the documentation classifies the IDs. Only pseudonymous and non_identifying can support the committed route. unknown fails closed."""
    licence_entry: Text
    route: Literal["hash_only", "committed"]
    owner_approval: OwnerApproval | None
    committed_route_justification: Text | None = None
    """R18.9: the specific justification of the committed route. May stay None for a hash-only record."""


class GroupLevelDataset(_Doc):
    statement: Literal["No usable individual worker IDs are available in the collected source files."]


class TimingMeaning(_Doc):
    field: Text
    meaning: Text
    unit: Text
    author_source: Text


class MissingReason(_Doc):
    field: Text
    reason: Text
    author_source: Text


class Statement(_Doc):
    text: Text
    author_source: Text


class ScreenshotsSection(_Doc):
    statement: Text
    text_accessibility_condition: Text
    author_source: Text


class PublishedCount(_Doc):
    figure_id: Text
    value: int | float
    unit: Text
    version: Text
    author_source: Text
    definition_status: Literal["checked", "definition_unchecked"]


class ExcludedItem(_Doc):
    item_id: Text
    reason_codes: Annotated[list[ExclusionReason], Field(min_length=1)]

    @field_validator("reason_codes")
    @classmethod
    def _reason_codes_sorted_and_unique(cls, value: list[str]) -> list[str]:
        if value != sorted(set(value)):
            raise ValueError("reason_codes must be sorted and unique")
        return value


class SampledScreenshotArchive(_Doc):
    name: FileName
    size: Annotated[int, Field(strict=True, ge=0)] | None
    published_sha256: Sha256Hex
    sampled_trajectory_ids: Annotated[list[Text], Field(min_length=1)]
    source_url: Text
    source_date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    size_open_item: Text | None = None

    @field_validator("source_date")
    @classmethod
    def _source_date(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("source_date must be a real ISO date") from exc
        return value

    @field_validator("sampled_trajectory_ids")
    @classmethod
    def _sampled_ids_sorted_and_unique(cls, value: list[str]) -> list[str]:
        if value != sorted(set(value)):
            raise ValueError("sampled_trajectory_ids must be sorted and unique")
        return value

    @model_validator(mode="after")
    def _size_open_item_matches(self) -> SampledScreenshotArchive:
        if self.size is None and self.size_open_item is None:
            raise ValueError("an unknown archive size needs a size_open_item")
        if self.size is not None and self.size_open_item is not None:
            raise ValueError("a known archive size has no size_open_item")
        return self


class DatasetRecord(_Doc):
    dataset_id: Text
    revision: Text
    release_date: SourcedValue
    collection_period: CollectionPeriod
    instructions: Instructions
    annotators: Annotators
    uncertainties: list[Uncertainty]
    author_figures: list[AuthorFigure]
    licence_entries: Annotated[list[LicenceEntry], Field(min_length=1)]
    human_reasons: HumanReasons
    worker_id_basis: WorkerIdBasis | GroupLevelDataset
    timing: list[TimingMeaning]
    missing_reasons: list[MissingReason]
    required_output_labels: list[Text]
    strata_forbidden: list[Text] = Field(default_factory=list)
    revision_note: Text | None = None
    released_subset: Statement | None = None
    gold_definition: Statement | None = None
    author_split: Statement | None = None
    screenshots: ScreenshotsSection | None = None
    counts: list[PublishedCount] | None = None
    excluded_items: list[ExcludedItem] | None = None
    sampled_screenshot_archives: list[SampledScreenshotArchive] | None = None

    @field_validator("dataset_id")
    @classmethod
    def _dataset_id(cls, value: str) -> str:
        return check_dataset_id(value)

    @model_validator(mode="after")
    def _excluded_items_sorted_and_unique(self) -> DatasetRecord:
        if self.excluded_items is not None:
            item_ids = [item.item_id for item in self.excluded_items]
            if item_ids != sorted(set(item_ids)):
                raise ValueError("excluded_items must be sorted by unique item_id")
        if self.sampled_screenshot_archives is not None:
            names = [archive.name for archive in self.sampled_screenshot_archives]
            if names != sorted(set(names)):
                raise ValueError("sampled_screenshot_archives must be sorted by unique name")
            trajectory_ids = [
                trajectory_id
                for archive in self.sampled_screenshot_archives
                for trajectory_id in archive.sampled_trajectory_ids
            ]
            if len(trajectory_ids) != len(set(trajectory_ids)):
                raise ValueError("a sampled trajectory appears in more than one archive")
        return self


# ---------------------------------------------------------------- Scope_Decision


class ScopeApproval(_Doc):
    by: Text
    date: Text


class TaskSamplingDecision(_Doc):
    eligibility_rule: Text
    seed: Seed


class ScopeFile(_Doc):
    path: Text
    role: Literal["collect", "exclude"]
    group: Text
    format: Text
    delimiter: Text | None
    licence_entries: list[Text]
    approval_required_for_download: bool
    approval: ScopeApproval | None
    reason: Text | None
    model_id: str | None = None
    """Model identifier of a collected file (never trimmed or normalised). The loader plan checks the file's route."""

    @model_validator(mode="after")
    def _role_rules(self) -> ScopeFile:
        if self.role == "exclude" and self.reason is None:
            raise ValueError(f"excluded file {self.path!r} needs a reason")
        if self.role == "collect" and not self.licence_entries:
            raise ValueError(f"collected file {self.path!r} needs at least one licence entry")
        if self.model_id is not None:
            if self.role != "collect":
                raise ValueError(f"file {self.path!r}: model_id is allowed only on a collected file")
            if self.model_id == "" or self.model_id != self.model_id.strip():
                raise ValueError(
                    f"file {self.path!r}: model_id must be non-empty with no whitespace at the start or end"
                )
        return self


def duplicate_hosts(patterns: Sequence[str]) -> list[str]:
    """Patterns that occur more than once after lower-casing (first spelling of each), in list order."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for pattern in patterns:
        key = pattern.lower()
        if key in seen and pattern not in duplicates:
            duplicates.append(pattern)
        seen.add(key)
    return duplicates


class ScopeDecision(_Doc):
    scope_version: Text
    source_type: Text
    files: Annotated[list[ScopeFile], Field(min_length=1)]
    audio_policy: Text | None = None
    task_sampling: TaskSamplingDecision | None = None
    """Optional task-sampling rule and seed required for MobileJudgeBench by R23.7."""
    allowed_redirect_hosts: list[Text] = Field(default_factory=list)
    """Host patterns a fetch may follow a redirect to (R3.43). Default empty: no redirect to another host.
    Each pattern satisfies ``urltext.validate_host_pattern`` and none repeats after lower-casing."""

    @field_validator("allowed_redirect_hosts")
    @classmethod
    def _redirect_hosts(cls, value: list[str]) -> list[str]:
        for pattern in value:
            validate_host_pattern(pattern)
        repeated = duplicate_hosts(value)
        if repeated:
            raise ValueError(f"allowed_redirect_hosts repeats {', '.join(ascii(p) for p in repeated)} after lower-casing")
        return value


# ---------------------------------------------------------------- Pin_File


class PinIdentifier(_Doc):
    type: Literal["lfs_sha256", "git_blob_id", "xet_hash", "author_sha256_file"]
    value: Text


class Unclassified(_Doc):
    kind: Text
    value: Text


class PinEntry(_Doc):
    path: Text
    url: Text
    size: Annotated[int, Field(strict=True, ge=0)]
    sha256: Sha256Hex
    sha256_label: Literal["computed_by_download", "lfs_sha256", "author_sha256_file"]
    identifiers: list[PinIdentifier]
    unclassified: list[Unclassified] = Field(default_factory=list)
    url_check: Literal["no_query", "query_confirmed_by_owner"]
    revision: Text


class PinCapture(_Doc):
    captured_at_utc: Text
    tool_revision: Text
    captured_by: Text


class PinApproval(_Doc):
    by: Text | None
    date: Text | None
    approved_revision: Text | None
    confirmed_query_urls: list[Text]
    approved_pin_sha256: Sha256Hex | None = None
    """The Pin_Digest the owner pasted after approval (R3.46): 64 lowercase hex or null.

    The model does not require it for an approved file, so ``pin_study.py --mode digest`` can load
    an approved file that has no digest yet; ``check_pin_file`` requires and verifies it."""


class PinFile(_Doc):
    pin_version: Text
    scope_version: Text
    status: Literal["proposed", "approved"]
    revision_kind: Literal["commit", "doi", "content_pinned"]
    revision: Text
    manifest_format: Literal["snapshot-manifest-v1"] | None = None
    revision_note: Text | None = None
    allowed_redirect_hosts: list[Text] = Field(default_factory=list)
    """Copy of the Scope_Decision list (R3.45). Patterns are not validated here, so ``check_pin_file``
    can report a bad pattern by name; it also compares this list with the Scope_Decision's."""
    capture: PinCapture
    approval: PinApproval
    entries: list[PinEntry]

    @model_validator(mode="after")
    def _kind_and_status_rules(self) -> PinFile:
        if self.status == "proposed" and self.approval.approved_pin_sha256 is not None:
            raise ValueError("a proposed Pin_File keeps approval approved_pin_sha256 null")
        pinned = self.revision_kind == "content_pinned"
        if pinned and (self.manifest_format is None or self.revision_note is None):
            raise ValueError("a content_pinned Pin_File needs manifest_format and revision_note")
        if not pinned and self.manifest_format is not None:
            raise ValueError("manifest_format appears only for content_pinned")
        approval = (self.approval.by, self.approval.date, self.approval.approved_revision)
        if self.status == "proposed" and any(v is not None for v in approval):
            raise ValueError("a proposed Pin_File keeps approval by, date and approved_revision null")
        if self.status == "approved" and any(v is None for v in approval):
            raise ValueError("an approved Pin_File needs approval by, date and approved_revision")
        return self


# ---------------------------------------------------------------- plans


class EligibleRule(_Doc):
    require_fields: list[Text]
    statement: Text | None = None


class TaskSamplePlan(_Doc):
    seed: Seed
    sample_size: Annotated[int, Field(strict=True, ge=0)]
    strata_fields: list[Text]
    eligible_rule: EligibleRule
    allocation: Text
    development_splits: list[Text]


class PerGroup(_Doc):
    low: Annotated[int, Field(strict=True, ge=0)]
    medium: Annotated[int, Field(strict=True, ge=0)]
    high: Annotated[int, Field(strict=True, ge=0)]


class WorkerSamplePlan(_Doc):
    seed: Seed
    per_group: PerGroup


class SamplingVolumeRule(_Doc):
    kind: Text
    low_max: int | float | None
    medium_max: int | float | None
    tie_rule: Text


class FinalComparisonPlan(_Doc):
    enabled: bool
    final_splits: list[Text]


def _check_version(value: str, prefix: str) -> str:
    check_plan_version(value)
    if not value.startswith(prefix):
        raise ValueError(f"plan version {value!r} must start with {prefix!r}")
    return value


class SamplingPlan(_Doc):
    plan_kind: Literal["sampling"]
    plan_version: Text
    dataset_id: Text
    method: Text
    task_sample: TaskSamplePlan
    worker_sample: WorkerSamplePlan
    volume_group_rule: SamplingVolumeRule
    final_comparison_sample: FinalComparisonPlan

    @field_validator("plan_version")
    @classmethod
    def _version(cls, value: str) -> str:
        return _check_version(value, "sampling-")

    @field_validator("dataset_id")
    @classmethod
    def _dataset_id(cls, value: str) -> str:
        return check_dataset_id(value)


class SplitVolumeRule(_Doc):
    """The complete Volume_Group rule of a Split_Plan: the four fields of ``SamplingVolumeRule``.

    ``low_max`` and ``medium_max`` default to None, so a tercile Split_Plan written without them stays valid.
    Whether bounds are complete and ordered is checked where the rule is applied (``check_volume_rule``).
    """

    kind: Text
    tie_rule: Text
    low_max: int | float | None = None
    medium_max: int | float | None = None


class SplitPlan(_Doc):
    plan_kind: Literal["split"]
    plan_version: Text
    dataset_id: Text
    method: Text
    seed: Seed
    sampling_plan_version: Text
    volume_group_rule: SplitVolumeRule
    odd_count_rule: Text

    @field_validator("plan_version")
    @classmethod
    def _version(cls, value: str) -> str:
        return _check_version(value, "split-")

    @field_validator("sampling_plan_version")
    @classmethod
    def _sampling_version(cls, value: str) -> str:
        return _check_version(value, "sampling-")

    @field_validator("dataset_id")
    @classmethod
    def _dataset_id(cls, value: str) -> str:
        return check_dataset_id(value)


# ---------------------------------------------------------------- generation records


class GenerationEntry(_Doc):
    file: FileName
    sha256: Sha256Hex
    seed: Seed


class _GenerationRecord(_Doc):
    """Shared shape of the three records. It has no worker ID field."""

    schema_version: Literal[1]
    dataset_id: Text
    plan_version: Text
    plan_sha256: Sha256Hex
    generation_base_revision: Text
    generated_at_utc: UtcTime
    entries: Annotated[list[GenerationEntry], Field(min_length=1)]

    @field_validator("plan_version")
    @classmethod
    def _version(cls, value: str) -> str:
        return check_plan_version(value)

    @field_validator("dataset_id")
    @classmethod
    def _dataset_id(cls, value: str) -> str:
        return check_dataset_id(value)


class HashRecord(_GenerationRecord):
    pass


class SplitGenerationRecord(_GenerationRecord):
    pass


class SampleGenerationRecord(_GenerationRecord):
    pass


# ---------------------------------------------------------------- Freeze_Record (format only, R25.18)

SettingValue = str | int | float | bool


class FreezeRecord(_Doc):
    """Format of the owner's Freeze_Record. No record is created by the collection tools (G10)."""

    prompt_version: Text
    rules: Annotated[list[Text], Field(min_length=1)]
    model_versions: Annotated[list[Text], Field(min_length=1)]
    settings: Annotated[dict[Text, SettingValue], Field(min_length=1)]
    date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]

    @field_validator("date")
    @classmethod
    def _real_date(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"date {value!r} is not a real calendar date") from exc
        return value


# ---------------------------------------------------------------- JSON writer and reader

DocT = TypeVar("DocT", bound=BaseModel)


class DocumentError(ValueError):
    """A document file cannot be read: the message names the file and the problem."""


def dumps_document(model: BaseModel) -> str:
    """Canonical JSON text: sorted keys, 2-space indent, LF, trailing newline."""
    if isinstance(model, DatasetRecord):
        exclude = {
            name
            for name in ("excluded_items", "sampled_screenshot_archives")
            if getattr(model, name) is None
        }
        data = model.model_dump(mode="json", exclude=exclude)
    elif isinstance(model, ScopeDecision) and model.task_sampling is None:
        data = model.model_dump(mode="json", exclude={"task_sampling"})
    elif isinstance(model, SamplingPlan) and model.task_sample.eligible_rule.statement is None:
        data = model.model_dump(mode="json")
        data["task_sample"]["eligible_rule"].pop("statement", None)
    else:
        data = model.model_dump(mode="json")
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def write_document(path: Path, model: BaseModel) -> None:
    """Write ``model`` as UTF-8 (no BOM) atomically, creating the parent folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, dumps_document(model).encode("utf-8"))


def _reject_constant(name: str) -> object:
    raise ValueError(f"constant {name} is not valid JSON")


def _describe_error(error: ValidationError) -> str:
    parts: list[str] = []
    for item in error.errors():
        where = ".".join(str(p) for p in item["loc"]) or "document"
        kind = {"missing": "missing section or field", "extra_forbidden": "unknown field"}.get(item["type"], "invalid value")
        parts.append(f"{kind} '{where}': {item['msg']}")
    return "; ".join(parts)


def read_document(path: Path, model_type: type[DocT]) -> DocT:
    """Read and validate one document, raising ``DocumentError`` that names ``path``."""
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise DocumentError(f"{path}: cannot read file: {exc}") from exc
    try:
        data = json.loads(text, parse_constant=_reject_constant)
    except ValueError as exc:
        raise DocumentError(f"{path}: invalid JSON: {exc}") from exc
    try:
        return model_type.model_validate(data)
    except ValidationError as exc:
        raise DocumentError(f"{path}: {_describe_error(exc)}") from exc
