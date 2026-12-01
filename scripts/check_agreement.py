"""Author-labeller agreement and adjudication of a round (dev-benchmark-tools task 23.2).

Subcommands ``report`` (``--round``, ``--authoring-file``, ``--selection-file``, ``--output-folder``; or ``--print
--folder F``, read-only), ``adjudicate`` (``--round``, ``--case-id``, ``--decision``, ``--reason``, ``--output-folder``)
and ``invalidate-round`` (``--round``, ``--reason``, ``--output-folder``). Exit codes: 0 done, 1 answer or gold-key
problems, 2 usage or input error, 3 refused, 70 internal error.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.benchmark.commands.check_agreement import main  # noqa: E402
from annotation_autopsy.benchmark.tools.cli import run  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run(main))
