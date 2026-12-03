"""Stage 6 task 4: HMAC-SHA-256 references (made-up salts only)."""

from __future__ import annotations

import hashlib
import hmac
import re
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch.identity import DOMAINS, References, Salt, SaltError, message

SALT_A = "made-up-test-salt-aaaaaaaaaaaaaaaaaaaaaaaaaaaa"
SALT_B = "made-up-test-salt-bbbbbbbbbbbbbbbbbbbbbbbbbbbb"
ROOT = Path(__file__).resolve().parents[2]


def refs(salt: str = SALT_A, version: str = "v1") -> References:
    return References(Salt(salt), version)


def test_person_refs_use_hmac_sha256_with_secret_salt_key() -> None:
    expected = hmac.new(SALT_A.encode(), b"aa.person.v1|v1|synworker001", hashlib.sha256).hexdigest()
    assert refs().person("synworker001") == expected and re.fullmatch(r"[0-9a-f]{64}", expected)
    assert refs(SALT_B).person("synworker001") != expected


def test_hmac_message_uses_domain_salt_version_and_trimmed_identifier() -> None:
    assert message("aa.person.v1", "v1", "  synworker001 \n") == "aa.person.v1|v1|synworker001"
    assert refs().person(" synworker001 ") == refs().person("synworker001")
    assert refs().person("SynWorker001") != refs().person("synworker001")  # no other change than trimming


def test_reference_matches_hmac_sha256_expected_value() -> None:
    key = b"made-up-test-key-for-the-hmac-check-0001"
    expected = hmac.new(key, b"aa.flag.v1|v2|w/A1/rules-v1", hashlib.sha256).hexdigest()
    assert References(Salt(key.decode()), "v2").flag("w", "A1", "rules-v1") == expected


def test_salt_rotation_creates_new_reference_set() -> None:
    old, new = refs(version="v1"), refs(version="v2")
    assert old.person("synworker001") != new.person("synworker001")
    assert old.person("synworker001") == refs(version="v1").person("synworker001")  # the old set is unchanged


def test_salt_is_never_shown_and_short_salts_are_refused() -> None:
    assert SALT_A not in repr(Salt(SALT_A)) and SALT_A not in str(Salt(SALT_A)) and SALT_A not in repr(refs())
    with pytest.raises(SaltError) as error:
        Salt("short")
    assert "short" not in str(error.value)


def test_no_salt_value_in_repository_code_or_committed_files() -> None:
    """No real salt is stored in the repository: only the made-up test salts of this file look like one."""
    tracked = subprocess.run(["git", "ls-files", "src", "scripts", "data", "results"], cwd=ROOT, capture_output=True, text=True)
    names = tracked.stdout.split() if tracked.returncode == 0 else [str(p.relative_to(ROOT)) for p in (ROOT / "src").rglob("*.py")]
    pattern = re.compile(r"WATCH_REPORT_SALT\s*=\s*['\"][^'\"]{8,}|salt\s*=\s*['\"][^'\"]{32,}['\"]", re.IGNORECASE)
    for name in names:
        path = ROOT / name
        if path.suffix in (".py", ".json", ".md", ".txt", ".csv") and path.is_file() and path.stat().st_size < 5_000_000:
            assert not pattern.search(path.read_text(encoding="utf-8", errors="ignore")), name


@settings(max_examples=50, deadline=None)
@given(identifier=st.text(min_size=1, max_size=40).filter(lambda s: s.strip() and "|" not in s))
def test_property_person_refs_are_domain_separated_and_keyed(identifier: str) -> None:
    a, b = refs(SALT_A), refs(SALT_B)
    values = {a.ref(domain, identifier) for domain in DOMAINS}
    assert len(values) == len(DOMAINS)  # every domain gives a different reference
    assert a.person(identifier) != b.person(identifier)  # keyed by the salt
