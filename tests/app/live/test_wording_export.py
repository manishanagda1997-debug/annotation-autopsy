"""The wording review export lists every proposed live key once, with its current text (task 20.2)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "export_live_wording.py"
EXPORT = ROOT / "docs" / "live_recorder_wording_for_review.md"


def _load():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location("export_live_wording", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _table_rows(text: str) -> list[tuple[str, str, str]]:
    rows = []
    for line in text.splitlines():
        match = re.match(r"^\| (\d+) \| `([^`]+)` \| (.*) \| ([^|]*) \|$", line)
        if match:
            rows.append((match.group(2), match.group(3), match.group(1)))
    return rows


def test_every_key_appears_once_with_current_text() -> None:
    module = _load()
    expected = module.collect_rows()
    rows = _table_rows(EXPORT.read_text(encoding="utf-8"))
    keys = [key for key, _, _ in rows]
    assert len(keys) == len(set(keys)), "a key appears more than once"
    by_key = {key: text for key, text, _ in rows}
    assert set(by_key) == {key for key, _, _ in expected}
    for key, text, _ in expected:
        assert by_key[key] == module._cell(text)
    assert [int(n) for _, _, n in rows] == list(range(1, len(rows) + 1))


def test_export_file_matches_regenerated_output_and_states_proposed() -> None:
    module = _load()
    content = EXPORT.read_text(encoding="utf-8")
    assert content == module.render()
    assert "proposed and unapproved" in content
    assert "`pending_marker`" in content
