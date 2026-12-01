"""Record the owner's confirmation that the pushed Commitment_Record is unchanged (dev-benchmark-tools task 20.2).

``--round N``, ``--pushed-record-sha256``, ``--pushed-commit-id``, ``--confirmed-by`` and ``--output-folder``
(required). The script never runs Git. Exit codes: 0 written, 2 usage error, 3 ``confirmation_mismatch``, 70 internal
error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.confirm_commitment import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
