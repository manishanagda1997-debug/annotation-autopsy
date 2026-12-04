"""The simulated video-viewing timing test: plan, generation, labels and ground truth (study task 26.2; R19.2 to R19.9, R14.2)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.simulation.video import (
    AUTOMATION_ID,
    GROUND_TRUTH_FIELDS,
    RECORD_FIELDS,
    VideoPlanError,
    VideoRecordError,
    generate_group,
    group_bytes,
    group_seed,
    public_ids,
    read_plan,
    read_video_records,
    satisfies,
    video_lengths,
    write_group,
)
from tests.support.study_video import PLAN_FILE, committed_plan, files_under, plan_dict, plan_from, plan_root

GROUPS = ("development", "evaluation")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_the_committed_plan_holds_the_approved_parameters() -> None:
    plan, digest = read_plan(PLAN_FILE)
    assert len(digest) == 64
    assert (plan.seeds.video_length, plan.seeds.development, plan.seeds.evaluation) == (702519, 318407, 764192)
    assert (plan.tasks_per_worker, plan.workers_per_pattern) == (12, 4)
    assert plan.task_requirement.requires_full_video and plan.task_requirement.required_speed == 1.0
    assert plan.patterns[AUTOMATION_ID].shortfall_fraction_range == (0.2, 0.8)
    assert sorted(plan.controls) == ["natural_pauses", "plain_full_watch", "replays"]
    assert (plan.video_length.min_ms, plan.video_length.max_ms, plan.video_length.step_ms) == (30000, 600000, 1000)


def _without(path: tuple[str, ...]) -> dict[str, Any]:
    data = plan_dict()
    node = data
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return data


def _with(path: tuple[str, ...], value: Any) -> dict[str, Any]:
    data = plan_dict()
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return data


SEED_NAMES = ("video_length", "development", "evaluation")
BAD_SEEDS = ("1", 1.5, True, None, [1], -1)


@pytest.mark.parametrize("name", SEED_NAMES)
def test_plan_requires_integer_seed(name: str) -> None:
    with pytest.raises(Exception):
        plan_from(_without(("seeds", name)))
    for bad in BAD_SEEDS:
        with pytest.raises(Exception):
            plan_from(_with(("seeds", name), bad))
    assert plan_from(_with(("seeds", name), 12345 if name != "evaluation" else 12346)).seeds is not None


def test_plan_requires_a_seeds_section_and_different_group_seeds() -> None:
    with pytest.raises(Exception):
        plan_from(_without(("seeds",)))
    with pytest.raises(Exception):
        plan_from(_with(("seeds", "evaluation"), 318407))


def test_a_bad_seed_in_a_plan_file_is_a_plan_error(tmp_path: Path) -> None:
    data = _with(("seeds", "development"), True)
    path = plan_root(tmp_path, "bad", data) / "data" / "simulated" / "plans" / PLAN_FILE.name
    with pytest.raises(VideoPlanError):
        read_plan(path)
    with pytest.raises(VideoPlanError):
        read_plan(tmp_path / "missing.json")
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(VideoPlanError):
        read_plan(path)


@pytest.mark.parametrize(
    "path, value",
    [
        (("dataset_id",), "video_test"),
        (("patterns", AUTOMATION_ID, "shortfall_fraction_range"), [0.9, 0.3]),
        (("patterns", AUTOMATION_ID, "shortfall_fraction_range"), [0.0, 0.5]),
        (("patterns", AUTOMATION_ID, "shortfall_fraction_range"), [0.2, 1.0]),
        (("patterns", AUTOMATION_ID, "playback_floor_ms"), 100000),
        (("task_requirement", "required_speed"), 1.5),
        (("task_requirement", "requires_full_video"), False),
        (("video_length", "min_ms"), 30500),
        (("video_length", "rule"), "other"),
        (("controls", "natural_pauses", "pause_count_range"), [3, 1]),
        (("stream_prefix",), "a|b"),
        (("tasks_per_worker",), 0),
        (("extra_field",), 1),
    ],
)
def test_invalid_plan_parameters_are_rejected(path: tuple[str, ...], value: Any) -> None:
    with pytest.raises(Exception):
        plan_from(_with(path, value))


def test_the_plan_needs_the_automation_pattern_and_a_control() -> None:
    with pytest.raises(Exception):
        plan_from(_with(("patterns",), {}))
    with pytest.raises(Exception):
        plan_from(_with(("controls",), {}))
    data = plan_dict()
    data["controls"][AUTOMATION_ID] = data["controls"]["replays"]
    with pytest.raises(Exception):
        plan_from(data)


@pytest.mark.parametrize("group", GROUPS)
def test_same_seed_same_output_in_two_separate_folders(tmp_path: Path, group: str) -> None:
    plan = committed_plan()
    one = write_group(plan, generate_group(plan, group), tmp_path / "one")
    two = write_group(plan, generate_group(plan, group), tmp_path / "two")
    for name in ("records.csv", "ground_truth.csv"):
        assert (one / name).read_bytes() == (two / name).read_bytes()
        assert b"\r" not in (one / name).read_bytes() and (one / name).read_bytes().endswith(b"\n")
    assert group_bytes(plan, generate_group(plan, group)) == {n: (one / n).read_bytes() for n in group_bytes(plan, generate_group(plan, group))}


def test_the_groups_differ_and_the_video_lengths_are_shared() -> None:
    plan = committed_plan()
    development, evaluation = (group_bytes(plan, generate_group(plan, g)) for g in GROUPS)
    assert development["records.csv"] != evaluation["records.csv"]
    lengths = video_lengths(plan)
    assert len(lengths) == 12 and all(30000 <= n <= 600000 and n % 1000 == 0 for n in lengths)
    for group in GROUPS:
        for worker in generate_group(plan, group).workers:
            assert [r.video_length_ms for r in worker.records] == lengths


def test_a_different_video_length_seed_changes_only_the_lengths() -> None:
    plan = committed_plan()
    other = plan_from(_with(("seeds", "video_length"), 702520))
    assert video_lengths(plan) != video_lengths(other)
    assert [r.submission_time for r in generate_group(plan, "development").workers[0].records] == [
        r.submission_time for r in generate_group(other, "development").workers[0].records
    ]


@pytest.mark.parametrize("group", GROUPS)
def test_labels_counts_and_written_fields(tmp_path: Path, group: str) -> None:
    plan = committed_plan()
    folder = write_group(plan, generate_group(plan, group), tmp_path)
    assert sorted(p.name for p in folder.iterdir()) == ["ground_truth.csv", "records.csv"]
    assert folder == tmp_path / "data" / "simulated" / "generated" / "video_test" / group
    rows = read_video_records(folder / "records.csv")
    assert len(rows) == 192 and len({r["worker_id"] for r in rows}) == 16
    assert tuple(rows[0]) == RECORD_FIELDS
    assert all(r["is_simulated"] == "true" and r["worker_id"].startswith("SIM-") and r["dataset_id"] == "simulated_video_test" for r in rows)
    assert all(r["video_length_ms"].isdigit() and r["playback_time_ms"].isdigit() and r["submission_time"].isdigit() for r in rows)


@pytest.mark.parametrize("group", GROUPS)
def test_ground_truth_names_every_worker_and_its_pattern(tmp_path: Path, group: str) -> None:
    plan = committed_plan()
    folder = write_group(plan, generate_group(plan, group), tmp_path)
    truth = _rows(folder / "ground_truth.csv")
    assert tuple(truth[0]) == GROUND_TRUTH_FIELDS and len(truth) == 16
    assert {t["worker_id"] for t in truth} == {r["worker_id"] for r in _rows(folder / "records.csv")}
    patterns = [t["pattern_id"] for t in truth]
    assert patterns.count(AUTOMATION_ID) == 4
    assert all(patterns.count(name) == 4 for name in plan.controls)
    assert all(t["group"] == group and "slot_key" in json.loads(t["params_json"]) for t in truth)


def test_public_ids_are_unique_prefixed_and_do_not_name_the_pattern() -> None:
    plan = committed_plan()
    for group in GROUPS:
        ids = public_ids(plan, group)
        assert len(set(ids.values())) == 16 and all(v.startswith("SIM-") for v in ids.values())
        assert not any("automation" in v.lower() or "control" in v.lower() for v in ids.values())
        assert sorted(ids) == sorted(public_ids(plan, group))


def test_every_generated_worker_meets_its_numeric_definition() -> None:
    plan = committed_plan()
    for group in GROUPS:
        for worker in generate_group(plan, group).workers:
            assert satisfies(worker.pattern_id, worker.records, plan), worker.pattern_id
            if worker.pattern_id == AUTOMATION_ID:
                assert all(r.playback_time_ms < r.video_length_ms for r in worker.records)
            else:
                assert all(r.playback_time_ms >= r.video_length_ms for r in worker.records)


def test_controls_include_natural_pauses_and_replays() -> None:
    plan = committed_plan()
    workers = generate_group(plan, "development").workers
    plain = [r for w in workers if w.pattern_id == "plain_full_watch" for r in w.records]
    pauses = [r for w in workers if w.pattern_id == "natural_pauses" for r in w.records]
    replays = [r for w in workers if w.pattern_id == "replays" for r in w.records]
    assert max(r.playback_time_ms - r.video_length_ms for r in plain) <= max(r.video_length_ms for r in plain) // 10
    assert all(r.playback_time_ms - r.video_length_ms >= 2000 for r in pauses)
    assert all(r.playback_time_ms - r.video_length_ms >= 0.1 * r.video_length_ms for r in replays)


def test_a_record_that_breaks_a_definition_is_found() -> None:
    plan = committed_plan()
    worker = next(w for w in generate_group(plan, "development").workers if w.pattern_id == AUTOMATION_ID)
    first = worker.records[0]
    broken = type(first)(first.worker_id, first.task_id, first.video_length_ms, first.video_length_ms, first.submission_time)
    assert not satisfies(AUTOMATION_ID, [broken], plan)
    control = next(w for w in generate_group(plan, "development").workers if w.pattern_id == "plain_full_watch")
    short = type(first)(first.worker_id, first.task_id, first.video_length_ms, first.video_length_ms - 1, first.submission_time)
    assert not satisfies("plain_full_watch", [short], plan) and satisfies("plain_full_watch", control.records, plan)


def test_playback_and_submission_come_from_separate_streams() -> None:
    plan = committed_plan()
    data = plan_dict()
    data["submission_time"]["offset_range_ms"] = [1, 5]
    data["submission_time"]["start_jitter_max_ms"] = 0
    moved = plan_from(data)
    for group in GROUPS:
        for before, after in zip(generate_group(plan, group).workers, generate_group(moved, group).workers, strict=True):
            assert [r.playback_time_ms for r in before.records] == [r.playback_time_ms for r in after.records]
            assert [r.submission_time for r in before.records] != [r.submission_time for r in after.records]
    data = plan_dict()
    data["patterns"][AUTOMATION_ID]["shortfall_fraction_range"] = [0.3, 0.4]
    data["controls"]["replays"]["replay_count_range"] = [2, 2]
    changed = plan_from(data)
    for before, after in zip(generate_group(plan, "development").workers, generate_group(changed, "development").workers, strict=True):
        assert [r.submission_time for r in before.records] == [r.submission_time for r in after.records]


def test_the_stream_key_of_the_submission_draw_is_the_approved_one() -> None:
    import hashlib
    import random

    from annotation_autopsy.simulation import video

    plan = committed_plan()
    slot = "replays-01"
    seed = group_seed(plan, "development")
    key = f"video-v1|{seed}|submission|{slot}|3"
    rng = random.Random(int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big"))
    spec = plan.submission_time
    jitter = video._pick(rng.random(), 0, spec.start_jitter_max_ms)
    offset = video._pick(rng.random(), *spec.offset_range_ms)
    assert video.submission_time(plan, seed, slot, 3) == spec.base_ms + 3 * spec.task_spacing_ms + jitter + offset


def test_unknown_group_is_refused() -> None:
    plan = committed_plan()
    with pytest.raises(ValueError):
        group_seed(plan, "other")
    with pytest.raises(ValueError):
        generate_group(plan, "other")


def test_the_reader_refuses_an_unlabelled_or_wrongly_shaped_file(tmp_path: Path) -> None:
    plan = committed_plan()
    folder = write_group(plan, generate_group(plan, "development"), tmp_path)
    good = (folder / "records.csv").read_text(encoding="utf-8")
    bad = tmp_path / "bad.csv"
    for old, new in (("true", "false"), ("SIM-", "W-"), ("simulated_video_test", "video_test")):
        bad.write_text(good.replace(old, new, 1) if old != "true" else good.replace(",true,", ",false,", 1), encoding="utf-8")
        with pytest.raises(VideoRecordError):
            read_video_records(bad)
    bad.write_text("worker_id,submission_time\nSIM-VT-D001,1\n", encoding="utf-8")
    with pytest.raises(VideoRecordError):
        read_video_records(bad)


def test_writing_touches_only_the_simulated_folder(tmp_path: Path) -> None:
    plan = committed_plan()
    root = plan_root(tmp_path, "root")
    before = files_under(root)
    write_group(plan, generate_group(plan, "evaluation"), root)
    after = files_under(root)
    assert {k: v for k, v in after.items() if k in before} == before
    assert all(k.startswith("data/simulated/generated/video_test/evaluation/") for k in set(after) - set(before))
