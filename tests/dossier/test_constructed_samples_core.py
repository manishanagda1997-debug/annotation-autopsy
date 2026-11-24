"""Task 1.5: the constructed sample builder core."""

from __future__ import annotations

import hashlib
import re

from annotation_autopsy.report.constructed_samples import guideline_clause, minimal_valid_dossier, serialise, sha256_hex, with_changes, without
from annotation_autopsy.report.dossier_format import Dossier

FICTIONAL = re.compile(r"^(DEMO-[A-Z-]+-[0-9]{3}|worker-demo-[0-9]{2}|reviewer-demo-[0-9]{2})$")


def test_minimal_dossier_parses_with_the_models() -> None:
    Dossier.model_validate(minimal_valid_dossier())


def test_minimal_dossier_uses_only_fictional_identifier_patterns() -> None:
    d = minimal_valid_dossier()
    ids = [d["case"]["task_id"], d["case"]["annotation_id"], d["case"]["worker_ref"], d["reviewer_record"]["reviewer_id"]]
    assert all(FICTIONAL.match(i) for i in ids), ids


def test_minimal_dossier_is_marked_constructed() -> None:
    d = minimal_valid_dossier()
    assert d["generator"]["kind"] == "constructed_sample"
    assert d["data_provenance"]["kind"] == "constructed_demonstration"
    assert "Constructed demonstration data" in d["data_provenance"]["statement"]


def test_serialise_is_byte_stable() -> None:
    first, second = serialise(minimal_valid_dossier()), serialise(minimal_valid_dossier())
    assert first == second
    assert first.endswith(b"}\n") and b"\r" not in first and not first.startswith(b"\xef\xbb\xbf")


def test_with_changes_does_not_mutate_the_input() -> None:
    original = minimal_valid_dossier()
    snapshot = serialise(original)
    changed = with_changes(original, ["case", "task_id"], "DEMO-T-999")
    assert serialise(original) == snapshot
    assert changed["case"]["task_id"] == "DEMO-T-999"


def test_without_removes_exactly_one_path() -> None:
    original = minimal_valid_dossier()
    smaller = without(original, ["case", "task_type"])
    assert "task_type" not in smaller["case"]
    assert set(original["case"]) - set(smaller["case"]) == {"task_type"}
    assert "task_type" in original["case"]


def test_sha256_hex_matches_hashlib() -> None:
    assert sha256_hex(b"abc") == hashlib.sha256(b"abc").hexdigest()
    assert sha256_hex(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_clause_text_is_the_exact_guideline_line() -> None:
    text, line = guideline_clause("2.1")
    assert text.startswith("2.1 **Advice.**") and line == 36
    clause = minimal_valid_dossier()["evidence_cards"][0]["detail"]["clauses"][0]
    assert clause["text"] == text and clause["line_start"] == line
    assert clause["text_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
