"""Committed Scope_Decision check (local git only, read-only).

``scope_is_committed`` answers one question: is the Scope_Decision file in the working tree
tracked by git and identical to its committed content? It runs three fixed git argument lists
through an injectable runner: ``rev-parse --is-inside-work-tree`` (must print ``true``),
``ls-files --error-unmatch -- <path>`` (must succeed) and ``status --porcelain -- <path>``
(must print nothing). It never runs ``add``, ``commit``, ``push``, ``fetch`` or ``pull``.

What a pass proves: the file content equals the committed content of the repository.
What it does not prove: who made the commit, or that the owner approved the file. The owner's
review and commit is the approval; this check only stops ``pin_study.py`` from using an
uncommitted or modified Scope_Decision. It also does not make the licence gate approve
redirect hosts. A file marked ``assume-unchanged`` or ``skip-worktree`` can hide a change from
``status``. The check covers the Scope_Decision file only, and the default runner is
``identity.make_git_runner``.

A refusal names the file and gives one fixed reason. Git's own output is never included.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.identity import make_git_runner

Runner = Callable[[Sequence[str]], str]

REASON_GIT_FAILED = "git is unavailable or failed"
REASON_NOT_WORK_TREE = "the folder is not inside a git work tree"
REASON_NOT_TRACKED = "the file is not tracked by git"
REASON_UNCOMMITTED = "the file has uncommitted changes"
REASON_OUTSIDE = "the file is outside the repository folder"
REASONS: frozenset[str] = frozenset({
    REASON_GIT_FAILED, REASON_NOT_WORK_TREE, REASON_NOT_TRACKED, REASON_UNCOMMITTED, REASON_OUTSIDE,
})


@dataclass(frozen=True)
class CommitCheck:
    ok: bool
    reason: str


def _refuse(name: str, reason: str) -> CommitCheck:
    return CommitCheck(False, f"Scope_Decision {name} is not usable: {reason}.")


def _relative_posix(path: Path, repo_root: Path) -> str | None:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def scope_is_committed(path: Path, repo_root: Path, run: Runner | None = None) -> CommitCheck:
    """Return ``CommitCheck(True, "")`` only if ``path`` is tracked and has no change."""
    rel = _relative_posix(path, repo_root)
    if rel is None or rel in ("", "."):
        return _refuse(str(path), REASON_OUTSIDE)
    runner = run if run is not None else make_git_runner(repo_root)
    try:
        inside = runner(["rev-parse", "--is-inside-work-tree"])
    except Exception:
        return _refuse(rel, REASON_GIT_FAILED)
    if not isinstance(inside, str):
        return _refuse(rel, REASON_GIT_FAILED)
    if inside.strip() != "true":
        return _refuse(rel, REASON_NOT_WORK_TREE)
    try:
        runner(["ls-files", "--error-unmatch", "--", rel])
    except Exception:
        return _refuse(rel, REASON_NOT_TRACKED)
    try:
        changes = runner(["status", "--porcelain", "--", rel])
    except Exception:
        return _refuse(rel, REASON_GIT_FAILED)
    if not isinstance(changes, str):
        return _refuse(rel, REASON_GIT_FAILED)
    if changes != "":
        return _refuse(rel, REASON_UNCOMMITTED)
    return CommitCheck(True, "")
