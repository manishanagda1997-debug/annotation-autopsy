"""Dataset licence check (Requirement 3, criterion 3).

A confirmed licence is necessary for sending dataset text and is not sufficient: the owner's
per-combination approval is a separate check. For a study dataset, every Licence_Entry of the
committed Dataset_Record must be a complete confirmed entry. DICES-350 has no Study_Dataset
record, so its licence is the constant recorded in ``NOTICE``.
"""

from __future__ import annotations

from pathlib import Path

from annotation_autopsy.ingest.study.docs import DatasetRecord, DocumentError, read_document
from annotation_autopsy.ingest.study.licence import is_complete_confirmed
from annotation_autopsy.model_answers.allowlist import REPO_ROOT

DICES350_DATASET_ID = "dices350"
DICES350_LICENCE = "CC BY 4.0"
STUDY_DATASET_IDS: tuple[str, ...] = ("goemotions", "measuring_hate_speech", "privacyalign")
DATASET_RECORD_PATH = "data/study_datasets/{dataset_id}/dataset_record.json"


class LicenceNotConfirmed(Exception):
    """The licence of a dataset is not confirmed. The text names the dataset and the entries."""


def check_dataset_licence(dataset_id: str, root: Path = REPO_ROOT) -> str:
    """Return a short licence text, or raise ``LicenceNotConfirmed``. Writes nothing."""
    if dataset_id == DICES350_DATASET_ID:
        return DICES350_LICENCE
    if dataset_id not in STUDY_DATASET_IDS:
        raise LicenceNotConfirmed(f"dataset {dataset_id!r} is not a Stage 4 dataset")
    path = root / DATASET_RECORD_PATH.format(dataset_id=dataset_id)
    try:
        record: DatasetRecord = read_document(path, DatasetRecord)
    except DocumentError as exc:
        raise LicenceNotConfirmed(f"dataset {dataset_id!r}: the Dataset_Record cannot be read: {exc}") from exc
    bad = [e.entry_id for e in record.licence_entries if not is_complete_confirmed(e)]
    if bad:
        raise LicenceNotConfirmed(f"dataset {dataset_id!r}: licence entries not confirmed: {', '.join(bad)}")
    return ", ".join(e.licence_id for e in record.licence_entries)
