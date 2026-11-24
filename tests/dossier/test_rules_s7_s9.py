"""Task 2.3: rules S7, S8 and S9."""

from __future__ import annotations

import pytest

from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS  # read only: the project's own list of rater attribute names
from annotation_autopsy.report.constructed_samples import with_changes, without
from annotation_autopsy.report.forbidden_keys import DEMOGRAPHIC_NAMES, is_demographic_key
from tests.support.dossier_tools import codes, run, valid

# ---------------------------------------------------------------- S7


def test_S7_rejects_unknown_key_at_equal_minor() -> None:  # I17
    result = run(with_changes(valid(), ["extra_field"], 1))
    assert codes(result) == ["S7"] and result.issues[0].error_view == "E4" and result.dossier is None
    assert result.issues[0].plain_path == "extra_field"


def test_S7_rejects_unknown_key_at_older_minor() -> None:
    obj = with_changes(with_changes(valid(), ["dossier_format_version"], "1.1"), ["extra_field"], 1)
    assert codes(run(obj, app_minor=2)) == ["S7"]


def test_S7_rejects_unknown_key_in_a_nested_object() -> None:
    assert codes(run(with_changes(valid(), ["case", "extra_field"], 1))) == ["S7"]
    assert codes(run(with_changes(valid(), ["evidence_cards", 0, "extra_field"], 1))) == ["S7"]


def test_S7_ignores_unknown_optional_key_at_newer_minor() -> None:  # S18: version 1.1 with one extra optional field
    obj = with_changes(with_changes(valid(), ["dossier_format_version"], "1.1"), ["extra_field"], 1)
    obj = with_changes(obj, ["case", "extra_field"], "x")
    result = run(obj)
    assert result.ok and result.dossier is not None
    assert "S7" not in codes(result)
    assert result.notices == ("N1",)


def test_S7_newer_minor_still_rejects_a_missing_required_field() -> None:
    obj = without(with_changes(valid(), ["dossier_format_version"], "1.1"), ["system_assessment", "provisional_outcome"])
    result = run(obj)
    assert "S4" in codes(result) and result.dossier is None


# ---------------------------------------------------------------- S8


def test_S8_rejects_rater_gender_key_inside_a_card() -> None:  # I13
    result = run(with_changes(valid(), ["evidence_cards", 0, "rater_gender"], "x"))
    assert codes(result) == ["S8"] and result.issues[0].plain_path == "evidence_cards, item 1, rater_gender"
    assert result.issues[0].error_view == "E4"


def test_S8_rejects_demographic_key_at_top_level() -> None:
    assert codes(run(with_changes(valid(), ["rater_age"], 30))) == ["S8"]


def test_S8_rejects_demographic_key_inside_a_list_item() -> None:
    obj = with_changes(valid(), ["evidence_cards", 0, "findings", 0, "rater_race"], "x")
    result = run(obj)
    assert codes(result) == ["S8"] and "item 1, findings, item 1" in result.issues[0].plain_path


@pytest.mark.parametrize("key", ["gender", "race", "ethnicity", "age", "religion", "nationality", "Age_Group", "worker_nationality"])
def test_S8_rejects_each_generic_name(key: str) -> None:
    assert codes(run(with_changes(valid(), ["case", key], "x"))) == ["S8"]


def test_S8_applies_at_a_newer_minor() -> None:
    obj = with_changes(with_changes(valid(), ["dossier_format_version"], "1.1"), ["rater_gender"], "x")
    result = run(obj)
    assert [i.code for i in result.errors] == ["S8"] and result.dossier is None


def test_S8_list_covers_every_project_demographic_field() -> None:
    assert set(DEMOGRAPHIC_FIELDS) <= DEMOGRAPHIC_NAMES
    assert all(is_demographic_key(name) for name in DEMOGRAPHIC_FIELDS)


def test_S8_does_not_flag_the_keys_of_the_format_itself() -> None:
    assert "S8" not in codes(run(valid()))
    for key in ("language", "message", "page", "stage", "image"):
        assert not is_demographic_key(key)


# ---------------------------------------------------------------- S9


def test_S9_rejects_human_decision_key_at_top_level() -> None:  # I22
    result = run(with_changes(valid(), ["human_decision"], {"status": "pending"}))
    assert codes(result) == ["S9"] and result.issues[0].error_view == "E4"
    assert "decision files" in result.issues[0].message


def test_S9_rejects_human_decision_key_nested() -> None:
    assert codes(run(with_changes(valid(), ["system_assessment", "human_decision"], "x"))) == ["S9"]


def test_S9_applies_at_a_newer_minor() -> None:
    obj = with_changes(with_changes(valid(), ["dossier_format_version"], "1.1"), ["human_decision"], "x")
    assert [i.code for i in run(obj).errors] == ["S9"]
