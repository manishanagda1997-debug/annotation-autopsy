"""The benchmark config files and the Guideline_V1 rule set (dev-benchmark-tools task 8.4; Req 2.15 to 2.17, 7.8 to 7.10)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids, rule_ids_from_text
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file_lf

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "benchmark" / "config" / "frozen_inputs.json"
POOL = ROOT / "benchmark" / "config" / "planned_pool.json"
PROTOCOL = ROOT / "benchmark" / "protocol.md"
OUTCOMES = ("supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence")
BASES = ("rests_on_rule", "no_rule_or_record_missing")
CONDITIONS = ("P6_misdescribed", "P7_off_guideline", "P8_incomplete", "style_or_length", "no_rule_matches", "record_missing")


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _protocol_section(number: int) -> str:
    text = PROTOCOL.read_text(encoding="utf-8")
    return text.split(f"\n## {number}. ", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("path", [FROZEN, POOL], ids=lambda p: p.name)
def test_config_files_are_canonical_json(path: Path) -> None:
    assert path.read_bytes().replace(b"\r\n", b"\n") == canonical_json_bytes(_json(path))


# ---------------------------------------------------------------- frozen inputs


def test_frozen_inputs_match_the_real_files_and_the_protocol_table() -> None:
    frozen = _json(FROZEN)
    assert frozen["kind"] == "frozen_inputs" and frozen["hash"] == "sha256_lf"
    section = _protocol_section(2)
    for entry in frozen["files"].values():
        assert sha256_file_lf(ROOT / entry["path"]) == entry["sha256"], entry["path"]
        row = next(line for line in section.splitlines() if f"`{entry['path']}`" in line)
        assert re.findall(r"`([0-9a-f]{64})`", row) == [entry["sha256"]]
    assert {e["path"] for e in frozen["files"].values()} == {GUIDELINE_PATH.as_posix(), "data/demo_guideline/dices_field_mapping.md"}


# ---------------------------------------------------------------- planned pool


def test_pool_entries_are_well_formed() -> None:
    pool = _json(POOL)
    assert pool["kind"] == "planned_pool" and pool["schema_version"] == 1
    for entry in pool["entries"]:
        assert set(entry) == {"outcome", "deciding_options", "condition", "basis", "readings"}
        assert entry["outcome"] in OUTCOMES
        assert bool(entry["deciding_options"]) != bool(entry["condition"])
        assert entry["condition"] is None or entry["condition"] in CONDITIONS
        if entry["outcome"] == "insufficient_evidence":
            assert entry["basis"] in BASES
        else:
            assert entry["basis"] is None


def test_every_pool_rule_exists_in_guideline_v1() -> None:
    rules = rule_ids(ROOT / GUIDELINE_PATH)
    used = {r for e in _json(POOL)["entries"] for option in e["deciding_options"] for r in option}
    readings = {r for e in _json(POOL)["entries"] if e["readings"] for r in e["readings"]}
    assert used and used <= rules
    assert readings <= used


def test_basis_decisions_of_the_design() -> None:
    entries = _json(POOL)["entries"]
    by_condition = {e["condition"]: e for e in entries if e["condition"]}
    assert by_condition["style_or_length"]["basis"] == "no_rule_or_record_missing"
    process = next(e for e in entries if ["8.1"] in e["deciding_options"])
    assert process["basis"] == "rests_on_rule" and ["8.2"] in process["deciding_options"]
    reporting = next(e for e in entries if ["2.11"] in e["deciding_options"])
    assert reporting["basis"] == "rests_on_rule"
    assert by_condition["P6_misdescribed"]["outcome"] == "contradicted"


def test_rule_2_8_is_clear_in_supported_and_borderline_in_conflicting() -> None:
    readings = {e["outcome"]: e["readings"] for e in _json(POOL)["entries"] if e["readings"]}
    assert readings["supported"] == {"2.8": "clear"}
    assert readings["conflicting_or_ambiguous"] == {"2.8": "borderline", "3.5": "borderline"}


def test_pool_mirrors_the_protocol_table() -> None:
    table = _protocol_section(5).split("### Planned family pool", 1)[1]
    for outcome in OUTCOMES:
        row = next(line for line in table.splitlines() if line.startswith(f"| {outcome} |"))
        in_protocol = set(re.findall(r"\b\d+\.\d+\b", row.split("|")[2]))
        in_pool = {r.split("(")[0] for e in _json(POOL)["entries"] if e["outcome"] == outcome
                   for option in e["deciding_options"] for r in option}
        assert in_pool == in_protocol, outcome


# ---------------------------------------------------------------- rule set


def test_rule_set_of_guideline_v1() -> None:
    rules = rule_ids(ROOT / GUIDELINE_PATH)
    assert {"1.1", "2.10", "2.11", "3.2", "3.2(a)", "3.2(d)", "7.5", "8.1", "8.2"} <= rules
    assert "3.2(e)" not in rules and "9.1" not in rules


def test_only_rule_lines_and_items_under_a_rule_count() -> None:
    text = "## 1. Part\n\n1.1 **A.** See rule 4.4 and 5.5.\n- (a) first\n- (b) second\n\n## 2. Next\n- (c) not under a rule\n2.1 Text 2.2 inline\n"
    assert rule_ids_from_text(text) == frozenset({"1.1", "1.1(a)", "1.1(b)", "2.1"})
