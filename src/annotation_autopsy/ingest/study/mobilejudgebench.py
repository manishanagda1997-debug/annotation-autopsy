"""Eligibility records for MobileJudgeBench metadata."""

from __future__ import annotations

import csv
import json
import re
import tarfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from annotation_autopsy.ingest.fileio import sha256_file, write_bytes_atomic
from annotation_autopsy.ingest.study.docs import (
    DatasetRecord,
    ExcludedItem,
    ExclusionReason,
    PinFile,
    Sha256Hex,
    Text,
)
from annotation_autopsy.ingest.study.field_mapping import StudyMapping
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root

DATASET_ID = "mobilejudgebench"
REASON_CODES: tuple[ExclusionReason, ...] = (
    "androidarena_no_licence",
    "trajectory_not_listed",
    "ui_elements_not_listed",
)
ANNOTATION_ID_FIELDS: tuple[str, ...] = ("trajectory_id", "benchmark", "agent", "task_id")
_CHECKSUM_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_METADATA_LIST_START = "lists seven files outside the trajectories folder:"
_METADATA_LIST_END = ". The README describes"


class EligibilityError(ValueError):
    """A MobileJudgeBench eligibility input or result is invalid."""


class _EligibilityModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class RawFingerprint(_EligibilityModel):
    path: Text
    size: Annotated[int, Field(strict=True, ge=0)]
    sha256: Sha256Hex


class EligibilityCounts(_EligibilityModel):
    checksum_file_lines: Annotated[int, Field(strict=True, ge=0)]
    checksum_trajectory_ids: Annotated[int, Field(strict=True, ge=0)]
    checksum_only_trajectory_ids: Annotated[int, Field(strict=True, ge=0)]
    annotation_rows: Annotated[int, Field(strict=True, ge=0)]
    unique_annotation_ids: Annotated[int, Field(strict=True, ge=0)]
    duplicate_annotation_rows: Annotated[int, Field(strict=True, ge=0)]
    eligible_trajectory_ids: Annotated[int, Field(strict=True, ge=0)]
    excluded_trajectory_ids: Annotated[int, Field(strict=True, ge=0)]
    reason_counts: dict[ExclusionReason, Annotated[int, Field(strict=True, ge=0)]]


class EligibilityDocument(_EligibilityModel):
    schema_version: Literal[1]
    dataset_id: Literal["mobilejudgebench"]
    pin_version: Text
    revision: Text
    raw_inputs: list[RawFingerprint]
    eligible_ids: list[Text]
    excluded_items: list[ExcludedItem]
    counts: EligibilityCounts
    metadata_archive_member_count: Annotated[int, Field(strict=True, ge=0)]

    @model_validator(mode="after")
    def _ordered_counts_match(self) -> EligibilityDocument:
        if self.eligible_ids != sorted(set(self.eligible_ids)):
            raise ValueError("eligible_ids must be sorted and unique")
        item_ids = [item.item_id for item in self.excluded_items]
        if item_ids != sorted(set(item_ids)):
            raise ValueError("excluded_items must be sorted by unique item_id")
        if set(item_ids) & set(self.eligible_ids):
            raise ValueError("eligible and excluded IDs must be disjoint")
        if self.raw_inputs != sorted(self.raw_inputs, key=lambda item: item.path):
            raise ValueError("raw_inputs must be sorted by path")
        reason_counts = {code: 0 for code in REASON_CODES}
        for item in self.excluded_items:
            for code in item.reason_codes:
                reason_counts[code] += 1
        if self.counts.reason_counts != reason_counts:
            raise ValueError("reason_counts do not match excluded_items")
        if self.counts.eligible_trajectory_ids != len(self.eligible_ids):
            raise ValueError("eligible_trajectory_ids does not match eligible_ids")
        if self.counts.excluded_trajectory_ids != len(self.excluded_items):
            raise ValueError("excluded_trajectory_ids does not match excluded_items")
        if self.counts.unique_annotation_ids != len(self.eligible_ids) + len(self.excluded_items):
            raise ValueError("unique_annotation_ids does not match eligibility records")
        if self.counts.annotation_rows - self.counts.unique_annotation_ids != self.counts.duplicate_annotation_rows:
            raise ValueError("duplicate_annotation_rows does not match annotation counts")
        return self


@dataclass(frozen=True)
class ChecksumIndex:
    trajectory_ids: frozenset[str]
    trajectory_json_ids: frozenset[str]
    ui_elements_ids: frozenset[str]
    line_count: int


def _raw_entry_path(base: Path, relative: str) -> Path:
    parts = relative.split("/")
    if not relative or relative.startswith("/") or "\\" in relative or any(p in {"", ".", ".."} for p in parts):
        raise EligibilityError("a Pin_File path is unsafe")
    return base.joinpath(*parts)


