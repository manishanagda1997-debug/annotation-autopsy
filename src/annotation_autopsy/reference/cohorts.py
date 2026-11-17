"""The three rater cohorts, built from the dataset authors' own removed-rater list.

The 19 removed raters are human participants flagged by the dataset authors for
quality concerns. The list is taken from the pinned DICES-350 README, in README
order, as strings. The project never chooses which raters to exclude.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.sources import COMMIT, README_SOURCE, SourceFile

COHORT_NAMES: tuple[str, ...] = ("retained_104", "removed_19", "all_123")
LIST_VARIABLE = "removed_raters_350"
HEADING = re.compile(r"^#+\s*Removed raters\b", re.MULTILINE)
LIST_LITERAL = re.compile(LIST_VARIABLE + r"\s*=\s*(\[[^\[\]]*\])", re.S)
DESCRIPTION = (
    "retained_104: raters kept by the dataset authors (main reference cohort). "
    "removed_19: human participants flagged by the dataset authors for quality concerns. "
    "all_123: every rater in the dataset (sensitivity analysis)."
)


class CohortError(Exception):
    """A cohort could not be built. No cohort file is written."""


@dataclass(frozen=True)
class CohortSet:
    retained_104: tuple[str, ...]
    removed_19: tuple[str, ...]  # README order
    all_123: tuple[str, ...]  # dataset order of first appearance

    def members(self, name: str) -> tuple[str, ...]:
        if name not in COHORT_NAMES:
            raise KeyError(name)
        return getattr(self, name)


@dataclass(frozen=True)
class ReadmeSource:
    readme_url: str
    commit: str
    readme_sha256: str


PINNED_README = ReadmeSource(README_SOURCE.url, COMMIT, README_SOURCE.sha256)


def extract_removed_raters(readme_text: str) -> list[str]:
    """The removed-rater IDs exactly as listed after the ``Removed raters`` heading."""
    heading = HEADING.search(readme_text)
    if heading is None:
        raise CohortError("step 'find heading': no 'Removed raters' heading in the README")
    match = LIST_LITERAL.search(readme_text, heading.end())
    if match is None:
        raise CohortError(f"step 'find list': no '{LIST_VARIABLE} = [...]' list after the heading")
    try:
        value = ast.literal_eval(match.group(1))
    except (ValueError, SyntaxError) as exc:
        raise CohortError(f"step 'parse list': the list literal does not parse: {exc}") from exc
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise CohortError("step 'parse list': the list must hold non-empty strings only")
    return value


def build_cohort_set(removed: Sequence[str], dataset_rater_ids: Sequence[str]) -> CohortSet:
    all_ids = tuple(dict.fromkeys(dataset_rater_ids))
    removed_set = set(removed)
    return CohortSet(
        retained_104=tuple(r for r in all_ids if r not in removed_set),
        removed_19=tuple(removed),
        all_123=all_ids,
    )


def cohort_file_bytes(cohorts: CohortSet, source: ReadmeSource) -> bytes:
    payload = {
        "schema_version": 1,
        "source": {"readme_url": source.readme_url, "commit": source.commit, "readme_sha256": source.readme_sha256},
        "removed_list_variable": LIST_VARIABLE,
        "description": DESCRIPTION,
        "cohorts": {name: list(cohorts.members(name)) for name in COHORT_NAMES},
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def write_cohort_file(path: Path, cohorts: CohortSet, source: ReadmeSource) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, cohort_file_bytes(cohorts, source))


def read_cohort_file(path: Path) -> tuple[CohortSet, ReadmeSource]:
    data = json.loads(path.read_text(encoding="utf-8"))
    groups = data["cohorts"]
    cohorts = CohortSet(*(tuple(str(r) for r in groups[name]) for name in COHORT_NAMES))
    src = data["source"]
    return cohorts, ReadmeSource(src["readme_url"], src["commit"], src["readme_sha256"])


def _verify_readme(raw_readme: Path, expected: SourceFile = README_SOURCE) -> str:
    try:
        data = raw_readme.read_bytes()
    except OSError as exc:
        raise CohortError(f"step 'read README': {raw_readme}: {exc}") from exc
    sha = hashlib.sha256(data).hexdigest()
    if len(data) != expected.size or sha != expected.sha256:
        raise CohortError(
            f"step 'verify README': expected {expected.size} bytes and sha256 {expected.sha256}, "
            f"observed {len(data)} bytes and sha256 {sha}"
        )
    return data.decode("utf-8")


def build_cohorts(
    raw_readme: Path, dataset_rater_ids: Sequence[str], out_path: Path, expected: SourceFile = README_SOURCE
) -> CohortSet:
    """Verify the README, extract the list, check the cohorts, then write the file.

    Nothing is written unless every cohort check passes. ``expected`` is the
    pinned README; tests pass a constructed one.
    """
    from annotation_autopsy.ingest.checks.cohort_checks import check_cohort_lists

    removed = extract_removed_raters(_verify_readme(raw_readme, expected))
    cohorts = build_cohort_set(removed, dataset_rater_ids)
    results: list[CheckResult] = check_cohort_lists(cohorts, dataset_rater_ids)
    failed = [r.name for r in results if r.status == "fail"]
    if failed:
        raise CohortError("cohort checks failed: " + ", ".join(failed))
    write_cohort_file(out_path, cohorts, ReadmeSource(expected.url, COMMIT, expected.sha256))
    return cohorts