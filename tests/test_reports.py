"""Tests for the working reports. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.report import build_report, exit_code, render_markdown, write_reports

summary_value = st.one_of(st.none(), st.integers(), st.dictionaries(st.sampled_from(["a", "b"]), st.integers(), max_size=2))
result = st.builds(
    CheckResult,
    name=st.from_regex(r"[a-z]{1,6}\.[a-z_]{1,8}", fullmatch=True),
    requirements=st.lists(st.from_regex(r"[0-9]{1,2}\.[0-9]{1,2}", fullmatch=True), max_size=3).map(tuple),
    status=st.sampled_from(["pass", "fail"]),
    expected=summary_value,
    observed=summary_value,
    details=st.dictionaries(st.sampled_from(["violations", "note"]), st.lists(st.text(max_size=5), max_size=60) | st.text(max_size=8), max_size=2),
)


# Feature: dices-data-foundation, Property 28: Both working reports hold the same checks and the exit code follows the outcome
@given(results=st.lists(result, max_size=8, unique_by=lambda r: r.name), refused=st.lists(st.text(min_size=1, max_size=5), max_size=2))
def test_reports_hold_same_checks_and_exit_code_follows_outcome(results: list[CheckResult], refused: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_reports(results, folder / "r.json", folder / "r.md")
        first = (folder / "r.json").read_bytes(), (folder / "r.md").read_bytes()
        write_reports(results, folder / "r.json", folder / "r.md")
        assert ((folder / "r.json").read_bytes(), (folder / "r.md").read_bytes()) == first
        data = json.loads(first[0])
        markdown = first[1].decode("utf-8")
    assert [c["name"] for c in data["checks"]] == [r.name for r in results]
    table_rows = [line.split(" | ")[0].lstrip("| ") for line in markdown.splitlines() if line.startswith("| ") and not line.startswith("| Check")]
    assert table_rows == [r.name for r in results]
    for check in data["checks"]:
        assert set(check) == {"name", "requirements", "status", "expected", "observed", "details"}
    failed = any(r.status == "fail" for r in results)
    assert exit_code(results, refused) == (1 if failed else 3 if refused else 0)
    assert data["summary"]["failed"] == sum(r.status == "fail" for r in results)


def test_markdown_shows_first_50_violations_with_total() -> None:
    r = CheckResult("values.x", ("5.6",), "fail", 0, 60, {"violations": [f"v{i}" for i in range(60)]})
    text = render_markdown([r])
    assert "violations: 60 entries (first 50 shown)" in text
    assert '"v49"' in text and '"v50"' not in text
    assert build_report([r])["checks"][0]["details"]["violations"][59] == "v59"