"""Task 6.3: the new-file-only writer and the record flow."""

from __future__ import annotations

import ast
import inspect
import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from annotation_autopsy.app import decision_file
from annotation_autopsy.app.decision_file import DecisionRefused, DecisionWriteError, DossierChanged, Recorded, record_decision, sha256_of_bytes, write_decision
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.sample_fixtures import DECISIONS_BY_ID, dossier_bytes
from tests.support.decision_tools import BytesProvider, provider_for, snapshot

S01 = dossier_bytes("S01")
KEY = ("DEMO-T-001", "DEMO-A-001")
FIXED_TIME = datetime(2026, 2, 1, 9, 30, 15, 999_000, tzinfo=UTC)


def clock() -> datetime:
    return FIXED_TIME


def ids(*values: str):
    queue = list(values)
    return lambda: queue.pop(0)


def record(folder: Path, provider: BytesProvider | None = None, **overrides: object) -> object:
    args: dict[str, object] = dict(decision="uphold_reviewer_decision", role="qa_lead", rationale=None)
    args.update(overrides)
    return record_decision(provider or provider_for("S01"), None, *KEY, sha256_of_bytes(S01), args["decision"], args["role"], args["rationale"], folder, clock=clock, id_factory=args.get("ids", ids("DEC-1")))  # type: ignore[arg-type]


def test_writer_creates_a_new_file_with_the_expected_fields(tmp_path: Path) -> None:
    outcome = record(tmp_path)
    assert isinstance(outcome, Recorded) and outcome.path == tmp_path / "DEC-1.decision.json"
    content = json.loads(outcome.path.read_text(encoding="utf-8"))
    assert content["dossier_id"] == "DEMO-DOSSIER-001" and content["dossier_sha256"] == sha256_of_bytes(S01)
    assert (content["decision"], content["decided_by_role"], content["rationale"]) == ("uphold_reviewer_decision", "qa_lead", None)
    assert content["data_provenance"]["kind"] == "constructed_demonstration"
    assert validate_decision_bytes(outcome.path.read_bytes()).ok


def test_writer_refuses_an_existing_path_and_leaves_its_bytes_unchanged(tmp_path: Path) -> None:
    content = json.loads(DECISIONS_BY_ID["D02"].content())
    first = write_decision(tmp_path, content)
    before = first.read_bytes()
    with pytest.raises(DecisionWriteError, match="already exists"):
        write_decision(tmp_path, {**content, "decision": "uphold_reviewer_decision"})
    assert first.read_bytes() == before


def test_writer_uses_exclusive_create() -> None:
    source = inspect.getsource(decision_file.write_decision)
    assert 'open(path, "xb")' in source


def test_changed_decision_is_a_second_file_and_the_first_is_untouched(tmp_path: Path) -> None:
    first = record(tmp_path, ids=ids("DEC-1"))
    before = snapshot(tmp_path)
    second = record(tmp_path, decision="overturn_reviewer_decision", ids=ids("DEC-2"))
    assert isinstance(first, Recorded) and isinstance(second, Recorded) and first.path != second.path
    after = snapshot(tmp_path)
    assert after["DEC-1.decision.json"] == before["DEC-1.decision.json"] and set(after) == {"DEC-1.decision.json", "DEC-2.decision.json"}


def test_file_name_comes_from_decision_id_not_from_role_or_rationale(tmp_path: Path) -> None:
    outcome = record(tmp_path, rationale="../../escape/attempt\\..\\x.decision.json", ids=ids("DEC-7"))
    assert isinstance(outcome, Recorded) and outcome.path.name == "DEC-7.decision.json" and outcome.path.parent == tmp_path
    assert [p.name for p in tmp_path.iterdir()] == ["DEC-7.decision.json"]


def test_a_decision_id_that_is_not_an_identifier_is_refused(tmp_path: Path) -> None:
    outcome = record(tmp_path, ids=ids("../outside"))
    assert isinstance(outcome, DecisionRefused) and list(tmp_path.iterdir()) == []


FORBIDDEN_CALLS = {"remove", "unlink", "rmtree", "replace", "rename", "rmdir", "truncate", "write_text", "write_bytes"}


def test_module_has_no_delete_edit_or_overwrite_function_or_call() -> None:
    tree = ast.parse(Path(decision_file.__file__).read_text(encoding="utf-8"))
    names = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "") for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not names & FORBIDDEN_CALLS
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert not {n for n in defined if any(w in n for w in ("delete", "remove", "edit", "overwrite", "update", "rename"))}
    modes = [n.args[1].value for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "open" and len(n.args) > 1 and isinstance(n.args[1], ast.Constant)]
    assert modes == ["xb"]


def test_recorded_at_is_utc_whole_seconds_from_the_clock(tmp_path: Path) -> None:
    outcome = record(tmp_path)
    assert json.loads(outcome.path.read_text(encoding="utf-8"))["recorded_at"] == "2026-02-01T09:30:15Z"
    local = datetime(2026, 2, 1, 11, 30, 15, tzinfo=timezone(timedelta(hours=2)))
    assert decision_file.format_recorded_at(local) == "2026-02-01T09:30:15Z"
    with pytest.raises(ValueError):
        decision_file.format_recorded_at(datetime(2026, 2, 1))


def test_record_writes_the_hash_of_the_bytes_just_obtained(tmp_path: Path) -> None:
    provider = provider_for("S01")
    outcome = record(tmp_path, provider)
    assert isinstance(outcome, Recorded) and outcome.dossier_sha256 == sha256_of_bytes(provider.by_key[KEY]) and provider.calls == 1


def test_record_refuses_with_E7_when_the_bytes_changed_and_writes_no_file(tmp_path: Path) -> None:
    changed = BytesProvider({KEY: S01.replace(b"Fictional answer", b"Fictional answer!", 1)})
    outcome = record(tmp_path, changed)
    assert isinstance(outcome, DossierChanged) and outcome.error_view == "E7"
    assert not tmp_path.exists() or list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("field", "value"), [("decision", "reject_annotation"), ("role", "Jane Smith"), ("role", "auditor")])
def test_record_validates_role_and_decision_values(tmp_path: Path, field: str, value: str) -> None:
    outcome = record(tmp_path, **{field: value})
    assert isinstance(outcome, DecisionRefused) and outcome.issues and list(tmp_path.iterdir()) == []


def test_record_has_no_link_to_the_recommended_action() -> None:
    parameters = set(inspect.signature(record_decision).parameters)
    assert not {p for p in parameters if "action" in p or "recommend" in p}
    assert {"decision", "role", "rationale", "shown_sha256"} <= parameters


def test_viewing_a_dossier_writes_no_file(tmp_path: Path) -> None:
    from annotation_autopsy.app.service import open_case
    from tests.support.vm_tools import CAT

    open_case(provider_for("S01"), None, *KEY, tmp_path, CAT)  # type: ignore[arg-type]
    assert list(tmp_path.iterdir()) == []
