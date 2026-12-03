"""Guideline integrity and plan file (Requirements 2.1 to 2.4, 3.7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.rubric_eval.guideline import (
    AGREED_RULES,
    GUIDELINE_RELATIVE,
    PLAN_RELATIVE,
    GuidelineError,
    agreed_rule_problems,
    build_plan,
    guideline_sha256,
    read_guideline,
    read_plan,
    write_plan,
)

ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC = "\n".join(sentence for _, sentence in AGREED_RULES) + "\n"


def test_committed_guideline_holds_every_agreed_rule_and_matches_the_plan() -> None:
    text = read_guideline(ROOT / GUIDELINE_RELATIVE, read_plan(ROOT / PLAN_RELATIVE).guideline_sha256)
    assert agreed_rule_problems(text) == []


def test_committed_plan_holds_no_seed_or_assignment() -> None:
    data = json.loads((ROOT / PLAN_RELATIVE).read_text(encoding="utf-8"))
    assert set(data) == {
        "schema_version", "kind", "guideline_path", "guideline_sha256", "guideline_note", "item_ids", "providers",
        "ceiling_usd", "stage9_reserve_usd",
    }
    assert data["item_ids"] == [f"i{n:02d}" for n in range(1, 25)]
    text = json.dumps(data).lower()
    for word in ("seed", "repeat", "stronger", "expected", "pair"):
        assert word not in text


@pytest.mark.parametrize("index", range(len(AGREED_RULES)))
def test_each_missing_agreed_rule_is_named(index: int) -> None:
    section, sentence = AGREED_RULES[index]
    problems = agreed_rule_problems(SYNTHETIC.replace(sentence, "changed"))
    assert problems == [f"section {section}: agreed rule not found"]


def test_build_plan_refuses_a_guideline_without_the_agreed_rules() -> None:
    with pytest.raises(GuidelineError, match="agreed rule not found"):
        build_plan("synthetic guideline without the rules\n")


def test_read_guideline_refuses_any_changed_byte(tmp_path: Path) -> None:
    path = tmp_path / "guideline.md"
    path.write_bytes(SYNTHETIC.encode())
    expected = guideline_sha256(SYNTHETIC.encode())
    assert read_guideline(path, expected) == SYNTHETIC
    path.write_bytes(SYNTHETIC.replace("never", "nevr").encode())
    with pytest.raises(GuidelineError, match="differs from the recorded"):
        read_guideline(path, expected)


def test_read_guideline_refuses_crlf_even_with_a_matching_hash(tmp_path: Path) -> None:
    data = SYNTHETIC.replace("\n", "\r\n").encode()
    path = tmp_path / "guideline.md"
    path.write_bytes(data)
    with pytest.raises(GuidelineError, match="not LF"):
        read_guideline(path, guideline_sha256(data))


def test_plan_round_trip_is_byte_stable(tmp_path: Path) -> None:
    plan = build_plan(SYNTHETIC)
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    write_plan(first, plan)
    write_plan(second, read_plan(first))
    assert first.read_bytes() == second.read_bytes()
    assert plan.ceiling_usd == 3.0 and plan.stage9_reserve_usd == 4.0
