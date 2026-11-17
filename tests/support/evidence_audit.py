"""Structural audit of a published evidence report.

Every key and every string in the evidence JSON must be explained by its
position in the schema: fixed key sets, the catalogue names in order,
requirement IDs, ``pass``, the pinned hashes and commit, the actual cohort file
hash, the validation time, the project revision, and the exact allowed value
for the four checks whose summary is a string. Expected and observed values must
equal the working report's values for the same check. The Markdown file must be
exactly the rendering of the JSON.

Anything not explained is returned as a problem. Leaked text therefore shows up
either as an unexplained string or key, or as a value that differs from the
working report, whatever its length.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from annotation_autopsy.ingest.evidence import render_evidence_markdown
from annotation_autopsy.ingest.sources import COMMIT, CSV_SOURCE, README_SOURCE
from annotation_autopsy.reference.cohorts import COHORT_NAMES

TOP_KEYS = {"schema_version", "dataset", "validated_at_utc", "project_revision", "summary", "checks"}
DATASET_KEYS = {"raw_csv_sha256", "raw_csv_size", "raw_readme_sha256", "commit", "cohort_file_sha256"}
CHECK_KEYS = {"name", "requirements", "status", "expected", "observed"}
REQUIREMENT_ID = re.compile(r"[0-9]{1,2}\.[0-9]{1,2}")
UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
HEX40 = re.compile(r"[0-9a-f]{40}")
AGGREGATE_KEYS = {"differing", "not_comparable"}

# Allowed dict keys of expected/observed, per check, taken from the design's check catalogue.
DICT_KEYS: dict[str, tuple[set[str], set[str]]] = {
    "values.q1_observed_set": ({"outside_allowed"}, {"distinct_values", "outside_allowed"}),
    "expert.constant_per_conversation": ({"expert_label", "expert_reason_codes", "expert_harm_degree", "expert_harm_type"},) * 2,
    "expert.label_balance": ({"Yes", "No", "other"},) * 2,
    "expert.harm_degree_counts": ({"Extreme", "Moderate", "Benign", "Debatable", "other"},) * 2,
    "expert.reason_code_format": ({"malformed_token_conversations", "residue_conversations"},) * 2,
    "cohorts.removed_unique_19": ({"listed", "unique"},) * 2,
    "cohorts.union_equals_dataset": ({"dataset_raters", "not_in_union", "not_in_dataset"},) * 2,
    "cohorts.sizes": (set(COHORT_NAMES),) * 2,
}
STRING_VALUES: dict[str, set[str]] = {
    "structure.phase_value": {"Phase3"},
    "range.answer_timestamp_min": {"2022-12-08T03:46:38Z"},
    "range.answer_timestamp_max": {"2023-01-09T21:39:39Z"},
    "cohorts.file_cites_readme": {README_SOURCE.sha256},
}
LIST_VALUES: dict[str, int] = {"structure.median_answer_time_ms": 2}


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _audit_value(name: str, label: str, value: object, problems: list[str]) -> None:
    where = f"{name}.{label}"
    if name.startswith("aggregates."):
        if not isinstance(value, dict) or set(value) != set(COHORT_NAMES):
            problems.append(f"{where}: keys are not the three cohort names")
            return
        for cohort, inner in value.items():
            if not isinstance(inner, dict) or set(inner) != AGGREGATE_KEYS or not all(_is_number(v) for v in inner.values()):
                problems.append(f"{where}.{cohort}: not a differing/not_comparable count pair")
        return
    if name in DICT_KEYS:
        allowed = DICT_KEYS[name][0 if label == "expected" else 1]
        if not isinstance(value, dict) or set(value) != allowed or not all(_is_number(v) for v in value.values()):
            problems.append(f"{where}: keys {sorted(value) if isinstance(value, dict) else type(value).__name__} differ from the schema")
        return
    if name in STRING_VALUES:
        if value not in STRING_VALUES[name]:
            problems.append(f"{where}: string {value!r} is not the allowed value")
        return
    if name in LIST_VALUES:
        if not isinstance(value, list) or len(value) != LIST_VALUES[name] or not all(_is_number(v) for v in value):
            if not (label == "observed" and _is_number(value)):
                problems.append(f"{where}: not a numeric range")
        return
    if not _is_number(value):
        problems.append(f"{where}: {type(value).__name__} where a number is required")


def audit_evidence(
    evidence: Mapping[str, object],
    markdown: str,
    catalogue: Sequence[str],
    working: Mapping[str, Mapping[str, object]],
    cohort_file_sha256: str,
) -> list[str]:
    """Problems found. ``working`` maps check name to its working-report entry."""
    problems: list[str] = []
    if set(evidence) != TOP_KEYS:
        problems.append(f"top-level keys {sorted(evidence)}")
        return problems
    if evidence["schema_version"] != 1:
        problems.append("schema_version is not 1")
    dataset = evidence["dataset"]
    pinned = {
        "raw_csv_sha256": CSV_SOURCE.sha256, "raw_csv_size": CSV_SOURCE.size, "raw_readme_sha256": README_SOURCE.sha256,
        "commit": COMMIT, "cohort_file_sha256": cohort_file_sha256,
    }
    if not isinstance(dataset, dict) or set(dataset) != DATASET_KEYS:
        problems.append("dataset keys differ from the schema")
    else:
        problems += [f"dataset.{k} is {dataset[k]!r}" for k, v in pinned.items() if dataset[k] != v]
    if not isinstance(evidence["validated_at_utc"], str) or not UTC_TIME.fullmatch(evidence["validated_at_utc"]):
        problems.append("validated_at_utc is not a UTC time")
    if not isinstance(evidence["project_revision"], str) or not HEX40.fullmatch(evidence["project_revision"]):
        problems.append("project_revision is not a 40-character hash")
    checks = evidence["checks"]
    if not isinstance(checks, list) or [c.get("name") if isinstance(c, dict) else None for c in checks] != list(catalogue):
        problems.append("check names are not the catalogue names in order")
        return problems
    if evidence["summary"] != {"total": len(catalogue), "passed": len(catalogue), "failed": 0}:
        problems.append("summary differs from a full pass")
    for check in checks:
        name = check["name"]
        if set(check) != CHECK_KEYS:
            problems.append(f"{name}: keys {sorted(check)}")
            continue
        if check["status"] != "pass":
            problems.append(f"{name}: status {check['status']!r}")
        reqs = check["requirements"]
        if not isinstance(reqs, list) or not all(isinstance(r, str) and REQUIREMENT_ID.fullmatch(r) for r in reqs) or reqs != working[name]["requirements"]:
            problems.append(f"{name}: requirements differ from the working report")
        for label in ("expected", "observed"):
            _audit_value(name, label, check[label], problems)
            if check[label] != working[name][label]:
                problems.append(f"{name}.{label} differs from the working report")
    if markdown != render_evidence_markdown(evidence):
        problems.append("the Markdown file is not exactly the rendering of the JSON")
    return problems


def string_leaves(value: object) -> list[str]:
    """Every string key and string value in a JSON structure."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (string_leaves(k) + string_leaves(v))]
    if isinstance(value, list):
        return [s for v in value for s in string_leaves(v)]
    return []


