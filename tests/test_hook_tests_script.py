"""The focused save-hook runner: area selection, path handling and the overlap lock."""

from __future__ import annotations

from pathlib import Path

import pytest

import hook_tests as ht


@pytest.mark.parametrize(
    ("path", "area"),
    [
        ("src/annotation_autopsy/app/messages.py", "app"),
        ("src/annotation_autopsy/app/web/routes_import.py", "app"),
        ("src/annotation_autopsy/report/dossier_validate.py", "app"),
        ("tests/app/test_messages.py", "app"),
        ("tests/dossier/test_rules_c1_c5.py", "app"),
        ("tests/support/web_tools.py", "app"),
        ("tests/test_build_demo_samples_script.py", "app"),
        ("src/annotation_autopsy/model_answers/config.py", "model_answers"),
        ("src/annotation_autopsy/model_answers/providers/openai_rest.py", "model_answers"),
        ("tests/model_answers/test_boundaries.py", "model_answers"),
        ("scripts/run_model_answers.py", "model_answers"),
        ("scripts/compare_model_answers.py", "model_answers"),
        ("scripts/model_transport.py", "model_answers"),
        ("src/annotation_autopsy/model_answers_other/x.py", "other"),
        ("tests/model_answers_other/test_x.py", "other"),
        ("scripts/model_transport_x.py", "other"),
        ("scripts/sub/model_transport.py", "other"),
        ("scripts/run_app.py", "app"),
        ("scripts/fetch_study.py", "other"),
        ("src/annotation_autopsy/ingest/study/loader.py", "study"),
        ("tests/study/test_goemotions.py", "study"),
        ("tests/fixtures/study_goemotions.py", "study"),
        ("src/annotation_autopsy/ingest/loader.py", "other"),
        ("src/annotation_autopsy/reference/cohorts.py", "other"),
        ("tests/test_cohorts.py", "other"),
        ("pytest.ini", "other"),
    ],
)
def test_area_of_each_kind_of_path(path: str, area: str) -> None:
    assert ht.area_of(ht.relative_path(path)) == area


def test_absolute_and_windows_paths_are_made_relative(tmp_path: Path) -> None:
    absolute = ht.REPO_ROOT / "src" / "annotation_autopsy" / "app" / "messages.py"
    assert ht.relative_path(str(absolute)) == "src/annotation_autopsy/app/messages.py"
    assert ht.relative_path(f'"{absolute}"') == "src/annotation_autopsy/app/messages.py"
    assert ht.relative_path("src\\annotation_autopsy\\app\\messages.py") in {"src/annotation_autopsy/app/messages.py", "src\\annotation_autopsy\\app\\messages.py"}
    assert ht.relative_path(str(tmp_path / "x.py")) is None


def test_an_unsubstituted_placeholder_or_empty_path_falls_back_to_other() -> None:
    assert ht.relative_path("{{filePath}}") is None and ht.relative_path("") is None
    assert ht.area_of(None) == "other"


def test_hygiene_always_runs_first_and_only_once() -> None:
    for area in ("app", "study", "other"):
        targets = ht.test_targets(area)
        assert targets[0] == ht.HYGIENE and targets.count(ht.HYGIENE) == 1
    assert ht.test_targets("app") == (ht.HYGIENE, "tests/app", "tests/dossier", "tests/test_build_demo_samples_script.py")
    assert ht.test_targets("study") == (ht.HYGIENE,)
    other = ht.test_targets("other")
    assert all(t.startswith("tests/test_") for t in other) and "tests/test_cohorts.py" in other


def test_model_answers_area_runs_its_folder_and_hygiene_once(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, [], ["tests/model_answers/test_a.py", "tests/model_answers/sub/test_b.py"])
    for rel in ("src/annotation_autopsy/model_answers/config.py", "scripts/model_transport.py", "tests/model_answers/test_a.py"):
        assert ht.test_targets("model_answers", root, rel) == (ht.HYGIENE, "tests/model_answers")


