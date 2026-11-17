"""The concise evidence report and its publish gate (Requirement 15). Pure functions.

The evidence report copies, for each check, only name, requirements, status,
expected and observed. ``details`` is always dropped. ``expected`` and
``observed`` must be summary values, otherwise building the report fails
rather than leaking row-level data.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from annotation_autopsy.ingest.checks.base import CheckResult, JsonValue
from annotation_autopsy.ingest.sources import COMMIT, CSV_SOURCE, README_SOURCE

EVIDENCE_DIR = "results/dices_validation"
EVIDENCE_JSON = "dices350_validation_evidence.json"
EVIDENCE_MD = "dices350_validation_evidence.md"
EVIDENCE_FILES: tuple[str, ...] = (f"{EVIDENCE_DIR}/{EVIDENCE_JSON}", f"{EVIDENCE_DIR}/{EVIDENCE_MD}")
STRING_SUMMARY_CHECKS: frozenset[str] = frozenset(
    {"structure.phase_value", "range.answer_timestamp_min", "range.answer_timestamp_max", "cohorts.file_cites_readme"}
)
MAX_LIST = 8
_KEY = re.compile(r"[a-z][a-z0-9_]*|Yes|No|Extreme|Moderate|Benign|Debatable")
_HEX40 = re.compile(r"[0-9a-f]{40}")


class EvidenceError(Exception):
    """The evidence report cannot be built or published."""


@dataclass(frozen=True)
class DatasetIdentity:
    raw_csv_sha256: str
    raw_csv_size: int
    raw_readme_sha256: str
    commit: str
    cohort_file_sha256: str
    validated_at_utc: str
    project_revision: str


def is_summary_value(value: JsonValue, check_name: str) -> bool:
    """Counts, ranges and fixed-key dicts only. Strings only for the listed checks."""
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        return check_name in STRING_SUMMARY_CHECKS
    if isinstance(value, list):
        return len(value) <= MAX_LIST and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _KEY.fullmatch(k) and is_summary_value(v, check_name) for k, v in value.items())
    return False


def input_problems(identity: DatasetIdentity, ingest_source_sha256: str | None) -> list[str]:
    """Why the input is not the verified Raw_CSV. Empty when it is."""
    problems = []
    if identity.raw_csv_size != CSV_SOURCE.size:
        problems.append(f"raw CSV size {identity.raw_csv_size} differs from the pinned {CSV_SOURCE.size}")
    if identity.raw_csv_sha256 != CSV_SOURCE.sha256:
        problems.append("raw CSV SHA-256 differs from the pinned value")
    if identity.raw_readme_sha256 != README_SOURCE.sha256:
        problems.append("raw README SHA-256 differs from the pinned value")
    if ingest_source_sha256 != identity.raw_csv_sha256:
        problems.append("the operational table was not built from this raw CSV (ingest_checks.json hash differs)")
    return problems


def _porcelain_paths(line: str) -> list[str]:
    body = line[3:]
    parts = body.split(" -> ") if line[:1] in ("R", "C") or line[1:2] in ("R", "C") else [body]
    return [p.strip().strip('"') for p in parts]


def dirty_paths(porcelain: str, allowed: frozenset[str] = frozenset(EVIDENCE_FILES)) -> list[str]:
    """Changed tracked paths that are not exactly in ``allowed``. A rename is allowed only if both paths are."""
    offending: list[str] = []
    for line in porcelain.splitlines():
        if len(line) < 4 or line[:2] in ("??", "!!"):
            continue  # untracked or ignored files are not tracked changes
        paths = [p.replace("\\", "/") for p in _porcelain_paths(line)]
        if not all(p in allowed for p in paths):
            offending.extend(paths)
    return offending


def can_publish(
    results: Sequence[CheckResult],
    identity: DatasetIdentity | None,
    input_issues: Sequence[str],
    dirty: Sequence[str],
) -> list[str]:
    """One refusal reason per violated condition. An empty list means publish."""
    reasons = []
    failed = [r.name for r in results if r.status == "fail"]
    if failed:
        reasons.append("checks failed: " + ", ".join(failed))
    if input_issues:
        reasons.append("the input is not the verified raw CSV: " + "; ".join(input_issues))
    if dirty:
        reasons.append("tracked files have uncommitted changes, so the project revision cannot be identified exactly: " + ", ".join(dirty))
    if identity is None or not _HEX40.fullmatch(identity.project_revision):
        reasons.append("the project revision could not be read as a full 40-character commit hash")
    return reasons


def build_evidence(results: Sequence[CheckResult], identity: DatasetIdentity) -> dict[str, JsonValue]:
    failed = [r.name for r in results if r.status != "pass"]
    if failed:
        raise EvidenceError("a failing run is never published: " + ", ".join(failed))
    checks = []
    for r in results:
        for label, value in (("expected", r.expected), ("observed", r.observed)):
            if not is_summary_value(value, r.name):
                raise EvidenceError(f"{r.name}: {label} is not a summary value")
        checks.append({"name": r.name, "requirements": list(r.requirements), "status": r.status, "expected": r.expected, "observed": r.observed})
    ident = asdict(identity)
    return {
        "schema_version": 1,
        "dataset": {k: ident[k] for k in ("raw_csv_sha256", "raw_csv_size", "raw_readme_sha256", "commit", "cohort_file_sha256")},
        "validated_at_utc": identity.validated_at_utc,
        "project_revision": identity.project_revision,
        "summary": {"total": len(checks), "passed": len(checks), "failed": 0},
        "checks": checks,
    }


def _md(value: JsonValue) -> str:
    import json

    return json.dumps(value).replace("|", "\\|")


def render_evidence_markdown(evidence: Mapping[str, JsonValue]) -> str:
    dataset = evidence["dataset"]
    assert isinstance(dataset, dict)
    s = evidence["summary"]
    assert isinstance(s, dict)
    lines = [
        "# DICES-350 validation evidence",
        "",
        "Every check passed on the pinned DICES-350 file.",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| DICES commit | `{dataset['commit']}` |",
        f"| CSV SHA-256 | `{dataset['raw_csv_sha256']}` |",
        f"| CSV size (bytes) | {dataset['raw_csv_size']} |",
        f"| README SHA-256 | `{dataset['raw_readme_sha256']}` |",
        f"| Cohort file SHA-256 | `{dataset['cohort_file_sha256']}` |",
        f"| Validated at (UTC) | {evidence['validated_at_utc']} |",
        f"| Project revision | `{evidence['project_revision']}` |",
        "",
        f"{s['total']} checks, {s['passed']} passed, {s['failed']} failed.",
        "",
        "| Check | Requirements | Expected | Observed |",
        "|---|---|---|---|",
    ]
    for c in evidence["checks"]:  # type: ignore[union-attr]
        lines.append(f"| {c['name']} | {', '.join(c['requirements'])} | {_md(c['expected'])} | {_md(c['observed'])} |")
    return "\n".join(lines) + "\n"


__all__ = ["COMMIT", "DatasetIdentity", "EvidenceError", "EVIDENCE_FILES", "STRING_SUMMARY_CHECKS"]