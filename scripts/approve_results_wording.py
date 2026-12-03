"""Owner-only: switch named Stage 11 results-page wording entries from proposed to approved.

Run by the project owner after approving the wording. Each named key must exist as a proposed (``_p``) entry in
``src/annotation_autopsy/app/results/messages.py``; it becomes an approved (``_a``) entry. ``--group rubric`` names the
rubric page, pending, error and mascot entries. Prints the keys switched; changes nothing else.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

MESSAGES = Path(__file__).resolve().parents[1] / "src" / "annotation_autopsy" / "app" / "results" / "messages.py"
GROUPS = {"rubric": ("results.title.rubric", "results.pending", "results.pending.rubric", "results.error", "results.error.item",
                     "results.ghost_alt", "results.rubric.")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="approve_results_wording.py")
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--group", choices=sorted(GROUPS))
    parser.add_argument("--all-proposed", action="store_true", help="every proposed entry (use after approving the whole list)")
    parser.add_argument("--except", dest="excluded", nargs="*", default=[], help="keys to leave proposed with --all-proposed")
    args = parser.parse_args(argv)
    text = MESSAGES.read_text(encoding="utf-8")
    proposed = re.findall(r'_p\("([^"]+)"', text)
    wanted = set(args.keys)
    if args.excluded and not args.all_proposed:
        print("REFUSED --except is used only with --all-proposed", file=sys.stderr)
        return 2
    if set(args.excluded) - set(proposed):  # a mistyped key must not be approved by accident
        print(f"REFUSED --except names keys that are not proposed: {', '.join(sorted(set(args.excluded) - set(proposed)))}", file=sys.stderr)
        return 2
    if args.all_proposed:
        wanted |= set(proposed) - set(args.excluded)
    if args.group:
        wanted |= {k for k in proposed if any(k == g or (g.endswith(".") and k.startswith(g)) for g in GROUPS[args.group])}
    unknown = sorted(wanted - set(proposed))
    if unknown or not wanted:
        print(f"REFUSED unknown or already approved keys: {', '.join(unknown) or 'none given'}", file=sys.stderr)
        return 2
    for key in sorted(wanted):
        text = text.replace(f'_p("{key}"', f'_a("{key}"', 1)
    MESSAGES.write_text(text, encoding="utf-8", newline="\n")
    print(f"approved {len(wanted)} wording entries: {', '.join(sorted(wanted))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
