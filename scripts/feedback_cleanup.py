"""Owner-only retention cleanup of the Protected_Store (app-results design section 7).

Without ``--confirm`` it lists what it would remove and changes nothing. With ``--confirm`` it first completes any
interrupted earlier run, then writes a ``cleanup_started`` access-log record listing every expired reference (nothing
is removed if that write fails), removes the files and writes ``cleanup_completed``. Prints counts and file names only.

Exit codes: 0 done; 3 refused (store check or log failure).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.app.results.store import Store, StoreError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="feedback_cleanup.py", allow_abbrev=False)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--retention-days", type=int, default=30)
    parser.add_argument("--access-log-retention-days", type=int, default=365)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    store = Store(root=args.store.resolve(), repo_root=REPO_ROOT, actor_ref=hashlib.sha256(b"aa.app.person|owner").hexdigest())
    try:
        plan = store.cleanup(args.retention_days, args.access_log_retention_days, confirm=args.confirm)
    except StoreError as error:
        print(f"REFUSED {error}", file=sys.stderr)
        return 3
    verb = "removed" if args.confirm else "would remove"
    print(f"{verb} {len(plan['remove'])} file(s); completed {len(plan['resume'])} interrupted run(s)")
    for name in plan["remove"]:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
