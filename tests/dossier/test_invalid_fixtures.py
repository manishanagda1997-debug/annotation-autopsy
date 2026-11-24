"""Task 5.2: the invalid fixtures I01 to I25."""

from __future__ import annotations

import pytest

from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from annotation_autopsy.report.sample_fixtures import INVALID_FIXTURES

BY_ID = {f.fixture_id: f for f in INVALID_FIXTURES}


def test_the_fixtures_are_exactly_I01_to_I25() -> None:
    assert sorted(BY_ID) == [f"I{n:02d}" for n in range(1, 26)]


@pytest.mark.parametrize("fixture_id", sorted(BY_ID))
def test_I01_to_I25_each_fail_with_the_expected_rule_and_error_view(fixture_id: str) -> None:
    fixture = BY_ID[fixture_id]
    result = validate_dossier_bytes(fixture.build())
    assert not result.ok and result.dossier is None
    assert result.errors[0].error_view == fixture.error_view


@pytest.mark.parametrize("fixture_id", sorted(BY_ID))
def test_each_invalid_fixture_has_exactly_one_defect(fixture_id: str) -> None:
    """The only errors are those of the fixture's own rule (I15 has two cards wrong, both under C1)."""
    fixture = BY_ID[fixture_id]
    assert {i.code for i in validate_dossier_bytes(fixture.build()).errors} == set(fixture.rules)


def test_I19_I20_I21_cover_the_timing_and_reason_category_rule() -> None:
    assert all(BY_ID[f].rules == ("C19",) for f in ("I19", "I20", "I21"))
    messages = {validate_dossier_bytes(BY_ID[f].build()).errors[0].message for f in ("I19", "I20", "I21")}
    assert all("explicitly classified as time related" in m for m in messages)


def test_I02_is_built_in_memory_and_never_committed() -> None:
    assert BY_ID["I02"].committed is False and len(BY_ID["I02"].build()) > 2 * 1024 * 1024
    assert all(f.committed for f in INVALID_FIXTURES if f.fixture_id != "I02")
