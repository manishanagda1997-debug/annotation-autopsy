"""Gate files of a live run (Requirement 11, criteria 2 to 4; P13). Temporary trees only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers import gates

DAY = "2026-11-27"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_approval(root: Path, gate: str, listed: dict[str, str], *, name: str | None = None) -> None:
    target = root / gates.APPROVALS_DIR / f"{name or gate}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"gate": gate, "approved_on": DAY, "artefact_sha256": listed}), encoding="utf-8")


def _file(root: Path, rel: str, data: bytes = b"content") -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _sha(data)


def test_a_current_gate_passes(tmp_path: Path) -> None:
    _write_approval(tmp_path, "M5", {"a/b.txt": _file(tmp_path, "a/b.txt")})
    assert gates.check_gate(tmp_path, "M5", ("a/b.txt",)).ok


def test_a_missing_gate_file_is_missing(tmp_path: Path) -> None:
    problems = gates.check_gate(tmp_path, "M3")
    assert problems.missing and not problems.changed


@pytest.mark.parametrize("text", ["{", "[]", '{"gate": "M3"}', '{"gate": "M3", "approved_on": "x", "artefact_sha256": {"a": "b"}}', '{"gate": "M3", "approved_on": "2026-11-27", "artefact_sha256": {}}'])
def test_an_invalid_gate_file_is_missing_not_changed(tmp_path: Path, text: str) -> None:
    target = tmp_path / gates.APPROVALS_DIR / "M3.json"
    target.parent.mkdir(parents=True)
    target.write_text(text, encoding="utf-8")
    problems = gates.check_gate(tmp_path, "M3")
    assert problems.missing and not problems.changed


def test_a_file_that_names_another_gate_is_refused(tmp_path: Path) -> None:
    _write_approval(tmp_path, "M4", {"a.txt": _file(tmp_path, "a.txt")}, name="M3")
    assert gates.check_gate(tmp_path, "M3").missing


def test_a_changed_artefact_is_reported_as_changed(tmp_path: Path) -> None:
    _write_approval(tmp_path, "M3", {"a.txt": _file(tmp_path, "a.txt")})
    (tmp_path / "a.txt").write_bytes(b"other")
    problems = gates.check_gate(tmp_path, "M3")
    assert problems.changed and not problems.missing


def test_a_deleted_artefact_is_missing(tmp_path: Path) -> None:
    _write_approval(tmp_path, "M3", {"a.txt": _file(tmp_path, "a.txt")})
    (tmp_path / "a.txt").unlink()
    assert gates.check_gate(tmp_path, "M3").missing


@pytest.mark.parametrize("rel", ["../outside.txt", "/etc/hosts", "C:/x.txt", "a\\b.txt", "a/../../b.txt"])
def test_a_path_outside_the_tree_is_refused(tmp_path: Path, rel: str) -> None:
    _write_approval(tmp_path, "M3", {rel: "0" * 64})
    problems = gates.check_gate(tmp_path, "M3")
    assert problems.missing and not problems.changed


def test_every_required_artefact_must_be_listed(tmp_path: Path) -> None:
    _write_approval(tmp_path, "M5", {"a.txt": _file(tmp_path, "a.txt")})
    problems = gates.check_gate(tmp_path, "M5", ("a.txt", "m.json"))
    assert problems.missing == ["gate M5: m.json is not listed in approvals/M5.json"]


def test_required_artefacts_of_each_gate() -> None:
    assert gates.required_artefacts("M3", "goemotions", "emotion_labels") == (gates.PLAN_PATH, gates.PRICES_PATH, gates.CAPABILITY_ITEMS_PATH)
    assert gates.required_artefacts("M5", "goemotions", "emotion_labels") == (
        "data/model_answers/manifests/goemotions/emotion_labels/m1.json",
    )
    assert gates.required_artefacts("M2", "x", "y") == gates.TERMS_FILES
    assert gates.required_artefacts("M7", "goemotions", "emotion_labels") == ()
    m4 = gates.required_artefacts("M4", "dices350", "safety_rating")
    assert any(p.endswith("questions.v1.json") for p in m4) and any("allowlists/safety_rating.json" in p for p in m4)
    assert any(p.endswith("measuring_hate_speech_mapping.json") for p in gates.required_artefacts("M4", "measuring_hate_speech", "survey_answers"))
    assert not any("mapping.json" in p or "questions" in p for p in gates.required_artefacts("M4", "goemotions", "emotion_labels"))


def test_the_live_gates_are_the_seven_gates_from_m2_on() -> None:
    assert gates.LIVE_GATES == ("M2", "M3", "M3R", "M4", "M5", "M6", "M7")


def test_check_live_gates_collects_every_problem(tmp_path: Path) -> None:
    problems = gates.check_live_gates(tmp_path, "goemotions", "emotion_labels")
    assert len(problems.missing) == 7 and not problems.changed
