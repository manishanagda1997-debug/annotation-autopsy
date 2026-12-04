"""Export the proposed live recorder wording (app and extension) to a numbered review table.

Read-only on ``app/messages.py`` and ``extension/live-recorder/text/strings.json``. It writes only
``docs/live_recorder_wording_for_review.md`` and changes no wording or status.

Usage: python scripts/export_live_wording.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from annotation_autopsy.app.messages import LIVE_ENTRIES  # noqa: E402

STRINGS = ROOT / "extension" / "live-recorder" / "text" / "strings.json"
OUTPUT = ROOT / "docs" / "live_recorder_wording_for_review.md"

HEADER = """# Live recorder wording for review

This file lists the proposed fixed wording of the live activity recorder: the app pages and the
browser extension. Every entry is proposed and unapproved. Nothing here is approved wording until the
owner approves it.

The app entries come from `LIVE_ENTRIES` in `src/annotation_autopsy/app/messages.py`. The extension
entries come from `extension/live-recorder/text/strings.json`. Regenerate this file with
`python scripts/export_live_wording.py`.

"""

MARKER_WHERE = "Extension popup, notice and settings pages, shown in place of any entry that is still pending"


def _cell(value: str) -> str:
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _extension_where(key: str) -> str:
    area = key.split(".", 1)[0]
    if area in ("popup", "notice", "settings"):
        return f"Extension {area}"
    return "Extension"


def collect_rows(strings_path: Path = STRINGS) -> list[tuple[str, str, str]]:
    """Return (key, text, where shown) rows of proposed wording: app entries, extension entries, then the pending marker.

    An app entry is proposed while its status is ``blocked``; an extension entry while its status is ``pending``.
    """
    rows: list[tuple[str, str, str]] = [(e.key, e.text, e.shown_where) for e in LIVE_ENTRIES if e.status == "blocked"]
    data = json.loads(strings_path.read_text(encoding="utf-8"))
    for key, entry in data["entries"].items():
        if entry.get("status") == "pending":
            rows.append((key, entry["text"], _extension_where(key)))
    rows.append(("pending_marker", data["pending_marker"], MARKER_WHERE))
    return rows


def render(strings_path: Path = STRINGS) -> str:
    lines = [HEADER.rstrip("\n"), "", "| number | key | text | where it is shown |", "|---|---|---|---|"]
    for number, (key, text, where) in enumerate(collect_rows(strings_path), start=1):
        lines.append(f"| {number} | `{_cell(key)}` | {_cell(text)} | {_cell(where)} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