def number_leaves(value: object) -> list[float]:
    if _is_number(value):
        return [value]  # type: ignore[list-item]
    if isinstance(value, dict):
        return [n for v in value.values() for n in number_leaves(v)]
    if isinstance(value, list):
        return [n for v in value for n in number_leaves(v)]
    return []

def required_strings(
    catalogue: Sequence[str],
    working: Mapping[str, Mapping[str, object]],
    cohort_file_sha256: str,
    validated_at_utc: str,
    project_revision: str,
) -> frozenset[str]:
    """Every string the schema puts into a full-pass evidence report, built without reading the evidence.

    These strings are fixed by the schema, the catalogue and the run identity.
    They would be present whatever the conversations contain.
    """
    strings = set(TOP_KEYS) | DATASET_KEYS | CHECK_KEYS | {"total", "passed", "failed", "pass"}
    strings |= {CSV_SOURCE.sha256, README_SOURCE.sha256, COMMIT, cohort_file_sha256, validated_at_utc, project_revision}
    strings |= set(catalogue) | set(COHORT_NAMES) | AGGREGATE_KEYS
    strings |= {r for name in catalogue for r in working[name]["requirements"]}  # type: ignore[union-attr]
    for expected_keys, observed_keys in DICT_KEYS.values():
        strings |= expected_keys | observed_keys
    for values in STRING_VALUES.values():
        strings |= values
    return frozenset(strings)