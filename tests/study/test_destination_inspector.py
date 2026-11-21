"""Cross-OS tests of the destination checks with an injected inspector (no real links)."""

from __future__ import annotations

import builtins
import os
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study import snapshot
from annotation_autopsy.ingest.study.snapshot import (
    Inspection,
    ManifestError,
    SnapshotExistsError,
    UnsafeDestinationError,
    safe_destination,
    safe_snapshot_rename,
)

LINK = Inspection(exists=True, is_link=True)
JUNCTION = Inspection(exists=True, is_reparse_point=True, is_dir=True)
DIR = Inspection(exists=True, is_dir=True)


class FakeInspector:
    """Maps path -> Inspection or exception; every other path is missing."""

    def __init__(self, table: dict[Path, Inspection | Exception] | None = None) -> None:
        self.table = table or {}

    def __call__(self, path: Path) -> Inspection:
        entry = self.table.get(path)
        if entry is None:
            raise FileNotFoundError(str(path))
        if isinstance(entry, Exception):
            raise entry
        return entry


@pytest.fixture(autouse=True)
def no_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("a refused check must not create or write anything")

    monkeypatch.setattr(os, "mkdir", forbidden)
    monkeypatch.setattr(Path, "mkdir", forbidden)
    monkeypatch.setattr(builtins, "open", forbidden)


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    anchor = tmp_path / "raw"
    return anchor, anchor / "ds1"


def test_missing_components_are_accepted(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    dest = safe_destination(anchor, root, "a/b.csv", FakeInspector())
    assert dest == root / "a" / "b.csv"


def test_plain_directories_are_accepted(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    inspector = FakeInspector({anchor: DIR, root: DIR, root / "a": DIR})
    assert safe_destination(anchor, root, "a/b.csv", inspector) == root / "a" / "b.csv"


def test_bad_canonical_path_is_refused(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    with pytest.raises(ManifestError):
        safe_destination(anchor, root, "../x", FakeInspector())


@pytest.mark.parametrize("link", [LINK, JUNCTION])
@pytest.mark.parametrize("where", ["root", "parent", "anchor", "component", "file"])
def test_link_in_chain_is_refused(layout: tuple[Path, Path], where: str, link: Inspection) -> None:
    anchor, root = layout
    target = {
        "root": root,
        "parent": anchor,
        "anchor": anchor,
        "component": root / "a",
        "file": root / "a" / "b.csv",
    }[where]
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, root, "a/b.csv", FakeInspector({target: link}))
    assert caught.value.reason == "link"
    assert ascii(str(target)) == caught.value.path


def test_root_below_two_link_levels_is_refused(tmp_path: Path) -> None:
    anchor = tmp_path / "raw"
    root = anchor / "ds1" / "snapshots"
    for linked in (anchor / "ds1", root):
        with pytest.raises(UnsafeDestinationError) as caught:
            safe_destination(anchor, root, "f.csv", FakeInspector({linked: LINK}))
        assert caught.value.path == ascii(str(linked))


def test_link_pointing_inside_root_is_still_refused(layout: tuple[Path, Path]) -> None:
    anchor, root = layout
    inspector = FakeInspector({root / "alias": LINK, root / "real": DIR})
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, root, "alias/f.csv", inspector)
    assert caught.value.reason == "link"


def test_root_outside_anchor_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(tmp_path / "raw", tmp_path / "other", "f.csv", FakeInspector())
    assert caught.value.reason == "outside_anchor"


def test_destination_escaping_through_dotdot_in_root_is_refused(tmp_path: Path) -> None:
    anchor = tmp_path / "raw"
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, anchor / ".." / "elsewhere", "f.csv", FakeInspector())
    assert caught.value.reason == "outside_anchor"


def test_resolved_destination_outside_anchor_is_refused(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    anchor, root = layout

    def fake_realpath(path: Path) -> Path:
        return path if Path(path) == anchor else Path(anchor.parent / "escaped" / "f.csv")

    monkeypatch.setattr(snapshot, "_realpath", fake_realpath)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, root, "f.csv", FakeInspector())
    assert caught.value.reason == "outside_anchor"


@pytest.mark.parametrize("error", [PermissionError("denied"), OSError("odd")])
def test_inspection_errors_fail_closed(layout: tuple[Path, Path], error: OSError) -> None:
    anchor, root = layout
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, root, "f.csv", FakeInspector({root: error}))
    assert caught.value.reason == "cannot_inspect"
    assert caught.value.path == ascii(str(root))


def test_resolve_error_fails_closed(
    layout: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    anchor, root = layout

    def boom(path: Path) -> Path:
        raise OSError("cannot resolve")

    monkeypatch.setattr(snapshot, "_realpath", boom)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_destination(anchor, root, "f.csv", FakeInspector())
    assert caught.value.reason == "cannot_resolve"


# ---- safe_snapshot_rename ----


def _rename_paths(anchor: Path) -> tuple[Path, Path]:
    return anchor / "ds1" / "snapshots" / ".pending-x", anchor / "ds1" / "snapshots" / ("a" * 64)


def test_rename_accepts_missing_final(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    safe_snapshot_rename(anchor, pending, final, FakeInspector({pending: DIR}))


def test_rename_existing_snapshot_has_distinct_reason(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    with pytest.raises(SnapshotExistsError) as caught:
        safe_snapshot_rename(anchor, pending, final, FakeInspector({final: DIR, pending: DIR}))
    assert caught.value.reason == "existing_snapshot"
    assert caught.value.path == ascii(str(final))


def test_rename_link_at_final_is_refused_as_link_not_existing(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_snapshot_rename(anchor, pending, final, FakeInspector({final: LINK}))
    assert caught.value.reason == "link"
    assert not isinstance(caught.value, SnapshotExistsError)


def test_rename_link_at_pending_is_refused(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_snapshot_rename(anchor, pending, final, FakeInspector({pending: JUNCTION}))
    assert caught.value.reason == "link"
    assert caught.value.path == ascii(str(pending))


@pytest.mark.parametrize("level", ["ds1", "snapshots"])
def test_rename_link_in_parent_path_is_refused(layout: tuple[Path, Path], level: str) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    linked = final.parent if level == "snapshots" else anchor / "ds1"
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_snapshot_rename(anchor, pending, final, FakeInspector({linked: LINK}))
    assert caught.value.path == ascii(str(linked))


def test_rename_final_outside_anchor_is_refused(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, _final = _rename_paths(anchor)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_snapshot_rename(anchor, pending, anchor.parent / "x", FakeInspector())
    assert caught.value.reason == "outside_anchor"


def test_rename_inspection_error_fails_closed(layout: tuple[Path, Path]) -> None:
    anchor, _ = layout
    pending, final = _rename_paths(anchor)
    with pytest.raises(UnsafeDestinationError) as caught:
        safe_snapshot_rename(anchor, pending, final, FakeInspector({pending: PermissionError("x")}))
    assert caught.value.reason == "cannot_inspect"
