"""One definition of the URL rule and of every URL text (R1.13, R4.15, R4.17, R4.18, R15.12).

Standard library only; of ``urllib`` only ``urllib.parse`` is imported, so the static network
scan does not flag this module and no network call is possible from it. Every text built here
names at most the host of a URL. A path, query, fragment or user information never appears.

``https_url_problem`` is the https rule (R4.15). ``validate_host_pattern`` and ``host_matches``
are the Redirect_Host_List grammar and matcher (R4.17). ``scrub`` and ``retrieval_error_text``
build error text (R4.4, R4.18). The pattern grammar does not consult a public-suffix list, so
``*.co.uk`` is accepted (documented limitation S18).
"""

from __future__ import annotations

import re
from typing import NamedTuple
import unicodedata
from urllib.parse import SplitResult, unquote, unquote_plus, urlsplit

UNPARSEABLE_HOST = "<unparseable URL>"
REMOVED = "<removed>"
MIN_SECRET_LENGTH = 3
HTTPS_PORT = "443"

_LABEL_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_URL_HOST_RE = re.compile(r"[a-z0-9_.-]+")
_NUMERIC_LABEL_RE = re.compile(r"[0-9]+|0x[0-9a-f]*")


# ------------------------------------------------------------------ host of a URL


def _split(url: str) -> SplitResult | None:
    try:
        return urlsplit(url)
    except ValueError:
        return None


def _escape(text: str) -> str:
    """Printable ASCII form of ``text`` (control characters and non-ASCII are escaped)."""
    return ascii(text)[1:-1]


def safe_host(url: str) -> str:
    """Lower-case host of ``url`` and nothing else; ``<unparseable URL>`` when there is none."""
    parts = _split(url)
    try:
        host = None if parts is None else parts.hostname
    except ValueError:
        host = None
    return _escape(host) if host else UNPARSEABLE_HOST


# ------------------------------------------------------------------ https rule (R4.15)


class _HostPort(NamedTuple):
    host: str
    port: str | None


def _has_forbidden_character(text: str) -> bool:
    """True for a control character (category Cc) or a lone surrogate (category Cs)."""
    return any(unicodedata.category(c) in ("Cc", "Cs") for c in text)


def _split_host_port(netloc: str) -> _HostPort:
    """Host text (brackets kept) and raw port text of an authority without user information."""
    if netloc.startswith("["):
        host, bracket, rest = netloc.partition("]")
        host += bracket
        return _HostPort(host, rest[1:] if rest.startswith(":") else None)
    host, colon, port = netloc.rpartition(":")
    return _HostPort(host, port) if colon else _HostPort(netloc, None)


def _is_numeric_label(label: str) -> bool:
    """A label that makes the host an IPv4 form: decimal, octal or hexadecimal digits."""
    return _NUMERIC_LABEL_RE.fullmatch(label) is not None


def _host_reason(host: str) -> str | None:
    """First reason a lower-cased host is refused by R4.15, or ``None``."""
    if not host:
        return "url has no host"
    if not host.isascii():
        return "host is not ASCII"
    if "[" in host or ":" in host:
        return "host is an IP literal"
    if host.endswith("."):
        return "host has a trailing dot"
    if host == "localhost":
        return "host is localhost"
    if _is_numeric_label(host.rpartition(".")[2]):
        return "host is an IP literal"
    if "." not in host:
        return "host is a single label"
    if _URL_HOST_RE.fullmatch(host) is None:
        return "host has a character other than a letter, digit, hyphen, underscore or dot"
    return None


def _url_reason(url: str) -> str | None:
    if _has_forbidden_character(url):
        return "url contains a control character or a lone surrogate"
    parts = _split(url)
    if parts is None:
        return "url cannot be parsed"
    if parts.scheme != "https":
        return "scheme is not https"
    if "@" in parts.netloc:
        return "url contains user information"
    host, port = _split_host_port(parts.netloc)
    if port is not None and port != HTTPS_PORT:
        return "port is not 443"
    return _host_reason(host.lower())


def https_url_problem(url: str) -> str | None:
    """Why ``url`` is refused by R4.15, or ``None``. The text names the host only.

    Accepted: scheme ``https``, port absent or ``443``, no user information, no control
    character or lone surrogate, an ASCII host that is not an IP literal in any form (dotted
    decimal, octal, hexadecimal, undotted, bracketed), not ``localhost``, not single-label and
    without a trailing dot. Characters outside letters, digits, hyphen, underscore and dot are
    also refused in the host (stricter than R4.15, which lists none).
    """
    reason = _url_reason(url)
    return None if reason is None else f"{reason} (host {safe_host(url)})"


# ------------------------------------------------------------------ host patterns (R4.17)


