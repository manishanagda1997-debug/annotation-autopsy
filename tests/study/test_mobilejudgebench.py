"""MobileJudgeBench synthetic tests (Requirements 23.16, 23.17 and 23.26)."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from annotation_autopsy.ingest.study.archives import open_archive, read_permitted
from annotation_autopsy.ingest.study.checks.mobilejudgebench import (
    NAME_MEMBERS_READABLE,
    build_catalogue,
    check_members_readable,
)
from annotation_autopsy.ingest.study.field_mapping import MappedColumn, SOURCE_NULL, apply_missing_code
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


def test_members_readable_catalogue_uses_counts_without_reopening_archives(tmp_path: Path) -> None:
    ctx = SimpleNamespace(
        processed_dir=tmp_path,
        cache={
            "load_checks": {
                "counts": {
                    "mobilejudgebench.permitted_members.expected": 2,
                    "mobilejudgebench.permitted_members.opened": 2,
                    "mobilejudgebench.trajectory_shortfalls": 0,
                }
            }
        },
    )

    result = check_members_readable(ctx)  # type: ignore[arg-type]
    specs = build_catalogue()

    assert [spec.names[0] for spec in specs] == [NAME_MEMBERS_READABLE]
    assert result[0].status == "pass"
    assert result[0].observed == {"opened_members": 2, "trajectory_shortfalls": 0}


def test_members_readable_reports_shortfalls() -> None:
    ctx = SimpleNamespace(
        processed_dir=Path("."),
        cache={
            "load_checks": {
                "counts": {
                    "mobilejudgebench.permitted_members.expected": 2,
                    "mobilejudgebench.permitted_members.opened": 1,
                    "mobilejudgebench.trajectory_shortfalls": 1,
                }
            }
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
    }


def test_members_readable_is_not_verifiable_before_loader_counts_exist(tmp_path: Path) -> None:
    ctx = SimpleNamespace(processed_dir=tmp_path, cache={"load_checks": {"counts": {}}})

    result = check_members_readable(ctx)  # type: ignore[arg-type]

    assert result[0].status == "not_verifiable"
    assert result[0].reason == "No MobileJudgeBench archive-read counts are present in load_checks.json."