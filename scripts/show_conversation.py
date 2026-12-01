"""Print one conversation of the operational table, read-only (dev-benchmark-tools task 13.1).

``--conversation-id ID`` (required). No output folder: the command writes nothing.
Exit codes: 0 printed, 2 usage or input error or unknown id, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.show import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
