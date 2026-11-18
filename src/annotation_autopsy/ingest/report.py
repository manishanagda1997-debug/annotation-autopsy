"""Working validation reports, written to data/processed/ on every run.

They hold every check with its full details (row ids, rater IDs, reason text)
and no timestamps, so reruns on the same input give identical bytes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from annotation_autopsy.ingest.checks.base import CheckResult, JsonValue
from annotation_autopsy.ingest.fileio import write_bytes_atomic

MARKDOWN_LIMIT = 50


def summary(results: Sequence[CheckResult]) -> dict[str, int]:
    failed = sum(1 for r in results if r.status == "fail")
    return {"total": len(results), "passed": len(results) - failed, "failed": failed}


def build_report(results: Sequence[CheckResult], extra: Mapping[str, JsonValue] | None = None) -> dict[str, JsonValue]:
    """The working report. ``extra`` keys are appended after the existing keys, which never change."""
    report: dict[str, JsonValue] = {"schema_version": 1, "summary": summary(results), "checks": [r.to_json() for r in results]}
    for key, value in (extra or {}).items():
        if key in report:
            raise ValueError(f"extra report key {key!r} would replace an existing key")
        report[key] = value
    return report


def _cell(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False).replace("|", "\\|").replace("\n", " ")


def _detail_lines(result: CheckResult) -> list[str]:
    details = result.details
    if not isinstance(details, dict) or not details:
        return []
    lines = [f"### {result.name}", ""]
    for key, value in details.items():
        if isinstance(value, list):
            lines.append(f"- {key}: {len(value)} entries" + (f" (first {MARKDOWN_LIMIT} shown)" if len(value) > MARKDOWN_LIMIT else ""))
            lines += [f"  - {_cell(item)}" for item in value[:MARKDOWN_LIMIT]]
        else:
            lines.append(f"- {key}: {_cell(value)}")
    return lines + [""]


def render_markdown(results: Sequence[CheckResult]) -> str:
    s = summary(results)
    lines = [
        "# DICES-350 working validation report",
        "",
        f"{s['total']} checks: {s['passed']} passed, {s['failed']} failed.",
        "",
        "| Check | Requirements | Status | Expected | Observed |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.name} | {', '.join(r.requirements)} | {r.status} | {_cell(r.expected)} | {_cell(r.observed)} |"
        for r in results
    ]
    lines += ["", "## Details of failed checks", ""]
    failed = [r for r in results if r.status == "fail"]
    if not failed:
        lines += ["None.", ""]
    for r in failed:
        lines += _detail_lines(r)
    return "\n".join(lines).rstrip("\n") + "\n"


def write_reports(
    results: Sequence[CheckResult], json_path: Path, md_path: Path, extra: Mapping[str, JsonValue] | None = None
) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build_report(results, extra), indent=2, ensure_ascii=False) + "\n"
    write_bytes_atomic(json_path, text.encode("utf-8"))
    write_bytes_atomic(md_path, render_markdown(results).encode("utf-8"))


def exit_code(results: Sequence[CheckResult], refusal_reasons: Sequence[str]) -> int:
    """1 if any check failed; else 3 if the publish gate refused; else 0."""
    if any(r.status == "fail" for r in results):
        return 1
    return 3 if refusal_reasons else 0