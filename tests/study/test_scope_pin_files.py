"""Scope_Decision against Pin_File: R3.5 refusals, R3.8, R3.11, R3.21, R3.26. No network."""
from __future__ import annotations

import hashlib
from typing import Any

import pytest

from annotation_autopsy.ingest.study.docs import PinApproval, PinCapture, PinFile, PinIdentifier, ScopeDecision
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
NAMES = ["data/a.csv", "data/b.csv"]
OTHER_SHA = hashlib.sha256(b"other").hexdigest()
COMMIT = "c" * 40


def sha_of(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def make_scope(**overrides: Any) -> ScopeDecision:
    files = [scope_file_data(path=n) for n in NAMES]
    files.append(scope_file_data(path="data/skip.csv", role="exclude", licence_entries=[], reason="synthetic-reason"))
    return scope_decision(files=files, **overrides)


def approve(pin: PinFile) -> PinFile:
    approval = PinApproval(by="synthetic-owner", date="synthetic-date", approved_revision=pin.revision, confirmed_query_urls=[])
    return with_digest(pin.model_copy(update={"status": "approved", "approval": approval}))


def pinned_pin() -> PinFile:
    listings = [FileListing(n, "https://example.invalid/" + n, None, (), ()) for n in NAMES]
    captured = {n: CapturedFile(len(n), sha_of(n)) for n in NAMES}
    settings = PinSettings("pin-v1", "content_pinned", None, CAPTURE, "synthetic-note")
    return approve(build_proposed_pin_file(make_scope(), listings, captured, settings))


def commit_pin() -> PinFile:
    ident = lambda n: (("lfs_sha256", sha_of(n)), ("git_blob_id", "e" * 40))  # noqa: E731
    listings = [FileListing(n, "https://example.invalid/" + n, len(n), ident(n), ()) for n in NAMES]  # type: ignore[arg-type]
    settings = PinSettings("pin-v1", "commit", COMMIT, CAPTURE)
    return approve(build_proposed_pin_file(make_scope(), listings, {}, settings))


def with_entry(pin: PinFile, index: int, **changes: Any) -> PinFile:
    entries = list(pin.entries)
    entries[index] = entries[index].model_copy(update=changes)
    return pin.model_copy(update={"entries": entries})


def has(problems: list[str], *needles: str) -> bool:
    return any(all(n in p for n in needles) for p in problems)


# ---------------------------------------------------------------- accepted


def test_approved_pins_of_each_kind_have_no_problems() -> None:
    assert check_pin_file(pinned_pin(), make_scope()) == []
    assert check_pin_file(commit_pin(), make_scope()) == []


def test_proposed_pin_is_refused_as_unapproved() -> None:
    proposed = pinned_pin().model_copy(update={"status": "proposed"})
    assert has(check_pin_file(proposed, make_scope()), "unapproved")


# ---------------------------------------------------------------- R3.5


def test_r35_non_immutable_revision() -> None:
    pin = commit_pin()
    bad = pin.model_copy(update={"revision": "main", "approval": pin.approval.model_copy(update={"approved_revision": "main"})})
    bad = bad.model_copy(update={"entries": [e.model_copy(update={"revision": "main"}) for e in bad.entries]})
    problems = check_pin_file(bad, make_scope())
    assert has(problems, "not an immutable commit revision")
    assert not has(problems, "differs from the top-level")


def test_r35_doi_kind_with_a_commit_hash_is_refused() -> None:
    assert has(check_pin_file(commit_pin().model_copy(update={"revision_kind": "doi"}), make_scope()), "immutable doi")


def test_r35_missing_url_size_and_sha256() -> None:
    pin = pinned_pin()
    for field, value, text in [("url", "", "missing URL"), ("size", -1, "byte size"), ("size", None, "byte size"),
                               ("sha256", "", "SHA-256"), ("sha256", "A" * 64, "SHA-256")]:
        problems = check_pin_file(with_entry(pin, 0, **{field: value}), make_scope())
        assert has(problems, "data/a.csv", text), (field, value, problems)


def test_r35_label_outside_the_three_allowed() -> None:
    for label in ("git_blob_id", "xet_hash", "etag", ""):
        assert has(check_pin_file(with_entry(pinned_pin(), 0, sha256_label=label), make_scope()), "label")


def test_r35_git_blob_or_xet_cannot_supply_a_published_sha256_label() -> None:
    pin = commit_pin()
    only_blob = [i for i in pin.entries[0].identifiers if i.type == "git_blob_id"]
    problems = check_pin_file(with_entry(pin, 0, identifiers=only_blob), make_scope())
    assert has(problems, "data/a.csv", "lfs_sha256", "git_blob_id or xet_hash cannot supply")


def test_r35_xet_or_blob_value_used_as_the_sha256_field() -> None:
    pin = pinned_pin()
    xet = [PinIdentifier(type="xet_hash", value=pin.entries[0].sha256)]
    problems = check_pin_file(with_entry(pin, 0, identifiers=xet), make_scope())
    assert has(problems, "xet_hash value is used as the SHA-256")


def test_r35_published_identifier_that_differs_from_the_sha256() -> None:
    pin = commit_pin()
    problems = check_pin_file(with_entry(pin, 0, sha256=OTHER_SHA), make_scope())
    assert has(problems, "lfs_sha256 differs from the SHA-256")


def test_r35_computed_label_with_only_a_git_blob_is_accepted() -> None:
    """The computed SHA-256 is the content identifier; the git blob id is extra information."""
    blob = [PinIdentifier(type="git_blob_id", value="e" * 40)]
    assert check_pin_file(with_digest(with_entry(pinned_pin(), 0, identifiers=blob)), make_scope()) == []


# ---------------------------------------------------------------- R3.4 and scope version


def test_r34_entry_revision_must_equal_the_top_level_revision() -> None:
    other = "content-sha256:" + OTHER_SHA
    assert has(check_pin_file(with_entry(pinned_pin(), 1, revision=other), make_scope()), "data/b.csv", "top-level revision")


def test_scope_version_mismatch() -> None:
    assert has(check_pin_file(pinned_pin(), make_scope(scope_version="scope-v2")), "scope_version")


# ---------------------------------------------------------------- R3.8


def test_r38_entry_for_a_file_not_in_scope() -> None:
    pin = pinned_pin()
    extra = pin.entries[0].model_copy(update={"path": "data/extra.csv"})
    problems = check_pin_file(pin.model_copy(update={"entries": [*pin.entries, extra]}), make_scope())
    assert has(problems, "data/extra.csv", "not in the Scope_Decision")


def test_r38_entry_for_an_excluded_file() -> None:
    pin = pinned_pin()
    extra = pin.entries[0].model_copy(update={"path": "data/skip.csv"})
    problems = check_pin_file(pin.model_copy(update={"entries": [*pin.entries, extra]}), make_scope())
    assert has(problems, "data/skip.csv", "marked exclude")


def test_r38_collect_file_missing_from_the_pin() -> None:
    pin = pinned_pin()
    problems = check_pin_file(pin.model_copy(update={"entries": pin.entries[:1]}), make_scope())
    assert has(problems, "data/b.csv", "no Pin_File entry")


# ---------------------------------------------------------------- R3.11


def group_scope(approved: bool) -> ScopeDecision:
    approval = {"by": "synthetic-owner", "date": "synthetic-date"} if approved else None
    files = [scope_file_data(path=NAMES[0]),
             scope_file_data(path=NAMES[1], group="big-group", approval_required_for_download=True, approval=approval)]
    return scope_decision(files=files)


def test_r311_unapproved_group_is_refused_and_named() -> None:
    problems = check_pin_file(pinned_pin(), group_scope(approved=False))
    assert has(problems, "big-group", "data/b.csv", "approval_required_for_download")


def test_r311_recorded_group_approval_is_accepted() -> None:
    assert check_pin_file(pinned_pin(), group_scope(approved=True)) == []


# ---------------------------------------------------------------- R3.21 URL checks


def url_pin(url: str, url_check: str, confirmed: list[str]) -> PinFile:
    pin = with_entry(pinned_pin(), 0, url=url, url_check=url_check)
    return pin.model_copy(update={"approval": pin.approval.model_copy(update={"confirmed_query_urls": confirmed})})


def test_r321_query_url_needs_the_owner_list() -> None:
    url = "https://example.invalid/a.csv?download=1"
    # the manifest changes with the URL, so only the URL problems are looked at here
    unlisted = check_pin_file(url_pin(url, "query_confirmed_by_owner", []), make_scope())
    assert has(unlisted, "data/a.csv", "confirmed_query_urls")
    listed = check_pin_file(url_pin(url, "query_confirmed_by_owner", [url]), make_scope())
    assert not has(listed, "confirmed_query_urls") and not has(listed, "URL check gives")


def test_r321_declared_check_must_match_the_url() -> None:
    url = "https://example.invalid/a.csv?download=1"
    assert has(check_pin_file(url_pin(url, "no_query", [url]), make_scope()), "URL check gives")
    assert has(check_pin_file(url_pin("https://example.invalid/a.csv", "query_confirmed_by_owner", []), make_scope()), "URL check gives")


@pytest.mark.parametrize("declared", ["no_query", "query_confirmed_by_owner", "token_suspected"])
def test_r321_token_suspected_is_never_accepted_and_values_stay_out(declared: str) -> None:
    url = "https://example.invalid/a.csv?sig=SECRETVALUE"
    problems = check_pin_file(url_pin(url, declared, [url]), make_scope())
    assert has(problems, "credential or signature", "sig")
    assert not has(problems, "SECRETVALUE")


def test_lone_surrogate_url_is_reported_without_crashing() -> None:
    problems = check_pin_file(with_entry(pinned_pin(), 0, url="https://example.invalid/\ud800"), make_scope())
    assert has(problems, "lone_surrogate")
    "\n".join(problems).encode("utf-8")


# ---------------------------------------------------------------- R3.26 unapproved and tampered


def test_r326_missing_approval_block() -> None:
    pin = pinned_pin()
    empty = PinApproval(by=None, date=None, approved_revision=None, confirmed_query_urls=[])
    assert has(check_pin_file(pin.model_copy(update={"approval": empty}), make_scope()), "approval block is incomplete")


@pytest.mark.parametrize("field,value", [("sha256", OTHER_SHA), ("size", 999), ("path", "data/c.csv"),
                                         ("url", "https://example.invalid/changed.csv")])
def test_r326_tampered_entry_is_refused(field: str, value: Any) -> None:
    problems = check_pin_file(with_entry(pinned_pin(), 0, **{field: value}), make_scope())
    assert has(problems, "differs from the recomputed manifest revision"), problems


def test_r326_tampered_top_level_revision() -> None:
    pin = pinned_pin()
    fake = "content-sha256:" + OTHER_SHA
    problems = check_pin_file(pin.model_copy(update={"revision": fake}), make_scope())
    assert has(problems, "revision", "recomputed manifest revision")
    assert has(problems, "approved_revision", "differs from revision")


def test_r326_tampered_approved_revision() -> None:
    pin = pinned_pin()
    approval = pin.approval.model_copy(update={"approved_revision": "content-sha256:" + OTHER_SHA})
    problems = check_pin_file(pin.model_copy(update={"approval": approval}), make_scope())
    assert has(problems, "approved_revision", "recomputed manifest revision")


def test_r326_consistent_fake_revision_everywhere_is_still_refused() -> None:
    pin = pinned_pin()
    fake = "content-sha256:" + OTHER_SHA
    entries = [e.model_copy(update={"revision": fake}) for e in pin.entries]
    approval = pin.approval.model_copy(update={"approved_revision": fake})
    problems = check_pin_file(pin.model_copy(update={"revision": fake, "entries": entries, "approval": approval}), make_scope())
    assert has(problems, "recomputed manifest revision")


def test_r326_empty_entry_list_cannot_rebuild_a_manifest() -> None:
    problems = check_pin_file(pinned_pin().model_copy(update={"entries": []}), make_scope())
    assert has(problems, "no entries") and has(problems, "manifest cannot be rebuilt")


def test_r326_manifest_format_is_checked_for_content_pinned() -> None:
    assert has(check_pin_file(pinned_pin().model_copy(update={"manifest_format": None}), make_scope()), "manifest_format")
