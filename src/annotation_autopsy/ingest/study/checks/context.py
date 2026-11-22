"""Input of a study-dataset check run and the check specification (design C7).

``StudyCheckContext`` holds paths and parsed documents only. It never holds a Research_Only_File
path: research consistency is read from ``load_checks.json``, which the loader wrote.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision
from annotation_autopsy.ingest.study.field_mapping import StudyMapping


@dataclass(frozen=True)
class StudyCheckContext:
    dataset_id: str
    record: DatasetRecord
    scope: ScopeDecision
    pin: PinFile
    mapping: StudyMapping
    raw_base: Path
    """Folder that holds the Raw_Files under their canonical paths (``pinning.raw_root``)."""
    processed_dir: Path
    """Folder with the loader outputs (``data/processed/<dataset_id>/``)."""
    cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
    """Per-run cache of tables read from ``processed_dir``. Not part of the context identity."""


@dataclass(frozen=True)
class StudyCheckSpec:
    names: tuple[str, ...]
    requirements: tuple[str, ...]
    run: Callable[[StudyCheckContext], list[StudyCheckResult]]
