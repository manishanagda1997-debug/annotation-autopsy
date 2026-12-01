"""Seal a split, or verify a sealed split (dev-benchmark-tools task 24.1).

Seal: ``--split``, ``--round N``, ``--work-folder`` (read only), ``--family-file``, ``--candidates-file``,
``--authoring-file``, ``--selection-file`` and ``--output-folder`` (the folder that keeps ``split_hashes.md``, normally
``benchmark``). Verify (read-only): ``--split``, ``--verify``, ``--folder`` and ``--hashes-file``. Exit codes: 0 sealed or
both hashes match, 1 a check failed or a hash differs, 2 usage or input error, 3 a row for the split exists, 70
internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.seal_split import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
