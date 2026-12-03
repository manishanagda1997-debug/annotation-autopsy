"""Tests for scripts/feedback_cleanup.py (synthetic store only)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "feedback_cleanup.py"


def _load():
    spec = importlib.util.spec_from_file_location("feedback_cleanup", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def store_dir(tmp_path: Path) -> Path:
    root = tmp_path / "store"
    root.mkdir()
    os.chmod(root, 0o700)
    return root


def _expired_outcome(store_dir: Path) -> Path:
    _load().main(["--store", str(store_dir)])  # first check prepares the store folders
    path = store_dir / "outcomes" / ("a" * 64 + ".json")
    path.write_text("{}", encoding="utf-8")
    os.utime(path, (0, 0))
    return path


def test_dry_run_lists_and_changes_nothing(store_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _expired_outcome(store_dir)
    capsys.readouterr()
    before = sorted(str(p) for p in store_dir.rglob("*"))
    assert _load().main(["--store", str(store_dir)]) == 0
    assert sorted(str(p) for p in store_dir.rglob("*")) == before
    out = capsys.readouterr().out
    assert "would remove 1 file(s)" in out and f"outcomes/{path.name}" in out


def test_confirm_removes_with_logged_start_and_finish(store_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _expired_outcome(store_dir)
    capsys.readouterr()
    assert _load().main(["--store", str(store_dir), "--confirm"]) == 0
    assert not path.exists()
    assert capsys.readouterr().out.startswith("removed 1 file(s)")
    actions = sorted(__import__("json").loads(p.read_text())["action"] for p in (store_dir / "access_log").glob("*.json"))
    assert "cleanup_started" in actions and "cleanup_completed" in actions


def test_store_inside_repo_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert _load().main(["--store", str(REPO_ROOT / "results")]) == 3
    assert "REFUSED" in capsys.readouterr().err
