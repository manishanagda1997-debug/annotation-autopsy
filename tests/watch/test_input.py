"""Stage 6 task 3: Stage 5 input verification (synthetic fixture only)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from annotation_autopsy.watch.input import (
    EVALUATION_RECORD, FREEZE_RECORD, PREDICTIONS, RULES, InputError, read_stage5_inputs,
)
from tests.fixtures.watch_stage5 import write_stage5


def test_valid_inputs_are_read(tmp_path: Path) -> None:
    inputs = read_stage5_inputs(write_stage5(tmp_path))
    assert inputs.rules_version == "rules-v1" and len(inputs.predictions) == 3 * 14
    assert PREDICTIONS in inputs.sources and len(inputs.evaluation_chain_ref) == 64


def test_freeze_hash_mismatch_refuses_input(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    (tmp_path / RULES).write_text(json.dumps({"rules_version": "changed"}))
    with pytest.raises(InputError) as error:
        read_stage5_inputs(tmp_path)
    assert error.value.file == RULES and "freeze record" in error.value.check


def test_evaluation_chain_mismatch_refuses_input(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    path = tmp_path / EVALUATION_RECORD
    lines = path.read_text().splitlines(keepends=True)
    path.write_text(lines[1] + lines[0])  # reordered lines break the chain
    with pytest.raises(InputError) as error:
        read_stage5_inputs(tmp_path)
    assert error.value.file == EVALUATION_RECORD and "chain" in error.value.check


def test_changed_predictions_refuse_input(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    with (tmp_path / PREDICTIONS).open("a") as handle:
        handle.write("synworker999,A1,fires,{},x\n")
    with pytest.raises(InputError, match="evaluation record"):
        read_stage5_inputs(tmp_path)


def test_edited_freeze_record_breaks_the_chain(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    record = json.loads((tmp_path / FREEZE_RECORD).read_text())
    (tmp_path / FREEZE_RECORD).write_text(json.dumps(record, indent=1))  # same content, different bytes
    with pytest.raises(InputError) as error:
        read_stage5_inputs(tmp_path)
    assert error.value.file == EVALUATION_RECORD


def test_prediction_rows_are_simulated_summaries(tmp_path: Path) -> None:
    rows = read_stage5_inputs(write_stage5(tmp_path)).predictions
    assert {r.status for r in rows} == {"fires", "does_not_fire"}
    assert all(r.source_worker_id.startswith("synworker") for r in rows)
    assert all(isinstance(r.values, dict) for r in rows)  # per-pattern aggregate metrics, not task-level evidence
    assert "synworker" not in repr(rows[0]) and "values" not in repr(rows[0])


def test_input_reader_does_not_write_sources(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()}
    read_stage5_inputs(tmp_path)
    after = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()}
    assert before == after


def test_invalid_input_error_does_not_echo_values(tmp_path: Path) -> None:
    write_stage5(tmp_path)
    rows = (tmp_path / PREDICTIONS).read_text().splitlines(keepends=True)
    rows[1] = rows[1].replace(",fires,", ",secretstatus,").replace(",does_not_fire,", ",secretstatus,")
    data = "".join(rows).encode()
    (tmp_path / PREDICTIONS).write_bytes(data)
    # Re-point the evaluation record at the changed file so the row check is reached.
    from tests.fixtures.watch_stage5 import write_stage5 as rewrite
    rewrite(tmp_path, predictions=data)
    with pytest.raises(InputError) as error:
        read_stage5_inputs(tmp_path)
    text = str(error.value)
    assert "secretstatus" not in text and "synworker" not in text and "row 2" in text


def test_reader_opens_only_approved_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_stage5(tmp_path)
    opened: list[str] = []
    real = Path.read_bytes

    def spy(self: Path) -> bytes:
        opened.append(os.path.relpath(self, tmp_path).replace(os.sep, "/"))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", spy)
    read_stage5_inputs(tmp_path)
    allowed = {FREEZE_RECORD, EVALUATION_RECORD, RULES, PREDICTIONS, "results/pattern_analysis/applicability.json"}
    assert all(name in allowed or name.startswith("results/pattern_analysis/real_") for name in opened)
