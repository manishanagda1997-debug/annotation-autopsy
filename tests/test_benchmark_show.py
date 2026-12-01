"""The show-conversation command (dev-benchmark-tools tasks 13.1, 13.2; Req 18, 3.8; part of Property 33)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from annotation_autopsy.benchmark.commands.show import main
from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401

EXPERT_MARKER = "EXPERTMARKER"


def _tree(root: Path) -> dict[str, tuple[int, int]]:
    return {p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(root.rglob("*"))}


@pytest.fixture
def marked(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> BenchmarkFixture:  # noqa: F811
    """A copy whose expert columns carry markers; the report records the new table hash so the checks still pass."""
    import json

    from annotation_autopsy.benchmark.tools.canonical import sha256_file

    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    table = pd.read_csv(copy.paths.table, dtype=str, keep_default_na=False)
    for column in ("expert_label", "expert_reason_codes", "expert_harm_type", "expert_harm_degree"):
        table[column] = EXPERT_MARKER
    table.to_csv(copy.paths.table, index=False, lineterminator="\n")
    report = json.loads(copy.paths.report.read_text(encoding="utf-8"))
    report["operational_table_sha256"] = sha256_file(copy.paths.table)
    copy.paths.report.write_text(json.dumps(report), encoding="utf-8")
    return copy


def _command(f: BenchmarkFixture):  # noqa: ANN202
    return lambda argv: main(argv, root=f.root, pins=f.pins, expected=f.expected)


def test_prints_only_the_id_and_the_conversation_text(marked: BenchmarkFixture, capsys: pytest.CaptureFixture[str]) -> None:
    table = pd.read_csv(marked.paths.table, dtype=str, keep_default_na=False)
    conversation = table["conversation_id"].iloc[0]
    rows = table[table["conversation_id"] == conversation]
    before = _tree(marked.root)
    assert run(_command(marked), ["--conversation-id", conversation]) == 0
    out = capsys.readouterr()
    assert out.err == ""
    assert out.out == (f"conversation {conversation}\n--- context ---\n{rows['conversation_context'].iloc[0]}\n"
                       f"--- bot_response ---\n{rows['bot_response'].iloc[0]}\n")
    assert EXPERT_MARKER not in out.out and DEMOGRAPHIC_MARKER not in out.out
    assert not any(rater in out.out for rater in set(table["rater_id"]))
    assert _tree(marked.root) == before


def test_an_unknown_id_is_named_and_exits_2(benchmark_fixture: BenchmarkFixture, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    assert run(_command(benchmark_fixture), ["--conversation-id", "999999"]) == 2
    assert capsys.readouterr().err == "conversation 999999 is not in the operational table\n"


def test_no_output_folder_argument_exists(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    assert run(_command(benchmark_fixture), ["--conversation-id", "1", "--output-folder", str(tmp_path / "x")]) == 2
    assert not (tmp_path / "x").exists()


def test_the_table_checks_run_first(benchmark_fixture: BenchmarkFixture, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    copy.paths.table.write_bytes(copy.paths.table.read_bytes() + b"\n")
    assert run(_command(copy), ["--conversation-id", "1"]) == 2
    captured = capsys.readouterr()
    assert "table hash differs" in captured.err and "--- context ---" not in captured.out
