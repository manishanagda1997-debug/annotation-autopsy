"""Task_Sample identity keys (task 17.9; R6.14, R22.3).

A sample of a dataset whose load uses Derived_Task_IDs names the Revision and the task ID basis, and a HelpSteer3
sample carries the released-subset label. Every other dataset's sample file gets no new key, so its bytes stay the
same. No real data and no network.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.evidence import HELPSTEER3_LABEL
from annotation_autopsy.ingest.study.generation import GenerationError, check_sample_revision, judgement_rows, sample_identity
from annotation_autopsy.ingest.study.sampling import Table

REVISION = "f" * 40


def _processed(tmp_path: Path, **extra: object) -> Path:
    folder = tmp_path / "processed"
    folder.mkdir(parents=True)
    document = {"dataset_id": "synthetic", "revision": {"kind": "commit", "value": REVISION}, **extra}
    (folder / "load_checks.json").write_text(json.dumps(document), encoding="utf-8")
    return folder


def test_a_source_id_dataset_without_a_label_gets_no_key(tmp_path: Path) -> None:
    assert sample_identity(_processed(tmp_path), "judgmentbench") == {}
    assert sample_identity(_processed(tmp_path / "b"), "privacyalign") == {}


def test_derived_task_ids_add_the_revision_and_the_basis(tmp_path: Path) -> None:
    folder = _processed(tmp_path, task_id_basis={"preference": "record_position"})
    assert sample_identity(folder, "helpsteer3") == {
        "label": HELPSTEER3_LABEL, "revision": REVISION, "task_id_basis": {"preference": "record_position"},
    }


def test_the_helpsteer3_label_is_added_even_without_a_basis(tmp_path: Path) -> None:
    assert sample_identity(_processed(tmp_path), "helpsteer3") == {"label": HELPSTEER3_LABEL}


def test_derived_task_ids_without_a_revision_are_refused(tmp_path: Path) -> None:
    folder = tmp_path / "processed"
    folder.mkdir()
    (folder / "load_checks.json").write_text(json.dumps({"task_id_basis": {"g": "record_position"}}), encoding="utf-8")
    with pytest.raises(GenerationError, match="no Revision"):
        sample_identity(folder, "helpsteer3")


def test_a_sample_of_another_revision_is_refused() -> None:
    check_sample_revision({"revision": REVISION}, REVISION)
    check_sample_revision({}, REVISION)  # a sample with source task IDs names no Revision
    with pytest.raises(GenerationError, match="names Revision"):
        check_sample_revision({"revision": "e" * 40}, REVISION)


def test_judgement_rows_counts_every_row_of_the_selected_tasks() -> None:
    table = Table(("task_id", "worker_id"), (("a", "w1"), ("a", "w2"), ("b", "w1"), ("c", "w3"), (None, "w4")))
    assert judgement_rows(table, {"a", "c"}) == 3
    assert judgement_rows(table, set()) == 0
    assert judgement_rows(Table(("worker_id",), (("w1",),)), {"a"}) == 0
