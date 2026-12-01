"""Check a Family_File against protocol sections 5, 6 and 7 (dev-benchmark-tools task 11.4).

``--family-file PATH`` (required), ``--other-family-file PATH`` (the other split, for the cross-split rules),
``--output-folder DIR`` (required), ``--create-output-folder``, ``--overwrite``.
Exit codes: 0 pass, 1 violations, 2 usage or input error, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.validate_families import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
