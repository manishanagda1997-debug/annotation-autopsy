"""Dataset identity for the evidence report: hashes from bytes, git revision, UTC time. Standard library only."""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.ingest.evidence import DatasetIdentity, EvidenceError
from annotation_autopsy.ingest.sources import COMMIT

GitRunner = Callable[[Sequence[str]], str]
_HEX40 = re.compile(r"[0-9a-f]{40}")


def make_git_runner(repo: Path) -> GitRunner:
    def run(args: Sequence[str]) -> str:
        done = subprocess.run(["git", *args], capture_output=True, text=True, check=True, cwd=repo)
        return done.stdout

    return run


def format_utc(moment: datetime) -> str:
    """Aware datetime -> UTC with whole seconds and a trailing Z."""
    if moment.tzinfo is None:
        raise ValueError("a timezone-aware datetime is required")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(path: Path) -> tuple[int, str]:
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


def read_revision(git: GitRunner) -> str:
    revision = git(["rev-parse", "HEAD"]).strip()
    if not _HEX40.fullmatch(revision):
        raise EvidenceError(f"git rev-parse HEAD did not return a 40-character hash: {revision!r}")
    return revision


def collect_identity(
    raw_csv: Path, raw_readme: Path, cohort_file: Path, git: GitRunner, now: Callable[[], datetime] = utc_now
) -> DatasetIdentity:
    csv_size, csv_sha = _hash(raw_csv)
    _, readme_sha = _hash(raw_readme)
    _, cohort_sha = _hash(cohort_file)
    return DatasetIdentity(csv_sha, csv_size, readme_sha, COMMIT, cohort_sha, format_utc(now()), read_revision(git))


def tracked_changes(git: GitRunner) -> str:
    return git(["status", "--porcelain=v1", "--untracked-files=no"])