"""Property 7: an unregistered list version or fingerprint is refused (Requirements 5.9, 5.11, 5.14, 15.5, 15.15)."""

from __future__ import annotations

import logging

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.service_match import ServiceRegistry, match_service
from annotation_autopsy.watch.formats import ServiceEntry, ServiceList, ServiceMatch
from annotation_autopsy.watch.observations import service_list_sha256

_CODE = st.from_regex(r"^[a-z0-9][a-z0-9_.-]{0,20}$", fullmatch=True)
_SHA = st.from_regex(r"^[0-9a-f]{64}$", fullmatch=True)


def make_list(domain: str = "assistant.example.test", sha: str | None = None) -> ServiceList:
    entries = [ServiceEntry(service_id="svc1", domain=domain, disclosed_at="2025-01-01T00:00:00Z")]
    probe = ServiceList.model_construct(entries=entries)
    return ServiceList(format_id="annotation-autopsy-watch-service-list", format_version="1.0", list_version="v1",
                       published_at="2025-01-01T00:00:00Z", list_sha256=sha or service_list_sha256(probe),
                       entries=entries)


@given(registered=st.sets(st.tuples(_CODE, _SHA), max_size=5), asked=st.tuples(_CODE, _SHA))
@settings(max_examples=60, deadline=None)
def test_only_registered_pairs_are_accepted(registered: set[tuple[str, str]], asked: tuple[str, str]) -> None:
    registry = ServiceRegistry()
    for version, sha in registered:
        assert registry.register(version, sha)
    assert registry.is_registered(*asked) == (asked in registered)


def test_changing_version_or_fingerprint_breaks_registration() -> None:
    registry = ServiceRegistry()
    listed = make_list()
    assert registry.register_list(listed)
    assert registry.is_registered("v1", listed.list_sha256)
    assert not registry.is_registered("v2", listed.list_sha256)
    assert not registry.is_registered("v1", "0" * 64)


def test_empty_registry_and_malformed_values_register_nothing() -> None:
    registry = ServiceRegistry()
    assert not registry.is_registered("v1", "a" * 64)
    assert not registry.register("V 1", "a" * 64)
    assert not registry.register("v1", "short")
    assert not registry.register(None, None)  # type: ignore[arg-type]
    assert len(registry) == 0


def test_list_with_wrong_fingerprint_is_not_registered() -> None:
    registry = ServiceRegistry()
    assert not registry.register_list(make_list(sha="f" * 64))
    assert len(registry) == 0


def test_unlisted_site_creates_no_record_count_or_log(caplog) -> None:
    registry = ServiceRegistry()
    listed = make_list()
    registry.register_list(listed)
    with caplog.at_level(logging.DEBUG):
        assert match_service("other.example.test", listed) is None
    assert caplog.records == []
    assert len(registry) == 1


def test_service_match_holds_only_servicematch_fields() -> None:
    expected = {"kind", "observation_ref", "evidence_ref", "task_ref", "service_id", "observed_at", "duration_ms",
                "list_version", "list_sha256", "task_expectation"}
    assert set(ServiceMatch.model_fields) == expected
    assert "domain" not in ServiceMatch.model_fields