def test_model_answers_area_runs_hygiene_only_while_the_folder_has_no_test_files(tmp_path: Path) -> None:
    missing = fake_repo(tmp_path / "missing", [], ["tests/test_project_hygiene.py"])
    assert ht.test_targets("model_answers", missing, "scripts/model_transport.py") == (ht.HYGIENE,)
    empty = fake_repo(tmp_path / "empty", [], ["tests/model_answers/__init__.py", "tests/model_answers/conftest.py"])
    assert (empty / "tests" / "model_answers").is_dir()
    assert ht.test_targets("model_answers", empty, "tests/model_answers/conftest.py") == (ht.HYGIENE,)


def test_the_other_areas_are_unchanged_by_the_model_answers_area(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/cohorts.py"], ["tests/test_cohorts.py", "tests/model_answers/test_a.py"])
    assert ht.test_targets("other", root, "src/pkg/cohorts.py") == (ht.HYGIENE, "tests/test_cohorts.py")
    assert ht.test_targets("app") == (ht.HYGIENE, "tests/app", "tests/dossier", "tests/test_build_demo_samples_script.py")
    assert ht.test_targets("study") == (ht.HYGIENE,)
    assert ht.ignored_options("model_answers") == ()


def test_main_runs_the_model_answers_area_without_ignores(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[list[str]] = []

    class Done:
        returncode = 0

    root = fake_repo(tmp_path / "repo", [], ["tests/model_answers/test_a.py"])
    monkeypatch.setattr(ht, "REPO_ROOT", root)
    monkeypatch.setattr(ht, "lock_path", lambda root=root: tmp_path / "hook.lock")
    monkeypatch.setattr(ht.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Done())
    assert ht.main(["scripts/model_transport.py"]) == 0
    assert seen[0][3:5] == [ht.HYGIENE, "tests/model_answers"] and not [a for a in seen[0] if a.startswith("--ignore=")]
    seen.clear()
    (root / "tests" / "model_answers" / "test_a.py").unlink()
    assert ht.main(["scripts/model_transport.py"]) == 0
    assert seen[0][3] == ht.HYGIENE and "tests/model_answers" not in seen[0]


def fake_repo(tmp_path: Path, modules: list[str], tests: list[str]) -> Path:
    for rel in [*modules, *tests]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("", encoding="utf-8")
    (tmp_path / "scripts").mkdir(exist_ok=True)
    return tmp_path


def test_other_area_runs_the_one_matching_test_file(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/cohorts.py", "src/pkg/mapping.py"], ["tests/test_cohorts.py", "tests/test_mapping.py"])
    assert ht.test_targets("other", root, "src/pkg/cohorts.py") == (ht.HYGIENE, "tests/test_cohorts.py")
    assert ht.test_targets("other", root, "tests/test_mapping.py") == (ht.HYGIENE, "tests/test_mapping.py")


def test_other_area_falls_back_to_the_full_set_when_nothing_matches(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/names.py", "src/pkg/cohorts.py"], ["tests/test_cohorts.py", "tests/test_other.py"])
    full = (ht.HYGIENE, "tests/test_cohorts.py", "tests/test_other.py")
    assert ht.test_targets("other", root, "src/pkg/names.py") == full
    assert ht.test_targets("other", root, "pytest.ini") == full
    assert ht.test_targets("other", root, None) == full


def test_other_area_falls_back_when_more_than_one_file_could_match(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/evidence.py"], ["tests/test_evidence.py", "tests/test_evidence_unchanged.py", "tests/test_other.py"])
    assert ht.matching_tests("src/pkg/evidence.py", root) == (("tests/test_evidence.py", "tests/test_evidence_unchanged.py"), False)
    assert ht.test_targets("other", root, "src/pkg/evidence.py") == (ht.HYGIENE, "tests/test_evidence.py", "tests/test_evidence_unchanged.py", "tests/test_other.py")


def test_other_area_falls_back_when_several_modules_share_the_name(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/loader.py", "src/pkg/sub/loader.py"], ["tests/test_loader.py", "tests/test_other.py"])
    assert ht.matching_tests("src/pkg/loader.py", root) == (("tests/test_loader.py",), True)
    assert ht.test_targets("other", root, "src/pkg/loader.py") == (ht.HYGIENE, "tests/test_loader.py", "tests/test_other.py")


def test_matching_is_deterministic(tmp_path: Path) -> None:
    root = fake_repo(tmp_path, ["src/pkg/cohorts.py"], ["tests/test_cohorts_b.py", "tests/test_cohorts_a.py"])
    first = ht.matching_tests("src/pkg/cohorts.py", root)
    assert first == ht.matching_tests("src/pkg/cohorts.py", root) == (("tests/test_cohorts_a.py", "tests/test_cohorts_b.py"), False)


def test_main_passes_the_saved_path_to_the_other_area(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[list[str]] = []

    class Done:
        returncode = 0

    monkeypatch.setattr(ht, "lock_path", lambda root=ht.REPO_ROOT: tmp_path / "hook.lock")
    monkeypatch.setattr(ht.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Done())
    assert ht.main(["src/annotation_autopsy/reference/cohorts.py"]) == 0
    assert seen[0][3:5] == [ht.HYGIENE, "tests/test_cohorts.py"] and not [a for a in seen[0] if a.startswith("--ignore=")]


def test_a_second_run_cannot_take_the_lock_while_the_first_holds_it(tmp_path: Path) -> None:
    lock = tmp_path / "hook.lock"
    first = ht.try_lock(lock)
    assert first is not None
    try:
        assert ht.try_lock(lock) is None
    finally:
        import os

        os.close(first)
    again = ht.try_lock(lock)
    assert again is not None
    import os

    os.close(again)


def test_the_saved_path_is_read_from_the_hook_payload() -> None:
    payload = '{"cwd": "x", "file_path": "src/annotation_autopsy/app/messages.py", "hook_event_name": "PostFileSave", "session_id": "s"}'
    assert ht.path_from_payload(payload) == ("src/annotation_autopsy/app/messages.py", ["cwd", "file_path", "hook_event_name", "session_id"])
    nested = '{"event": {"files": ["tests/app/test_messages.py"]}}'
    assert ht.path_from_payload(nested)[0] == "tests/app/test_messages.py"
    assert ht.path_from_payload("not json") == (None, [])
    assert ht.path_from_payload('{"file_path": "{{filePath}}"}')[0] is None


def test_main_uses_the_payload_when_no_argument_is_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[list[str]] = []

    class Done:
        returncode = 0

    monkeypatch.setattr(ht, "lock_path", lambda root=ht.REPO_ROOT: tmp_path / "hook.lock")
    monkeypatch.setattr(ht.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Done())
    assert ht.main([], stdin_text='{"file_path": "src/annotation_autopsy/report/dossier_validate.py"}') == 0
    assert "tests/app" in seen[0]


def test_main_skips_when_the_lock_is_held(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(ht, "try_lock", lambda path: None)
    monkeypatch.setattr(ht, "log_run", lambda *a, **k: None)
    monkeypatch.setattr(ht.subprocess, "run", lambda *a, **k: pytest.fail("pytest must not start"))
    assert ht.main(["src/annotation_autopsy/app/messages.py"]) == 0
    assert "skipped" in capsys.readouterr().out


def test_main_runs_pytest_on_the_area_targets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[list[str]] = []

    class Done:
        returncode = 0

    monkeypatch.setattr(ht, "lock_path", lambda root=ht.REPO_ROOT: tmp_path / "hook.lock")
    assert ht.lock_path().with_suffix(".log") == tmp_path / "hook.log"
    monkeypatch.setattr(ht.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Done())
    assert ht.main(["tests/app/test_messages.py"]) == 0
    assert seen[0][3:7] == [ht.HYGIENE, "tests/app", "tests/dossier", "tests/test_build_demo_samples_script.py"]
    assert "not real_data" in seen[0] and "--hypothesis-profile=hook" in seen[0]
    assert [a for a in seen[0] if a.startswith("--ignore=")] == [f"--ignore={p}" for p in ht.HOOK_SKIPPED_APP_TESTS]


def test_only_the_app_area_leaves_out_the_six_whole_journey_modules() -> None:
    assert ht.HOOK_SKIPPED_APP_TESTS == (
        "tests/app/test_journey.py",
        "tests/app/test_journey_decisions.py",
        "tests/app/test_wording_and_tone.py",
        "tests/app/test_escaping.py",
        "tests/app/test_boundaries.py",
        "tests/app/test_a11y_screens.py",
    )
    assert all((ht.REPO_ROOT / p).is_file() for p in ht.HOOK_SKIPPED_APP_TESTS)
    assert len(ht.ignored_options("app")) == 6 and ht.ignored_options("study") == () and ht.ignored_options("other") == ()
