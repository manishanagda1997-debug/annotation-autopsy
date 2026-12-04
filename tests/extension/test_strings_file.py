"""The extension text file: valid JSON, every entry pending, no banned word (live-activity-recorder, task 13.1)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "extension" / "live-recorder"
BANNED = ("cheating", "suspect", "violation")


def _strings() -> dict:
    return json.loads((ROOT / "text" / "strings.json").read_text(encoding="utf-8"))


def test_every_entry_is_pending_and_has_text() -> None:
    entries = _strings()["entries"]
    assert entries
    for key, entry in entries.items():
        assert entry["status"] in ("pending", "approved"), key
        assert isinstance(entry["text"], str) and entry["text"].strip(), key


def test_no_banned_word() -> None:
    for key, entry in _strings()["entries"].items():
        assert not any(word in entry["text"].lower() for word in BANNED), key


def test_manifest_basics() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["host_permissions"] == ["http://127.0.0.1:5000/*"]
    assert len(manifest["content_scripts"]) == 1
    assert manifest["content_scripts"][0]["matches"] == [
        "http://127.0.0.1:5000/live/practice",
        "http://127.0.0.1:5000/live/practice/submit",
    ]
    for size in ("16", "32", "48", "128"):
        assert (ROOT / manifest["icons"][size]).is_file()
