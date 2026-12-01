"""Group generation, writers, readers and the retry table (study task 24.5; plan sections 3, 12, 16, 18)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from annotation_autopsy.simulation import generate as gen
from annotation_autopsy.simulation.context import GenerationError
from annotation_autopsy.simulation.generate import (
    GENERATED_ROOT,
    RECORD_FIELDS,
    SimulatedRecordError,
    generate_group,
    generate_worker,
    ground_truth_rows,
    public_ids,
    read_simulated_records,
    render_retry_table,
    slot_keys,
    write_group,
)
from tests.support.study_sim import full_group, plan


def test_the_roster_and_public_ids() -> None:
    keys = slot_keys(plan())
    assert len(keys) == 264 and len({k for k, _ in keys}) == 264
    dev, ev = public_ids(plan(), "development"), public_ids(plan(), "evaluation")
    assert sorted(dev.values()) == [f"SIM-D-{i:04d}" for i in range(1, 265)]
    assert sorted(ev.values()) == [f"SIM-E-{i:04d}" for i in range(1, 265)]
    activity = {k for k, b in keys if b in gen.ACTIVITY_BLOCKS}
    assert len(activity) == 80 and all(int(dev[k][-4:]) > 184 for k in activity)


def test_no_worker_is_in_both_groups_and_the_groups_differ() -> None:
    dev, ev = full_group("development"), full_group("evaluation")
    assert not {w.worker_id for w in dev.workers} & {w.worker_id for w in ev.workers}
    assert plan().seed("development") != plan().seed("evaluation")
    by_slot = {w.slot_key: w for w in ev.workers}
    differ = sum(1 for w in dev.workers if [t.duration_ms for t in w.data.tasks] != [t.duration_ms for t in by_slot[w.slot_key].data.tasks])
    assert differ == 264


def test_full_groups_have_the_planned_size() -> None:
    for group in ("development", "evaluation"):
        workers = full_group(group).workers
        assert len(workers) == 264
        assert sum(len(w.data.tasks) for w in workers) == 10_460
        assert sum(1 for w in workers if len(w.data.tasks) == 15) == 4


def test_output_only_in_the_simulated_folder_and_files_read_back(tmp_path: Path) -> None:
    group = generate_group(plan(), "development", per_block=1)
    folder = write_group(plan(), group, tmp_path)
    assert folder == tmp_path / GENERATED_ROOT / "development"
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()) == sorted(
        f"data/simulated/generated/development/{name}" for name in ("records.csv", "ground_truth.csv", "activity_events.csv", "activity_capture_status.csv")
    )
    rows = read_simulated_records(folder / "records.csv")
    assert {r["dataset_id"] for r in rows} == {"simulated_pattern_test"} and {r["is_simulated"] for r in rows} == {"true"}
    meanings = {r["timing_meaning"] for r in rows}
    assert meanings == {"simulated_duration_ms", "simulated_submission_gap_ms"}
    truth = list(csv.DictReader((folder / "ground_truth.csv").open(encoding="utf-8")))
    assert all("slot_key" in json.loads(r["params_json"]) for r in truth)
    assert "signals" not in rows[0] and "pattern_id" not in rows[0]


def _rewrite(path: Path, change: dict[str, str]) -> None:
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    rows[0].update(change)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, RECORD_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize("change", [{"is_simulated": "false"}, {"worker_id": "W0001"}, {"dataset_id": "dices350"}, {"timing_meaning": "elapsed"}, {"timing_unit": "s"}])
def test_the_simulated_reader_refuses_an_unlabelled_record(tmp_path: Path, change: dict[str, str]) -> None:
    folder = write_group(plan(), generate_group(plan(), "development", only_blocks=["C2"], per_block=1), tmp_path)
    _rewrite(folder / "records.csv", change)
    with pytest.raises(SimulatedRecordError):
        read_simulated_records(folder / "records.csv")


def test_the_simulated_reader_refuses_other_columns(tmp_path: Path) -> None:
    path = tmp_path / "records.csv"
    path.write_text("worker_id,label\nSIM-D-0001,x\n", encoding="utf-8")
    with pytest.raises(SimulatedRecordError):
        read_simulated_records(path)


def test_an_unknown_group_is_refused() -> None:
    with pytest.raises(GenerationError):
        generate_group(plan(), "practice")


def test_retry_table_in_report(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}
    real = gen.met_definitions

    def flaky(data, common):
        calls["n"] += 1
        met = real(data, common)
        return met + ("T1",) if calls["n"] == 1 else met

    monkeypatch.setattr(gen, "met_definitions", flaky)
    group = generate_group(plan(), "development", only_blocks=["C2", "T3"], per_block=2)
    table = render_retry_table(plan(), ground_truth_rows(group, plan()))
    lines = table.splitlines()
    assert lines[0].startswith("block | workers | with retry | total | max | timing")
    assert len([line for line in lines if line.count(" | ") == 8]) == 48
    assert "C2 | 2 | 1 | 1 | 1 | 1 | 0 | 0 | 0" in lines or "T3 | 2 | 1 | 1 | 1 | 1 | 0 | 0 | 0" in lines
    assert "W1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0" in lines
    assert any(line.endswith("timing 1, label 0, writing 0, activity 0") for line in lines)


def test_the_retry_cap_stops_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gen, "met_definitions", lambda data, common: ("T1",))
    with pytest.raises(GenerationError, match="retries"):
        generate_worker(plan(), "development", "C2-01", "C2", "SIM-D-0001")


def test_a_worker_with_no_retry_reports_zeros() -> None:
    w = generate_worker(plan(), "development", "C2-01", "C2", "SIM-D-0001")
    assert w.retries == {"timing": 0, "label": 0, "writing": 0, "activity": 0}


def test_write_group_refuses_the_evaluation_group_before_the_freeze(tmp_path: Path) -> None:
    from annotation_autopsy.simulation.generate import BeforeFreezeError

    group = generate_group(plan(), "evaluation", only_blocks=["C2"], per_block=1)
    with pytest.raises(BeforeFreezeError, match="freeze"):
        write_group(plan(), group, tmp_path)
    assert not (tmp_path / "data").exists()
    from tests.support.study_freeze import frozen_root

    assert (write_group(plan(), group, frozen_root(tmp_path)) / "records.csv").is_file()


def test_group_bytes_equals_what_write_group_writes(tmp_path: Path) -> None:
    from annotation_autopsy.simulation.generate import group_bytes

    group = generate_group(plan(), "development", per_block=1)
    folder = write_group(plan(), group, tmp_path)
    assert group_bytes(plan(), group) == {p.name: p.read_bytes() for p in sorted(folder.iterdir())}
    assert sorted(group_bytes(plan(), group)) == ["activity_capture_status.csv", "activity_events.csv", "ground_truth.csv", "records.csv"]
