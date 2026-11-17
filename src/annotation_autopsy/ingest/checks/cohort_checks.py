"""Checks on the three rater cohorts (Requirement 10)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING

from annotation_autopsy.ingest.checks.base import CheckResult, status_of
from annotation_autopsy.ingest.sources import COMMIT, README_SOURCE

if TYPE_CHECKING:
    from annotation_autopsy.reference.cohorts import CohortSet, ReadmeSource

EXPECTED_REMOVED = 19
EXPECTED_RETAINED = 104
EXPECTED_ALL = 123


def check_removed_unique(removed: Sequence[str]) -> CheckResult:
    duplicates = sorted(r for r, n in Counter(removed).items() if n > 1)
    unique = len(set(removed))
    return CheckResult(
        "cohorts.removed_unique_19", ("10.5",), status_of(unique == EXPECTED_REMOVED and not duplicates),
        {"listed": EXPECTED_REMOVED, "unique": EXPECTED_REMOVED}, {"listed": len(removed), "unique": unique},
        {"duplicate_ids": duplicates},
    )


def check_removed_in_dataset(removed: Sequence[str], dataset_ids: Sequence[str]) -> CheckResult:
    known = set(dataset_ids)
    absent = [r for r in removed if r not in known]
    return CheckResult(
        "cohorts.removed_in_dataset", ("10.6",), status_of(not absent), 0, len(absent), {"absent_ids": absent}
    )


def check_disjoint(cohorts: "CohortSet") -> CheckResult:
    shared = sorted(set(cohorts.retained_104) & set(cohorts.removed_19))
    return CheckResult("cohorts.disjoint", ("10.7",), status_of(not shared), 0, len(shared), {"shared_ids": shared})


def check_union(cohorts: "CohortSet", dataset_ids: Sequence[str]) -> CheckResult:
    union = set(cohorts.retained_104) | set(cohorts.removed_19)
    dataset = set(dataset_ids)
    return CheckResult(
        "cohorts.union_equals_dataset", ("10.8",), status_of(union == dataset and len(dataset) == EXPECTED_ALL),
        {"dataset_raters": EXPECTED_ALL, "not_in_union": 0, "not_in_dataset": 0},
        {"dataset_raters": len(dataset), "not_in_union": len(dataset - union), "not_in_dataset": len(union - dataset)},
        {"not_in_union": sorted(dataset - union), "not_in_dataset": sorted(union - dataset)},
    )


def check_sizes(cohorts: "CohortSet") -> CheckResult:
    observed = {"retained_104": len(cohorts.retained_104), "removed_19": len(cohorts.removed_19), "all_123": len(cohorts.all_123)}
    expected = {"retained_104": EXPECTED_RETAINED, "removed_19": EXPECTED_REMOVED, "all_123": EXPECTED_ALL}
    return CheckResult("cohorts.sizes", ("10.9",), status_of(observed == expected), expected, observed, {})


def check_cohort_lists(cohorts: "CohortSet", dataset_ids: Sequence[str]) -> list[CheckResult]:
    """The five list checks of 10.5 to 10.9."""
    return [
        check_removed_unique(cohorts.removed_19),
        check_removed_in_dataset(cohorts.removed_19, dataset_ids),
        check_disjoint(cohorts),
        check_union(cohorts, dataset_ids),
        check_sizes(cohorts),
    ]


def check_file_cites_readme(source: "ReadmeSource | None") -> CheckResult:
    if source is None:
        return CheckResult(
            "cohorts.file_cites_readme", ("10.12", "1.13"), "fail", README_SOURCE.sha256, None,
            {"reason": "cohort file missing or unreadable"},
        )
    mismatched = [
        name
        for name, recorded, pinned in (
            ("readme_url", source.readme_url, README_SOURCE.url),
            ("commit", source.commit, COMMIT),
            ("readme_sha256", source.readme_sha256, README_SOURCE.sha256),
        )
        if recorded != pinned
    ]
    return CheckResult(
        "cohorts.file_cites_readme", ("10.12", "1.13"), status_of(not mismatched), README_SOURCE.sha256, source.readme_sha256,
        {
            "mismatched_fields": mismatched,
            "expected_url": README_SOURCE.url,
            "recorded_url": source.readme_url,
            "expected_commit": COMMIT,
            "recorded_commit": source.commit,
        },
    )