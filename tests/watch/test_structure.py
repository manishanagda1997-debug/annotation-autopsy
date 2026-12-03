"""Stage 6 task 2: the approved structure.md entries are present exactly."""

from __future__ import annotations

from pathlib import Path

STRUCTURE = Path(__file__).resolve().parents[2] / ".kiro" / "steering" / "structure.md"
APPROVED = (
    "│   │   ├── annotator-watch-report/  Stage 6 spec: annotator watch report",
    "│                        and scripts/watch_report.py, the Stage 6 offline report generator",
    "│   ├── watch/           Stage 6: watch report formats, input checks, pattern flags,",
    "│   │                    coverage, outcomes, feedback and rule records (no web, no network)",
    "│   ├── watch_report/   committed Stage 6 report, readable summary, manifest and",
    "│   │                    constructed observations; aggregate and pseudonymous only",
    "│   │   ├── watch_*.py   Stage 6 synthetic fixtures",
    "│   ├── watch/           Stage 6 tests (synthetic and constructed fixtures only)",
)


def test_stage6_structure_entries_match_approved_lines() -> None:
    lines = STRUCTURE.read_text(encoding="utf-8").splitlines()
    for entry in APPROVED:
        assert entry in lines, entry
    assert "`results/watch_report/`" in STRUCTURE.read_text(encoding="utf-8")
