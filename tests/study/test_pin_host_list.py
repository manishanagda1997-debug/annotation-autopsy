"""Redirect host lists: Pin_File list equals Scope_Decision list as sets (R3.43, R3.45, Property 37). No network."""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from annotation_autopsy.ingest.study.docs import PinApproval, PinCapture, PinFile, ScopeDecision
from annotation_autopsy.ingest.study.pinning import (
    CapturedFile,
    FileListing,
    PinSettings,
    build_proposed_pin_file,
    check_pin_file,
)
from tests.fixtures.study_synthetic import scope_decision, scope_file_data
from tests.support.study_pin_digest import with_digest

CAPTURE = PinCapture(captured_at_utc="synthetic-time", tool_revision="synthetic-rev", captured_by="synthetic-person")
NAMES = ["data/a.csv"]
URL = "https://example.invalid/"
VALID = ["hf.co", "*.hf.co", "cdn.example.invalid", "*.example.invalid"]
INVALID = ["*", "*.com", "a.*.co", "https://x.example.invalid", "localhost", "10.0.0.1"]


def scope_with(hosts: list[str]) -> ScopeDecision:
    """A Scope_Decision with ``hosts``; model_copy skips validation so a bad list can be planted."""
    base = scope_decision(files=[scope_file_data(path=n) for n in NAMES])
    return base.model_copy(update={"allowed_redirect_hosts": hosts})


def pin_with(hosts: list[str]) -> PinFile:
    listings = [FileListing(n, URL + n, None, (), ()) for n in NAMES]
    captured = {n: CapturedFile(len(n), "a" * 64) for n in NAMES}
    settings = PinSettings("pin-v1", "content_pinned", None, CAPTURE, "synthetic-note")
    proposed = build_proposed_pin_file(scope_with([]), listings, captured, settings)
    approval = PinApproval(by="o", date="d", approved_revision=proposed.revision, confirmed_query_urls=[])
    approved = proposed.model_copy(update={"status": "approved", "approval": approval, "allowed_redirect_hosts": hosts})
    return with_digest(approved)  # digest recomputed, so a host-list problem is the only possible problem


def host_problems(pin_hosts: list[str], scope_hosts: list[str]) -> list[str]:
    problems = check_pin_file(pin_with(pin_hosts), scope_with(scope_hosts))
    return [p for p in problems if "allowed_redirect_hosts" in p]


def test_empty_lists_pass() -> None:
    assert check_pin_file(pin_with([]), scope_with([])) == []


def test_equal_lists_pass() -> None:
    assert check_pin_file(pin_with(["hf.co", "*.hf.co"]), scope_with(["hf.co", "*.hf.co"])) == []


def test_reordered_lists_pass() -> None:
    assert host_problems(["*.hf.co", "hf.co"], ["hf.co", "*.hf.co"]) == []


def test_case_variants_pass() -> None:
    assert host_problems(["HF.co", "*.HF.CO"], ["hf.co", "*.hf.co"]) == []


def test_a_missing_pattern_is_refused_naming_both_lists() -> None:
    problems = host_problems(["hf.co"], ["hf.co", "*.hf.co"])
    assert len(problems) == 1 and "'*.hf.co'" in problems[0] and "'hf.co'" in problems[0]


def test_an_extra_pattern_in_the_pin_is_refused() -> None:
    assert host_problems(["hf.co", "*.hf.co"], ["hf.co"])


def test_the_scope_list_empty_and_the_pin_list_not_is_refused() -> None:
    assert host_problems(["*.hf.co"], [])


def test_a_duplicate_after_lower_casing_is_refused_in_either_list() -> None:
    in_pin = host_problems(["hf.co", "HF.co"], ["hf.co"])
    in_scope = host_problems(["hf.co"], ["hf.co", "HF.CO"])
    assert any("repeats" in p and "Pin_File" in p for p in in_pin)
    assert any("repeats" in p and "Scope_Decision" in p for p in in_scope)


@pytest.mark.parametrize("pattern", INVALID)
def test_an_invalid_pattern_is_refused_naming_it(pattern: str) -> None:
    for problems in (host_problems([pattern], [pattern]), host_problems([pattern], []), host_problems([], [pattern])):
        assert any(ascii(pattern) in p for p in problems), pattern


def test_the_model_refuses_a_bad_or_repeated_pattern_in_the_scope_decision() -> None:
    from pydantic import ValidationError

    base = scope_decision(files=[scope_file_data()]).model_dump(mode="json")
    for hosts in (["*.com"], ["hf.co", "HF.co"], ["*"]):
        with pytest.raises(ValidationError, match="allowed_redirect_hosts|host pattern"):
            ScopeDecision.model_validate({**base, "allowed_redirect_hosts": hosts})


def test_the_proposed_pin_copies_the_scope_list_exactly() -> None:
    hosts = ["*.Example.invalid", "cdn.example.invalid"]
    scope = scope_decision(files=[scope_file_data(path=n) for n in NAMES], allowed_redirect_hosts=hosts)
    listings = [FileListing(n, URL + n, None, (), ()) for n in NAMES]
    captured = {n: CapturedFile(len(n), "a" * 64) for n in NAMES}
    settings = PinSettings("pin-v1", "content_pinned", None, CAPTURE, "synthetic-note")
    pin = build_proposed_pin_file(scope, listings, captured, settings)
    assert pin.allowed_redirect_hosts == hosts and pin.approval.approved_pin_sha256 is None


# ---------------------------------------------------------------- Property 37

pattern_lists = st.lists(st.sampled_from(VALID), max_size=4)
cases = st.sampled_from(["lower", "upper", "swap"])


def vary(patterns: list[str], mode: str) -> list[str]:
    return [p.lower() if mode == "lower" else p.upper() if mode == "upper" else p.swapcase() for p in patterns]


@given(scope_hosts=pattern_lists, pin_hosts=pattern_lists, mode=cases, shuffle=st.booleans())
def test_property_37_lists_are_equal_as_sets(scope_hosts: list[str], pin_hosts: list[str], mode: str, shuffle: bool) -> None:
    """**Validates: Requirements 3.43, 3.45, 4.17**"""
    pin_list = vary(list(reversed(pin_hosts)) if shuffle else pin_hosts, mode)
    expected_equal = {p.lower() for p in scope_hosts} == {p.lower() for p in pin_hosts}
    unique = len({p.lower() for p in scope_hosts}) == len(scope_hosts) and len({p.lower() for p in pin_hosts}) == len(pin_hosts)
    assert (host_problems(pin_list, scope_hosts) == []) == (expected_equal and unique)


@given(valid=pattern_lists, bad=st.sampled_from(INVALID), position=st.integers(min_value=0, max_value=4))
def test_property_37_an_invalid_pattern_is_reported_by_name(valid: list[str], bad: str, position: int) -> None:
    """**Validates: Requirements 3.45, 4.17**"""
    hosts = list(valid)
    hosts.insert(min(position, len(hosts)), bad)
    assert any(ascii(bad) in p for p in host_problems(hosts, hosts))
