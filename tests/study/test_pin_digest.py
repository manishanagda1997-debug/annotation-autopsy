"""Pin_Digest: every field except its own is protected (R3.46 to R3.50, Property 36). No network.

The digest is an integrity check, not a cryptographic signature and not authentication of the
owner (R3.49): these tests show that a protected field changed WITHOUT recomputing the digest is
refused, not that an editor who also recomputes the digest could be stopped.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import given, strategies as st
from pydantic import ValidationError

from annotation_autopsy.ingest.study.docs import PinApproval, PinCapture, PinFile, PinIdentifier, ScopeDecision, Unclassified
from annotation_autopsy.ingest.study.pinning import (
    CapturedFile,
    FileListing,
    PinSettings,
    build_proposed_pin_file,
    check_pin_file,
    pin_digest,
)
from tests.fixtures.study_synthetic import pin_file_data, scope_decision, scope_file_data
from tests.support.study_pin_digest import oracle_digest, with_digest

CAPTURE = PinCapture(captured_at_utc="synthetic-time", tool_revision="synthetic-rev", captured_by="synthetic-person")
NAMES = ["data/a.csv", "data/b.csv"]
HOSTS = ["*.example.invalid", "cdn.example.invalid"]
URL = "https://example.invalid/"
REVISIONS = {"commit": "c" * 40, "doi": "10.5281/zenodo.123456"}
KINDS = ["commit", "doi", "content_pinned"]
HEX = "0123456789abcdef"


def make_scope() -> ScopeDecision:
    return scope_decision(files=[scope_file_data(path=n) for n in NAMES], allowed_redirect_hosts=list(HOSTS))


def sha_of(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def build_approved(kind: str) -> PinFile:
    if kind == "content_pinned":
        listings = [FileListing(n, URL + n, None, (), ()) for n in NAMES]
        captured = {n: CapturedFile(len(n), sha_of(n)) for n in NAMES}
        settings = PinSettings("pin-v1", "content_pinned", None, CAPTURE, "synthetic-note")
    else:
        identifiers = lambda n: (("lfs_sha256", sha_of(n)), ("git_blob_id", "e" * 40))  # noqa: E731
        listings = [FileListing(n, URL + n, len(n), identifiers(n), ()) for n in NAMES]  # type: ignore[arg-type]
        captured = {}
        settings = PinSettings("pin-v1", kind, REVISIONS[kind], CAPTURE)  # type: ignore[arg-type]
    proposed = build_proposed_pin_file(make_scope(), listings, captured, settings)
    approval = PinApproval(
        by="synthetic-owner",
        date="synthetic-date",
        approved_revision=proposed.revision,
        confirmed_query_urls=[URL + "unused?x=1"],
    )
    return with_digest(proposed.model_copy(update={"status": "approved", "approval": approval}))


def entry(pin: PinFile, index: int, **changes: Any) -> PinFile:
    entries = list(pin.entries)
    entries[index] = entries[index].model_copy(update=changes)
    return pin.model_copy(update={"entries": entries})


def approval(pin: PinFile, **changes: Any) -> PinFile:
    return pin.model_copy(update={"approval": pin.approval.model_copy(update=changes)})


def capture(pin: PinFile, **changes: Any) -> PinFile:
    return pin.model_copy(update={"capture": pin.capture.model_copy(update=changes)})


def top(**changes: Any) -> Callable[[PinFile], PinFile]:
    return lambda pin: pin.model_copy(update=changes)


def other_kind(pin: PinFile) -> PinFile:
    return pin.model_copy(update={"revision_kind": "doi" if pin.revision_kind == "commit" else "commit"})


def other_manifest_format(pin: PinFile) -> PinFile:
    value = None if pin.manifest_format is not None else "snapshot-manifest-v1"
    return pin.model_copy(update={"manifest_format": value})


# every protected field except status (status is tested on its own below)
MUTATIONS: dict[str, Callable[[PinFile], PinFile]] = {
    "revision_kind": other_kind,
    "revision": top(revision="changed-revision"),
    "pin_version": top(pin_version="pin-v2"),
    "scope_version": top(scope_version="scope-v2"),
    "manifest_format": other_manifest_format,
    "revision_note": top(revision_note="changed-note"),
    "capture.captured_at_utc": lambda p: capture(p, captured_at_utc="changed"),
    "capture.tool_revision": lambda p: capture(p, tool_revision="changed"),
    "capture.captured_by": lambda p: capture(p, captured_by="changed"),
    "allowed_redirect_hosts.append": lambda p: p.model_copy(update={"allowed_redirect_hosts": [*p.allowed_redirect_hosts, "x.example.invalid"]}),
    "allowed_redirect_hosts.order": lambda p: p.model_copy(update={"allowed_redirect_hosts": list(reversed(p.allowed_redirect_hosts))}),
    "allowed_redirect_hosts.empty": top(allowed_redirect_hosts=[]),
    "entry.path": lambda p: entry(p, 0, path="data/z.csv"),
    "entry.url": lambda p: entry(p, 0, url=p.entries[0].url + "x"),
    "entry.size": lambda p: entry(p, 0, size=p.entries[0].size + 1),
    "entry.sha256": lambda p: entry(p, 0, sha256="f" * 64),
    "entry.sha256_label": lambda p: entry(p, 0, sha256_label="author_sha256_file" if p.entries[0].sha256_label != "author_sha256_file" else "lfs_sha256"),
    "entry.identifiers": lambda p: entry(p, 0, identifiers=[PinIdentifier(type="xet_hash", value="f" * 64)]),
    "entry.unclassified": lambda p: entry(p, 0, unclassified=[Unclassified(kind="etag", value="changed")]),
    "entry.url_check": lambda p: entry(p, 0, url_check="query_confirmed_by_owner"),
    "entry.revision": lambda p: entry(p, 1, revision="changed-revision"),
    "entries.order": lambda p: p.model_copy(update={"entries": list(reversed(p.entries))}),
    "entries.dropped": lambda p: p.model_copy(update={"entries": p.entries[:1]}),
    "approval.approved_revision": lambda p: approval(p, approved_revision="changed-revision"),
    "approval.by": lambda p: approval(p, by="someone-else"),
    "approval.date": lambda p: approval(p, date="another-date"),
    "approval.confirmed_query_urls": lambda p: approval(p, confirmed_query_urls=[]),
}


def digest_problems(pin: PinFile) -> list[str]:
    return [p for p in check_pin_file(pin, make_scope()) if "Pin_Digest" in p]


# ---------------------------------------------------------------- accepted and refused digests


@pytest.mark.parametrize("kind", KINDS)
def test_a_correct_digest_passes_every_check(kind: str) -> None:
    pin = build_approved(kind)
    assert pin.approval.approved_pin_sha256 == pin_digest(pin)
    assert check_pin_file(pin, make_scope()) == []


@pytest.mark.parametrize("kind", KINDS)
def test_pin_digest_equals_the_independent_oracle(kind: str) -> None:
    pin = build_approved(kind)
    assert pin_digest(pin) == oracle_digest(pin.model_dump(mode="json"))
    assert len(pin_digest(pin)) == 64 and set(pin_digest(pin)) <= set(HEX)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_a_protected_field_changed_without_updating_the_digest_is_refused(kind: str, name: str) -> None:
    pin = build_approved(kind)
    tampered = MUTATIONS[name](pin)
    recomputed = pin_digest(tampered)
    assert recomputed != pin_digest(pin), name
    problems = digest_problems(tampered)
    stored = pin.approval.approved_pin_sha256
    assert len(problems) == 1 and stored in problems[0] and recomputed in problems[0], (name, problems)


@pytest.mark.parametrize("kind", KINDS)
def test_status_is_protected_by_the_digest(kind: str) -> None:
    pin = build_approved(kind)
    proposed = pin.model_copy(update={"status": "proposed"})
    assert pin_digest(proposed) != pin_digest(pin)
    assert any("unapproved" in p for p in check_pin_file(proposed, make_scope()))


@pytest.mark.parametrize("kind", KINDS)
def test_a_wrong_digest_is_refused_naming_both_values(kind: str) -> None:
    pin = approval(build_approved(kind), approved_pin_sha256="0" * 64)
    problems = digest_problems(pin)
    assert len(problems) == 1 and "0" * 64 in problems[0] and pin_digest(pin) in problems[0]


@pytest.mark.parametrize("kind", KINDS)
def test_a_missing_digest_on_an_approved_pin_is_refused(kind: str) -> None:
    pin = approval(build_approved(kind), approved_pin_sha256=None)
    problems = digest_problems(pin)
    assert len(problems) == 1 and "missing" in problems[0] and pin_digest(pin) in problems[0]


def test_a_proposed_pin_with_a_digest_is_refused_by_the_model() -> None:
    data = pin_file_data(approval={"by": None, "date": None, "approved_revision": None,
                                   "confirmed_query_urls": [], "approved_pin_sha256": "a" * 64})
    with pytest.raises(ValidationError, match="proposed"):
        PinFile.model_validate(data)


def test_the_digest_after_a_legitimate_recomputation_passes() -> None:
    pin = MUTATIONS["approval.by"](build_approved("commit"))
    assert digest_problems(pin)
    assert check_pin_file(with_digest(pin), make_scope()) == []


# ---------------------------------------------------------------- what does not change the digest


def _reverse_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _reverse_keys(v) for k, v in reversed(list(value.items()))}
    if isinstance(value, list):
        return [_reverse_keys(v) for v in value]
    return value


@pytest.mark.parametrize("kind", KINDS)
def test_key_order_of_the_input_does_not_change_the_digest(kind: str) -> None:
    pin = build_approved(kind)
    text = json.dumps(_reverse_keys(pin.model_dump(mode="json")))
    assert pin_digest(PinFile.model_validate(json.loads(text))) == pin_digest(pin)


@pytest.mark.parametrize("kind", KINDS)
def test_only_the_digest_field_itself_does_not_change_the_digest(kind: str) -> None:
    pin = build_approved(kind)
    assert pin_digest(approval(pin, approved_pin_sha256="1" * 64)) == pin_digest(pin)
    assert pin_digest(approval(pin, approved_pin_sha256=None)) == pin_digest(pin)


def test_the_digest_input_has_every_field_but_its_own() -> None:
    document = build_approved("commit").model_dump(mode="json")
    expected = {"pin_version", "scope_version", "status", "revision_kind", "revision", "manifest_format",
                "revision_note", "allowed_redirect_hosts", "capture", "approval", "entries"}
    assert set(document) == expected
    assert set(document["approval"]) == {"by", "date", "approved_revision", "confirmed_query_urls", "approved_pin_sha256"}
    mutated = copy.deepcopy(document)
    mutated["approval"]["approved_pin_sha256"] = "9" * 64
    assert oracle_digest(mutated) == oracle_digest(document)


# ---------------------------------------------------------------- golden digest of one synthetic Pin_File

GOLDEN_DIGEST = "a0da79bd1ef2806dde4593135bcecdcbcdf94fbcdfdc6568a09d9d61a41a8261"


def golden_pin() -> PinFile:
    """A fixed synthetic Pin_File written out in full, so a fixture change cannot move the golden value."""
    return PinFile.model_validate(
        {
            "pin_version": "pin-v1",
            "scope_version": "scope-v1",
            "status": "approved",
            "revision_kind": "commit",
            "revision": "c" * 40,
            "manifest_format": None,
            "revision_note": None,
            "allowed_redirect_hosts": ["*.example.invalid"],
            "capture": {"captured_at_utc": "synthetic-time", "tool_revision": "synthetic-rev", "captured_by": "synthetic-person"},
            "approval": {"by": "synthetic-owner", "date": "synthetic-date", "approved_revision": "c" * 40,
                         "confirmed_query_urls": [], "approved_pin_sha256": None},
            "entries": [
                {"path": "data/a.csv", "url": "https://example.invalid/data/a.csv", "size": 3, "sha256": "b" * 64,
                 "sha256_label": "computed_by_download", "identifiers": [], "unclassified": [],
                 "url_check": "no_query", "revision": "c" * 40}
            ],
        }
    )


def test_golden_pin_digest() -> None:
    """Constants live in this test only. A different value means the Pin_File format changed."""
    pin = golden_pin()
    assert pin_digest(pin) == GOLDEN_DIGEST
    assert oracle_digest(pin.model_dump(mode="json")) == GOLDEN_DIGEST


# ---------------------------------------------------------------- Property 36

@given(
    kind=st.sampled_from(KINDS),
    name=st.sampled_from(sorted(MUTATIONS)),
    stored=st.text(alphabet=HEX, min_size=64, max_size=64),
)
def test_property_36_pin_digest_covers_every_field_except_its_own(kind: str, name: str, stored: str) -> None:
    """**Validates: Requirements 3.46, 3.47, 3.48, 3.50**"""
    pin = build_approved(kind)
    base = pin_digest(pin)
    assert pin_digest(approval(pin, approved_pin_sha256=stored)) == base
    tampered = MUTATIONS[name](pin)
    assert pin_digest(tampered) != base
    # the stored digest still has the old value, so the refusal names the stored and the recomputed value
    problems = digest_problems(tampered)
    assert len(problems) == 1 and base in problems[0] and pin_digest(tampered) in problems[0]
    # a stored value passes exactly when it equals the recomputed one
    candidate = approval(pin, approved_pin_sha256=stored)
    assert (digest_problems(candidate) == []) == (stored == base)
