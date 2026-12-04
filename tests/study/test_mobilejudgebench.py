"""MobileJudgeBench synthetic tests (Requirements 23.16, 23.17 and 23.26)."""

from __future__ import annotations

import json
import tarfile
import csv
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from annotation_autopsy.ingest.study.archives import open_archive, read_permitted
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, read_document, write_document
from annotation_autopsy.ingest.study.checks.mobilejudgebench import (
    NAME_MEMBERS_READABLE,
    build_catalogue,
    check_members_readable,
)
from annotation_autopsy.ingest.study.field_mapping import (
    MappedColumn,
    SOURCE_NULL,
    StudyMapping,
    apply_missing_code,
    read_study_mapping,
)
from annotation_autopsy.ingest.study.mobilejudgebench import (
    DATASET_ID,
    EligibilityError,
    build_eligibility,
    read_checksum_index,
    read_eligibility,
    verify_eligibility_sources,
    write_eligibility,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.script_steps import Settings
from annotation_autopsy.ingest.study.loader import LoadSummary
from tests.fixtures.study_mobilejudgebench import (
    IMAGE_EXTENSIONS,
    IMAGE_MARKER,
    NON_IMAGE_EXTENSIONS,
    SAMPLED,
    member_path,
    permitted_member_paths,
    screenshot_archive_members,
    write_tar,
)
from tests.fixtures.study_synthetic import licence_entry_data
from tests.support.study_loader_env import FileSpec, build_env, toy_mapping
from tests.support.study_mapping import render_mapping
from tests.support.study_pin_digest import data_with_digest
import record_mobilejudgebench_exclusions as record_exclusions_script
import load_study

def _column(source_column: str, missing_codes: tuple[Any, ...], source: str) -> MappedColumn:
    return MappedColumn(
        source_column=source_column,
        internal_name=source_column.replace(".", "_"),
        field_class="linked",
        target="linked.synthetic",
        derived=False,
        source_location="FORMAT.md, synthetic field description",
        missing_codes=missing_codes,
        missing_code_source=source,
        marker="",
        note="synthetic source value",
    )


def test_archive_reads_only_permitted_members_and_skips_all_other_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    members = screenshot_archive_members()
    path = write_tar(tmp_path / "synthetic.tar", members)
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

    permitted = permitted_member_paths((SAMPLED,))
    result = dict(read_permitted(open_archive(path, "tar"), permitted, 1 << 20))

    assert result == {name: members[name] for name in permitted}
    assert opened == list(permitted)
    assert not any(IMAGE_MARKER in data for data in result.values())


def test_fixture_holds_every_listed_image_and_non_image_extension() -> None:
    names = screenshot_archive_members()
    extensions = {name.rsplit(".", 1)[-1].lower() for name in names if "." in name.rsplit("/", 1)[-1]}
    assert set(IMAGE_EXTENSIONS) <= extensions
    assert set(NON_IMAGE_EXTENSIONS) <= extensions
    for extension in IMAGE_EXTENSIONS:
        assert any(n.startswith(member_path(SAMPLED, "screenshots/")) and n.endswith("." + extension) for n in names)


def test_json_null_matches_only_the_field_specific_source_null() -> None:
    elements = _column(
        "elements",
        (SOURCE_NULL,),
        "FORMAT.md, ui_elements.json: elements may be JSON null when no list is available",
    )
    goal = _column("goal", (), "none documented")
    actual_json_null = json.loads("null")
    literal_string = json.loads('"null"')

    assert actual_json_null is None
    assert literal_string == "null"
    assert apply_missing_code(actual_json_null, elements) is None
    assert apply_missing_code(literal_string, elements) == "null"
    assert apply_missing_code(literal_string, goal) == "null"
    with pytest.raises(ValueError, match="not a documented missing code"):
        apply_missing_code(actual_json_null, goal)


def _readable_ctx(
    expected: int, opened: int, shortfalls: int, image_fields: int | None = 0, *,
    record: object = None, extra: dict[str, Any] | None = None,
) -> SimpleNamespace:
    counts: dict[str, Any] = {
        "mobilejudgebench.permitted_members.expected": expected,
        "mobilejudgebench.permitted_members.opened": opened,
        "mobilejudgebench.trajectory_shortfalls": shortfalls,
    }
    if image_fields is not None:
        counts["mobilejudgebench.model_input_image_fields"] = image_fields
    document: dict[str, Any] = {"counts": counts, **(extra or {})}
    return SimpleNamespace(processed_dir=Path("."), record=record, cache={"load_checks": document})


def _record_with_uncertainty(item: str, acknowledged: bool) -> SimpleNamespace:
    ack = SimpleNamespace(on="2026-01-02", by="Synthetic Reviewer") if acknowledged else None
    return SimpleNamespace(uncertainties=[SimpleNamespace(item=item, acknowledged=ack)])


def test_members_readable_catalogue_uses_counts_without_reopening_archives(tmp_path: Path) -> None:
    ctx = _readable_ctx(2, 2, 0)
    ctx.processed_dir = tmp_path

    result = check_members_readable(ctx)  # type: ignore[arg-type]
    specs = build_catalogue()

    assert [spec.names[0] for spec in specs] == [NAME_MEMBERS_READABLE]
    assert result[0].status == "pass"
    assert result[0].observed == {"opened_members": 2, "trajectory_shortfalls": 0, "model_input_image_fields": 0}


def test_members_readable_reports_shortfalls() -> None:
    ctx = _readable_ctx(
        2, 1, 1,
        extra={
            "counts": {
                "mobilejudgebench.permitted_members.expected": 2,
                "mobilejudgebench.permitted_members.opened": 1,
                "mobilejudgebench.trajectory_shortfalls": 1,
                "mobilejudgebench.model_input_image_fields": 0,
                "mobilejudgebench.shortfall_reason.member_missing": 1,
                "mobilejudgebench.shortfall_reason.not_in_archive": 0,
            },
            "mobilejudgebench_archive_read": {"shortfalls": [{"trajectory_id": "syn/a/SynTask", "reason": "member_missing"}]},
        },
    )

    result = check_members_readable(ctx)  # type: ignore[arg-type]

    assert result[0].status == "fail"
    assert result[0].details == {
        "problems": [
            "the number of opened members differs from the permitted-member count",
            "one or more sampled trajectories has an unreadable or incomplete permitted member",
        ],
        "permitted_members": 2,
        "opened_members": 1,
        "trajectory_shortfalls": 1,
        "model_input_image_fields": 0,
        "shortfall_reasons": {"member_missing": 1, "not_in_archive": 0},
        "shortfalls": [{"trajectory_id": "syn/a/SynTask", "reason": "member_missing"}],
    }


def test_members_readable_acknowledged_shortfall_is_a_reported_difference() -> None:
    acknowledged = _record_with_uncertainty(NAME_MEMBERS_READABLE, acknowledged=True)
    unacknowledged = _record_with_uncertainty(NAME_MEMBERS_READABLE, acknowledged=False)
    other_item = _record_with_uncertainty("some.other_check", acknowledged=True)

    assert check_members_readable(_readable_ctx(4, 4, 1, record=acknowledged))[0].status == "reported_difference"  # type: ignore[arg-type]
    assert check_members_readable(_readable_ctx(4, 4, 1, record=unacknowledged))[0].status == "fail"  # type: ignore[arg-type]
    assert check_members_readable(_readable_ctx(4, 4, 1, record=other_item))[0].status == "fail"  # type: ignore[arg-type]


def test_members_readable_image_field_fails_even_when_acknowledged() -> None:
    acknowledged = _record_with_uncertainty(NAME_MEMBERS_READABLE, acknowledged=True)

    result = check_members_readable(_readable_ctx(2, 2, 0, image_fields=1, record=acknowledged))  # type: ignore[arg-type]

    assert result[0].status == "fail"
    assert "the Model_Input holds one or more fields with an image reference" in result[0].details["problems"]  # type: ignore[index]


def test_members_readable_is_not_verifiable_without_the_image_field_count() -> None:
    result = check_members_readable(_readable_ctx(2, 2, 0, image_fields=None))  # type: ignore[arg-type]

    assert result[0].status == "not_verifiable"


def test_members_readable_is_not_verifiable_before_loader_counts_exist(tmp_path: Path) -> None:
    ctx = SimpleNamespace(processed_dir=tmp_path, cache={"load_checks": {"counts": {}}})

    result = check_members_readable(ctx)  # type: ignore[arg-type]

    assert result[0].status == "not_verifiable"
    assert result[0].reason == "No MobileJudgeBench archive-read counts are present in load_checks.json."


_SYNTHETIC_MEMBER_NAMES = tuple(f"release_{index}.txt" for index in range(1, 8))
_ANNOTATION_HEADERS = ("trajectory_id", "benchmark", "agent", "task_id", "label")


def _metadata_text() -> str:
    names = ", ".join(_SYNTHETIC_MEMBER_NAMES[:-1]) + " and " + _SYNTHETIC_MEMBER_NAMES[-1]
    return (
        "Synthetic checksum metadata lists seven files outside the trajectories folder: "
        f"{names}. The README describes the Metadata_Archive as holding these release files."
    )


def _ui_uncertainty_text() -> str:
    return (
        "Synthetic source states that UI-TARS trajectories may lack element lists, so every UI-TARS trajectory "
        "is expected to be excluded with that reason. This is confirmed from CHECKSUMS_files.sha256 at task "
        "18.6. A null entry inside a present file does not change eligibility."
    )


def _metadata_archive_bytes() -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name in _SYNTHETIC_MEMBER_NAMES:
            data = b"synthetic metadata"
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return stream.getvalue()


def _annotations_text(rows: list[tuple[str, str, str, str, str]]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(_ANNOTATION_HEADERS)
    writer.writerows(rows)
    return stream.getvalue()


def _checksum_text(paths: tuple[str, ...]) -> str:
    return "".join(f"{hashlib.sha256(path.encode()).hexdigest()}  {path}\n" for path in paths)


def _make_mobile_repo(
    root: Path,
    rows: list[tuple[str, str, str, str, str]],
    checksum_paths: tuple[str, ...],
) -> tuple[StudyPaths, DatasetRecord, PinFile, StudyMapping]:
    files = [
        FileSpec("annotations.csv", "metadata", _annotations_text(rows)),
        FileSpec("CHECKSUMS_files.sha256", "metadata", _checksum_text(checksum_paths), format="text", delimiter=None),
        FileSpec(
            "MobileJudgeBench-v1.0.0-metadata.tar.gz",
            "metadata",
            "synthetic archive placeholder",
            format="archive",
            delimiter=None,
        ),
    ]
    env = build_env(root, dataset_id=DATASET_ID, mapping=toy_mapping(DATASET_ID), files=files, timing=[])
    record_data = env.record.model_dump(mode="json")
    record_data["licence_entries"] = [licence_entry_data(covers=["metadata"], status="confirmed")]
    record_data["uncertainties"] = [
        {"id": "metadata-archive-members", "item": "synthetic members", "text": _metadata_text(), "acknowledged": None},
        {"id": "ui-tars-no-elements", "item": "synthetic missing elements", "text": _ui_uncertainty_text(), "acknowledged": None},
    ]
    record = DatasetRecord.model_validate(record_data)
    pin_data = env.pin.model_dump(mode="json")
    pin_data["status"] = "approved"
    pin_data["approval"] = {
        "by": "synthetic-owner",
        "date": "2026-12-03",
        "approved_revision": pin_data["revision"],
        "confirmed_query_urls": [],
        "approved_pin_sha256": None,
    }
    archive_bytes = _metadata_archive_bytes()
    archive_path = env.paths.raw_dir(DATASET_ID) / "MobileJudgeBench-v1.0.0-metadata.tar.gz"
    archive_path.write_bytes(archive_bytes)
    for entry in pin_data["entries"]:
        entry["url"] = "https://example.invalid/" + entry["path"]
        entry["sha256_label"] = "computed_by_download"
        entry["identifiers"] = []
        entry["unclassified"] = []
        entry["url_check"] = "no_query"
        if entry["path"] == "MobileJudgeBench-v1.0.0-metadata.tar.gz":
            entry["size"] = len(archive_bytes)
            entry["sha256"] = hashlib.sha256(archive_bytes).hexdigest()
    pin_data = data_with_digest(pin_data)
    pin = PinFile.model_validate(pin_data)
    folder = env.paths.study_dir(DATASET_ID)
    write_document(folder / "dataset_record.json", record)
    write_document(folder / "scope_decision.json", env.scope)
    write_document(folder / "pin_file.json", pin)
    (folder / "field_mapping.md").write_bytes(render_mapping(env.mapping).encode("utf-8"))
    return env.paths, record, pin, env.mapping


def _rows_for_eligibility() -> list[tuple[str, str, str, str, str]]:
    return [
        ("browser/agent-a/task-a", "browser", "agent-a", "task-a", "yes"),
        ("ui-tars/agent-b/task-b", "ui-tars", "agent-b", "task-b", "no"),
        ("android_arena/agent-c/task-c", "android_arena", "agent-c", "task-c", "yes"),
        ("missing/agent-d/task-d", "missing", "agent-d", "task-d", "no"),
        ("browser/agent-a/task-a", "browser", "agent-a", "task-a", "yes"),
    ]


def _paths_for_eligibility() -> tuple[str, ...]:
    return (
        "manifest.json",
        "trajectories/browser/agent-a/task-a/trajectory.json",
        "trajectories/browser/agent-a/task-a/ui_elements.json",
        "trajectories/ui-tars/agent-b/task-b/trajectory.json",
        "trajectories/android_arena/agent-c/task-c/trajectory.json",
        "trajectories/android_arena/agent-c/task-c/ui_elements.json",
        "trajectories/orphan/agent-e/task-e/trajectory.json",
    )


def test_checksum_index_reads_paths_without_opening_member_data(tmp_path: Path) -> None:
    path = tmp_path / "checksums.txt"
    path.write_text(_checksum_text(_paths_for_eligibility()), encoding="utf-8")

    index = read_checksum_index(path)

    assert index.line_count == 7
    assert index.trajectory_json_ids == frozenset(
        {"browser/agent-a/task-a", "ui-tars/agent-b/task-b", "android_arena/agent-c/task-c", "orphan/agent-e/task-e"}
    )
    assert index.ui_elements_ids == frozenset({"browser/agent-a/task-a", "android_arena/agent-c/task-c"})
    assert index.trajectory_ids == index.trajectory_json_ids


@pytest.mark.parametrize(
    "line",
    (
        "a  trajectories/a/b/c/trajectory.json\n",
        f"{'a' * 64} trajectories/a/b/c/trajectory.json\n",
        f"{'a' * 64}  trajectories/a/b/../trajectory.json\n",
    ),
)
def test_checksum_index_refuses_malformed_or_unsafe_lines(tmp_path: Path, line: str) -> None:
    path = tmp_path / "checksums.txt"
    path.write_text(line, encoding="utf-8")

    with pytest.raises(EligibilityError):
        read_checksum_index(path)


def test_build_eligibility_counts_duplicates_orphans_and_all_reasons(tmp_path: Path) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", _rows_for_eligibility(), _paths_for_eligibility())

    result = build_eligibility(paths, pin, record, mapping)

    assert result.eligible_ids == ["browser/agent-a/task-a"]
    assert [item.model_dump(mode="json") for item in result.excluded_items] == [
        {"item_id": "android_arena/agent-c/task-c", "reason_codes": ["androidarena_no_licence"]},
        {"item_id": "missing/agent-d/task-d", "reason_codes": ["trajectory_not_listed", "ui_elements_not_listed"]},
        {"item_id": "ui-tars/agent-b/task-b", "reason_codes": ["ui_elements_not_listed"]},
    ]
    assert result.counts.annotation_rows == 5
    assert result.counts.duplicate_annotation_rows == 1
    assert result.counts.checksum_only_trajectory_ids == 1
    assert result.counts.reason_counts == {
        "androidarena_no_licence": 1,
        "trajectory_not_listed": 1,
        "ui_elements_not_listed": 2,
    }
    assert result.metadata_archive_member_count == 7


@pytest.mark.parametrize(
    ("rows", "message"),
    (
        (
            [("bench/agent/task", "other", "agent", "task", "yes")],
            "identity mismatch",
        ),
        (
            [
                ("bench/agent/task", "bench", "agent", "task", "yes"),
                ("bench/agent/task", "bench", "agent", "task", "no"),
            ],
            "different labels",
        ),
    ),
)
def test_build_eligibility_stops_on_identity_or_duplicate_label_conflict(
    tmp_path: Path, rows: list[tuple[str, str, str, str, str]], message: str
) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", rows, ())

    with pytest.raises(EligibilityError, match=message):
        build_eligibility(paths, pin, record, mapping)


def test_eligibility_file_round_trip_and_source_hash_check(tmp_path: Path) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", _rows_for_eligibility(), _paths_for_eligibility())
    result = build_eligibility(paths, pin, record, mapping)
    target = paths.data / "processed" / DATASET_ID / "eligibility.json"

    write_eligibility(target, result)
    loaded = read_eligibility(target)
    verify_eligibility_sources(paths, pin, loaded)

    assert loaded == result
    raw_annotations = paths.raw_dir(DATASET_ID) / "annotations.csv"
    raw_annotations.write_bytes(raw_annotations.read_bytes() + b"\n")
    with pytest.raises(EligibilityError, match="raw file differs"):
        verify_eligibility_sources(paths, pin, loaded)


def test_record_exclusions_refuses_missing_and_changed_eligibility_sources(tmp_path: Path) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", _rows_for_eligibility(), _paths_for_eligibility())
    record_path = paths.study_dir(DATASET_ID) / "dataset_record.json"
    before = record_path.read_bytes()

    with pytest.raises(EligibilityError, match="eligibility.json is missing"):
        record_exclusions_script.record_exclusions(paths.root)
    assert record_path.read_bytes() == before

    result = build_eligibility(paths, pin, record, mapping)
    eligibility_path = paths.data / "processed" / DATASET_ID / "eligibility.json"
    write_eligibility(eligibility_path, result)
    raw_annotations = paths.raw_dir(DATASET_ID) / "annotations.csv"
    raw_annotations.write_bytes(raw_annotations.read_bytes() + b"\n")
    with pytest.raises(EligibilityError, match="raw file differs"):
        record_exclusions_script.record_exclusions(paths.root)
    assert record_path.read_bytes() == before


def test_record_exclusions_writes_sorted_counts_deterministically(tmp_path: Path) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", _rows_for_eligibility(), _paths_for_eligibility())
    result = build_eligibility(paths, pin, record, mapping)
    write_eligibility(paths.data / "processed" / DATASET_ID / "eligibility.json", result)
    record_path = paths.study_dir(DATASET_ID) / "dataset_record.json"

    document = record_exclusions_script.record_exclusions(paths.root)
    first = record_path.read_bytes()
    record_exclusions_script.record_exclusions(paths.root)
    second = record_path.read_bytes()
    updated = read_document(record_path, DatasetRecord)

    assert first == second
    assert updated.excluded_items == result.excluded_items
    assert document.counts.reason_counts == result.counts.reason_counts
    uncertainty = next(item for item in updated.uncertainties if item.id == "ui-tars-no-elements")
    assert "androidarena_no_licence=1" in uncertainty.text
    assert "trajectory_not_listed=1" in uncertainty.text
    assert "ui_elements_not_listed=2" in uncertainty.text
    assert [item.item_id for item in updated.excluded_items or []] == sorted(
        item.item_id for item in updated.excluded_items or []
    )


def test_load_study_writes_eligibility_only_under_processed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, record, pin, mapping = _make_mobile_repo(tmp_path / "repo", _rows_for_eligibility(), _paths_for_eligibility())
    result = build_eligibility(paths, pin, record, mapping)
    record_path = paths.study_dir(DATASET_ID) / "dataset_record.json"
    before = record_path.read_bytes()
    output = paths.data / "processed" / DATASET_ID
    documents = SimpleNamespace(record=record, scope=SimpleNamespace(), pin=pin, mapping=mapping, collect=())
    summary = LoadSummary(DATASET_ID, output, (), {}, {})

    monkeypatch.setattr(load_study, "read_documents", lambda _settings: documents)
    monkeypatch.setattr(load_study, "check_paths", lambda _documents: None)
    monkeypatch.setattr(load_study, "check_gates", lambda _documents: None)
    monkeypatch.setattr(load_study, "check_anchor", lambda *_args: None)
    monkeypatch.setattr(load_study, "build_eligibility", lambda *_args: result)
    monkeypatch.setattr(load_study, "read_sampled_archives", lambda *_args: None)  # covered in test_load_script.py
    monkeypatch.setattr(load_study, "_load", lambda _settings, _documents: summary)

    settings = Settings(DATASET_ID, paths.root, paths.study_dir(DATASET_ID) / "pin_file.json", paths.study_dir(DATASET_ID) / "field_mapping.md")
    assert load_study._run(settings, lambda _path: None) == 0

    eligibility_path = output / "eligibility.json"
    assert eligibility_path.is_file()
    assert read_eligibility(eligibility_path) == result
    assert record_path.read_bytes() == before
