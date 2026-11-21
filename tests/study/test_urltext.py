"""Tests of ``ingest/study/urltext.py``: the https rule, ``safe_host``, ``scrub`` and error text.

**Validates: Requirements 4.15, 4.18, 4.4, 1.13, 15.12** (Properties 35 and 38, URL parts).

Pure functions only. Every test runs under the autouse ``no_real_network`` guard and imports
neither ``urllib.request`` nor ``urllib.error``.
"""

from __future__ import annotations

import ast
from pathlib import Path
import sys

from hypothesis import given, strategies as st
import pytest

from annotation_autopsy.ingest.study import urltext
from annotation_autopsy.ingest.study.urltext import (
    UNPARSEABLE_HOST,
    https_url_problem,
    retrieval_error_text,
    safe_host,
    scrub,
)
from tests.support.network_scan import scan_source, violations

SOURCE = Path(urltext.__file__)
TAIL = "/path-SECRETPATH/f.csv?sig=SECRETQUERY#SECRETFRAG"
SECRETS = ("SECRETPATH", "SECRETQUERY", "SECRETFRAG", "SECRETUSER", "SECRETPASS")


# ------------------------------------------------------------------ https_url_problem


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/a.csv",
        "https://Example.ORG:443/a.csv?x=1#f",
        "https://a.b.example.org/a b.csv",
        "https://xn--bcher-kva.example/x",
        "https://cdn_1.example.org",
        "https://1.example.org/x",
    ],
)
def test_accepted_urls(url: str) -> None:
    assert https_url_problem(url) is None


REFUSED = [
    ("http://example.org/a", "scheme is not https"),
    ("ftp://example.org/a", "scheme is not https"),
    ("file:///etc/passwd", "scheme is not https"),
    ("HTTP://example.org/", "scheme is not https"),
    ("//example.org/a", "scheme is not https"),
    ("https://example.org:8443/a", "port is not 443"),
    ("https://example.org:80/a", "port is not 443"),
    ("https://example.org:/a", "port is not 443"),
    ("https://example.org:abc/a", "port is not 443"),
    ("https://SECRETUSER:SECRETPASS@example.org/a", "user information"),
    ("https://SECRETUSER@example.org/a", "user information"),
    ("https://example.org/a\x00b", "control character"),
    ("https://example.org/a\nb", "control character"),
    ("https://exa\tmple.org/a", "control character"),
    ("https://example.org/\x7f", "control character"),
    ("https://example.org/\ud800", "lone surrogate"),
    ("https://example.org/\udfff", "lone surrogate"),
    ("https://exämple.org/a", "not ASCII"),
    ("https://例え.jp/a", "not ASCII"),
    ("https://127.0.0.1/a", "IP literal"),
    ("https://0177.0.0.1/a", "IP literal"),
    ("https://0x7f.0.0.1/a", "IP literal"),
    ("https://0X7F.0.0.0XFF/a", "IP literal"),
    ("https://2130706433/a", "IP literal"),
    ("https://0x7f000001/a", "IP literal"),
    ("https://127.1/a", "IP literal"),
    ("https://[::1]/a", "IP literal"),
    ("https://[::1]:443/a", "IP literal"),
    ("https://[2001:db8::1]/a", "IP literal"),
    ("https://localhost/a", "localhost"),
    ("https://LOCALHOST:443/a", "localhost"),
    ("https://intranet/a", "single label"),
    ("https://example.org./a", "trailing dot"),
    ("https:///a", "no host"),
    ("https:example.org/a", "no host"),
    ("https://exa%6dple.org/a", "character other than"),
    ("https://exa mple.org/a", "character other than"),
    ("https://example.org\\@evil.org/a", "user information"),
]


@pytest.mark.parametrize(("url", "expected"), REFUSED)
def test_every_refusal_names_a_reason(url: str, expected: str) -> None:
    problem = https_url_problem(url)
    assert problem is not None and expected in problem


