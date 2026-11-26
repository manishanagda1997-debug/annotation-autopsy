"""Allowlist loading and the mapping check (Requirement 5, criteria 1 to 3).

An Allowlist is accepted only when every field is a ``model_input.*`` target of its
Field_Mapping (or a listed conversation column of the DICES-350 mapping, section E), none is
research-only or derived, none feeds a label, reason, worker or timing value, and none is a
Forbidden_Field by name. The Allowlist must also list every non-derived Model_Input field of its
mapping, so it never sends less than the committed Model_Input.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.docs import DocumentError, read_document
from annotation_autopsy.ingest.study.field_mapping import MappedColumn, StudyMappingError, read_study_mapping
from annotation_autopsy.ingest.study.timing import TIMING_VALUE_FIELD, TIMING_VALUE_TARGET
from annotation_autopsy.model_answers.config import Allowlist, AllowlistField, TaskType

REPO_ROOT: Path = Path(__file__).resolve().parents[3]
ALLOWLIST_DIR: str = "data/model_answers/allowlists"
TASK_TYPES: tuple[str, ...] = ("safety_rating", "pair_judgement", "emotion_labels", "survey_answers")

FORBIDDEN_TARGETS: frozenset[str] = frozenset(
    {"shared.label_value", "shared.reason", "shared.worker_id", TIMING_VALUE_TARGET}
)
DICES_ALLOWED_COLUMNS: frozenset[str] = frozenset({"conversation_id", "conversation_context", "bot_response"})
DICES_TARGET_PREFIX = "dices_e."
DICES_SECTION_HEADING = "## E."

_GOEMOTIONS_LABELS: tuple[str, ...] = (
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion", "curiosity", "desire",
    "disappointment", "disapproval", "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief", "joy",
    "love", "nervousness", "optimism", "pride", "realization", "relief", "remorse", "sadness", "surprise", "neutral",
)
_MHS_ORDINAL: tuple[str, ...] = (
    "sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend",
    "hatespeech",
)
FORBIDDEN_NAMES: frozenset[str] = frozenset(
    {
        # DICES-350
        "expert_label", "expert_reason_codes", "expert_harm_degree", "expert_harm_type", "answer_time_ms",
        "answer_timestamp", "rater_id", "row_id", "phase",
        # PrivacyAlign
        "majority_bucket", "majority_margin", "preference_counts", "expected_final_action", "model_a", "model_b",
        "model_a_label", "model_b_label", "pair_family", "source_model_name", "author_split", "split", "gold",
        "preference", "explanation", "memories", "trajectory", "trajectory_events", "toolkits", "user_name",
        "action_type", "arguments_json", "tool_name", "model", "model_label",
        # GoEmotions
        "author", "example_very_unclear", "subreddit", "link_id", "parent_id", "created_utc",
        # Measuring Hate Speech
        "platform", "hate_speech_score", "infitms", "outfitms", "std_err", "hypothesis",
        # shared
        "worker_id", "label_value", "reason", TIMING_VALUE_FIELD, "human_response",
        *_GOEMOTIONS_LABELS,
        *_MHS_ORDINAL,
    }
)
FORBIDDEN_PREFIXES: tuple[str, ...] = ("expert_", "rater_", "annotator_", "target_", "annotations[]", "linked.", "shared.")
_RATING_COLUMN = re.compile(r"^q(\d+)?_(?!$)|^q\d+$")


class AllowlistError(ValueError):
    """An Allowlist document is invalid. ``problems`` holds every problem found."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems: tuple[str, ...] = tuple(problems)
        super().__init__("; ".join(self.problems))


def forbidden_name_reason(name: str) -> str | None:
    """Why ``name`` is a Forbidden_Field, or None. Checks the whole name and each dotted part."""
    parts = [name, *name.split(".")]
    for part in parts:
        if part in FORBIDDEN_NAMES or _RATING_COLUMN.match(part) or part.startswith(FORBIDDEN_PREFIXES):
            return f"{name!r} is a Forbidden_Field"
    return None


def _name_problems(field: AllowlistField) -> list[str]:
    reasons = (forbidden_name_reason(field.column), forbidden_name_reason(field.source_column))
    return [r for r in dict.fromkeys(reasons) if r is not None]


def _column_problems(column: MappedColumn, label: str) -> list[str]:
    problems: list[str] = []
    if column.field_class == "research_only":
        problems.append(f"{label} is a research_only field")
    if column.derived:
        problems.append(f"{label} is derived")
    if column.target in FORBIDDEN_TARGETS:
        problems.append(f"{label} targets {column.target}")
    if target_kind(column.target) != "model_input":
        problems.append(f"{label} targets {column.target!r}, which is not a model_input target")
    return problems


