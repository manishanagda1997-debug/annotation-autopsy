"""Patterns for worker-ID-like values and email-like text in committed files (R14.10, R14.16).

Shared by the repository hygiene test (task 22.3) and the fixture hygiene scan (task 22.6).
A pattern catches the forms that study worker IDs take in the collected releases; it cannot
recognise an ID of another form, so the hygiene tests also compare exact real IDs where the
processed files exist.
"""
from __future__ import annotations

import re

WORKER_ID_PATTERNS: dict[str, re.Pattern[str]] = {
    "32 hex characters": re.compile(r"(?<![0-9A-Fa-f])[0-9a-f]{32}(?![0-9A-Fa-f])"),
    "A followed by 9 to 13 upper-case letters or digits, with a digit": re.compile(r"\bA(?=[A-Z0-9]*\d)[A-Z0-9]{9,13}\b"),
}
EMAIL_LIKE = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
# Reserved names for documentation and testing (RFC 2606, RFC 6761): never a real address.
RESERVED_EMAIL_HOST = re.compile(
    r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|example|invalid|test|localhost)\b|@127\.0\.0\.1\b", re.IGNORECASE
)

# Permitted_Worker_ID_Files: the only committed files that may hold worker IDs (Committed_ID_Route).
PERMITTED_WORKER_ID_FILES = (
    "data/cohorts/dices350_cohorts.json",
    "data/cohorts/dices350_worker_split.json",
    "data/cohorts/*/*/*",
    "data/samples/*/*/worker_sample*",
    "data/samples/*/*/worker_count*",
)
HEX = "32 hex characters"
# Files whose 32-hex values are known not to be worker IDs: (file, pattern name) -> reason.
# The release worker IDs of these datasets are numeric, so no worker ID of this form can hide here.
ALLOWED_PATTERN_IN_FILE: dict[tuple[str, str], str] = {
    ("data/study_datasets/crowdspeech/dataset_record.json", HEX): "author MD5 checksums of the release files, used as cross-checks",
    ("data/study_datasets/goemotions/dataset_record.json", HEX): "HTTP ETags and checksums of the source files",
    ("data/study_datasets/judgmentbench/scope_decision.json", HEX): "file names of the excluded PDF documents",
}
# Single values that match a pattern but are not a worker ID or an address: (file, value) -> reason.
ALLOWED_VALUES: dict[tuple[str, str], str] = {
    ("tests/study/test_dataset_records.py", "A1B2C3D4E5F6G"): "planted worker-ID-like value that the record validator must refuse",
    ("tests/study/test_host_patterns.py", "user@hf.co"): "URL user-info in a host-pattern test, not an address",
    ("tests/support/study_id_patterns.py", "A1B2C3D4E5F6G"): "this allow-list's own entry for the planted value above",
    ("tests/support/study_id_patterns.py", "user@hf.co"): "this allow-list's own entry for the host-pattern value above",
    ("data/rubric_eval/items_v1.json", "dana.archive@mailbox-safe.net"):
        "made-up address planted in a constructed rubric privacy item; the item text is frozen by the rubric commitment",
    ("tests/support/study_id_patterns.py", "dana.archive@mailbox-safe.net"): "this allow-list's own entry for the rubric value above",
}


def worker_id_like(text: str) -> list[tuple[str, str]]:
    """Every worker-ID-like value in ``text``, as (pattern name, value)."""
    found: list[tuple[str, str]] = []
    for name, pattern in WORKER_ID_PATTERNS.items():
        found.extend((name, value) for value in pattern.findall(text))
    return found


def email_like(text: str) -> list[str]:
    """Email-like text that does not use a reserved documentation or test host."""
    return [m for m in EMAIL_LIKE.findall(text) if not RESERVED_EMAIL_HOST.search(m)]
