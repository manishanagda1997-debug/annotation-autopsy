"""Domain-separated, project-scoped HMAC-SHA-256 references (design section 4; Requirement 12).

A reference is ``HMAC-SHA-256(key=salt, message="<domain tag>|<salt version>|<trimmed identifier>")`` as 64 lowercase
hexadecimal characters. The salt is supplied at run time (``scripts/watch_report.py``) and kept in memory only: it is
never written, logged or shown, and ``repr`` never reveals it. Tests use their own made-up salt.
"""

from __future__ import annotations

import hashlib
import hmac

MIN_SALT_CHARS = 32
DOMAINS = {
    "person": "aa.person.v1", "task": "aa.task.v1", "flag": "aa.flag.v1", "case": "aa.case.v1",
    "evidence": "aa.evidence.v1", "constructed": "aa.constructed.v1", "project": "aa.project.v1", "report": "aa.report.v1",
    **{f"record.{kind}": f"aa.record.{kind}.v1"
       for kind in ("outcome", "feedback", "proposal", "change", "decline", "reversal", "release_evidence")},
}


class SaltError(ValueError):
    """The salt is missing or too short. The message never contains the salt."""


class Salt:
    """A salt held in memory. Its value is never part of ``repr`` or ``str``."""

    __slots__ = ("_key",)

    def __init__(self, value: str) -> None:
        value = value.rstrip("\r\n")
        if len(value) < MIN_SALT_CHARS:
            raise SaltError(f"the salt must have at least {MIN_SALT_CHARS} characters")
        self._key = value.encode("utf-8")

    def __repr__(self) -> str:
        return "Salt(<hidden>)"

    __str__ = __repr__

    def digest(self, message: str) -> str:
        return hmac.new(self._key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def message(domain_tag: str, salt_version: str, identifier: str) -> str:
    """The exact HMAC message: domain tag, salt version and trimmed identifier separated by ``|``."""
    if "|" in salt_version:
        raise ValueError("a salt version cannot contain |")
    return f"{domain_tag}|{salt_version}|{identifier.strip()}"


class References:
    """One reference set: a salt and its version. A new salt version is a new set; existing references never change."""

    def __init__(self, salt: Salt, salt_version: str) -> None:
        self._salt, self.salt_version = salt, salt_version

    def __repr__(self) -> str:
        return f"References(salt_version={self.salt_version!r})"

    def ref(self, domain: str, identifier: str) -> str:
        if domain not in DOMAINS:
            raise KeyError(f"unknown reference domain {domain!r}")
        return self._salt.digest(message(DOMAINS[domain], self.salt_version, identifier))

    def person(self, source_id: str) -> str:
        return self.ref("person", source_id)

    def flag(self, source_id: str, signal_code: str, rule_version: str) -> str:
        return self.ref("flag", f"{source_id.strip()}/{signal_code}/{rule_version}")