def _fingerprint_inputs(paths: StudyPaths, pin: PinFile) -> tuple[RawFingerprint, ...]:
    base = raw_root(paths, DATASET_ID, pin)
    results: list[RawFingerprint] = []
    for entry in sorted(pin.entries, key=lambda item: item.path):
        target = _raw_entry_path(base, entry.path)
        try:
            size = target.stat().st_size
            digest = sha256_file(target)
        except OSError as exc:
            raise EligibilityError(f"pinned raw file is unavailable: {PurePosixPath(entry.path).name}") from exc
        if size != entry.size or digest != entry.sha256:
            raise EligibilityError(f"pinned raw file differs: {PurePosixPath(entry.path).name}")
        results.append(RawFingerprint(path=entry.path, size=size, sha256=digest))
    return tuple(results)


def _entry_path(pin: PinFile, name: str) -> str:
    matches = [entry.path for entry in pin.entries if PurePosixPath(entry.path).name == name]
    if len(matches) != 1:
        raise EligibilityError(f"Pin_File must name exactly one {name}")
    return matches[0]


def _metadata_archive_path(pin: PinFile) -> str:
    matches = [entry.path for entry in pin.entries if PurePosixPath(entry.path).name.endswith("-metadata.tar.gz")]
    if len(matches) != 1:
        raise EligibilityError("Pin_File must name exactly one metadata archive")
    return matches[0]


def _expected_metadata_members(record: DatasetRecord) -> frozenset[str]:
    matches = [item for item in record.uncertainties if item.id == "metadata-archive-members"]
    if len(matches) != 1:
        raise EligibilityError("Dataset_Record must contain one metadata-archive-members uncertainty")
    text = matches[0].text
    if _METADATA_LIST_START not in text or _METADATA_LIST_END not in text:
        raise EligibilityError("metadata-archive-members does not contain the expected release-file list")
    section = text.split(_METADATA_LIST_START, 1)[1].split(_METADATA_LIST_END, 1)[0].strip()
    names = [part.strip() for part in re.split(r",\s*|\s+and\s+", section)]
    if names and names[-1].endswith("."):
        names[-1] = names[-1][:-1]
    if len(names) != 7 or len(set(names)) != 7 or any("/" in name or "\\" in name for name in names):
        raise EligibilityError("metadata-archive-members must list seven unique root members")
    return frozenset(names)


def _check_metadata_archive(path: Path, record: DatasetRecord) -> int:
    expected = _expected_metadata_members(record)
    names: list[str] = []
    try:
        with tarfile.open(path, mode="r|gz") as archive:
            for member in archive:
                if not member.isfile():
                    raise EligibilityError("Metadata_Archive contains a non-file member")
                names.append(member.name)
    except (OSError, tarfile.TarError) as exc:
        raise EligibilityError("Metadata_Archive is not a readable .tar.gz archive") from exc
    if len(names) != 7 or len(set(names)) != 7 or set(names) != expected:
        raise EligibilityError("Metadata_Archive member names differ from the seven recorded release files")
    return len(names)


def read_checksum_index(path: Path) -> ChecksumIndex:
    trajectory_ids: set[str] = set()
    trajectory_json_ids: set[str] = set()
    ui_elements_ids: set[str] = set()
    seen_paths: set[str] = set()
    line_count = 0
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for line_count, line in enumerate(handle, start=1):
                value = line.rstrip("\r\n")
                if len(value) <= 66 or value[64:66] != "  ":
                    raise EligibilityError(f"CHECKSUMS_files.sha256 line {line_count} has an invalid format")
                digest, relative = value[:64], value[66:]
                if not _CHECKSUM_RE.fullmatch(digest) or relative != relative.strip() or "\\" in relative:
                    raise EligibilityError(f"CHECKSUMS_files.sha256 line {line_count} has an invalid path or hash")
                parts = relative.split("/")
                if relative.startswith("/") or any(part in {"", ".", ".."} for part in parts):
                    raise EligibilityError(f"CHECKSUMS_files.sha256 line {line_count} has an unsafe path")
                if relative in seen_paths:
                    raise EligibilityError(f"CHECKSUMS_files.sha256 line {line_count} repeats a path")
                seen_paths.add(relative)
                if parts[0] != "trajectories":
                    continue
                if len(parts) < 5:
                    raise EligibilityError(f"CHECKSUMS_files.sha256 line {line_count} has an incomplete trajectory path")
                item_id = "/".join(parts[1:4])
                trajectory_ids.add(item_id)
                member_path = parts[4:]
                if member_path == ["trajectory.json"]:
                    trajectory_json_ids.add(item_id)
                elif member_path == ["ui_elements.json"]:
                    ui_elements_ids.add(item_id)
    except OSError as exc:
        raise EligibilityError("CHECKSUMS_files.sha256 is unavailable") from exc
    return ChecksumIndex(frozenset(trajectory_ids), frozenset(trajectory_json_ids), frozenset(ui_elements_ids), line_count)


def _label_column(mapping: StudyMapping) -> str:
    matches = [
        column.source_column
        for group in mapping.groups.values()
        for column in group.columns
        if column.target == "shared.label_value"
    ]
    if len(matches) != 1:
        raise EligibilityError("Field_Mapping must name one label-value column")
    return matches[0]


