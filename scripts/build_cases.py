"""Build the case input and the gold key from the author files (dev-benchmark-tools task 18.3).

``--family-file``, ``--candidates-file``, ``--selection-file``, ``--authoring-file``, ``--used-ids-file``, ``--seed`` and ``--output-folder`` (required), ``--round N``, ``--create-output-folder``,
``--overwrite``. Exit codes: 0 built, 1 check failed or leak, 2 usage or input error, 3 refused, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.build_cases import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
