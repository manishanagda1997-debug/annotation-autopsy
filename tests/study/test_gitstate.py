"""Tests for the committed Scope_Decision check. A fake runner only: no git, no subprocess, no network."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.gitstate import (
    REASON_GIT_FAILED,
    REASON_NOT_TRACKED,
    REASON_NOT_WORK_TREE,
    REASON_OUTSIDE,
    REASON_UNCOMMITTED,
    REASONS,
    CommitCheck,
    scope_is_committed,
)

REL = "data/study_datasets/demo/scope_decision.json"
SECRET = "SECRET-GIT-OUTPUT"


class FakeRunner:
    """Answers the three fixed commands; a value that is an Exception is raised."""

    def __init__(self, inside: object = "true\n", tracked: object = "", status: object = "") -> None:
        self.answers = {"rev-parse": inside, "ls-files": tracked, "status": status}
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[str]) -> str:
        self.calls.append(list(args))
        answer = self.answers[args[0]]
        if isinstance(answer, BaseException):
            raise answer
        return answer  # type: ignore[return-value]


def _check(tmp_path: Path, runner: FakeRunner) -> CommitCheck:
    return scope_is_committed(tmp_path / REL, tmp_path, runner)


def test_clean_tracked_file_passes_with_three_fixed_calls(tmp_path: Path) -> None:
    runner = FakeRunner()
    assert _check(tmp_path, runner) == CommitCheck(True, "")
    assert runner.calls == [
        ["rev-parse", "--is-inside-work-tree"],
        ["ls-files", "--error-unmatch", "--", REL],
        ["status", "--porcelain", "--", REL],
    ]


@pytest.mark.parametrize(
    "status_line",
    ["?? " + REL, " M " + REL, "M  " + REL, "MM " + REL, "A  " + REL, " D " + REL, "R  old -> " + REL],
)
def test_any_status_line_is_refused(tmp_path: Path, status_line: str) -> None:
    result = _check(tmp_path, FakeRunner(status=status_line + "\n"))
    assert not result.ok and REASON_UNCOMMITTED in result.reason and REL in result.reason


def test_untracked_file_is_refused(tmp_path: Path) -> None:
    runner = FakeRunner(tracked=RuntimeError(SECRET))
    result = _check(tmp_path, runner)
    assert not result.ok and REASON_NOT_TRACKED in result.reason and REL in result.reason
    assert len(runner.calls) == 2


@pytest.mark.parametrize("inside", ["false\n", "", "maybe\n"])
def test_not_a_work_tree_is_refused(tmp_path: Path, inside: str) -> None:
    result = _check(tmp_path, FakeRunner(inside=inside))
    assert not result.ok and REASON_NOT_WORK_TREE in result.reason and REL in result.reason


@pytest.mark.parametrize("error", [FileNotFoundError(SECRET), OSError(SECRET), RuntimeError(SECRET)])
def test_runner_errors_are_refused(tmp_path: Path, error: Exception) -> None:
    for runner in (FakeRunner(inside=error), FakeRunner(status=error)):
        result = _check(tmp_path, runner)
        assert not result.ok and REASON_GIT_FAILED in result.reason and REL in result.reason
        assert SECRET not in result.reason


def test_unexpected_output_type_is_refused(tmp_path: Path) -> None:
    assert not _check(tmp_path, FakeRunner(status=None)).ok
    assert not _check(tmp_path, FakeRunner(inside=None)).ok


def test_file_outside_repository_is_refused_without_git_call(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    runner = FakeRunner()
    result = scope_is_committed(tmp_path / "other" / "scope.json", repo, runner)
    assert not result.ok and REASON_OUTSIDE in result.reason and "scope.json" in result.reason
    assert runner.calls == []


def test_reason_never_contains_git_output(tmp_path: Path) -> None:
    result = _check(tmp_path, FakeRunner(status=" M " + SECRET + "\n"))
    assert not result.ok and SECRET not in result.reason


_outcome = st.sampled_from(["ok", "bad", "error"])


@settings(max_examples=60, deadline=None)
@given(inside=_outcome, tracked=st.sampled_from(["ok", "error"]), status=_outcome)
def test_property_43_passes_only_when_all_three_commands_are_clean(inside: str, tracked: str, status: str) -> None:
    """**Validates: Requirements 3.44**"""
    root = Path("repo-root-for-property")
    answers = {
        "inside": {"ok": "true\n", "bad": "false\n", "error": FileNotFoundError(SECRET)}[inside],
        "tracked": {"ok": "", "error": RuntimeError(SECRET)}[tracked],
        "status": {"ok": "", "bad": " M x\n", "error": OSError(SECRET)}[status],
    }
    runner = FakeRunner(answers["inside"], answers["tracked"], answers["status"])
    result = scope_is_committed(root / REL, root, runner)
    should_pass = (inside, tracked, status) == ("ok", "ok", "ok")
    assert result.ok is should_pass
    assert SECRET not in result.reason
    if not should_pass:
        assert REL in result.reason and any(r in result.reason for r in REASONS)
    assert all(call[0] in {"rev-parse", "ls-files", "status"} for call in runner.calls)
