"""Real-dataset adapters, the data check and the Applicability_Record (pattern-analysis Requirement 6; task 5.9)."""
from __future__ import annotations

import csv
import json
import re
import shutil
from pathlib import Path

import pytest

import detect_patterns
from annotation_autopsy.patterns import real_data as rd
from annotation_autopsy.simulation.patterns import ACTIVITY_IDS, DEFINITION_IDS
from tests.support.study_sim import ROOT

# The committed freeze and evaluation files of the project. These development-time tests start from the state
# before the freeze, so the copied folder leaves them out.
FROZEN_STATE = ("freeze_record.json", "evaluation_record.jsonl", "predictions_evaluation.csv")

SHARED = ["dataset_id", "worker_id", "task_id", "label_value", "timing_value", "timing_unit", "human_response", "original_record_id", "original_field_names"]


def _csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _split(path: Path, development: list[str], evaluation: list[str], flat: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    groups = {"development": development, "evaluation": evaluation} if flat else {"low": {"development": development, "evaluation": evaluation}}
    path.write_text(json.dumps({"groups": groups}), encoding="utf-8")


def _dices(root: Path) -> None:
    rows = []
    for rater, start in (("r1", 1_000_000), ("r2", 2_000_000), ("x9", 3_000_000)):
        for i in range(16):
            rows.append([rater, f"c{i:02d}", 60_000 + i, start + 100 * (15 - i), "No" if i % 4 else "Yes"])
    _csv(root / "data/processed/dices350_operational.csv", ["rater_id", "conversation_id", "answer_time_ms", "answer_timestamp", "q_overall"], rows)
    _split(root / "data/cohorts/dices350_worker_split.json", ["r1", "r2"], ["x9"], flat=True)
    (root / "data/cohorts/dices350_cohorts.json").write_text(json.dumps({"cohorts": {"retained_104": ["r1", "x9"], "removed_19": ["r2"]}}), encoding="utf-8")


def _judgmentbench(root: Path) -> None:
    folder = root / "data/processed/judgmentbench"
    shared, rubric, comparative = [], [], []
    for worker in ("a1", "a2", "a3"):
        for i in range(10):
            rid = f"rub#{worker}{i}"
            shared.append(["judgmentbench", worker, f"t{i % 4}", str(i % 3), "12.5", "s", "", rid, json.dumps({"label_value": "rubric_total_points"})])
            rubric.append([rid, str(10 - i)])
            cid = f"cmp#{worker}{i}"
            shared.append(["judgmentbench", worker, f"t{i % 4}", "A", "30", "s", "", cid, json.dumps({"label_value": "preferred_option"})])
            comparative.append([cid, str(i)])
    _csv(folder / "shared_table.csv", SHARED, shared)
    _csv(folder / "linked_human_rubric.csv", ["original_record_id", "annotation_order"], rubric)
    _csv(folder / "linked_human_comparative.csv", ["original_record_id", "annotation_order"], comparative)
    _split(folder / "split-v1/worker_split.json", ["a1", "a2"], ["a3"])


def _label_dataset(root: Path, dataset: str, linked: str, label_header: list[str], value: list[str]) -> None:
    folder = root / "data/processed" / dataset
    shared = [[dataset, f"w{w}", f"t{t}", "", "", "", "", f"f#{w}{t}", "{}"] for w in range(3) for t in range(16)]
    _csv(folder / "shared_table.csv", SHARED, shared)
    _csv(folder / linked, ["dataset_id", "original_record_id", *label_header], [[dataset, f"f#{w}{t}", *value] for w in range(3) for t in range(16)])
    _split(folder / "split-v1/worker_split.json", ["w0", "w1"], ["w2"])


def _crowdspeech(root: Path, duplicate: bool, repeated_pair: bool = False) -> None:
    folder = root / "data/processed/crowdspeech"
    shared = [["crowdspeech", f"w{w}", f"t{t}", "", "", "", f"text {w} {t}", f"cs#{w}{t}", "{}"] for w in range(3) for t in range(16)]
    if repeated_pair:
        shared.append(["crowdspeech", "w0", "t0", "", "", "", "another text", "cs#again", "{}"])
    if duplicate:
        shared.append(["crowdspeech", "w1", "t5", "", "", "", "another text", "cs#00", "{}"])
    _csv(folder / "shared_table.csv", SHARED, shared)
    _split(folder / "split-v1/worker_split.json", ["w0", "w1"], ["w2"])


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    _dices(tmp_path)
    _judgmentbench(tmp_path)
    _label_dataset(tmp_path, "goemotions", "linked_emotion_labels.csv", ["joy", "anger", "neutral"], ["1", "0", "1"])
    _label_dataset(tmp_path, "measuring_hate_speech", "linked_ordinal_labels.csv", ["hatespeech"], ["0.0"])
    _crowdspeech(tmp_path, duplicate=False)
    return tmp_path


def test_dices_reads_the_development_raters_in_timestamp_order_with_gaps_and_cohorts(root: Path) -> None:
    data = rd.load_dices(root)
    assert set(data.views["timing"]) == {"r1", "r2"} and data.cohort_of == {"r1": "retained_104", "r2": "removed_19"}
    tasks = data.views["timing"]["r1"].tasks
    assert [t.task_id for t in tasks[:2]] == ["c15", "c14"] and tasks[0].gap_ms is None and tasks[1].gap_ms == 100_000
    assert tasks[0].duration_ms == 60_015 and tasks[0].label == "No"


def test_judgmentbench_keys_methods_order_and_units(root: Path) -> None:
    data = rd.load_judgmentbench(root)
    timing, labels = data.views["timing"]["a1"], data.views["label"]["a1"]
    assert len(timing.tasks) == 20 and {t.duration_ms for t in timing.tasks} == {12_500, 30_000}
    assert len(labels.tasks) == 10 and [t.task_id for t in labels.tasks][:2] == ["rub#a19", "rub#a18"]
    assert data.t3_keys["a1"]["rub#a10"] == "t0|rubric" and data.t3_keys["a1"]["cmp#a10"] == "t0|comparative"


def test_label_datasets(root: Path) -> None:
    ge = rd.load_goemotions(root)
    assert {t.label for t in ge.views["label"]["w0"].tasks} == {"joy;neutral"} and set(ge.views["label"]) == {"w0", "w1"}
    mhs = rd.load_measuring_hate_speech(root)
    assert {t.label for t in mhs.views["label"]["w1"].tasks} == {"0.0"}
    cs = rd.load_crowdspeech(root)
    assert cs.views["writing"]["w1"].tasks[0].reason == "text 1 0"


def test_t3_references_need_three_durations_and_a_task_without_one_does_not_count(root: Path) -> None:
    data = rd.load_dices(root)
    references = rd.t3_reference_table(data)
    assert references == {}, "two development raters give two durations per conversation, fewer than three"
    rd.with_t3_references(data, {"c00": 600_000})
    view = data.views["timing"]["r1"]
    assert view.t3_references == {"c00": 600_000}


def test_t3_reference_median(root: Path) -> None:
    data = rd.load_judgmentbench(root)
    references = rd.t3_reference_table(data)
    assert references["t0|rubric"] == 12_500 and references["t0|comparative"] == 30_000


@pytest.mark.parametrize(("dataset", "file", "column"), [
    ("dices350", "data/processed/dices350_operational.csv", "q_overall"),
    ("judgmentbench", "data/processed/judgmentbench/linked_human_rubric.csv", "annotation_order"),
    ("goemotions", "data/processed/goemotions/shared_table.csv", "original_record_id"),
    ("crowdspeech", "data/processed/crowdspeech/shared_table.csv", "human_response"),
    ("crowdspeech", "data/processed/crowdspeech/shared_table.csv", "original_record_id"),
])
def test_the_data_check_names_the_file_and_column(root: Path, dataset: str, file: str, column: str) -> None:
    path = root / file
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    header = [c for c in rows[0] if c != column]
    _csv(path, header, [[r[c] for c in header] for r in rows])
    with pytest.raises(rd.DataCheckError, match=f"{file}: the column '{column}' is missing"):
        rd.LOADERS[dataset](root)


def test_crowdspeech_keeps_two_transcriptions_of_one_audio_as_two_logical_tasks(root: Path) -> None:
    _crowdspeech(root, duplicate=False, repeated_pair=True)
    tasks = rd.load_crowdspeech(root).views["writing"]["w0"].tasks
    assert len(tasks) == 17 and {t.task_id for t in tasks} >= {"cs#00", "cs#again"}
    assert [t.reason for t in tasks if t.task_id == "cs#again"] == ["another text"]


def test_the_data_check_stops_on_a_repeated_crowdspeech_record_id(root: Path) -> None:
    _crowdspeech(root, duplicate=True)
    with pytest.raises(rd.DataCheckError, match="crowdspeech/shared_table.csv: the Logical_Task key original_record_id is not unique"):
        rd.load_crowdspeech(root)


@pytest.mark.parametrize(("dataset", "linked"), [("goemotions", "linked_emotion_labels.csv"), ("measuring_hate_speech", "linked_ordinal_labels.csv")])
def test_a_repeated_record_in_a_linked_label_file_stops_the_data_check(root: Path, dataset: str, linked: str) -> None:
    path = root / "data/processed" / dataset / linked
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines + [lines[1]]), encoding="utf-8")
    with pytest.raises(rd.DataCheckError, match=f"{dataset}/{linked}: the Logical_Task key original_record_id is not unique"):
        rd.LOADERS[dataset](root)


