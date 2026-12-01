"""Lock the labeller's answers of a round (dev-benchmark-tools task 22.1).

``--round N``, ``--authoring-file``, ``--selection-file`` and ``--output-folder`` (required; the folder holding the
round's files). Exit codes: 0 locked, 1 answer problems, 2 usage or input error, 3 refused, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.lock_answers import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
