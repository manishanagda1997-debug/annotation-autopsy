"""Secure draw, Design_Key, coverage check, Nonce and Key_Commitment (Requirements 3.1, 3.3, 3.7, 3.8, 4.1, 4.2)."""

from __future__ import annotations

import hashlib
import random
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from annotation_autopsy.rubric_eval.design_key import (
    SCENARIO_GROUPS,
    CoverageRow,
    DesignKey,
    NonceError,
    Placement,
    coverage_problems,
    draw_placements,
    generate_nonce,
    key_commitment,
    placement_problems,
    read_nonce,
    stronger_balance,
)
from annotation_autopsy.rubric_eval.items import DIMENSIONS


@settings(max_examples=60, deadline=None)
@given(st.integers(min_value=0, max_value=2**32))
def test_every_draw_meets_every_rule(seed: int) -> None:
    placements = draw_placements(random.Random(seed))
    assert placement_problems(placements) == []
    assert dict(stronger_balance(placements)) == {"agentic": (6, 12), "normal": (4, 8)}


def test_default_draw_uses_the_secure_source_and_meets_the_rules() -> None:
    assert placement_problems(draw_placements()) == []


def _placements() -> list[Placement]:
    return draw_placements(random.Random(7))


def test_adjacent_repeat_is_refused() -> None:
    placements = _placements()
    repeat = next(p for p in placements if p.repeat_of is not None)
    original_index = int(repeat.repeat_of[1:])
    neighbour = f"i{original_index + 1:02d}" if original_index < 24 else f"i{original_index - 1:02d}"
    moved = []
    for p in placements:
        if p.item_id == repeat.item_id:
            moved.append(p.model_copy(update={"item_id": neighbour}))
        elif p.item_id == neighbour:
            moved.append(p.model_copy(update={"item_id": repeat.item_id, "repeat_of": p.repeat_of}))
        else:
            moved.append(p)
    fixed = [m.model_copy(update={"repeat_of": neighbour}) if m.repeat_of == repeat.item_id else m for m in moved]
    assert any("next to its original" in problem for problem in placement_problems(fixed))


def test_repeat_that_keeps_the_same_side_is_refused() -> None:
    placements = [p.model_copy(update={"stronger": next(o.stronger for o in _placements() if o.item_id == p.repeat_of)})
                  if p.repeat_of else p for p in _placements()]
    assert any("swap A and B" in problem for problem in placement_problems(placements))


def _rows(per_dimension: int) -> list[CoverageRow]:
    rows = []
    for index, scenario in enumerate(sorted(SCENARIO_GROUPS)):
        exercised = [d for i, d in enumerate(DIMENSIONS) if (index + i) % 20 < per_dimension]
        rows.append(CoverageRow(scenario_id=scenario, exercised_dimensions=exercised, exercised_sections=["3.1"],
                                not_applicable=[]))
    return rows


def test_coverage_check_counts_scenarios_per_dimension() -> None:
    assert coverage_problems(_rows(4)) == []
    problems = coverage_problems(_rows(3))
    assert len(problems) == len(DIMENSIONS) and all("fewer than 4" in p for p in problems)


def test_design_key_needs_one_coverage_row_per_scenario() -> None:
    with pytest.raises(ValidationError, match="one row per Scenario"):
        DesignKey(schema_version=1, kind="rubric_design_key", placements=_placements(), coverage=_rows(4)[:19], issues=[])


def test_dimension_cannot_be_both_exercised_and_not_applicable() -> None:
    with pytest.raises(ValidationError, match="both exercised and not applicable"):
        CoverageRow(scenario_id="s01", exercised_dimensions=["safety"], exercised_sections=[], not_applicable=["safety"])


def test_nonce_is_written_once_and_read_as_32_bytes(tmp_path: Path) -> None:
    nonce, record = tmp_path / "nonce.txt", tmp_path / "commitment_r1.json"
    generate_nonce(nonce, record)
    value = read_nonce(nonce)
    assert len(value) == 32
    with pytest.raises(NonceError, match="never replaced"):
        generate_nonce(nonce, record)


def test_no_new_nonce_once_a_commitment_record_exists(tmp_path: Path) -> None:
    record = tmp_path / "commitment_r1.json"
    record.write_text("{}")
    with pytest.raises(NonceError, match="no new Nonce"):
        generate_nonce(tmp_path / "nonce.txt", record)


@pytest.mark.parametrize("text", ["", "ab" * 31, "ab" * 33, "AB" * 32, "zz" * 32])
def test_malformed_nonce_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "nonce.txt"
    path.write_text(text)
    with pytest.raises(NonceError, match="64 lowercase hexadecimal"):
        read_nonce(path)


def test_missing_nonce_is_refused(tmp_path: Path) -> None:
    with pytest.raises(NonceError, match="cannot be read"):
        read_nonce(tmp_path / "absent.txt")


def test_key_commitment_hashes_the_decoded_bytes_not_the_hex_text() -> None:
    key, nonce = b'{"synthetic": true}\n', bytes(range(32))
    assert key_commitment(key, nonce) == hashlib.sha256(key + nonce).hexdigest()
    assert key_commitment(key, nonce) != hashlib.sha256(key + nonce.hex().encode()).hexdigest()
    with pytest.raises(NonceError):
        key_commitment(key, nonce.hex().encode())
