"""Node_Check pytest test (Property 18, module half).

**Validates: Requirements 15.2, 15.23, 15.24**

Runs the real Recorder_Logic_Module over every Shared_Test_Vector through Node.
Skipped, with a clear reason, when Node is not installed. Made-up data only,
no network.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "extension" / "live-recorder" / "tools" / "node_check.mjs"
SKIP_REASON = (
    "Node is not installed; the real Recorder_Logic_Module was not run; "
    "only the Python model was checked"
)


def test_real_module_agrees_with_every_shared_vector() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip(SKIP_REASON)
    assert SCRIPT.is_file()
    done = subprocess.run(
        [node, str(SCRIPT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert " 0 differences" in done.stdout.splitlines()[-1]
