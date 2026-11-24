"""Task 5.4: the bundle writer script."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_demo_samples as bds


def fake_root(tmp_path: Path) -> Path:
    marker = tmp_path / bds.ROOT_MARKER
    marker.parent.mkdir(parents=True)
    marker.write_text("marker", encoding="utf-8")
    return tmp_path


def files_under(root: Path) -> set[Path]:
    return {p.relative_to(root) for p in root.rglob("*") if p.is_file() and not p.is_relative_to(root / ".kiro")}


def test_script_writes_exactly_the_planned_files_to_a_temporary_root(tmp_path: Path) -> None:
    root = fake_root(tmp_path)
    changed = bds.build(root)
    planned = bds.planned_files()
    assert set(changed) == set(planned) == files_under(root)
    assert all((root / rel).read_bytes() == data for rel, data in planned.items())


def test_script_is_idempotent_and_byte_stable(tmp_path: Path) -> None:
    root = fake_root(tmp_path)
    bds.build(root)
    first = {rel: (root / rel).read_bytes() for rel in files_under(root)}
    assert bds.build(root) == []
    assert {rel: (root / rel).read_bytes() for rel in files_under(root)} == first


def test_script_rewrites_only_a_changed_file(tmp_path: Path) -> None:
    root = fake_root(tmp_path)
    bds.build(root)
    target = root / "data" / "demo_samples" / "dossiers" / "S01.dossier.json"
    target.write_bytes(b"changed")
    assert bds.build(root) == [Path("data") / "demo_samples" / "dossiers" / "S01.dossier.json"]


def test_script_does_not_write_outside_the_two_target_folders(tmp_path: Path) -> None:
    root = fake_root(tmp_path)
    bds.build(root)
    for rel in files_under(root):
        assert rel.is_relative_to(Path("data") / "demo_samples") or rel.is_relative_to(Path("tests") / "fixtures" / "dossiers"), rel


def test_script_refuses_a_folder_that_is_not_the_repository_root(tmp_path: Path) -> None:
    with pytest.raises(bds.BuildError, match="not the repository root"):
        bds.build(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_manifest_lists_every_file_with_its_hash(tmp_path: Path) -> None:
    import json

    from annotation_autopsy.report.constructed_samples import sha256_hex

    root = fake_root(tmp_path)
    bds.build(root)
    for folder in (Path("data") / "demo_samples", Path("tests") / "fixtures" / "dossiers"):
        manifest = json.loads((root / folder / "manifest.json").read_text(encoding="utf-8"))
        listed = {Path(e["path"]): e["sha256"] for e in manifest["files"]}
        on_disk = {p.relative_to(root / folder) for p in (root / folder).rglob("*") if p.is_file() and p.name != "manifest.json"}
        assert set(listed) == on_disk
        for rel, digest in listed.items():
            assert sha256_hex((root / folder / rel).read_bytes()) == digest
        assert manifest["data_provenance"]["kind"] == "constructed_demonstration"


def test_main_rejects_arguments(capsys: pytest.CaptureFixture[str]) -> None:
    assert bds.main(["--anything"]) == 2
