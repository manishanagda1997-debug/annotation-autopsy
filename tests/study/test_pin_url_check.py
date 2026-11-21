"""check_url_has_no_token and url_check_message (design C2 table, S5). No network."""
from __future__ import annotations

import pytest

from annotation_autopsy.ingest.study.pinning import check_url_has_no_token, url_check_message
from annotation_autopsy.ingest.study.snapshot import ManifestError

BASE = "https://example.invalid/data/file.csv"


def test_plain_url_is_no_query() -> None:
    assert check_url_has_no_token(BASE) == "no_query"
    assert check_url_has_no_token("https://example.invalid/a%20b/c.csv") == "no_query"


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@example.invalid/f.csv",
        "https://user@example.invalid/f.csv",
        "https://:pw@example.invalid/f.csv",
    ],
)
def test_userinfo_is_token_suspected(url: str) -> None:
    assert check_url_has_no_token(url) == "token_suspected"


@pytest.mark.parametrize(
    "name",
    [
        "sig", "SIG", "Se", "sp", "sV", "st", "token", "TOKEN", "key", "Key", "signature", "Signature",
        "access_token", "ACCESS_TOKEN", "X-Goog-Signature", "x-goog-credential", "X-Amz-Credential",
        "x-amz-security-token", "%73ig",
    ],
)
def test_credential_like_names_in_the_query(name: str) -> None:
    assert check_url_has_no_token(f"{BASE}?a=1&{name}=value") == "token_suspected"
    assert check_url_has_no_token(f"{BASE}?{name}") == "token_suspected"


def test_credential_like_name_in_the_fragment() -> None:
    assert check_url_has_no_token(f"{BASE}#access_token=value&x=1") == "token_suspected"


@pytest.mark.parametrize("url", [f"{BASE}?download=1", f"{BASE}?", f"{BASE}#part", f"{BASE}?keys=1&signing=2", f"{BASE}?x-ms-foo=1"])
def test_other_query_or_fragment_needs_owner_confirmation(url: str) -> None:
    assert check_url_has_no_token(url) == "query_confirmed_by_owner"


def test_message_names_host_path_and_parameter_names_only() -> None:
    url = "https://user:pa55word@Example.invalid/data/f.csv?sig=SECRETVALUE&download=OTHERVALUE#frag=FRAGVALUE"
    text = url_check_message(url)
    for expected in ("example.invalid", "/data/f.csv", "sig", "download", "frag", "userinfo present"):
        assert expected in text
    for forbidden in ("SECRETVALUE", "OTHERVALUE", "FRAGVALUE", "pa55word", "user:", "?sig", url):
        assert forbidden not in text


def test_message_for_a_plain_url_lists_no_names() -> None:
    assert url_check_message(BASE) == "host 'example.invalid', path '/data/file.csv', parameter names none"


def test_check_returns_a_label_and_the_url_string_is_unchanged() -> None:
    url = "HTTPS://Example.invalid/a%C3%A9?x=%2f&y=+"
    copy = str(url).encode("utf-8")
    assert check_url_has_no_token(url) == "query_confirmed_by_owner"
    assert url.encode("utf-8") == copy == b"HTTPS://Example.invalid/a%C3%A9?x=%2f&y=+"


@pytest.mark.parametrize("url", ["https://example.invalid/\ud800.csv", "https://example.invalid/a.csv?x=\udfff"])
def test_lone_surrogate_is_rejected_without_crashing(url: str) -> None:
    with pytest.raises(ManifestError, match="lone_surrogate") as info:
        check_url_has_no_token(url)
    str(info.value).encode("utf-8")
    with pytest.raises(ManifestError):
        url_check_message(url)


def test_unparsable_url_is_rejected_cleanly() -> None:
    with pytest.raises(ManifestError, match="cannot be parsed") as info:
        check_url_has_no_token("https://[::1/f.csv?sig=SECRETVALUE")
    assert "SECRETVALUE" not in str(info.value)