def test_a_missing_file_or_split_stops(root: Path) -> None:
    (root / "data/processed/goemotions/split-v1/worker_split.json").unlink()
    with pytest.raises(rd.DataCheckError, match="worker split is missing"):
        rd.load_goemotions(root)
    (root / "data/processed/dices350_operational.csv").unlink()
    with pytest.raises(rd.DataCheckError, match="file is missing"):
        rd.load_dices(root)


def test_the_applicability_record() -> None:
    record = rd.applicability()
    assert set(record) == set(rd.DATASETS)
    assert all(row["status"] == "not applicable" and "no worker IDs" in row["reason"] for row in record["privacyalign"].values())
    for dataset, rows in record.items():
        assert set(rows) == set(DEFINITION_IDS)
        assert all(rows[a]["status"] == "not applicable" for a in ACTIVITY_IDS)
        assert all(row["reason"] for row in rows.values() if row["status"] == "not applicable"), dataset
    assert [d for d, row in record["dices350"].items() if row["status"] == "applicable"] == ["T1", "T2", "T3", "T5", "L1", "L3"]


def test_the_script_writes_counts_without_worker_ids(root: Path) -> None:
    shutil.copytree(ROOT / "data/simulated/plans", root / "data/simulated/plans")
    shutil.copytree(ROOT / "data/pattern_analysis", root / "data/pattern_analysis", ignore=shutil.ignore_patterns("t3_reference_*", *FROZEN_STATE))
    _crowdspeech(root, duplicate=False, repeated_pair=True)
    for dataset in ("dices350", "judgmentbench", "goemotions", "measuring_hate_speech", "crowdspeech", "privacyalign"):
        assert detect_patterns.main(["--real", dataset, "--root", str(root)]) == 0
    text = "".join(p.read_text(encoding="utf-8") for p in (root / "results/pattern_analysis").glob("*.json"))
    text += "".join(p.read_text(encoding="utf-8") for p in (root / "data/pattern_analysis").glob("t3_reference_*.json"))
    for worker in ("r1", "r2", "x9", "a1", "a2", "w0", "w1"):
        assert f'"{worker}"' not in text
    dices = json.loads((root / "results/pattern_analysis/real_dices350.json").read_text(encoding="utf-8"))
    assert set(dices["development"]["counts"]) == {"retained_104", "removed_19"} and "share of eligible real workers" in dices["note"]
    crowd = json.loads((root / "results/pattern_analysis/real_crowdspeech.json").read_text(encoding="utf-8"))
    w1 = crowd["development"]["counts"]["all"]["W1"]
    assert w1["eligible_workers"] == 2 and w1["firing_rate"]["of"] == 2 and w1["firing_rate"]["wilson95"] is not None