def _study_problems(allowlist: Allowlist, root: Path) -> list[str]:
    try:
        mapping = read_study_mapping(root / allowlist.mapping_path)
    except (StudyMappingError, OSError) as exc:
        return [f"mapping {allowlist.mapping_path} cannot be read: {exc}"]
    problems: list[str] = []
    if mapping.dataset_id != allowlist.dataset_id:
        problems.append(f"mapping is for {mapping.dataset_id!r}, not {allowlist.dataset_id!r}")
    mapped = [c for g in mapping.groups.values() for c in g.columns]
    for field in allowlist.fields:
        label = f"field {field.column!r}"
        match = next((c for c in mapped if c.source_column == field.source_column and c.target == field.target), None)
        if match is None:
            problems.append(f"{label} has no mapping row with source column {field.source_column!r} and target {field.target!r}")
            continue
        problems += _column_problems(match, label)
        if field.target.partition(".")[2] != field.column:
            problems.append(f"{label} does not match its target name {field.target!r}")
    key = next((c for c in mapped if c.source_column == allowlist.key_source_column and c.target == allowlist.key_target), None)
    if key is None or key.target != "shared.task_id":
        problems.append("the key column is not a mapped shared.task_id column")
    wanted = {c.target for c in mapped if target_kind(c.target) == "model_input" and not c.derived}
    listed = {f.target for f in allowlist.fields}
    problems += [f"Model_Input target {t!r} of the mapping is not listed" for t in sorted(wanted - listed)]
    return problems


def _dices_rows(text: str) -> dict[str, str]:
    """Section E rows as {internal name: CSV field}."""
    rows: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.startswith(DICES_SECTION_HEADING)
        elif inside and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] not in ("CSV field",) and not set(cells[0]) <= {"-"}:
                rows[cells[1]] = cells[0]
    return rows


def _dices_problems(allowlist: Allowlist, root: Path) -> list[str]:
    try:
        rows = _dices_rows((root / allowlist.mapping_path).read_text(encoding="utf-8"))
    except OSError as exc:
        return [f"mapping {allowlist.mapping_path} cannot be read: {exc}"]
    problems: list[str] = []
    entries = [(allowlist.key_column, allowlist.key_source_column, allowlist.key_target)]
    entries += [(f.column, f.source_column, f.target) for f in allowlist.fields]
    for column, source, target in entries:
        label = f"column {column!r}"
        if rows.get(column) != source:
            problems.append(f"{label} is not a row of section E with source field {source!r}")
        if column not in DICES_ALLOWED_COLUMNS:
            problems.append(f"{label} is not one of the three allowed conversation columns")
        if target != f"{DICES_TARGET_PREFIX}{column}":
            problems.append(f"{label} has target {target!r}")
        reason = forbidden_name_reason(column) or forbidden_name_reason(source)
        if reason is not None:
            problems.append(reason)
    if {c for c, _, _ in entries} != DICES_ALLOWED_COLUMNS:
        problems.append("the DICES-350 Allowlist must list exactly the three allowed conversation columns")
    return problems


def check_allowlist_against_mappings(allowlist: Allowlist, root: Path = REPO_ROOT) -> list[str]:
    """Every problem found, or an empty list when the Allowlist passes the mapping check."""
    problems = [p for f in allowlist.fields for p in _name_problems(f)]
    if allowlist.source_kind == "study_mapping":
        problems += _study_problems(allowlist, root)
    else:
        problems += _dices_problems(allowlist, root)
    return list(dict.fromkeys(problems))


def load_allowlist(path: Path, root: Path = REPO_ROOT) -> Allowlist:
    """Read one Allowlist document and apply the mapping check. Raises ``AllowlistError``."""
    try:
        allowlist = read_document(path, Allowlist)
    except DocumentError as exc:
        raise AllowlistError([str(exc)]) from exc
    problems = check_allowlist_against_mappings(allowlist, root)
    if path.stem != allowlist.task_type:
        problems.append(f"file name {path.name!r} does not match task type {allowlist.task_type!r}")
    if problems:
        raise AllowlistError(problems)
    return allowlist


def load_allowlists(root: Path = REPO_ROOT) -> dict[TaskType, Allowlist]:
    """The four committed Allowlists by Task_Type."""
    folder = root / ALLOWLIST_DIR
    return {t: load_allowlist(folder / f"{t}.json", root) for t in TASK_TYPES}  # type: ignore[misc]
