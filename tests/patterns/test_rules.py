"""The Rules_File (pattern-analysis Requirement 4.1, 4.2; Stage 5 task 5.8)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.patterns.rules import RULES_PATH, RulesError, RulesFile, as_definitions, canonical_json, read_rules
from tests.support.study_sim import ROOT, plan

RULES_FILE = ROOT / RULES_PATH


def test_rules_match_plan() -> None:
    rules = read_rules(RULES_FILE)
    assert rules.rules_version == "rules-v1"
    assert as_definitions(rules) == plan().common.definitions
    d = plan().common.definitions
    assert (rules.T3.duration_multiplier, rules.A1.key_intervals_max) == (round(1 / d.t3_threshold_factor), d.a1_max_key_intervals - 1)
    assert rules.min_logical_tasks == 15 == d.minimum_records


def test_every_definition_has_a_rule() -> None:
    raw = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    assert set(raw) == {"rules_version", "min_logical_tasks", *[f"{k}{i}" for k, n in (("T", 5), ("L", 3), ("W", 2), ("A", 4)) for i in range(1, n + 1)]}


def _write(tmp_path: Path, raw: dict, canonical: bool = True) -> Path:
    path = tmp_path / "rules.json"
    path.write_bytes((canonical_json(raw) if canonical else json.dumps(raw)).encode("utf-8"))
    return path


@pytest.mark.parametrize("change", ["version", "extra", "negative", "missing", "not canonical"])
def test_an_invalid_rules_file_is_refused(tmp_path: Path, change: str) -> None:
    raw = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    if change == "version":
        raw["rules_version"] = "rules-v2"
    elif change == "extra":
        raw["T1"]["note"] = "x"
    elif change == "negative":
        raw["T2"]["cv_max"] = -0.05
    elif change == "missing":
        del raw["A4"]
    with pytest.raises(RulesError):
        read_rules(_write(tmp_path, raw, canonical=change != "not canonical"))


def test_an_unreadable_rules_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "rules.json"
    path.write_bytes(b"\xff")
    with pytest.raises(RulesError, match="cannot read"):
        read_rules(path)


def test_rules_v1_needs_one_minimum_one_away_length_and_one_set_of_cycles() -> None:
    raw = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    for key, field, value in (("W2", "min_records", 20), ("A2", "away_ms", 2000), ("L3", "cycle_lengths", [2, 3])):
        changed = json.loads(json.dumps(raw))
        changed[key][field] = value
        with pytest.raises(RulesError, match="one record minimum"):
            as_definitions(RulesFile.model_validate(changed))
