"""Task 8.5: the manual accessibility checklist names every manual check of design section 13."""

from __future__ import annotations

from pathlib import Path

CHECKLIST = Path(__file__).resolve().parents[2] / ".kiro" / "specs" / "investigation-app" / "accessibility-checklist.md"


def test_checklist_lists_every_manual_check_of_design_section_13() -> None:
    text = CHECKLIST.read_text(encoding="utf-8")
    for heading in ("Keyboard-only walkthrough", "Visible focus", "200% zoom", "320 px width", "Screen-reader pass on the dossier view"):
        assert heading in text, heading
    for screen in ("Import", "Select", "Dossier", "Record form", "Confirmation step", "Error views"):
        assert screen in text, screen
    assert "No keyboard trap" in text and text.count("- [ ]") + text.count("- [x]") >= 15
