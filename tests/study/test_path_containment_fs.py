"""Real file-system tests of the destination checks (symlinks and, on Windows, junctions).

Link cases are skipped with a visible reason where the machine does not allow links.
"""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.snapshot import (
    SnapshotExistsError,
    UnsafeDestinationError,
    ensure_anchor,
    safe_destination,
    safe_snapshot_rename,
)


def _probe_symlink() -> str | None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "t"
        target.mkdir()
        try:
            os.symlink(target, Path(tmp) / "l", target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            return f"symlink not permitted on this machine: {exc}"
    return None


_SYMLINK_SKIP = _probe_symlink()
needs_symlink = pytest.mark.skipif(_SYMLINK_SKIP is not None, reason=_SYMLINK_SKIP or "")
needs_junction = pytest.mark.skipif(sys.platform != "win32", reason="junctions exist on Windows only")


def _symlink(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, link, target_is_directory=target.is_dir())


def _junction(link: Path, target: Path) -> None:
    import _winapi  # type: ignore[import-not-found]

    link.parent.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(target), str(link))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot_tree(base: Path) -> list[str]:
    return sorted(str(p.relative_to(base)) for p in base.rglob("*"))


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    anchor = tmp_path / "raw"
    root = anchor / "ds1"
    root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("keep me", encoding="utf-8")
    inner = root / "real"
    inner.mkdir()
    return {"tmp": tmp_path, "anchor": anchor, "root": root, "outside": outside,
            "sentinel": sentinel, "inner": inner}


def _assert_untouched(w: dict[str, Path], before_digest: str, before_tree: list[str]) -> None:
    assert _digest(w["sentinel"]) == before_digest
    assert _snapshot_tree(w["tmp"]) == before_tree


def _refused(w: dict[str, Path], call: Callable[[], object], bad: Path) -> None:
    digest, tree = _digest(w["sentinel"]), _snapshot_tree(w["tmp"])
    with pytest.raises(UnsafeDestinationError) as caught:
        call()
    assert caught.value.path == ascii(str(bad))
    _assert_untouched(w, digest, tree)


@needs_symlink
def test_symlink_inside_root_pointing_outside(world: dict[str, Path]) -> None:
    bad = world["root"] / "alias"
    _symlink(bad, world["outside"])
    _refused(world, lambda: safe_destination(world["anchor"], world["root"], "alias/f.csv"), bad)


@needs_symlink
def test_symlink_as_directory_component(world: dict[str, Path]) -> None:
    bad = world["root"] / "sub" / "dir"
    _symlink(bad, world["outside"])
    _refused(world, lambda: safe_destination(world["anchor"], world["root"], "sub/dir/f.csv"), bad)


@needs_symlink
def test_symlink_at_final_file_destination(world: dict[str, Path]) -> None:
    bad = world["root"] / "f.csv"
    _symlink(bad, world["sentinel"])
    _refused(world, lambda: safe_destination(world["anchor"], world["root"], "f.csv"), bad)


@needs_symlink
def test_link_pointing_inside_root_is_still_refused(world: dict[str, Path]) -> None:
    bad = world["root"] / "alias"
    _symlink(bad, world["inner"])
    _refused(world, lambda: safe_destination(world["anchor"], world["root"], "alias/f.csv"), bad)


@needs_junction
def test_junction_as_directory_component(world: dict[str, Path]) -> None:
    bad = world["root"] / "jct"
    try:
        _junction(bad, world["outside"])
    except OSError as exc:
        pytest.skip(f"junction not permitted on this machine: {exc}")
    _refused(world, lambda: safe_destination(world["anchor"], world["root"], "jct/f.csv"), bad)


@needs_symlink
def test_link_at_destination_root(world: dict[str, Path]) -> None:
    root = world["anchor"] / "ds2"
    _symlink(root, world["outside"])
    _refused(world, lambda: safe_destination(world["anchor"], root, "f.csv"), root)


@needs_symlink
def test_link_in_parent_path_of_root(world: dict[str, Path]) -> None:
    bad = world["anchor"] / "ds3"
    _symlink(bad, world["outside"])
    root = bad / "snapshots"
    _refused(world, lambda: safe_destination(world["anchor"], root, "f.csv"), bad)


@needs_symlink
def test_link_at_final_snapshot_destination(world: dict[str, Path]) -> None:
    pending = world["root"] / "snapshots" / ".pending"
    pending.mkdir(parents=True)
    final = world["root"] / "snapshots" / ("b" * 64)
    _symlink(final, world["outside"])
    _refused(world, lambda: safe_snapshot_rename(world["anchor"], pending, final), final)


@needs_symlink
def test_link_planted_at_pending_folder(world: dict[str, Path]) -> None:
    snapshots = world["root"] / "snapshots"
    snapshots.mkdir()
    pending = snapshots / ".pending"
    _symlink(pending, world["outside"])
    final = snapshots / ("c" * 64)
    _refused(world, lambda: safe_snapshot_rename(world["anchor"], pending, final), pending)


def test_real_existing_snapshot_is_refused_distinctly(world: dict[str, Path]) -> None:
    snapshots = world["root"] / "snapshots"
    pending = snapshots / ".pending"
    final = snapshots / ("d" * 64)
    pending.mkdir(parents=True)
    final.mkdir()
    with pytest.raises(SnapshotExistsError):
        safe_snapshot_rename(world["anchor"], pending, final)


def test_real_safe_destination_without_links(world: dict[str, Path]) -> None:
    dest = safe_destination(world["anchor"], world["root"], "a/b.csv")
    assert dest == world["root"] / "a" / "b.csv"
    safe_snapshot_rename(
        world["anchor"], world["root"] / "p", world["root"] / "snapshots" / ("e" * 64)
    )

# ---------------------------------------------------------------------------
# Anchor: data/ and data/raw/ (R3.40, R3.41), real file system
# ---------------------------------------------------------------------------
def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    return repo


@needs_symlink
def test_anchor_data_symlink_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    real = tmp_path / "elsewhere"
    (real / "raw").mkdir(parents=True)
    _symlink(repo / "data", real)
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, True)
    assert caught.value.reason == "link"


@needs_symlink
def test_anchor_raw_symlink_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "data").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _symlink(repo / "data" / "raw", outside)
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, True)
    assert caught.value.reason == "link"
    assert list(outside.iterdir()) == []


@needs_junction
def test_anchor_data_junction_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    real = tmp_path / "elsewhere"
    (real / "raw").mkdir(parents=True)
    _junction(repo / "data", real)
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, True)
    assert caught.value.reason == "link"


@needs_junction
def test_anchor_raw_junction_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "data").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _junction(repo / "data" / "raw", outside)
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, True)
    assert caught.value.reason == "link"
    assert list(outside.iterdir()) == []


def test_anchor_missing_raw_is_created_only_after_whole_list_ok(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "data").mkdir()
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, False)
    assert caught.value.reason == "whole_list_not_ok"
    assert not (repo / "data" / "raw").exists()
    anchor = ensure_anchor(repo, True)
    assert anchor.is_dir() and not anchor.is_symlink()
    assert anchor == Path(os.path.realpath(repo / "data" / "raw"))


def test_anchor_missing_data_is_never_created(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    with pytest.raises(UnsafeDestinationError) as caught:
        ensure_anchor(repo, True)
    assert caught.value.reason == "missing_data_dir"
    assert not (repo / "data").exists()


def test_anchor_ordinary_folder_passes(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "data" / "raw").mkdir(parents=True)
    assert ensure_anchor(repo, False) == Path(os.path.realpath(repo / "data" / "raw"))
