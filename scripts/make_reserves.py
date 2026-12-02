"""Split the conversations into the dev and held-out reserves (dev-benchmark-tools task 30.1).

``--seed N`` and ``--dev-count N`` (required), ``--output-folder DIR`` (required), ``--create-output-folder``,
``--overwrite``. Exit codes: 0 written, 2 usage or input error, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.make_reserves import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
