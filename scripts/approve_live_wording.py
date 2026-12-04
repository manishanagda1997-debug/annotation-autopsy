"""Owner-only: switch named live recorder wording entries from proposed to approved.

Run by the project owner after approving the wording; the agent never runs it.

App wording: each named key must be a proposed (``_p``) entry in ``src/annotation_autopsy/app/messages.py``; it becomes an
approved (``_a``) entry, which ``LIVE_CATALOGUE`` then renders (only a blocked entry raises, so no catalogue change is needed
and the entry keeps its place in ``LIVE_ENTRIES``). ``--all-proposed`` names every proposed entry, ``--except`` leaves the
listed keys proposed.

Extension wording: with ``--extension`` the keys name entries of ``extension/live-recorder/text/strings.json`` whose status
is "pending"; each becomes "approved". ``--all-proposed`` and ``--except`` work the same way. Only the status text of the
named lines changes.

Unknown, already approved and mistyped ``--except`` keys are refused before anything is written. Prints the keys switched;
changes nothing else.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MESSAGES = ROOT / "src" / "annotation_autopsy" / "app" / "messages.py"
STRINGS = ROOT / "extension" / "live-recorder" / "text" / "strings.json"


def _app_proposed(text: str) -> list[str]:
    return re.findall(r'^\s*_p\("(live\.[^"]+)"', text, flags=re.MULTILINE)


def _extension_pending(text: str) -> list[str]:
    entries = json.loads(text).get("entries", {})
    return [key for key, entry in entries.items() if entry.get("status") == "pending"]


def _switch_app(text: str, keys: list[str]) -> str:
    for key in keys:
        text = text.replace(f'_p("{key}"', f'_a("{key}"', 1)
    return text


def _switch_extension(text: str, keys: list[str]) -> str | None:
    for key in keys:
        pattern = re.compile(r'("' + re.escape(key) + r'": \{"text": "(?:[^"\\]|\\.)*", "status": ")pending(")')
        text, count = pattern.subn(r"\g<1>approved\g<2>", text, count=1)
        if count != 1:
            return None
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="approve_live_wording.py")
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--extension", action="store_true", help="switch entries of the extension text file instead of the app catalogue")
    parser.add_argument("--all-proposed", action="store_true", help="every proposed entry (use after approving the whole list)")
    parser.add_argument("--except", dest="excluded", nargs="*", default=[], help="keys to leave proposed with --all-proposed")
    args = parser.parse_args(argv)
    path = STRINGS if args.extension else MESSAGES
    with path.open("r", encoding="utf-8", newline="") as handle:  # keep line endings as they are
        text = handle.read()
    proposed = _extension_pending(text) if args.extension else _app_proposed(text)
    if args.excluded and not args.all_proposed:
        print("REFUSED --except is used only with --all-proposed", file=sys.stderr)
        return 2
    if set(args.excluded) - set(proposed):  # a mistyped key must not be approved by accident
        print(f"REFUSED --except names keys that are not proposed: {', '.join(sorted(set(args.excluded) - set(proposed)))}", file=sys.stderr)
        return 2
    wanted = set(args.keys)
    if args.all_proposed:
        wanted |= set(proposed) - set(args.excluded)
    unknown = sorted(wanted - set(proposed))
    if unknown or not wanted:
        print(f"REFUSED unknown or already approved keys: {', '.join(unknown) or 'none given'}", file=sys.stderr)
        return 2
    ordered = sorted(wanted)
    new_text = _switch_extension(text, ordered) if args.extension else _switch_app(text, ordered)
    if new_text is None:
        print("REFUSED an extension entry is not in the expected one-line form; nothing was changed", file=sys.stderr)
        return 2
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(new_text)
    print(f"approved {len(ordered)} wording entries: {', '.join(ordered)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
