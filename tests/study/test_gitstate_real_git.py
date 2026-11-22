"""Real-git tests for scope_is_committed (assumption A14, task 5.12).

Each case builds its own fresh repository in its own tmp_path. The call under test always uses
the real default runner (run=None). Setup uses ``identity.make_git_runner`` with local commands only
(init, config, add, commit, update-index, rm): no remote, no network. User name, email and signing
are set in the temporary repository's own config. The global git config is neither read nor changed:
the process environment points it at an empty file for the duration of each test.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from annotation_autopsy.ingest.identity import make_git_runner
from annotation_autopsy.ingest.study import gitstate
from annotation_autopsy.ingest.study.gitstate import (
    REASON_GIT_FAILED,
    REASON_NOT_TRACKED,
    REASON_UNCOMMITTED,
    scope_is_committed,
)

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git is not installed: real-git tests cannot run"
)

REL = "scope_decision.json"


@pytest.fixture(autouse=True)
def isolated_git_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the user's global and system git config from every git call in the test."""
    empty = tmp_path / "empty_gitconfig"
    empty.write_bytes(b"")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # Stop git from discovering a repository above tmp_path.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def _new_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Create an initialised repository with one committed scope file; return (repo, file)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git = make_git_runner(repo)
    git(["init"])
    git(["config", "user.name", "Test User"])
    git(["config", "user.email", "test@example.invalid"])
    git(["config", "commit.gpgsign", "false"])
    git(["config", "core.autocrlf", "false"])
    target = repo / REL
    _write(target, '{"scope": "v1"}\n')
    git(["add", "--", REL])
    git(["commit", "-m", "add scope decision"])
    return repo, target


def test_1_committed_unchanged_file_passes(tmp_path: Path) -> None:
    repo, target = _new_repo(tmp_path)
    result = scope_is_committed(target, repo, run=None)
    assert result.ok is True
    assert result.reason == ""


def test_2_modified_after_commit_is_refused(tmp_path: Path) -> None:
    repo, target = _new_repo(tmp_path)
    _write(target, '{"scope": "v2"}\n')
    result = scope_is_committed(target, repo, run=None)
    assert result.ok is False
    assert "uncommitted changes" in result.reason
    assert REASON_UNCOMMITTED in result.reason


def test_3_staged_but_not_committed_is_refused(tmp_path: Path) -> None:
    repo, _ = _new_repo(tmp_path)
    git = make_git_runner(repo)
    staged = repo / "staged_scope.json"
    _write(staged, '{"scope": "new"}\n')
    git(["add", "--", "staged_scope.json"])
    result = scope_is_committed(staged, repo, run=None)
    assert result.ok is False
    assert REASON_UNCOMMITTED in result.reason


def test_3b_staged_edit_of_committed_file_is_refused(tmp_path: Path) -> None:
    repo, target = _new_repo(tmp_path)
    git = make_git_runner(repo)
    _write(target, '{"scope": "v2 staged"}\n')
    git(["add", "--", REL])
    result = scope_is_committed(target, repo, run=None)
    assert result.ok is False
    assert "uncommitted changes" in result.reason


def test_4_untracked_file_is_refused(tmp_path: Path) -> None:
    repo, _ = _new_repo(tmp_path)
    untracked = repo / "untracked_scope.json"
    _write(untracked, '{"scope": "x"}\n')
    result = scope_is_committed(untracked, repo, run=None)
    assert result.ok is False
    assert "not tracked" in result.reason
    assert REASON_NOT_TRACKED in result.reason


def test_5_deleted_after_commit_is_refused(tmp_path: Path) -> None:
    repo, target = _new_repo(tmp_path)
    target.unlink()
    result = scope_is_committed(target, repo, run=None)
    assert result.ok is False


def test_6_folder_that_is_not_a_work_tree_is_refused(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    target = plain / REL
    _write(target, '{"scope": "v1"}\n')
    result = scope_is_committed(target, plain, run=None)
    assert result.ok is False
    # The real runner uses check=True, so `git rev-parse --is-inside-work-tree` exiting non-zero
    # outside a work tree raises. scope_is_committed reports that as a git failure, not as
    # "not inside a git work tree".
    assert REASON_GIT_FAILED == "git is unavailable or failed"
    assert "git is unavailable or failed" in result.reason


def test_7_path_outside_repository_is_refused_before_any_git_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = _new_repo(tmp_path)
    outside = tmp_path / "outside.json"
    _write(outside, '{"scope": "x"}\n')
    calls: list[Path] = []

    def spy(repo_root: Path):  # noqa: ANN202
        calls.append(repo_root)
        raise AssertionError("make_git_runner must not be called for a path outside the repository")

    monkeypatch.setattr(gitstate, "make_git_runner", spy)
    result = scope_is_committed(outside, repo, run=None)
    assert result.ok is False
    assert gitstate.REASON_OUTSIDE in result.reason
    assert calls == []


def test_8_known_limitation_assume_unchanged_hides_a_modification(tmp_path: Path) -> None:
    """DOCUMENTED LIMITATION, not a protection: an owner can hide a change from git.

    After ``git update-index --assume-unchanged`` a modified file reports no change in
    ``git status``, so scope_is_committed passes it. This test records that behaviour. It must
    not be read as a guarantee that a passing file equals its committed content.
    """
    repo, target = _new_repo(tmp_path)
    git = make_git_runner(repo)
    git(["update-index", "--assume-unchanged", "--", REL])
    _write(target, '{"scope": "hidden change"}\n')
    result = scope_is_committed(target, repo, run=None)
    assert result.ok is True
    assert result.reason == ""
