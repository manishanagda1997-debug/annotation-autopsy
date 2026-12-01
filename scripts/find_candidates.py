"""Write identifier-only candidate lists for a Family_File (dev-benchmark-tools task 12.1).

``--family-file PATH`` and ``--seed N`` (required), ``--output-folder DIR`` (required), ``--create-output-folder``,
``--overwrite``. Exit codes: 0 written, 2 usage or input error, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.find_candidates import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