def test_the_script_stops_with_exit_2_naming_the_file(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shutil.copytree(ROOT / "data/simulated/plans", root / "data/simulated/plans")
    shutil.copytree(ROOT / "data/pattern_analysis", root / "data/pattern_analysis", ignore=shutil.ignore_patterns("t3_reference_*", *FROZEN_STATE))
    _crowdspeech(root, duplicate=True)
    assert detect_patterns.main(["--real", "crowdspeech", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "data/processed/crowdspeech/shared_table.csv" in err and str(root) not in err


@pytest.mark.parametrize(("dataset", "file", "column", "key"), [
    ("crowdspeech", "data/processed/crowdspeech/shared_table.csv", "original_record_id", "original_record_id"),
    ("goemotions", "data/processed/goemotions/shared_table.csv", "worker_id", "(worker_id, task_id)"),
    ("judgmentbench", "data/processed/judgmentbench/shared_table.csv", "original_record_id", "original_record_id"),
    ("dices350", "data/processed/dices350_operational.csv", "conversation_id", "(rater_id, conversation_id)"),
])
def test_a_single_empty_logical_task_key_stops_the_data_check(root: Path, dataset: str, file: str, column: str, key: str) -> None:
    path = root / file
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    rows[-1][column] = " "
    _csv(path, list(rows[0]), [list(r.values()) for r in rows])
    with pytest.raises(rd.DataCheckError, match=f"{file}: the Logical_Task key {re.escape(key)} is empty in a row"):
        rd.LOADERS[dataset](root)
