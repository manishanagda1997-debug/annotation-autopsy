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
