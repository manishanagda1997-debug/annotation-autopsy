"""Write the blank answer sheet and the Commitment_Record of a round, together (dev-benchmark-tools task 20.1).

``--round N``, ``--split``, ``--authoring-file``, ``--selection-file``, ``--labeller-name``, ``--labelled-on`` and
``--output-folder`` (required), ``--create-output-folder``, ``--overwrite``. Exit codes: 0 written, 2 usage or input
error, 3 refused (``round_exists`` or ``build_stale``), 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.make_answer_sheet import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
