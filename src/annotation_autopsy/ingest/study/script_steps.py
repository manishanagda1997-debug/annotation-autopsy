"""Steps shared by ``scripts/load_study.py`` and ``scripts/validate_study.py``.

Both scripts read the same four documents, check the same path lists, pass the same licence and
Pin_File gates and run the same anchor check. They share the exit codes, the ``Stop`` exception and
these steps. Everything specific to one command line (argument parser, ``main``, output) stays in
its script. This module reads no network, writes nothing and imports nothing from ``scripts/``.

Exit codes: 0 ok; 2 an input is missing or invalid; 3 a gate refused (licence, Pin_File, link,
missing ``data/`` or ``data/raw/``); 4 a raw file differs from its pin or changed during a run.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.study.docs import (
    DatasetRecord,
    DocumentError,
    PinFile,
    ScopeDecision,
    ScopeFile,
    read_document,
)
from annotation_autopsy.ingest.study.field_mapping import (
    StudyMapping,
    StudyMappingError,
    read_study_mapping,
)
from annotation_autopsy.ingest.study.licence import LicenceRefused, require_cleared
from annotation_autopsy.ingest.study.paths import StudyPaths, check_dataset_id
from annotation_autopsy.ingest.study.pinning import check_pin_file
from annotation_autopsy.ingest.study.snapshot import (
    Inspector,
    PathProblem,
    UnsafeDestinationError,
    check_path_set,
    ensure_anchor,
)

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_GATE = 3
EXIT_MISMATCH = 4


class Stop(Exception):
    """Stop the run with an exit code and a message."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class Settings:
    dataset_id: str
    root: Path
    pin_file: Path
    mapping: Path


@dataclass(frozen=True)
class Documents:
    record: DatasetRecord
    scope: ScopeDecision
    pin: PinFile
    mapping: StudyMapping
    collect: tuple[ScopeFile, ...]


def build_settings(dataset_id: str, root: Path, pin_file: Path | None, mapping: Path | None) -> Settings:
    """Check the dataset id and fill in the default Pin_File and Field_Mapping paths."""
    try:
        check_dataset_id(dataset_id)
    except ValueError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    folder = StudyPaths(root).study_dir(dataset_id)
    return Settings(
        dataset_id,
        root,
        pin_file if pin_file is not None else folder / "pin_file.json",
        mapping if mapping is not None else folder / "field_mapping.md",
    )


def read_documents(s: Settings) -> Documents:
    """Read the Dataset_Record, Scope_Decision, Pin_File and Field_Mapping (a problem: exit 2)."""
    folder = StudyPaths(s.root).study_dir(s.dataset_id)
    try:
        record = read_document(folder / "dataset_record.json", DatasetRecord)
        scope = read_document(folder / "scope_decision.json", ScopeDecision)
        pin = read_document(s.pin_file, PinFile)
    except DocumentError as exc:
        raise Stop(EXIT_INVALID, str(exc)) from exc
    try:
        mapping = read_study_mapping(s.mapping)
    except StudyMappingError as exc:
        raise Stop(EXIT_INVALID, "Field_Mapping invalid: " + "; ".join(exc.problems)) from exc
    except OSError as exc:
        raise Stop(EXIT_INVALID, f"Field_Mapping cannot be read ({type(exc).__name__})") from exc
    if record.dataset_id != s.dataset_id:
        raise Stop(EXIT_INVALID, f"Dataset_Record names dataset {ascii(record.dataset_id)}, not {ascii(s.dataset_id)}")
    collect = tuple(f for f in scope.files if f.role == "collect")
    if not collect:
        raise Stop(EXIT_INVALID, "the Scope_Decision collects no file")
    return Documents(record, scope, pin, mapping, collect)


def _describe_problem(problem: PathProblem) -> str:
    text = f"path {problem.path}: rule {problem.rule}"
    if problem.segment is not None:
        text += f", segment {problem.segment}"
    if problem.other_path is not None:
        text += f", other path {problem.other_path}"
    return text


def check_paths(docs: Documents) -> None:
    """Refuse unsafe or colliding paths in the collect list and the Pin_File (exit 2)."""
    problems = [("collect list", p) for p in check_path_set([f.path for f in docs.collect])]
    problems += [("Pin_File entries", p) for p in check_path_set([e.path for e in docs.pin.entries])]
    if problems:
        text = "; ".join(f"{where}: {_describe_problem(p)}" for where, p in problems)
        raise Stop(EXIT_INVALID, f"unsafe or colliding paths, nothing loaded or written: {text}")


def check_gates(docs: Documents) -> None:
    """Licence gate, then Pin_File approval and consistency (a refusal: exit 3)."""
    try:
        require_cleared(docs.record, docs.scope, [f.path for f in docs.collect])
    except LicenceRefused as exc:
        raise Stop(EXIT_GATE, f"licence gate refused: {exc}") from exc
    problems = check_pin_file(docs.pin, docs.scope)
    if problems:
        raise Stop(EXIT_GATE, "Pin_File refused, nothing loaded: " + "; ".join(problems))


def check_anchor(root: Path, inspect: Inspector) -> None:
    """Anchor check with creation switched off: a link or a missing ``data/raw/`` refuses (exit 3)."""
    try:
        ensure_anchor(root, False, inspect)
    except UnsafeDestinationError as exc:
        raise Stop(EXIT_GATE, str(exc)) from exc
