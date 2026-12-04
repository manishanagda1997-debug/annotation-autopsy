"""Synthetic MobileJudgeBench sample archive and summary checks."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from annotation_autopsy.ingest.study.checks.mobilejudgebench import check_members_readable
from annotation_autopsy.ingest.study.evidence import build_study_evidence
from annotation_autopsy.ingest.study.field_mapping import read_study_mapping
from annotation_autopsy.ingest.study.identity import RawFileIdentity, StudyIdentity
from annotation_autopsy.ingest.study.mobilejudgebench_pipeline import (
    SHORTFALL_REASONS,
    MobileJudgeBenchLoadError,
    TrajectoryArchive,
    archive_read_counts,
    archive_read_section,
    count_image_fields,
    load_sampled_trajectories,
    sampled_archives,
)
from tests.fixtures import study_mobilejudgebench as fixture
from tests.fixtures import study_synthetic as synthetic

ROOT = Path(__file__).resolve().parents[2]
MAPPING = read_study_mapping(ROOT / "data" / "study_datasets" / "mobilejudgebench" / "field_mapping.md")


def _archive(path: Path, members: dict[str, bytes], trajectory_ids: tuple[str, ...]) -> TrajectoryArchive:
    fixture.write_tar(path, members)
    data = path.read_bytes()
    return TrajectoryArchive(path, trajectory_ids, len(data), hashlib.sha256(data).hexdigest())


def _read_member_names(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []
    original = tarfile.TarFile.extractfile

    def record_open(self: tarfile.TarFile, member: object) -> object:
        if isinstance(member, tarfile.TarInfo):
            opened.append(member.name)
        return original(self, member)  # type: ignore[arg-type]

    def refuse_extract(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("archive extraction is not permitted")

    monkeypatch.setattr(tarfile.TarFile, "extractfile", record_open)
    monkeypatch.setattr(tarfile.TarFile, "extract", refuse_extract)
    monkeypatch.setattr(tarfile.TarFile, "extractall", refuse_extract)
    return opened


def test_pipeline_opens_only_the_two_permitted_members_and_builds_text_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _read_member_names(monkeypatch)
    archive = _archive(
        tmp_path / "synthetic.tar",
        fixture.screenshot_archive_members(),
        (fixture.SAMPLED, fixture.CROSS_APP, fixture.UI_TARS, fixture.NOT_SAMPLED),
    )

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert opened == [
        fixture.member_path(fixture.SAMPLED, "trajectory.json"),
        fixture.member_path(fixture.SAMPLED, "ui_elements.json"),
    ]
    assert result.trajectory_ids == (fixture.SAMPLED,)
    assert result.expected_members == result.opened_members == 2
    assert result.shortfall_ids == ()
    model_input_id, model_input = result.model_inputs[0]
    assert model_input_id == fixture.SAMPLED
    assert tuple(model_input) == ("goal", "actions", "reasoning", "elements")
    assert [step["step"] for step in model_input["actions"]] == [0, 1]  # type: ignore[index]
    assert [step["step"] for step in model_input["reasoning"]] == [0, 1]  # type: ignore[index]
    assert model_input["elements"] == fixture.ui_elements_json(fixture.SAMPLED)["elements"]
    assert "screenshots/step_000.png" not in repr(result)
    assert fixture.IMAGE_MARKER.decode() not in repr(result)


@pytest.mark.parametrize(
    "trajectory_id",
    (fixture.SAMPLED, fixture.NOT_SAMPLED, fixture.CROSS_APP),
    ids=("android-world", "bmoca", "spa-bench"),
)
def test_pipeline_reads_only_the_sampled_id_across_each_licensed_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trajectory_id: str
) -> None:
    opened = _read_member_names(monkeypatch)
    arena_id = "android_arena/synthetic-agent/SynUnlicensedTask"
    members = fixture.screenshot_archive_members()
    members[fixture.member_path(arena_id, "trajectory.json")] = json.dumps(fixture.trajectory_json(arena_id)).encode()
    members[fixture.member_path(arena_id, "ui_elements.json")] = json.dumps(fixture.ui_elements_json(arena_id)).encode()
    archive = _archive(
        tmp_path / "source-specific.tar",
        members,
        (*fixture.TRAJECTORIES, arena_id),
    )

    result = load_sampled_trajectories([archive], [trajectory_id], MAPPING)

    assert opened == [
        fixture.member_path(trajectory_id, "trajectory.json"),
        fixture.member_path(trajectory_id, "ui_elements.json"),
    ]
    assert result.trajectory_ids == (trajectory_id,)
    assert result.expected_members == result.opened_members == 2
    assert result.shortfall_ids == ()
    model_input_text = json.dumps(result.model_inputs)
    assert "screenshots/step_" not in model_input_text
    assert fixture.IMAGE_MARKER.decode() not in model_input_text


def test_pipeline_refuses_to_build_an_empty_model_input_before_opening_members(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _read_member_names(monkeypatch)
    archive = _archive(
        tmp_path / "synthetic.tar",
        fixture.screenshot_archive_members(),
        (fixture.SAMPLED,),
    )

    with pytest.raises(MobileJudgeBenchLoadError, match="no declared archive-member Model_Input fields"):
        load_sampled_trajectories([archive], [fixture.SAMPLED], replace(MAPPING, model_input_declarations=()))
    assert opened == []


def test_actions_and_reasoning_keep_source_indices_and_null_action_properties_are_dropped(tmp_path: Path) -> None:
    trajectory = fixture.trajectory_json(fixture.SAMPLED)
    trajectory["steps"][0]["step"] = 7  # type: ignore[index,union-attr]
    trajectory["steps"][1]["step"] = 11  # type: ignore[index,union-attr]
    trajectory["steps"][0]["action"]["unused"] = None  # type: ignore[index,union-attr]
    archive = _archive(
        tmp_path / "aligned.tar",
        {
            fixture.member_path(fixture.SAMPLED, "trajectory.json"): json.dumps(trajectory).encode(),
            fixture.member_path(fixture.SAMPLED, "ui_elements.json"): json.dumps(
                fixture.ui_elements_json(fixture.SAMPLED)
            ).encode(),
        },
        (fixture.SAMPLED,),
    )

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert result.trajectory_ids == (fixture.SAMPLED,)
    model_input = result.model_inputs[0][1]
    actions = model_input["actions"]
    reasoning = model_input["reasoning"]
    assert [step["step"] for step in actions] == [7, 11]  # type: ignore[union-attr]
    assert [step["step"] for step in reasoning] == [7, 11]  # type: ignore[union-attr]
    assert "unused" not in actions[0]["action"]  # type: ignore[index]


def test_model_input_keeps_json_null_for_elements_but_missing_key_is_a_shortfall(tmp_path: Path) -> None:
    trajectory = fixture.trajectory_json(fixture.SAMPLED)
    archive_with_null = _archive(
        tmp_path / "elements-null.tar",
        {
            fixture.member_path(fixture.SAMPLED, "trajectory.json"): json.dumps(trajectory).encode(),
            fixture.member_path(fixture.SAMPLED, "ui_elements.json"): json.dumps(
                {"trajectory_id": fixture.SAMPLED, "elements": None}
            ).encode(),
        },
        (fixture.SAMPLED,),
    )
    preserved = load_sampled_trajectories([archive_with_null], [fixture.SAMPLED], MAPPING)
    assert preserved.trajectory_ids == (fixture.SAMPLED,)
    assert preserved.model_inputs[0][1]["elements"] is None

    archive_without_key = _archive(
        tmp_path / "elements-missing.tar",
        {
            fixture.member_path(fixture.SAMPLED, "trajectory.json"): json.dumps(trajectory).encode(),
            fixture.member_path(fixture.SAMPLED, "ui_elements.json"): json.dumps(
                {"trajectory_id": fixture.SAMPLED}
            ).encode(),
        },
        (fixture.SAMPLED,),
    )
    missing = load_sampled_trajectories([archive_without_key], [fixture.SAMPLED], MAPPING)
    assert missing.trajectory_ids == ()
    assert missing.model_inputs == ()
    assert missing.shortfall_ids == (fixture.SAMPLED,)


@pytest.mark.parametrize(
    "missing_key",
    ["goal", "step", "action", "reasoning"],
)
def test_missing_required_input_is_a_shortfall_without_shifting_entries(
    tmp_path: Path, missing_key: str
) -> None:
    trajectory = fixture.trajectory_json(fixture.SAMPLED)
    if missing_key == "goal":
        trajectory.pop("goal")
    else:
        trajectory["steps"][1].pop(missing_key)  # type: ignore[index,union-attr]
    archive = _archive(
        tmp_path / f"missing-{missing_key}.tar",
        {
            fixture.member_path(fixture.SAMPLED, "trajectory.json"): json.dumps(trajectory).encode(),
            fixture.member_path(fixture.SAMPLED, "ui_elements.json"): json.dumps(
                fixture.ui_elements_json(fixture.SAMPLED)
            ).encode(),
        },
        (fixture.SAMPLED,),
    )
    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)
    assert result.trajectory_ids == ()
    assert result.model_inputs == ()
    assert result.shortfall_ids == (fixture.SAMPLED,)


def test_incomplete_sample_is_a_shortfall_and_is_never_replaced(tmp_path: Path) -> None:
    members = {
        fixture.member_path(fixture.SAMPLED, "trajectory.json"): json.dumps(
            fixture.trajectory_json(fixture.SAMPLED)
        ).encode()
    }
    archive = _archive(tmp_path / "incomplete.tar", members, (fixture.SAMPLED,))

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert result.trajectory_ids == ()
    assert result.expected_members == 2
    assert result.opened_members == 1
    assert result.shortfall_ids == (fixture.SAMPLED,)


def test_archive_hash_mismatch_stops_before_a_member_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = _read_member_names(monkeypatch)
    valid = _archive(tmp_path / "synthetic.tar", fixture.screenshot_archive_members(), (fixture.SAMPLED,))
    wrong = TrajectoryArchive(valid.path, valid.trajectory_ids, valid.size, "0" * 64)

    with pytest.raises(MobileJudgeBenchLoadError, match="SHA-256"):
        load_sampled_trajectories([wrong], [fixture.SAMPLED], MAPPING)
    assert opened == []


def test_mobilejudgebench_evidence_summary_contains_counts_only(tmp_path: Path) -> None:
    ctx = SimpleNamespace(
        processed_dir=tmp_path,
        cache={
            "load_checks": {
                "counts": {
                    "mobilejudgebench.permitted_members.expected": 2,
                    "mobilejudgebench.permitted_members.opened": 2,
                    "mobilejudgebench.trajectory_shortfalls": 0,
                    "mobilejudgebench.model_input_image_fields": 0,
                },
                "mobilejudgebench_archive_read": {"shortfalls": []},
            }
        },
    )
    check = check_members_readable(ctx)[0]  # type: ignore[arg-type]
    identity = StudyIdentity(
        "mobilejudgebench",
        "synthetic-revision",
        (RawFileIdentity("synthetic.tar", 10, "a" * 64),),
        "2026-12-03T00:00:00Z",
        "b" * 40,
    )
    record = synthetic.dataset_record(dataset_id="mobilejudgebench")

    evidence = build_study_evidence([check], identity, record)

    assert evidence["summary"] == {"total": 1, "pass": 1, "reported_difference": 0, "not_verifiable": 0, "fail": 0}
    assert evidence["checks"][0]["observed"] == {
        "opened_members": 2, "trajectory_shortfalls": 0, "model_input_image_fields": 0,
    }
    assert "details" not in evidence["checks"][0]
    assert fixture.IMAGE_MARKER.decode() not in json.dumps(evidence)


def test_evidence_summary_never_carries_shortfall_ids(tmp_path: Path) -> None:
    shortfall_id = "android_world/synthetic-agent/SynShortfallTask"
    acknowledged = SimpleNamespace(uncertainties=[SimpleNamespace(
        item="mobilejudgebench.members_readable", acknowledged=SimpleNamespace(on="2026-12-03", by="Synthetic Reviewer"),
    )])
    ctx = SimpleNamespace(
        processed_dir=tmp_path,
        record=acknowledged,
        cache={
            "load_checks": {
                "counts": {
                    "mobilejudgebench.permitted_members.expected": 2,
                    "mobilejudgebench.permitted_members.opened": 2,
                    "mobilejudgebench.trajectory_shortfalls": 1,
                    "mobilejudgebench.model_input_image_fields": 0,
                    "mobilejudgebench.shortfall_reason.model_input_incomplete": 1,
                },
                "mobilejudgebench_archive_read": {
                    "shortfalls": [{"trajectory_id": shortfall_id, "reason": "model_input_incomplete"}]
                },
            }
        },
    )
    check = check_members_readable(ctx)[0]  # type: ignore[arg-type]
    assert check.status == "reported_difference"
    assert check.details["shortfalls"] == [{"trajectory_id": shortfall_id, "reason": "model_input_incomplete"}]  # type: ignore[index]
    identity = StudyIdentity("mobilejudgebench", "synthetic-revision", (RawFileIdentity("synthetic.tar", 10, "a" * 64),),
                             "2026-12-03T00:00:00Z", "b" * 40)

    evidence = build_study_evidence([check], identity, synthetic.dataset_record(dataset_id="mobilejudgebench"))

    assert shortfall_id not in json.dumps(evidence)
    assert "SynShortfallTask" not in json.dumps(evidence)


# ------------------------------------------------------------ shortfall reasons (task 18.13)


def _two_member_archive(path: Path, trajectory: bytes | None, elements: bytes | None) -> TrajectoryArchive:
    members: dict[str, bytes] = {}
    if trajectory is not None:
        members[fixture.member_path(fixture.SAMPLED, "trajectory.json")] = trajectory
    if elements is not None:
        members[fixture.member_path(fixture.SAMPLED, "ui_elements.json")] = elements
    return _archive(path, members, (fixture.SAMPLED,))


def _good_trajectory() -> bytes:
    return json.dumps(fixture.trajectory_json(fixture.SAMPLED)).encode()


def _good_elements() -> bytes:
    return json.dumps(fixture.ui_elements_json(fixture.SAMPLED)).encode()


@pytest.mark.parametrize(
    ("trajectory", "elements", "reason"),
    [
        (_good_trajectory(), None, "member_missing"),
        (b"not json", _good_elements(), "member_not_json_object"),
        (b"[1, 2]", _good_elements(), "member_not_json_object"),
        (json.dumps({**fixture.trajectory_json(fixture.SAMPLED), "trajectory_id": "x/y/SynOther"}).encode(),
         _good_elements(), "member_id_mismatch"),
        (json.dumps({k: v for k, v in fixture.trajectory_json(fixture.SAMPLED).items() if k != "goal"}).encode(),
         _good_elements(), "model_input_incomplete"),
    ],
    ids=("member-missing", "not-json", "not-an-object", "id-mismatch", "model-input-incomplete"),
)
def test_each_shortfall_records_its_reason_category(
    tmp_path: Path, trajectory: bytes, elements: bytes | None, reason: str
) -> None:
    archive = _two_member_archive(tmp_path / "reason.tar", trajectory, elements)

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert result.trajectory_ids == () and result.model_inputs == ()
    assert result.shortfall_reasons == ((fixture.SAMPLED, reason),)
    assert reason in SHORTFALL_REASONS


def test_sampled_id_in_no_archive_is_a_not_in_archive_shortfall(tmp_path: Path) -> None:
    archive = _two_member_archive(tmp_path / "one.tar", _good_trajectory(), _good_elements())
    missing = "bmoca/synthetic-agent/SynAbsentTask"

    result = load_sampled_trajectories([archive], [fixture.SAMPLED, missing], MAPPING)

    assert result.trajectory_ids == (fixture.SAMPLED,)
    assert dict(result.shortfall_reasons) == {missing: "not_in_archive"}
    assert result.expected_members == 4 and result.opened_members == 2


def test_unreadable_permitted_member_is_an_archive_unreadable_shortfall(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.tar"
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:") as handle:
        for data in (_good_trajectory(), _good_trajectory()):  # the same permitted member twice
            info = tarfile.TarInfo(fixture.member_path(fixture.SAMPLED, "trajectory.json"))
            info.size = len(data)
            handle.addfile(info, io.BytesIO(data))
    path.write_bytes(buffer.getvalue())
    data = path.read_bytes()
    archive = TrajectoryArchive(path, (fixture.SAMPLED,), len(data), hashlib.sha256(data).hexdigest())

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert result.shortfall_reasons == ((fixture.SAMPLED, "archive_unreadable"),)


def test_archive_read_counts_hold_counts_only(tmp_path: Path) -> None:
    good = _two_member_archive(tmp_path / "good.tar", _good_trajectory(), _good_elements())
    missing = "bmoca/synthetic-agent/SynAbsentTask"
    result = load_sampled_trajectories([good], [fixture.SAMPLED, missing], MAPPING)

    counts = archive_read_counts(result, count_image_fields(result.model_inputs))

    assert counts["mobilejudgebench.permitted_members.expected"] == 4
    assert counts["mobilejudgebench.permitted_members.opened"] == 2
    assert counts["mobilejudgebench.trajectories_loaded"] == 1
    assert counts["mobilejudgebench.trajectory_shortfalls"] == 1
    assert counts["mobilejudgebench.model_input_image_fields"] == 0
    assert counts["mobilejudgebench.shortfall_reason.not_in_archive"] == 1
    assert sum(v for k, v in counts.items() if k.startswith("mobilejudgebench.shortfall_reason.")) == 1
    assert all(type(value) is int for value in counts.values())
    assert archive_read_section(result) == {"shortfalls": [{"trajectory_id": missing, "reason": "not_in_archive"}]}


# ------------------------------------------------------------ image fields in the Model_Input


def test_fixture_model_input_has_no_image_field(tmp_path: Path) -> None:
    archive = _archive(tmp_path / "synthetic.tar", fixture.screenshot_archive_members(), (fixture.SAMPLED,))

    result = load_sampled_trajectories([archive], [fixture.SAMPLED], MAPPING)

    assert result.trajectory_ids == (fixture.SAMPLED,)
    assert count_image_fields(result.model_inputs) == 0


@pytest.mark.parametrize(
    "value",
    [
        "screenshots/step_000.png",
        "step_001.JPG",
        {"nested": ["synthetic", "data:image/png;base64,AAAA"]},
        b"\x89PNG synthetic",
        [{"path": "frames/synthetic.webp"}],
    ],
    ids=("screenshot-path", "extension", "data-uri", "bytes", "nested-extension"),
)
def test_image_reference_counts_as_one_image_field(value: object) -> None:
    inputs = [
        ("a/b/SynOne", {"goal": "synthetic goal", "elements": value}),
        ("a/b/SynTwo", {"goal": "synthetic goal", "elements": value}),
    ]

    assert count_image_fields(inputs) == 1  # one field name, however many trajectories


def test_plain_text_is_not_an_image_field() -> None:
    inputs = [("a/b/SynOne", {"goal": "open the png settings page", "actions": [{"step": 0, "action": {"type": "click"}}]})]

    assert count_image_fields(inputs) == 0


# ------------------------------------------------------------ archive selection from the pin and the record


def _pin_and_record(
    tmp_path: Path, *, record_size: int | None = None, record_sha: str | None = None,
    pinned: bool = True, ids: tuple[str, ...] = (fixture.SAMPLED,),
) -> tuple[SimpleNamespace, SimpleNamespace, TrajectoryArchive]:
    archive = _two_member_archive(tmp_path / "MobileJudgeBench-synthetic.tar", _good_trajectory(), _good_elements())
    entry = SimpleNamespace(path="MobileJudgeBench-synthetic.tar", size=archive.size, sha256=archive.sha256)
    pin = SimpleNamespace(entries=[entry] if pinned else [])
    item = SimpleNamespace(
        name="MobileJudgeBench-synthetic.tar",
        size=archive.size if record_size is None else record_size,
        published_sha256=archive.sha256 if record_sha is None else record_sha,
        sampled_trajectory_ids=list(ids),
    )
    return pin, SimpleNamespace(sampled_screenshot_archives=[item]), archive


def test_sampled_archives_take_path_size_and_hash_from_the_pin(tmp_path: Path) -> None:
    pin, record, archive = _pin_and_record(tmp_path)

    (built,) = sampled_archives(pin, record, [fixture.SAMPLED], tmp_path)  # type: ignore[arg-type]

    assert built == archive


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"record_size": 1}, "size or SHA-256 differs"),
        ({"record_sha": "0" * 64}, "size or SHA-256 differs"),
        ({"pinned": False}, "no Pin_File entry"),
        ({"ids": ("a/b/SynOther",)}, "differ from the sampled trajectory IDs"),
    ],
    ids=("size", "sha256", "not-pinned", "other-ids"),
)
def test_sampled_archives_refuse_before_any_member_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any], message: str
) -> None:
    opened = _read_member_names(monkeypatch)
    pin, record, _archive_unused = _pin_and_record(tmp_path, **change)

    with pytest.raises(MobileJudgeBenchLoadError, match=message):
        sampled_archives(pin, record, [fixture.SAMPLED], tmp_path)  # type: ignore[arg-type]
    assert opened == []


def test_sampled_archives_refuse_a_record_without_archives(tmp_path: Path) -> None:
    with pytest.raises(MobileJudgeBenchLoadError, match="no sampled Screenshot_Archive"):
        sampled_archives(SimpleNamespace(entries=[]), SimpleNamespace(sampled_screenshot_archives=None),  # type: ignore[arg-type]
                         [fixture.SAMPLED], tmp_path)