@pytest.mark.parametrize(("url", "expected"), REFUSED)
def test_refusal_text_never_shows_path_query_fragment_or_userinfo(url: str, expected: str) -> None:
    bare = url.replace("/a", "", 1) if "/a" in url else url
    for variant in (url, bare + TAIL):
        problem = https_url_problem(variant)
        assert problem is not None
        assert not any(secret in problem for secret in SECRETS)
        assert "/" not in problem and "?" not in problem and "#" not in problem and "@" not in problem


def test_refusal_names_the_lower_case_host() -> None:
    problem = https_url_problem("http://Example.ORG/a")
    assert problem == "scheme is not https (host example.org)"


def test_unparseable_url_names_no_host() -> None:
    problem = https_url_problem("https://[::1/a")
    assert problem is not None and UNPARSEABLE_HOST in problem


# ------------------------------------------------------------------ safe_host


def test_safe_host_is_lower_case_host_only() -> None:
    assert safe_host("https://User:pw@Example.ORG:8080/p?q=1#f") == "example.org"
    assert safe_host("https://[::1]:443/") == "::1"


@pytest.mark.parametrize("url", ["not a url", "", "https://[::1/a", "https:///a", "file:///x", "/relative/path"])
def test_safe_host_without_host(url: str) -> None:
    assert safe_host(url) == UNPARSEABLE_HOST


def test_safe_host_escapes_what_is_not_plain_ascii() -> None:
    host = safe_host("https://ex\u00e4mple.org/a")
    assert host.isascii() and host.startswith("ex")


# ------------------------------------------------------------------ scrub


URL = "https://usr-SECRET:pw-SECRET@example.org/path-SECRET/f.csv?sig=val-SECRET&b=xy&tok=a%20b-SECRET#frag-SECRET"
PIECES = [
    URL,
    "/path-SECRET/f.csv",
    "sig=val-SECRET",
    "val-SECRET",
    "a%20b-SECRET",
    "a b-SECRET",
    "frag-SECRET",
    "usr-SECRET",
    "pw-SECRET",
    "usr-SECRET:pw-SECRET",
]


@pytest.mark.parametrize("piece", PIECES)
def test_scrub_removes_every_url_part(piece: str) -> None:
    out = scrub(f"failed with {piece} here", URL)
    assert "SECRET" not in out
    assert out.startswith("failed with ") and out.endswith(" here")


def test_scrub_keeps_short_values_and_unrelated_text() -> None:
    out = scrub("value xy stays; host example.org stays", URL)
    assert out == "value xy stays; host example.org stays"


def test_scrub_replacement_is_not_matched_again() -> None:
    out = scrub("a mov b", "https://example.org/x?k=mov&j=remov")
    assert out == "a <removed> b"


def test_scrub_with_unparseable_url_still_removes_the_whole_url() -> None:
    url = "https://[::1/SECRETPATH"
    assert scrub(f"see {url} now", url) == "see <removed> now"


# ------------------------------------------------------------------ retrieval_error_text


class _LeakyError(Exception):
    def __str__(self) -> str:
        raise AssertionError("str(exc) must not be used")

    def __repr__(self) -> str:
        raise AssertionError("repr(exc) must not be used")


class _SafeMessageError(Exception):
    def __init__(self, safe_message: object) -> None:
        super().__init__(f"leak {URL}")
        self.safe_message = safe_message


def test_error_text_has_path_host_and_type_name_only() -> None:
    text = retrieval_error_text("a/b.csv", URL, OSError(f"cannot read {URL} SECRET"))
    assert text == "'a/b.csv': retrieval failed from host example.org (OSError)"


def test_error_text_never_uses_str_or_repr_of_the_exception() -> None:
    text = retrieval_error_text("a.csv", URL, _LeakyError())
    assert "_LeakyError" in text and "SECRET" not in text


def test_error_text_uses_a_text_safe_message_after_scrubbing() -> None:
    text = retrieval_error_text("a.csv", URL, _SafeMessageError(f"bad reply from {URL}: val-SECRET"))
    assert "SECRET" not in text
    assert text.endswith("(_SafeMessageError: bad reply from <removed>: <removed>)")


