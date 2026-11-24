"""Task 2.2: byte-level entry point and rules S1 to S3."""

from __future__ import annotations

import json

import pytest

from annotation_autopsy.report.constructed_samples import serialise, with_changes, without
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from tests.support.dossier_tools import run, valid

# ---------------------------------------------------------------- S1


def test_S1_rejects_invalid_utf8() -> None:
    result = validate_dossier_bytes(b"\xff\xfe\x00{")
    assert [i.code for i in result.issues] == ["S1"] and result.issues[0].error_view == "E1" and result.dossier is None


def test_S1_rejects_invalid_json() -> None:  # I01
    result = validate_dossier_bytes(b"this is not json")
    assert [i.code for i in result.issues] == ["S1"] and "not valid JSON" in result.issues[0].message


def test_S1_rejects_file_over_2_MiB() -> None:  # I02
    result = validate_dossier_bytes(b" " * (2 * 1024 * 1024 + 1))
    assert [i.code for i in result.issues] == ["S1"] and "larger than the limit" in result.issues[0].message


def test_S1_accepts_a_file_of_exactly_2_MiB_of_valid_json() -> None:
    padding = " " * (2 * 1024 * 1024 - len(serialise(valid())))
    assert len(serialise(valid()) + padding.encode()) == 2 * 1024 * 1024
    assert "S1" not in [i.code for i in validate_dossier_bytes(serialise(valid()) + padding.encode()).issues]


def test_S1_rejects_json_that_is_not_an_object() -> None:
    for data in (b"[1, 2]", b'"text"', b"42", b"null"):
        assert [i.code for i in validate_dossier_bytes(data).issues] == ["S1"]


def test_S1_accepts_valid_bytes() -> None:
    assert validate_dossier_bytes(serialise(valid())).ok


# ---------------------------------------------------------------- S2


def test_S2_rejects_wrong_format_id() -> None:  # I03
    result = run(with_changes(valid(), ["format_id"], "some-other-format"))
    assert [i.code for i in result.issues] == ["S2"] and result.issues[0].error_view == "E1" and result.dossier is None


def test_S2_rejects_missing_format_id() -> None:
    assert [i.code for i in run(without(valid(), ["format_id"])).issues] == ["S2"]


def test_S2_accepts_correct_format_id() -> None:
    assert "S2" not in [i.code for i in run(valid()).issues]


# ---------------------------------------------------------------- S3


def test_S3_rejects_missing_version() -> None:  # I04
    result = run(without(valid(), ["dossier_format_version"]))
    assert [i.code for i in result.issues] == ["S3"] and result.issues[0].error_view == "E2"


@pytest.mark.parametrize("value", ["1", "1.x", 1.0, "", None, "1.0.0", True])
def test_S3_rejects_malformed_version(value: object) -> None:
    result = run(with_changes(valid(), ["dossier_format_version"], value))
    assert [i.code for i in result.issues] == ["S3"] and result.issues[0].error_view == "E2"


def test_S3_rejects_unsupported_major() -> None:  # I05
    result = run(with_changes(valid(), ["dossier_format_version"], "2.0"))
    issue = result.issues[0]
    assert [i.code for i in result.issues] == ["S3"] and issue.error_view == "E3"
    assert "2.0" in issue.message and "1.x" in issue.message  # the version found and the versions the app reads


def test_S3_accepts_1_0() -> None:
    assert "S3" not in [i.code for i in run(valid()).issues]


def test_a_refused_file_shows_nothing_from_its_content() -> None:
    obj = with_changes(valid(), ["dossier_format_version"], "2.0")
    result = run(obj)
    assert result.dossier is None
    assert json.dumps(obj["case"]) not in " ".join(i.message for i in result.issues)
