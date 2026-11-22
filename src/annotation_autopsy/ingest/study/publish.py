"""The only writer of results/study_datasets_validation/ (R10.12 to R10.15).

The gate runs first and touches nothing. Only after it passes are both files
rendered in memory and written with ``write_atomic_pair``. A refused, failed or
fixture run never writes, replaces or deletes anything. The input is the in-memory
check results; the gitignored working report is never read.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.publish import write_atomic_pair
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.docs import DatasetRecord
from annotation_autopsy.ingest.study.evidence import (
    build_study_evidence,
    can_publish_study,
    dirty_paths,
    evidence_files,
    render_study_markdown,
)
from annotation_autopsy.ingest.study.identity import GitRunner, StudyIdentity, tracked_changes

FIXTURE_REASON = "a fixture run is never published"

__all__ = ["PublishRefused", "publish_study_evidence"]


class PublishRefused(Exception):
    """The gate refused. ``reasons`` lists every violated condition."""

    def __init__(self, reasons: Sequence[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)


def _dirty(git: GitRunner, allowed: frozenset[str]) -> tuple[list[str], list[str]]:
    try:
        return dirty_paths(tracked_changes(git), allowed), []
    except (subprocess.CalledProcessError, OSError):
        return [], ["git status could not be read, so the tree is not known to be clean"]


def _bytes(evidence: Mapping[str, JsonValue]) -> tuple[bytes, bytes]:
    return (json.dumps(evidence, indent=2) + "\n").encode("utf-8"), render_study_markdown(evidence).encode("utf-8")


def publish_study_evidence(
    repo_root: Path,
    record: DatasetRecord,
    results: Sequence[StudyCheckResult],
    identity: StudyIdentity,
    input_issues: Sequence[str],
    git: GitRunner,
    *,
    fixture_run: bool = False,
    allowed_strings: Mapping[str, frozenset[str]] | None = None,
) -> tuple[Path, Path]:
    """Publish both files, or raise ``PublishRefused`` / ``EvidenceError`` having written nothing."""
    json_rel, md_rel = evidence_files(record.dataset_id)
    dirty, git_problems = _dirty(git, frozenset({json_rel, md_rel}))
    reasons = can_publish_study(results, identity, input_issues, dirty) + git_problems
    if fixture_run:
        reasons.append(FIXTURE_REASON)
    if reasons:
        raise PublishRefused(reasons)
    json_bytes, md_bytes = _bytes(build_study_evidence(results, identity, record, allowed_strings))
    json_path, md_path = repo_root / json_rel, repo_root / md_rel
    json_path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic_pair((json_path, json_bytes), (md_path, md_bytes))
    return json_path, md_path