@pytest.mark.parametrize("message", [123, None, b"SECRET", ["SECRET"]])
def test_error_text_ignores_a_safe_message_that_is_not_text(message: object) -> None:
    text = retrieval_error_text("a.csv", URL, _SafeMessageError(message))
    assert text == "'a.csv': retrieval failed from host example.org (_SafeMessageError)"


def test_error_text_escapes_an_odd_path() -> None:
    text = retrieval_error_text("a\nb\u00e9.csv", URL, OSError())
    assert text.isascii() and "\n" not in text


# ------------------------------------------------------------------ properties


_secret = st.from_regex(r"XQ[A-Z0-9]{6}", fullmatch=True)
_host = st.from_regex(r"[a-z][a-z0-9]{0,8}\.(org|com|net)", fullmatch=True)


@given(host=_host, path=_secret, value=_secret, frag=_secret, user=_secret, scheme=st.sampled_from(["http", "ftp", "https"]),
       port=st.sampled_from(["", ":443", ":8080"]), with_user=st.booleans())
def test_property_https_problem_text_has_no_url_part_beyond_the_host(
    host: str, path: str, value: str, frag: str, user: str, scheme: str, port: str, with_user: bool
) -> None:
    userinfo = f"{user}:{user}@" if with_user else ""
    url = f"{scheme}://{userinfo}{host}{port}/{path}/f?k={value}#{frag}"
    problem = https_url_problem(url)
    refused = scheme != "https" or port == ":8080" or with_user
    assert (problem is not None) is refused
    if problem is not None:
        assert host in problem
        assert not any(s in problem for s in (path, value, frag, user))


@given(host=_host, path=_secret, value=_secret, frag=_secret, user=_secret, noise=st.text(alphabet="abc xyz.,:", max_size=12))
def test_property_scrub_leaves_no_url_part(host: str, path: str, value: str, frag: str, user: str, noise: str) -> None:
    url = f"https://{user}:{user}@{host}/{path}/f?k={value}#{frag}"
    out = scrub(f"{noise}{url}{noise}|/{path}/f|{value}|{frag}|{user}|{noise}", url)
    assert not any(s in out for s in (path, value, frag, user, url))


@given(path=_secret, host=_host, message=st.text(alphabet="abc xyz", max_size=10))
def test_property_error_text_carries_only_path_host_type_and_scrubbed_message(path: str, host: str, message: str) -> None:
    url = f"https://{host}/{path}?k={path}"
    exc = _SafeMessageError(f"{message}{url}{path}")
    text = retrieval_error_text("data/f.csv", url, exc)
    assert path not in text and url not in text
    assert text.startswith(f"'data/f.csv': retrieval failed from host {host} (_SafeMessageError")


# ------------------------------------------------------------------ module imports (R15.12)


def _imported_modules(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "relative import"
            module = node.module or ""
            names += [module] if module == "urllib.parse" or not module.startswith("urllib") else [f"{module}.*"]
            if module == "urllib":
                names += [f"urllib.{alias.name}" for alias in node.names]
    return names


def test_urltext_imports_only_the_standard_library_and_urllib_parse() -> None:
    names = _imported_modules(ast.parse(SOURCE.read_text(encoding="utf-8")))
    assert "urllib.parse" in names
    for name in names:
        top = name.split(".")[0]
        assert top in sys.stdlib_module_names, name
        if top == "urllib":
            assert name == "urllib.parse", name


def test_the_import_collector_would_catch_a_planted_urllib_request() -> None:
    for source in ("import urllib.request", "from urllib import request", "from urllib.request import urlopen", "import requests"):
        names = _imported_modules(ast.parse(source))
        assert any(
            n.split(".")[0] not in sys.stdlib_module_names or (n.startswith("urllib") and n != "urllib.parse") for n in names
        ), source


def test_the_network_scan_does_not_flag_urltext() -> None:
    relative = "src/annotation_autopsy/ingest/study/urltext.py"
    assert violations(relative, scan_source(SOURCE.read_text(encoding="utf-8"))) == []
