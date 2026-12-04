"""Read approved MobileJudgeBench trajectory text and accessibility members."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.study.archives import ArchiveReadError, open_archive, read_permitted
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile
from annotation_autopsy.ingest.study.field_mapping import ModelInputDeclaration, StudyMapping
from annotation_autopsy.ingest.study.model_input import model_input_fields

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_JSON_PATH_TOKEN = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[\*\]")
_MAX_MEMBER_BYTES = 8 * 1024 * 1024
_MISSING = object()


class MobileJudgeBenchLoadError(ValueError):
    """A sampled archive does not match its approved metadata."""


class ArchiveMismatchError(MobileJudgeBenchLoadError):
    """An approved archive is present but differs from its recorded size or SHA-256."""


@dataclass(frozen=True)
class TrajectoryArchive:
    path: Path
    trajectory_ids: tuple[str, ...]
    size: int
    sha256: str


SHORTFALL_NOT_IN_ARCHIVE = "not_in_archive"
SHORTFALL_ARCHIVE_UNREADABLE = "archive_unreadable"
SHORTFALL_MEMBER_MISSING = "member_missing"
SHORTFALL_MEMBER_NOT_JSON_OBJECT = "member_not_json_object"
SHORTFALL_MEMBER_ID_MISMATCH = "member_id_mismatch"
SHORTFALL_MODEL_INPUT_INCOMPLETE = "model_input_incomplete"
SHORTFALL_REASONS: tuple[str, ...] = (
    SHORTFALL_NOT_IN_ARCHIVE,
    SHORTFALL_ARCHIVE_UNREADABLE,
    SHORTFALL_MEMBER_MISSING,
    SHORTFALL_MEMBER_NOT_JSON_OBJECT,
    SHORTFALL_MEMBER_ID_MISMATCH,
    SHORTFALL_MODEL_INPUT_INCOMPLETE,
)
ARCHIVE_READ_KEY = "mobilejudgebench_archive_read"
"""Top-level key of ``load_checks.json`` that holds the shortfall IDs with their reasons (working file only)."""
COUNT_EXPECTED = "mobilejudgebench.permitted_members.expected"
COUNT_OPENED = "mobilejudgebench.permitted_members.opened"
COUNT_LOADED = "mobilejudgebench.trajectories_loaded"
COUNT_SHORTFALLS = "mobilejudgebench.trajectory_shortfalls"
COUNT_IMAGE_FIELDS = "mobilejudgebench.model_input_image_fields"
COUNT_REASON_PREFIX = "mobilejudgebench.shortfall_reason."
_IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif", "svg", "avif", "ico", "jfif")
_IMAGE_PATH = re.compile(r"^[^\s]*\.(?:" + "|".join(_IMAGE_EXTENSIONS) + r")$", re.IGNORECASE)


@dataclass(frozen=True)
class MobileJudgeBenchLoadResult:
    trajectory_ids: tuple[str, ...]
    model_inputs: tuple[tuple[str, Mapping[str, object]], ...]
    expected_members: int
    opened_members: int
    shortfall_ids: tuple[str, ...]
    shortfall_reasons: tuple[tuple[str, str], ...] = ()
    """``(trajectory ID, reason category)`` for every shortfall, sorted by ID. The first reason found is kept."""


def _valid_trajectory_id(value: str) -> bool:
    parts = value.split("/")
    return (
        not value.startswith("/")
        and "\\" not in value
        and len(parts) == 3
        and all(part not in {"", ".", ".."} for part in parts)
    )


def _fingerprint(archive: TrajectoryArchive) -> None:
    if type(archive.size) is not int or archive.size < 0 or not _SHA256.fullmatch(archive.sha256):
        raise MobileJudgeBenchLoadError("archive metadata has an invalid size or SHA-256")
    try:
        size = archive.path.stat().st_size
    except OSError as exc:
        raise MobileJudgeBenchLoadError("an approved archive is missing or unreadable") from exc
    digest = hashlib.sha256()
    try:
        with archive.path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    except OSError as exc:
        raise MobileJudgeBenchLoadError("an approved archive is missing or unreadable") from exc
    if size != archive.size or digest.hexdigest() != archive.sha256:
        raise ArchiveMismatchError("an approved archive differs from its recorded size or SHA-256")


def _object(data: bytes) -> dict[str, object] | None:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


class _ModelInputShortfall(Exception):
    """A declared, required field is absent or has the wrong shape."""


def _json_path_parts(path: str) -> tuple[str, ...]:
    if not path.startswith("$"):
        raise _ModelInputShortfall
    parts: list[str] = []
    position = 1
    for match in _JSON_PATH_TOKEN.finditer(path, 1):
        if match.start() != position:
            raise _ModelInputShortfall
        parts.append(match.group(1) if match.group(1) is not None else "*")
        position = match.end()
    if position != len(path) or not parts:
        raise _ModelInputShortfall
    return tuple(parts)


def _at_path(value: object, parts: Sequence[str]) -> object:
    current = value
    for part in parts:
        if part == "*" or not isinstance(current, dict) or part not in current:
            return _MISSING
        current = current[part]
    return current


def _aligned_values(
    document: Mapping[str, object], declaration: ModelInputDeclaration
) -> list[dict[str, object]]:
    if declaration.alignment_path is None:
        raise _ModelInputShortfall
    value_parts = _json_path_parts(declaration.json_path)
    index_parts = _json_path_parts(declaration.alignment_path)
    if (
        len(value_parts) < 3
        or value_parts[-2] != "*"
        or index_parts[-2] != "*"
        or value_parts[:-2] != index_parts[:-2]
    ):
        raise _ModelInputShortfall
    steps = _at_path(document, value_parts[:-2])
    if not isinstance(steps, list):
        raise _ModelInputShortfall
    value_key = value_parts[-1]
    index_key = index_parts[-1]
    aligned: list[dict[str, object]] = []
    for step in steps:
        if not isinstance(step, dict):
            raise _ModelInputShortfall
        original_index = step.get(index_key, _MISSING)
        field_value = step.get(value_key, _MISSING)
        if original_index is _MISSING or original_index is None or field_value is _MISSING or field_value is None:
            raise _ModelInputShortfall
        if type(original_index) not in {int, str}:
            raise _ModelInputShortfall
        if declaration.expected_type == "ordered_action_objects":
            if not isinstance(field_value, dict):
                raise _ModelInputShortfall
            field_value = {key: item for key, item in field_value.items() if item is not None}
            if not field_value:
                raise _ModelInputShortfall
        elif declaration.expected_type == "ordered_non_empty_strings":
            if type(field_value) is not str or not field_value:
                raise _ModelInputShortfall
        else:
            raise _ModelInputShortfall
        aligned.append({index_key: original_index, value_key: field_value})
    return aligned


def _model_input_value(
    document: Mapping[str, object], declaration: ModelInputDeclaration
) -> object:
    parts = _json_path_parts(declaration.json_path)
    if "*" in parts:
        return _aligned_values(document, declaration)
    value = _at_path(document, parts)
    if value is _MISSING:
        if declaration.required:
            raise _ModelInputShortfall
        return None
    if declaration.expected_type == "non_empty_string":
        if type(value) is not str or not value:
            raise _ModelInputShortfall
        return value
    if declaration.expected_type == "ordered_screen_lists_or_null":
        if value is None:
            return None
        if not isinstance(value, list):
            raise _ModelInputShortfall
        for screen in value:
            if screen is None:
                continue
            if not isinstance(screen, list) or any(not isinstance(element, dict) for element in screen):
                raise _ModelInputShortfall
        return value
    raise _ModelInputShortfall


def _build_model_input(
    trajectory: Mapping[str, object],
    elements: Mapping[str, object],
    declarations: Sequence[ModelInputDeclaration],
) -> Mapping[str, object]:
    sources = {"trajectory.json": trajectory, "ui_elements.json": elements}
    result: dict[str, object] = {}
    for declaration in declarations:
        source = sources.get(declaration.source_member)
        if source is None:
            raise _ModelInputShortfall
        result[declaration.field] = _model_input_value(source, declaration)
    return result


def _validated_sample(
    sampled_ids: Sequence[str], mapping: StudyMapping
) -> tuple[tuple[str, ...], set[str]]:
    if not sampled_ids or len(sampled_ids) != len(set(sampled_ids)):
        raise MobileJudgeBenchLoadError("sampled trajectory IDs are empty or duplicated")
    declared_fields = model_input_fields(mapping)
    if not mapping.model_input_declarations or not declared_fields:
        raise MobileJudgeBenchLoadError("Field_Mapping has no declared archive-member Model_Input fields")
    if set(declared_fields) != {item.field for item in mapping.model_input_declarations}:
        raise MobileJudgeBenchLoadError("Field_Mapping mixes archive-member declarations and column targets")
    if any(not _valid_trajectory_id(item_id) for item_id in sampled_ids):
        raise MobileJudgeBenchLoadError("a sampled trajectory ID has an invalid path shape")
    return declared_fields, set(sampled_ids)


def _assign_archives(
    archives: Sequence[TrajectoryArchive], sample_set: set[str]
) -> dict[str, TrajectoryArchive]:
    assigned: dict[str, TrajectoryArchive] = {}
    for archive in archives:
        if len(archive.trajectory_ids) != len(set(archive.trajectory_ids)):
            raise MobileJudgeBenchLoadError("an archive repeats a trajectory ID")
        for trajectory_id in set(archive.trajectory_ids) & sample_set:
            if trajectory_id in assigned:
                raise MobileJudgeBenchLoadError("a sampled trajectory appears in more than one archive")
            assigned[trajectory_id] = archive
    return assigned


def _group_archives(
    assigned: Mapping[str, TrajectoryArchive]
) -> dict[TrajectoryArchive, list[str]]:
    grouped: dict[TrajectoryArchive, list[str]] = {}
    for trajectory_id, archive in assigned.items():
        grouped.setdefault(archive, []).append(trajectory_id)
    return grouped


def _read_sampled_members(
    archive: TrajectoryArchive,
    trajectory_ids: Sequence[str],
    members_by_id: dict[str, dict[str, dict[str, object]]],
) -> tuple[int, dict[str, str]]:
    _fingerprint(archive)
    permitted = {
        f"trajectories/{trajectory_id}/{name}": trajectory_id
        for trajectory_id in trajectory_ids
        for name in ("trajectory.json", "ui_elements.json")
    }
    opened = 0
    shortfalls: dict[str, str] = {}
    try:
        handle = open_archive(archive.path, "tar")
        for member_name, content in read_permitted(handle, permitted, _MAX_MEMBER_BYTES):
            opened += 1
            trajectory_id = permitted[member_name]
            parsed = _object(content)
            expected_name = member_name.rsplit("/", 1)[-1]
            if parsed is None:
                shortfalls.setdefault(trajectory_id, SHORTFALL_MEMBER_NOT_JSON_OBJECT)
                continue
            if parsed.get("trajectory_id") != trajectory_id:
                shortfalls.setdefault(trajectory_id, SHORTFALL_MEMBER_ID_MISMATCH)
                continue
            members_by_id.setdefault(trajectory_id, {})[expected_name] = parsed
    except ArchiveReadError:
        for trajectory_id in trajectory_ids:
            shortfalls.setdefault(trajectory_id, SHORTFALL_ARCHIVE_UNREADABLE)
    return opened, shortfalls


def _build_result_items(
    sample_set: set[str],
    members_by_id: Mapping[str, Mapping[str, Mapping[str, object]]],
    shortfalls: dict[str, str],
    mapping: StudyMapping,
    declared_fields: tuple[str, ...],
) -> tuple[list[str], list[tuple[str, Mapping[str, object]]]]:
    complete_ids: list[str] = []
    model_inputs: list[tuple[str, Mapping[str, object]]] = []
    for trajectory_id in sorted(sample_set):
        if trajectory_id in shortfalls:
            continue
        docs = members_by_id.get(trajectory_id, {})
        trajectory = docs.get("trajectory.json")
        elements = docs.get("ui_elements.json")
        if trajectory is None or elements is None:
            shortfalls[trajectory_id] = SHORTFALL_MEMBER_MISSING
            continue
        try:
            model_input = _build_model_input(trajectory, elements, mapping.model_input_declarations)
        except _ModelInputShortfall:
            shortfalls[trajectory_id] = SHORTFALL_MODEL_INPUT_INCOMPLETE
            continue
        if tuple(model_input) != declared_fields:
            raise MobileJudgeBenchLoadError("Model_Input field order differs from Field_Mapping")
        complete_ids.append(trajectory_id)
        model_inputs.append((trajectory_id, model_input))
    return complete_ids, model_inputs


def load_sampled_trajectories(
    archives: Sequence[TrajectoryArchive],
    sampled_ids: Sequence[str],
    mapping: StudyMapping,
) -> MobileJudgeBenchLoadResult:
    """Read permitted members and build Model_Input fields from their mapping declarations."""
    declared_fields, sample_set = _validated_sample(sampled_ids, mapping)
    assigned = _assign_archives(archives, sample_set)
    paths_by_archive = _group_archives(assigned)
    members_by_id: dict[str, dict[str, dict[str, object]]] = {}
    shortfalls: dict[str, str] = {item: SHORTFALL_NOT_IN_ARCHIVE for item in sample_set - assigned.keys()}
    opened = 0
    for archive, trajectory_ids in paths_by_archive.items():
        opened_here, shortfalls_here = _read_sampled_members(archive, trajectory_ids, members_by_id)
        opened += opened_here
        for trajectory_id, reason in shortfalls_here.items():
            shortfalls.setdefault(trajectory_id, reason)
    complete_ids, model_inputs = _build_result_items(
        sample_set, members_by_id, shortfalls, mapping, declared_fields
    )

    return MobileJudgeBenchLoadResult(
        trajectory_ids=tuple(complete_ids),
        model_inputs=tuple(model_inputs),
        expected_members=2 * len(sampled_ids),
        opened_members=opened,
        shortfall_ids=tuple(sorted(shortfalls)),
        shortfall_reasons=tuple(sorted(shortfalls.items())),
    )


def _holds_image_reference(value: object) -> bool:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return True
    if isinstance(value, str):
        lowered = value.lower()
        return "data:image/" in lowered or "screenshots/" in lowered or _IMAGE_PATH.match(value) is not None
    if isinstance(value, Mapping):
        return any(_holds_image_reference(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_holds_image_reference(item) for item in value)
    return False


def count_image_fields(model_inputs: Sequence[tuple[str, Mapping[str, object]]]) -> int:
    """Number of Model_Input field names whose value, in any trajectory, holds an image reference.

    An image reference is raw bytes, a ``data:image/`` text, a ``screenshots/`` path, or a text with no
    whitespace that ends in an image file extension. This is a text scan: it cannot find image data written
    in another form, and an on-screen file name such as ``photo.png`` in an element text also counts.
    """
    flagged = {
        field
        for _trajectory_id, model_input in model_inputs
        for field, value in model_input.items()
        if _holds_image_reference(value)
    }
    return len(flagged)


def sampled_archives(
    pin: PinFile, record: DatasetRecord, sampled_ids: Sequence[str], raw_base: Path
) -> list[TrajectoryArchive]:
    """The approved archives of the sample: path, size and SHA-256 from the Pin_File, IDs from the Dataset_Record.

    Raises ``MobileJudgeBenchLoadError`` before any archive is opened when the record and the pin disagree
    on an archive, an archive has no pin entry, or the record's IDs differ from the sampled IDs.
    """
    records = record.sampled_screenshot_archives
    if not records:
        raise MobileJudgeBenchLoadError("the Dataset_Record lists no sampled Screenshot_Archive")
    entries = {entry.path: entry for entry in pin.entries}
    archives: list[TrajectoryArchive] = []
    recorded_ids: list[str] = []
    for item in records:
        entry = entries.get(item.name)
        if entry is None:
            raise MobileJudgeBenchLoadError(f"sampled archive {item.name} has no Pin_File entry")
        if item.size != entry.size or item.published_sha256 != entry.sha256:
            raise MobileJudgeBenchLoadError(
                f"sampled archive {item.name}: Dataset_Record size or SHA-256 differs from the Pin_File"
            )
        recorded_ids.extend(item.sampled_trajectory_ids)
        path = raw_base.joinpath(*entry.path.split("/"))
        archives.append(TrajectoryArchive(path, tuple(item.sampled_trajectory_ids), entry.size, entry.sha256))
    if len(recorded_ids) != len(set(recorded_ids)) or set(recorded_ids) != set(sampled_ids):
        raise MobileJudgeBenchLoadError("the Dataset_Record archive IDs differ from the sampled trajectory IDs")
    return archives


def archive_read_counts(result: MobileJudgeBenchLoadResult, image_fields: int) -> dict[str, int]:
    """The archive-read counts written into ``load_checks.json`` (counts only, no IDs or text)."""
    counts = {
        COUNT_EXPECTED: result.expected_members,
        COUNT_OPENED: result.opened_members,
        COUNT_LOADED: len(result.trajectory_ids),
        COUNT_SHORTFALLS: len(result.shortfall_ids),
        COUNT_IMAGE_FIELDS: image_fields,
    }
    for reason in SHORTFALL_REASONS:
        counts[COUNT_REASON_PREFIX + reason] = sum(1 for _id, code in result.shortfall_reasons if code == reason)
    return counts


def archive_read_section(result: MobileJudgeBenchLoadResult) -> dict[str, object]:
    """Shortfall IDs with their reason categories, for the gitignored working ``load_checks.json`` only."""
    return {"shortfalls": [{"trajectory_id": item, "reason": reason} for item, reason in result.shortfall_reasons]}
