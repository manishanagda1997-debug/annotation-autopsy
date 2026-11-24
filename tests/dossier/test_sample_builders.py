"""Task 5.1: the valid dossier samples S01 to S25."""

from __future__ import annotations

from typing import Any

import pytest

from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE, serialise
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from annotation_autopsy.report.sample_dossiers import SAMPLES, sample
from tests.support.expected_matrix import MATRIX

LINES = DEMO_GUIDELINE.read_text(encoding="utf-8").split("\n")
IDS = sorted(SAMPLES)


def reason_codes(obj: dict[str, Any]) -> set[str]:
    found = {obj["reviewer_record"]["reason_code"]} - {None}
    found |= {p["reason_code"] for card in obj["evidence_cards"] for p in card["unavailable_parts"]}
    found |= {m["reason_code"] for m in obj["system_assessment"]["missing_information"]} - {None}
    return found


def test_the_samples_are_exactly_S01_to_S25() -> None:
    assert IDS == [f"S{n:02d}" for n in range(1, 26)] == sorted(MATRIX)


@pytest.mark.parametrize("sample_id", IDS)
def test_S01_to_S25_build_and_validate(sample_id: str) -> None:
    result = validate_dossier_bytes(serialise(sample(sample_id)), guideline_lookup=lambda version: LINES)
    assert result.ok and result.dossier is not None, [(i.code, i.message) for i in result.issues]


@pytest.mark.parametrize("sample_id", IDS)
def test_each_sample_matches_the_expected_matrix_row(sample_id: str) -> None:
    obj, row = sample(sample_id), MATRIX[sample_id]
    a, record = obj["system_assessment"], obj["reviewer_record"]
    assert a["provisional_outcome"] == row.outcome
    assert tuple(card["availability"] for card in obj["evidence_cards"]) == row.cards
    assert reason_codes(obj) == set(row.reason_codes)
    assert a["recommended_human_action"]["action"] == row.action
    assert (record["availability"], record["decision_class"], record["reason_category"]) == (row.record, row.decision_class, row.reason_category)


@pytest.mark.parametrize("sample_id", IDS)
def test_clause_texts_equal_the_demo_guideline_lines(sample_id: str) -> None:
    for card in sample(sample_id)["evidence_cards"]:
        if card["card_type"] != "guideline" or card["detail"] is None:
            continue
        for clause in card["detail"]["clauses"]:
            source = "\n".join(LINES[clause["line_start"] - 1 : clause["line_end"]])
            assert (clause["text"] == source) == (sample_id != "S19"), (sample_id, clause["clause_id"])


def test_S19_is_the_only_sample_with_a_W2_warning() -> None:
    with_w2 = [sid for sid in IDS if any(i.code == "W2" for i in validate_dossier_bytes(serialise(sample(sid)), guideline_lookup=lambda v: LINES).issues)]
    assert with_w2 == ["S19"]


def test_S18_gives_notice_N1() -> None:
    result = validate_dossier_bytes(serialise(sample("S18")))
    assert result.ok and result.notices == ("N1",)
    assert [sid for sid in IDS if validate_dossier_bytes(serialise(sample(sid))).notices] == ["S18"]


def test_each_sample_has_its_own_dossier_id_and_case_key() -> None:
    ids = [sample(sid)["dossier_id"] for sid in IDS]
    keys = [(sample(sid)["case"]["task_id"], sample(sid)["case"]["annotation_id"]) for sid in IDS]
    assert len(set(ids)) == 25 and len(set(keys)) == 25


def test_builders_return_fresh_copies() -> None:
    first = sample("S01")
    first["case"]["task_id"] = "changed"
    assert sample("S01")["case"]["task_id"] == "DEMO-T-001"