def _pattern_name_reason(name: str) -> str | None:
    """Reason a lower-case ASCII host name (no wildcard) is not a valid exact name, or ``None``."""
    if "://" in name:
        return "contains a scheme"
    for char, reason in (("/", "path"), ("@", "user information"), ("?", "query"), ("#", "fragment")):
        if char in name:
            return f"contains a {reason}"
    if ":" in name or "[" in name:
        return "contains a scheme, port or IP literal"
    if name.endswith("."):
        return "has a trailing dot"
    labels = name.split(".")
    if "" in labels:
        return "has an empty label"
    if _is_numeric_label(labels[-1]):
        return "is an IP literal"
    if not all(_LABEL_RE.fullmatch(label) for label in labels):
        return "has a label that is not 1 to 63 letters, digits or hyphens"
    return None


def _pattern_reason(pattern: str) -> str | None:
    if not pattern.isascii():
        return "is not ASCII"
    lowered = pattern.lower()
    if lowered == "*":
        return "is a bare wildcard"
    wildcard = lowered.startswith("*.")
    name = lowered[2:] if wildcard else lowered
    if "*" in name:
        return "has a wildcard other than a leading '*.'"
    reason = _pattern_name_reason(name)
    if reason is not None:
        return reason
    if name.count(".") < 1:
        return "needs a suffix of at least two labels" if wildcard else "needs at least two labels"
    return None


def validate_host_pattern(pattern: str) -> str:
    """Return the lower-cased pattern, or raise ``ValueError`` naming the pattern (R4.17).

    Accepts an exact host of at least two labels or ``*.<suffix>`` with at least two suffix
    labels. Labels are 1 to 63 characters of ``a-z``, ``0-9`` and ``-``, not starting or ending
    with ``-``. No public-suffix list is consulted, so ``*.co.uk`` is accepted (S18).
    """
    reason = _pattern_reason(pattern)
    if reason is not None:
        raise ValueError(f"invalid host pattern {ascii(pattern)}: {reason}")
    return pattern.lower()


def host_matches(host: str, pattern: str) -> bool:
    """Label-boundary, case-insensitive match of ``host`` against a validated ``pattern``.

    ``*.<suffix>`` matches a host that ends with ``.<suffix>``, never the bare suffix or a
    look-alike such as ``evilhf.co``. An exact pattern matches only the equal host. The pattern
    is not validated here; use ``validate_host_pattern`` first.
    """
    host, pattern = host.lower(), pattern.lower()
    if pattern.startswith("*."):
        return host.endswith(pattern[1:])
    return host == pattern


# ------------------------------------------------------------------ error text (R4.4, R4.18)


def _forms(value: str) -> list[str]:
    """``value`` as given and percent-decoded, without empty strings."""
    return [v for v in (value, unquote(value), unquote_plus(value)) if v]


def _url_secrets(url: str) -> list[str]:
    """URL parts that must not appear in a text: whole URL, path, query, values, fragment, userinfo."""
    parts = _split(url)
    pieces = [url]
    if parts is not None:
        pieces += [parts.path, parts.query, parts.fragment, parts.netloc.rpartition("@")[0]]
        pieces += [pair.partition("=")[2] for pair in parts.query.split("&")]
        try:
            pieces += [parts.username or "", parts.password or ""]
        except ValueError:
            pass
    found = {f for piece in pieces for f in _forms(piece) if len(f) >= MIN_SECRET_LENGTH}
    return sorted(found, key=lambda s: (-len(s), s))


def scrub(text: str, url: str) -> str:
    """Replace every secret part of ``url`` found in ``text`` by ``<removed>``, longest first.

    Removed: the whole URL, path, query, each query value, fragment and user information
    (user name, password and both together), each also percent-decoded. A part shorter than
    3 characters is skipped, because replacing it would garble the text. One pass, so a
    replacement is never matched again. The main protection is that messages never contain
    ``str(exc)`` of a foreign exception (D19).
    """
    secrets = _url_secrets(url)
    if not secrets:
        return text
    return re.sub("|".join(re.escape(s) for s in secrets), REMOVED, text)


def retrieval_error_text(path: str, url: str, exc: BaseException) -> str:
    """Error text with the Canonical_Path, the host, the exception type name and ``safe_message``.

    ``str(exc)`` and ``repr(exc)`` are never used: a foreign exception may carry the URL or a
    credential. ``exc.safe_message`` is used only when present and a text, and is scrubbed.
    """
    detail = type(exc).__name__
    message = getattr(exc, "safe_message", None)
    if isinstance(message, str):
        detail += f": {scrub(message, url)}"
    return f"{ascii(path)}: retrieval failed from host {safe_host(url)} ({detail})"
