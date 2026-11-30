"""Property 27: simulated records are separable from real records (study task 24.7)."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.tables import SimulatedRecordError as RealReaderRefusal
from annotation_autopsy.ingest.study.tables import read_shared_table
from annotation_autopsy.simulation.generate import RECORD_FIELDS, SimulatedRecordError, generate_group, read_simulated_records, write_group
from tests.support.study_sim import plan


@pytest.fixture(scope="module")
def simulated_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_group(plan(), generate_group(plan(), "development", only_blocks=["C2", "T3"], per_block=1), tmp_path_factory.mktemp("sim"))


def test_the_real_reader_refuses_simulated_records(simulated_folder: Path) -> None:
    with pytest.raises(RealReaderRefusal, match="simulated"):
        read_shared_table(simulated_folder / "records.csv", None)


def test_the_simulated_reader_refuses_real_records(tmp_path: Path) -> None:
    path = tmp_path / "records.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(RECORD_FIELDS)
        writer.writerow(["goemotions", "rater_7", "false", "t1", "1", "joy", "x", "10", "ms", "simulated_duration_ms"])
    with pytest.raises(SimulatedRecordError, match="line 2"):
        read_simulated_records(path)


@pytest.mark.parametrize("cut", ["is_simulated", "worker_id", "dataset_id"])
def test_a_record_with_an_inconsistent_label_set_is_refused(simulated_folder: Path, tmp_path: Path, cut: str) -> None:
    rows = list(csv.DictReader((simulated_folder / "records.csv").open(encoding="utf-8")))
    rows[3][cut] = {"is_simulated": "false", "worker_id": "D-0001", "dataset_id": "pattern_test"}[cut]
    path = tmp_path / "records.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, RECORD_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(SimulatedRecordError, match="line 5"):
        read_simulated_records(path)
