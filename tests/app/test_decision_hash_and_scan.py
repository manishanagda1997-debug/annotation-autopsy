"""Task 6.1: exact-byte hash, reader and classification."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from annotation_autopsy.app import decision_file
from annotation_autopsy.app.decision_file import classify_files, scan_decisions, sha256_of_bytes
from annotation_autopsy.report.sample_dossiers import sample
from annotation_autopsy.report.sample_fixtures import DECISIONS_BY_ID, dossier_bytes, s06_variant_bytes
from tests.support.decision_tools import place, snapshot

S01 = dossier_bytes("S01")


def test_hash_equals_hashlib_sha256_of_the_exact_bytes() -> None:
    assert sha256_of_bytes(S01) == hashlib.sha256(S01).hexdigest()


def test_hash_changes_when_only_a_trailing_newline_changes() -> None:
    assert sha256_of_bytes(S01) != sha256_of_bytes(S01.rstrip(b"\n"))


def test_hash_changes_when_only_line_endings_change() -> None:
    assert sha256_of_bytes(S01) != sha256_of_bytes(S01.replace(b"\n", b"\r\n"))


def test_hash_changes_when_only_key_order_changes() -> None:
    reordered = json.dumps(dict(reversed(list(json.loads(S01).items()))), indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    assert json.loads(reordered) == json.loads(S01) and sha256_of_bytes(reordered) != sha256_of_bytes(S01)


def test_hash_path_never_calls_json_dumps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[object] = []
    real = json.dumps
    monkeypatch.setattr(json, "dumps", lambda *a, **k: calls.append(a) or real(*a, **k))
    sha256_of_bytes(S01)
    scan_decisions(tmp_path, "DEMO-DOSSIER-001", sha256_of_bytes(S01))
    assert calls == []


def test_reserialised_dossier_gives_a_different_hash_and_the_file_is_not_applying(tmp_path: Path) -> None:  # D05
    place(tmp_path, "D05")
    s05 = dossier_bytes("S05")
    result = scan_decisions(tmp_path, sample("S05")["dossier_id"], sha256_of_bytes(s05))
    assert result.matching == () and [n.decision_id for n in result.not_applying] == ["DEMO-DECISION-005"]


def test_one_changed_character_gives_not_applying(tmp_path: Path) -> None:  # D06
    place(tmp_path, "D06")
    result = scan_decisions(tmp_path, sample("S06")["dossier_id"], sha256_of_bytes(s06_variant_bytes()))
    assert result.matching == () and [n.decision_id for n in result.not_applying] == ["DEMO-DECISION-006"]
    original = scan_decisions(tmp_path, sample("S06")["dossier_id"], sha256_of_bytes(dossier_bytes("S06")))
    assert [r.decision_id for r in original.matching] == ["DEMO-DECISION-006"]


def test_mismatched_hash_is_listed_as_not_applying(tmp_path: Path) -> None:
    place(tmp_path, "D02")
    result = scan_decisions(tmp_path, "DEMO-DOSSIER-001", "0" * 64)
    assert result.matching == () and [n.decision_id for n in result.not_applying] == ["DEMO-DECISION-002"]


def test_not_applying_file_is_never_current_and_never_history(tmp_path: Path) -> None:
    place(tmp_path, "D15", "D15M")
    summary = decision_file.summarise(scan_decisions(tmp_path, sample("S05")["dossier_id"], sha256_of_bytes(dossier_bytes("S05"))))
    assert summary.current.record.decision_id == "DEMO-DECISION-015M"
    assert [r.decision_id for r in summary.history] == []
    assert [n.decision_id for n in summary.not_applying] == ["DEMO-DECISION-015"]


def test_other_dossier_id_is_ignored(tmp_path: Path) -> None:  # D07
    place(tmp_path, "D07")
    result = scan_decisions(tmp_path, "DEMO-DOSSIER-001", sha256_of_bytes(S01))
    assert (result.matching, result.not_applying, result.invalid, result.ignored) == ((), (), (), 1)


@pytest.mark.parametrize(("sample_id", "rule"), [("D08", "DS4"), ("D09", "DS4"), ("D10", "DS6")])
def test_invalid_files_are_listed_with_reason_and_not_used(tmp_path: Path, sample_id: str, rule: str) -> None:
    place(tmp_path, sample_id)
    result = scan_decisions(tmp_path, "DEMO-DOSSIER-001", sha256_of_bytes(S01))
    assert result.matching == () and len(result.invalid) == 1
    assert result.invalid[0].rule_codes == (rule,) and result.invalid[0].reason


def test_unreadable_file_is_listed_as_invalid(tmp_path: Path) -> None:
    (tmp_path / "broken.decision.json").write_bytes(b"\xff\xfe not json")
    result = scan_decisions(tmp_path, "DEMO-DOSSIER-001", sha256_of_bytes(S01))
    assert [(i.file_name, i.rule_codes) for i in result.invalid] == [("broken.decision.json", ("DS1",))]


def test_scan_leaves_every_file_byte_identical_and_present(tmp_path: Path) -> None:
    place(tmp_path, *DECISIONS_BY_ID)
    before = snapshot(tmp_path)
    scan_decisions(tmp_path, "DEMO-DOSSIER-001", sha256_of_bytes(S01))
    scan_decisions(tmp_path, sample("S02")["dossier_id"], sha256_of_bytes(dossier_bytes("S02")))
    assert snapshot(tmp_path) == before


def test_scan_reads_only_decision_files_and_a_missing_folder_holds_none(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("not a decision", encoding="utf-8")
    assert scan_decisions(tmp_path, "x", "0" * 64) == classify_files([], "x", "0" * 64)
    assert scan_decisions(tmp_path / "missing", "x", "0" * 64).matching == ()
