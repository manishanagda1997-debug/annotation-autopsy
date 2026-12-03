"""Stage 11 task 1: source loading and results configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.app.results.config import ResultsConfig, ResultsConfigError, results_config_from_env
from annotation_autopsy.app.results.sources import Unit, read_json
from annotation_autopsy.app.web.config import demo_config


def test_absent_file_is_pending(tmp_path: Path) -> None:
    unit = Unit("u")
    assert read_json(unit, tmp_path / "missing.json", "missing.json") is None and unit.state == "pending"


def test_invalid_file_is_error_without_content(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("secretcontent{")
    unit = Unit("u")
    read_json(unit, tmp_path / "bad.json", "bad.json")
    assert unit.state == "error" and "secretcontent" not in repr(unit.failures)


@pytest.mark.parametrize("order", [("missing", "bad"), ("bad", "missing")])
def test_invalid_beats_missing_in_any_loader_order(tmp_path: Path, order: tuple[str, str]) -> None:
    (tmp_path / "bad.json").write_text("{")
    unit = Unit("u")
    for name in order:
        read_json(unit, tmp_path / f"{name}.json", f"{name}.json")
    assert unit.state == "error"


def test_all_failed_checks_are_listed(tmp_path: Path) -> None:
    for name in ("a", "b"):
        (tmp_path / f"{name}.json").write_text("{")
    unit = Unit("u")
    for name in ("a", "b"):
        read_json(unit, tmp_path / f"{name}.json", f"{name}.json")
    assert [f.file for f in unit.failures] == ["a.json", "b.json"]


def test_demo_config_has_no_results_folders(tmp_path: Path) -> None:
    results = demo_config(decisions_dir=tmp_path).results
    assert results is not None and results.engine_dev_record_folder is None and results.heldout_record_folder is None
    assert results.protected_store is None


def test_protected_store_inside_repo_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ResultsConfigError):
        ResultsConfig(repo_root=tmp_path, protected_store=tmp_path / "store")
    assert ResultsConfig(repo_root=tmp_path / "repo", protected_store=tmp_path / "store").protected_store is not None


def test_folders_come_from_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AA_ENGINE_DEV_RECORD_FOLDER", str(tmp_path / "records"))
    monkeypatch.delenv("AA_HELDOUT_RECORD_FOLDER", raising=False)
    config = results_config_from_env(tmp_path / "repo")
    assert config.engine_dev_record_folder == tmp_path / "records" and config.heldout_record_folder is None
