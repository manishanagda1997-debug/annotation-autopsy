"""Stage 6 task 9: package boundaries (static scans of the Stage 6 code)."""

from __future__ import annotations

import ast
import json
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.report import generate
from tests.fixtures.watch_stage5 import review_for, write_stage5

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = sorted((ROOT / "src" / "annotation_autopsy" / "watch").glob("*.py"))
SCRIPT = ROOT / "scripts" / "watch_report.py"
FORBIDDEN_IMPORTS = ("flask", "jinja2", "werkzeug", "requests", "urllib", "http", "socket", "ssl", "model_transport",
                     "annotation_autopsy.model_answers", "annotation_autopsy.patterns", "annotation_autopsy.app",
                     "annotation_autopsy.report", "annotation_autopsy.engine", "annotation_autopsy.ingest",
                     "annotation_autopsy.benchmark")


def imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


HELD_OUT_NAME = "-".join(("autopsy", "held" + "out"))  # built from parts so this file never names the folder

def test_no_credentials_network_demographics_or_heldout_access() -> None:
    for path in [*PACKAGE, SCRIPT]:
        text = path.read_text(encoding="utf-8")
        assert not any(i == f or i.startswith(f + ".") for i in imports(path) for f in FORBIDDEN_IMPORTS), path.name
        assert HELD_OUT_NAME not in text and "demographic" not in text.replace("demographic breakdown", "")
        assert "API_KEY" not in text and "set_keys" not in text
    assert "os.environ" not in "".join(p.read_text() for p in PACKAGE)  # only the script reads the salt variable


def test_no_dossier_or_decision_change() -> None:
    for path in [*PACKAGE, SCRIPT]:
        text = path.read_text(encoding="utf-8")
        assert "dossier" not in text.lower().replace("dossier format", "") or path.name == "formats.py"
        assert "decisions_dir" not in text and "decision_file" not in text


def test_no_combined_score_or_ranking(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    out = generate(root, References(Salt("made-up-test-salt-BBBBBBBBBBBBBBBBBBBBBBBBBBBB"), "v1"),
                   lambda: datetime(2026, 12, 4, tzinfo=timezone.utc), review_for(root))
    report = json.loads(out["watch_report.json"])
    text = json.dumps(report)
    for word in ("total_score", "combined", "rank", "percentile_rank", "overall"):
        assert word not in text
    for entry in report["annotator_reports"]:
        assert set(entry) == {"annotator_ref", "flags"}
