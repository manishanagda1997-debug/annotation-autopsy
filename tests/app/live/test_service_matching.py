"""Property 6: service matching is exact-domain only (Requirements 5.7, 5.11, 15.4)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from annotation_autopsy.app.live.service_match import match_service
from annotation_autopsy.watch.formats import ServiceEntry, ServiceList
from annotation_autopsy.watch.observations import service_list_sha256

_LABEL = st.from_regex(r"^[a-z][a-z0-9]{0,8}$", fullmatch=True)
_DOMAIN = st.builds(lambda a, b: f"{a}.{b}", _LABEL, _LABEL)


def make_list(domains: list[str]) -> ServiceList:
    entries = [ServiceEntry(service_id=f"svc{i}", domain=d, disclosed_at="2025-01-01T00:00:00Z")
               for i, d in enumerate(domains)]
    probe = ServiceList.model_construct(entries=entries)
    return ServiceList(format_id="annotation-autopsy-watch-service-list", format_version="1.0", list_version="v1",
                       published_at="2025-01-01T00:00:00Z", list_sha256=service_list_sha256(probe), entries=entries)


@given(domains=st.lists(_DOMAIN, min_size=1, max_size=5, unique=True), pick=st.integers(0, 4), upper=st.booleans())
@settings(max_examples=60, deadline=None)
def test_exact_domain_matches_case_folded(domains: list[str], pick: int, upper: bool) -> None:
    chosen = domains[pick % len(domains)]
    site = chosen.upper() if upper else chosen
    entry = match_service(site, make_list(domains))
    assert entry is not None and entry.domain == chosen


@given(domains=st.lists(_DOMAIN, min_size=1, max_size=5, unique=True), pick=st.integers(0, 4), label=_LABEL)
@settings(max_examples=60, deadline=None)
def test_variants_of_a_listed_domain_never_match(domains: list[str], pick: int, label: str) -> None:
    chosen = domains[pick % len(domains)]
    listed = make_list(domains)
    variants = [f"{label}.{chosen}", f"{label}{chosen}", f"{chosen}.{label}", f"{chosen}x", f"https://{chosen}",
                f"{chosen}/path", f"{chosen}?q=1", f"*.{chosen}", f" {chosen}", f"{chosen}."]
    for site in variants:
        if site.casefold() in domains:
            continue
        assert match_service(site, listed) is None


@given(site=st.text(max_size=30), domains=st.lists(_DOMAIN, min_size=1, max_size=4, unique=True))
@settings(max_examples=60, deadline=None)
def test_match_iff_equal_after_case_fold(site: str, domains: list[str]) -> None:
    result = match_service(site, make_list(domains))
    assert (result is not None) == (site.casefold() in domains)


@pytest.mark.parametrize("bad", ["*.example.test", "example.test/path", "example.test?x=1", "https://example.test",
                                 "Example.test", "example"])
def test_entries_with_wildcard_path_query_scheme_are_refused(bad: str) -> None:
    with pytest.raises(ValidationError):
        ServiceEntry(service_id="svc", domain=bad, disclosed_at="2025-01-01T00:00:00Z")


def test_example_cases() -> None:
    listed = make_list(["assistant.example.test"])
    assert match_service("assistant.example.test", listed) is not None
    assert match_service("ASSISTANT.Example.Test", listed) is not None
    assert match_service("www.assistant.example.test", listed) is None
    assert match_service("assistant.example.org", listed) is None
    assert match_service("my-assistant.example.test", listed) is None
    assert match_service(None, listed) is None  # type: ignore[arg-type]
