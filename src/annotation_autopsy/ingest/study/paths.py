"""Path layout of the study datasets (standard library only, no file access).

Every study-dataset path is built through ``StudyPaths(root)`` so that tests can run in
a temporary root. Generated sample, count and split files live in version folders named
after their governing plan version. The DICES split and cohort files are not versioned and
stay directly in ``data/cohorts/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

HASH_RECORD_NAME: str = "hash_record.json"
SPLIT_GENERATION_RECORD_NAME: str = "split_generation_record.json"
SAMPLE_GENERATION_RECORD_NAME: str = "sample_generation_record.json"
RECORD_FILE_NAMES: tuple[str, ...] = (
    HASH_RECORD_NAME,
    SPLIT_GENERATION_RECORD_NAME,
    SAMPLE_GENERATION_RECORD_NAME,
)

PLAN_VERSION_PREFIXES: tuple[str, ...] = ("sampling-", "split-")
_PLAN_VERSION_RE = re.compile(r"^(sampling|split)-[A-Za-z0-9][A-Za-z0-9._-]*$")
_DATASET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def check_plan_version(plan_version: str) -> str:
    """Return ``plan_version`` if it starts with ``sampling-`` or ``split-``, else raise."""
    if not _PLAN_VERSION_RE.match(plan_version) or ".." in plan_version:
        raise ValueError(
            f"plan version {plan_version!r} must start with 'sampling-' or 'split-' "
            "and contain only letters, digits, '.', '_' and '-'"
        )
    return plan_version


def check_dataset_id(dataset_id: str) -> str:
    """Return ``dataset_id`` if it is a safe single folder name, else raise."""
    if not _DATASET_ID_RE.match(dataset_id) or ".." in dataset_id:
        raise ValueError(f"dataset id {dataset_id!r} is not a valid folder name")
    return dataset_id


@dataclass(frozen=True)
class StudyPaths:
    """Path builder for one repository root (or a temporary test root)."""

    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def dices_cohorts_dir(self) -> Path:
        """Folder of the unversioned DICES cohort and split files."""
        return self.data / "cohorts"

    def raw_dir(self, dataset_id: str) -> Path:
        return self.data / "raw" / check_dataset_id(dataset_id)

    def study_dir(self, dataset_id: str) -> Path:
        return self.data / "study_datasets" / check_dataset_id(dataset_id)

    def plan_version_folder(self, dataset_id: str, plan_version: str) -> Path:
        """``data/study_datasets/<id>/plans/<plan_version>/`` (plan and generation records)."""
        return self.study_dir(dataset_id) / "plans" / check_plan_version(plan_version)

    def samples_version_folder(self, dataset_id: str, plan_version: str) -> Path:
        return self._version_folder("samples", dataset_id, plan_version)

    def cohorts_version_folder(self, dataset_id: str, plan_version: str) -> Path:
        return self._version_folder("cohorts", dataset_id, plan_version)

    def processed_version_folder(self, dataset_id: str, plan_version: str) -> Path:
        return self._version_folder("processed", dataset_id, plan_version)

    def generation_record_path(self, dataset_id: str, plan_version: str, record_name: str) -> Path:
        """Path of one of the three generation records in the Plan_Version_Folder."""
        if record_name not in RECORD_FILE_NAMES:
            raise ValueError(f"{record_name!r} is not a generation record file name")
        return self.plan_version_folder(dataset_id, plan_version) / record_name

    def _version_folder(self, area: str, dataset_id: str, plan_version: str) -> Path:
        return self.data / area / check_dataset_id(dataset_id) / check_plan_version(plan_version)