def _annotation_labels(path: Path, label_column: str) -> tuple[dict[str, str], int, int]:
    labels: dict[str, str] = {}
    annotation_rows = 0
    duplicate_rows = 0
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            headers = reader.fieldnames or []
            if len(headers) != len(set(headers)) or not set((*ANNOTATION_ID_FIELDS, label_column)) <= set(headers):
                raise EligibilityError("annotations.csv does not contain the mapped identity and label columns")
            for row in reader:
                annotation_rows += 1
                if None in row or any(row.get(field) is None for field in (*ANNOTATION_ID_FIELDS, label_column)):
                    raise EligibilityError(f"annotations.csv row {annotation_rows + 1} has an incomplete record")
                item_id = row["trajectory_id"]
                parts = item_id.split("/")
                identity = (row["benchmark"], row["agent"], row["task_id"])
                if len(parts) != 3 or tuple(parts) != identity:
                    raise EligibilityError(f"annotations.csv row {annotation_rows + 1} has an identity mismatch")
                label = row[label_column]
                previous = labels.get(item_id)
                if previous is None:
                    labels[item_id] = label
                else:
                    duplicate_rows += 1
                    if previous != label:
                        raise EligibilityError("duplicate trajectory_id rows have different labels")
    except (OSError, csv.Error) as exc:
        raise EligibilityError("annotations.csv is unavailable or malformed") from exc
    return labels, annotation_rows, duplicate_rows


def build_eligibility(paths: StudyPaths, pin: PinFile, record: DatasetRecord, mapping: StudyMapping) -> EligibilityDocument:
    if record.dataset_id != DATASET_ID or pin.status != "approved":
        raise EligibilityError("MobileJudgeBench requires its approved Pin_File and Dataset_Record")
    raw_inputs = _fingerprint_inputs(paths, pin)
    raw_base = raw_root(paths, DATASET_ID, pin)
    checksum_path = _raw_entry_path(raw_base, _entry_path(pin, "CHECKSUMS_files.sha256"))
    annotations_path = _raw_entry_path(raw_base, _entry_path(pin, "annotations.csv"))
    archive_path = _raw_entry_path(raw_base, _metadata_archive_path(pin))
    index = read_checksum_index(checksum_path)
    archive_member_count = _check_metadata_archive(archive_path, record)
    labels, row_count, duplicate_rows = _annotation_labels(annotations_path, _label_column(mapping))
    excluded: list[ExcludedItem] = []
    eligible: list[str] = []
    reason_counts = {code: 0 for code in REASON_CODES}
    for item_id in sorted(labels):
        benchmark = item_id.split("/", 1)[0]
        reasons: list[ExclusionReason] = []
        if benchmark == "android_arena":
            reasons.append("androidarena_no_licence")
        if item_id not in index.trajectory_json_ids:
            reasons.append("trajectory_not_listed")
        if item_id not in index.ui_elements_ids:
            reasons.append("ui_elements_not_listed")
        if reasons:
            codes = sorted(set(reasons))
            excluded.append(ExcludedItem(item_id=item_id, reason_codes=codes))
            for code in codes:
                reason_counts[code] += 1
        else:
            eligible.append(item_id)
    checksum_only = index.trajectory_ids - labels.keys()
    counts = EligibilityCounts(
        checksum_file_lines=index.line_count,
        checksum_trajectory_ids=len(index.trajectory_ids),
        checksum_only_trajectory_ids=len(checksum_only),
        annotation_rows=row_count,
        unique_annotation_ids=len(labels),
        duplicate_annotation_rows=duplicate_rows,
        eligible_trajectory_ids=len(eligible),
        excluded_trajectory_ids=len(excluded),
        reason_counts=reason_counts,
    )
    return EligibilityDocument(
        schema_version=1,
        dataset_id=DATASET_ID,
        pin_version=pin.pin_version,
        revision=pin.revision,
        raw_inputs=list(raw_inputs),
        eligible_ids=eligible,
        excluded_items=excluded,
        counts=counts,
        metadata_archive_member_count=archive_member_count,
    )


def write_eligibility(path: Path, document: EligibilityDocument) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document.model_dump(mode="json"), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))


def verify_eligibility_sources(paths: StudyPaths, pin: PinFile, document: EligibilityDocument) -> None:
    if pin.status != "approved" or document.dataset_id != DATASET_ID:
        raise EligibilityError("eligibility.json does not name the approved MobileJudgeBench Pin_File")
    if document.pin_version != pin.pin_version or document.revision != pin.revision:
        raise EligibilityError("eligibility.json was made from a different Pin_File revision")
    expected = tuple(
        RawFingerprint(path=entry.path, size=entry.size, sha256=entry.sha256)
        for entry in sorted(pin.entries, key=lambda item: item.path)
    )
    if tuple(document.raw_inputs) != expected:
        raise EligibilityError("eligibility.json raw fingerprints differ from the approved Pin_File")
    if _fingerprint_inputs(paths, pin) != expected:
        raise EligibilityError("current raw files differ from eligibility.json or the approved Pin_File")


def read_eligibility(path: Path) -> EligibilityDocument:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return EligibilityDocument.model_validate(raw)
    except OSError as exc:
        raise EligibilityError("eligibility.json is missing or unreadable") from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise EligibilityError("eligibility.json is invalid") from exc
