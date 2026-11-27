"""The cache key (Requirement 7, criterion 7; P21). Constructed records only."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from annotation_autopsy.model_answers.cache import KEY_PARTS, RECEIVED_STATUSES, CacheKey, find_reusable, key_from_record

KEY = CacheKey("dataset", "openai", "model-a", "v1", "p" * 64, "c" * 64, "s" * 64, "v1")


def _record(key: CacheKey = KEY, *, status: str = "ok", case_key: str = "k1") -> dict[str, Any]:
    return {"case_key": case_key, "status": status, "cache_key": key.as_dict()}


def _always(_: Any) -> bool:
    return True


def test_the_key_has_the_seven_parts_of_the_requirement_and_the_run_type() -> None:
    assert KEY_PARTS == ("run_type", "provider", "model_id", "template_version", "prompt_sha256", "case_input_sha256", "settings_sha256", "schema_version")
    assert set(KEY.as_dict()) == set(KEY_PARTS)


def test_the_same_inputs_under_the_two_run_types_never_share_a_key() -> None:
    capability = replace(KEY, run_type="capability")
    assert capability.sha256() != KEY.sha256()
    assert find_reusable([_record(KEY)], capability, "k1", _always) is None
    assert find_reusable([_record(capability)], KEY, "k1", _always) is None
    assert find_reusable([_record(capability)], capability, "k1", _always) is not None


def test_an_identical_key_is_reused() -> None:
    assert find_reusable([_record()], KEY, "k1", _always) is not None


@pytest.mark.parametrize("part", KEY_PARTS)
def test_changing_any_one_part_gives_a_miss(part: str) -> None:
    changed = replace(KEY, **{part: "other"})
    assert changed.sha256() != KEY.sha256()
    assert find_reusable([_record()], changed, "k1", _always) is None


def test_another_case_is_a_miss() -> None:
    assert find_reusable([_record()], KEY, "k2", _always) is None


@pytest.mark.parametrize("status", sorted(RECEIVED_STATUSES))
def test_a_received_response_is_reusable(status: str) -> None:
    assert find_reusable([_record(status=status)], KEY, "k1", _always) is not None


@pytest.mark.parametrize("status", ["error", "skipped_budget"])
def test_a_failed_attempt_holds_no_response_to_reuse(status: str) -> None:
    assert find_reusable([_record(status=status)], KEY, "k1", _always) is None


def test_a_response_that_does_not_verify_is_not_reused() -> None:
    assert find_reusable([_record()], KEY, "k1", lambda _: False) is None


@pytest.mark.parametrize("stored", [None, {}, "x", {**KEY.as_dict(), "extra": "x"}, {**KEY.as_dict(), "model_id": ""}, {**KEY.as_dict(), "model_id": 3}])
def test_an_incomplete_stored_key_is_never_a_hit(stored: Any) -> None:
    record = {"case_key": "k1", "status": "ok", "cache_key": stored}
    assert key_from_record(record) is None and find_reusable([record], KEY, "k1", _always) is None


def test_the_digest_is_stable() -> None:
    assert KEY.sha256() == CacheKey(**KEY.as_dict()).sha256()
