"""Frozen DICES files and the original NOTICE stay unchanged (R17.3, R17.4, R18.8).

Fixture-free and never skipped. Files are hashed as raw working-tree bytes. All of them are LF
files (`.gitattributes`: `* text=auto eol=lf`), so these hashes equal the hashes of the git blobs.

NOTICE rule: the COMPLETE original NOTICE (preamble, "Dataset: DICES-350", "Papers" and
"Demonstration guideline") is an immutable byte prefix. Two fixed literal constants,
NOTICE_ORIGINAL_BYTE_LENGTH and NOTICE_ORIGINAL_SHA256, describe it. The test never computes the
expected values from the NOTICE file. It fails unless the file is at least that long and its first
NOTICE_ORIGINAL_BYTE_LENGTH bytes hash to NOTICE_ORIGINAL_SHA256.

Append-only: every future credit (other dataset credits, the A21 study-methods credit and so on)
must be APPENDED AFTER the original text, at the END of NOTICE. Nothing may be inserted into,
removed from or substituted for any part of the original text, and line endings must stay LF.

NOTICE_ORIGINAL_TEXT is a copy of the original used ONLY by the self-checks, which mutate it in
memory. A consistency test ties the copy to the constants.

What this test cannot detect: an appended credit that is itself wrong, a credit that is missing,
or edits after the original bytes. Approval rules R18.2 and R18.3 are enforced elsewhere.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

FROZEN_SHA256: dict[str, str] = {
    "data/demo_guideline/demo_safety_guideline_v1.md": "148afc74a14b415c6e99adeac27fb497d58bcc156681d3daba2267cc7b3af7b2",
    "data/demo_guideline/dices_field_mapping.md": "ebf30742c139434485b5f2a19c29f4219f8711c70c186eca1094ecac71944dcb",
    "data/cohorts/dices350_cohorts.json": "67334ab2288db7615b6d93a8c62c8a20664fc5b4684fa625be8808435c1137d1",
    "results/dices_validation/dices350_validation_evidence.json": "12eb0bf0e320e2b25ab9976cbfb1662dd286b4681f3010bb2aaf5136cd6bf9c7",
    "results/dices_validation/dices350_validation_evidence.md": "7b4289fe9192dccad3275fe77936b98f275dfd4a12c2ded3084c04dc8b051012",
}

NOTICE_ORIGINAL_BYTE_LENGTH = 2767
NOTICE_ORIGINAL_SHA256 = "8b102c08936787a05f78050c5c4aa72abdb1326be495c6b7af593b58c11d0bf4"

# Used ONLY by the self-checks. The real check uses the two constants above.
NOTICE_ORIGINAL_TEXT = """\
Annotation Autopsy
Copyright 2026 Manisha Nagda

This product is licensed under the Apache License, Version 2.0. See LICENSE.

------------------------------------------------------------------------
Dataset: DICES-350
------------------------------------------------------------------------

This project uses the DICES-350 dataset (Diversity in Conversational AI
Evaluation for Safety), created by Google LLC.

  Source:  https://github.com/google-research-datasets/dices-dataset
  File:    350/diverse_safety_adversarial_dialog_350.csv
  Version: commit b5596d9edd585361967991a591abc7b11fb1f7a3
  Licence: Creative Commons Attribution 4.0 International (CC BY 4.0)
           https://creativecommons.org/licenses/by/4.0/

The dataset is provided "AS IS" without warranty of any kind.

Changes made by this project:
  - The raw files are downloaded by a script and are not stored in this
    repository.
  - Columns are renamed to internal names, and the rater attribute columns
    are moved to a separate research-only file. Values are not changed.
  - data/cohorts/dices350_cohorts.json lists DICES rater IDs in three groups,
    based on the list of 19 raters published in the DICES-350 README.
  - results/dices_validation/ holds summary counts computed from the dataset.

------------------------------------------------------------------------
Papers
------------------------------------------------------------------------

Aroyo, L., Taylor, A. S., Díaz, M., Homan, C. M., Parrish, A.,
Serapio-García, G., Prabhakaran, V. and Wang, D. (2023). DICES Dataset:
Diversity in Conversational AI Evaluation for Safety. NeurIPS 2023 Datasets
and Benchmarks Track. https://arxiv.org/abs/2306.11247

This project follows the method described in this paper and its
supplementary material for:
  - combining one rater's answers to the harm questions into that
    rater's overall rating;
  - the rating categories that the demonstration guideline paraphrases.

Wang, D., Díaz, M., Parrish, A., Aroyo, L., Homan, C., Serapio-García, G.,
Prabhakaran, V. and Taylor, A. S. (2023). All that Agrees Is Not Gold:
Evaluating Ground Truth Labels and Dialogue Content for Safety. Google
Research. The first three authors contributed equally.
https://research.google/pubs/pub52726/

This paper is cited only as a cross-check for the degree-of-harm counts in
DICES-350. It is not the source of the aggregation method.

------------------------------------------------------------------------
Demonstration guideline
------------------------------------------------------------------------

data/demo_guideline/demo_safety_guideline_v1.md is fictional. It is written
for this project. It is not Google's guidance and not the instruction set
used to collect the DICES dataset.
"""

APPEND_REMINDER = (
    "New credits must be appended at the END of NOTICE, after the original text. "
    "Do not insert into, remove or replace any part of the original text."
)


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_mismatch(relative: str, expected: str, data: bytes) -> str | None:
    """Return a failure message naming the file, or None when the hash matches."""
    observed = sha256_of_bytes(data)
    if observed == expected:
        return None
    return f"{relative} changed: expected SHA-256 {expected}, observed {observed}"


def notice_prefix_problem(actual: bytes) -> str | None:
    """Return a failure message unless `actual` starts with the unchanged original NOTICE bytes."""
    if len(actual) < NOTICE_ORIGINAL_BYTE_LENGTH:
        return (
            f"NOTICE is too short: {len(actual)} bytes, but the original text alone is "
            f"{NOTICE_ORIGINAL_BYTE_LENGTH} bytes, so part of it was removed. {APPEND_REMINDER}"
        )
    observed = sha256_of_bytes(actual[:NOTICE_ORIGINAL_BYTE_LENGTH])
    if observed != NOTICE_ORIGINAL_SHA256:
        return (
            f"NOTICE: the first {NOTICE_ORIGINAL_BYTE_LENGTH} bytes differ from the original text: "
            f"expected SHA-256 {NOTICE_ORIGINAL_SHA256}, observed {observed}. {APPEND_REMINDER}"
        )
    return None


def _original_bytes() -> bytes:
    return NOTICE_ORIGINAL_TEXT.encode("utf-8")


def _replace_once(old: str, new: str) -> Callable[[str], str]:
    def mutate(text: str) -> str:
        assert text.count(old) == 1, old
        return text.replace(old, new)

    return mutate


@pytest.mark.parametrize("relative", sorted(FROZEN_SHA256))
def test_frozen_dices_file_bytes_match_recorded_sha256(relative: str) -> None:
    data = (REPO_ROOT / relative).read_bytes()
    assert hash_mismatch(relative, FROZEN_SHA256[relative], data) is None


def test_notice_original_text_is_an_unchanged_prefix_of_notice() -> None:
    problem = notice_prefix_problem((REPO_ROOT / "NOTICE").read_bytes())
    assert problem is None, problem


def test_hash_check_detects_a_modified_byte_string() -> None:
    relative = "data/cohorts/dices350_cohorts.json"
    data = (REPO_ROOT / relative).read_bytes()
    message = hash_mismatch(relative, FROZEN_SHA256[relative], data + b"\n")
    assert message is not None
    assert relative in message and FROZEN_SHA256[relative] in message
    assert sha256_of_bytes(data + b"\n") in message


# ---- self-checks of the NOTICE prefix check (pure functions over bytes) ----


def test_embedded_original_text_matches_the_fixed_constants() -> None:
    data = _original_bytes()
    assert len(data) == NOTICE_ORIGINAL_BYTE_LENGTH
    assert sha256_of_bytes(data) == NOTICE_ORIGINAL_SHA256


def test_notice_check_accepts_the_original_text_exactly() -> None:
    assert notice_prefix_problem(_original_bytes()) is None


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_replace_once("Copyright 2026", "Copyright 2025"), id="preamble_copyright_changed"),
        pytest.param(_replace_once("Apache License, Version 2.0", "MIT License"), id="preamble_licence_text_changed"),
        pytest.param(_replace_once("(CC BY 4.0)", "(CC BY 3.0)"), id="dices_licence_changed"),
        pytest.param(_replace_once("created by Google LLC", "created by Someone"), id="dices_google_llc_changed"),
        pytest.param(
            _replace_once("commit b5596d9edd585361967991a591abc7b11fb1f7a3", "commit 0000"),
            id="dices_version_changed",
        ),
        pytest.param(_replace_once("Aroyo, L., Taylor", "Aroyo, M., Taylor"), id="papers_section_author_changed"),
        pytest.param(_replace_once("pub52726", "pub00000"), id="papers_section_url_changed"),
        pytest.param(
            _replace_once("It is not the source of the aggregation method.", "It is the source."),
            id="papers_section_last_sentence_changed",
        ),
        pytest.param(_replace_once("is fictional", "is real"), id="demonstration_section_changed"),
        pytest.param(_replace_once("used to collect the DICES dataset.", "used."), id="demonstration_last_line_changed"),
    ],
)
def test_notice_check_fails_when_original_text_is_edited(mutate: Callable[[str], str]) -> None:
    assert notice_prefix_problem(mutate(NOTICE_ORIGINAL_TEXT).encode("utf-8")) is not None


def test_notice_check_fails_when_a_line_is_added_before_the_header() -> None:
    assert notice_prefix_problem(("New first line\n" + NOTICE_ORIGINAL_TEXT).encode("utf-8")) is not None


def test_notice_check_fails_when_the_dices_block_is_removed() -> None:
    start = NOTICE_ORIGINAL_TEXT.index("------------------------------------------------------------------------\nDataset: DICES-350")
    end = NOTICE_ORIGINAL_TEXT.index("------------------------------------------------------------------------\nPapers")
    problem = notice_prefix_problem((NOTICE_ORIGINAL_TEXT[:start] + NOTICE_ORIGINAL_TEXT[end:]).encode("utf-8"))
    assert problem is not None


@pytest.mark.parametrize("cut", [1, 2, 50, 700, 1500])
def test_notice_check_fails_when_the_tail_is_truncated(cut: int) -> None:
    problem = notice_prefix_problem(_original_bytes()[:-cut])
    assert problem is not None and "too short" in problem


def test_notice_check_fails_when_the_papers_section_is_deleted() -> None:
    start = NOTICE_ORIGINAL_TEXT.index("------------------------------------------------------------------------\nPapers")
    end = NOTICE_ORIGINAL_TEXT.index("------------------------------------------------------------------------\nDemonstration guideline")
    assert notice_prefix_problem((NOTICE_ORIGINAL_TEXT[:start] + NOTICE_ORIGINAL_TEXT[end:]).encode("utf-8")) is not None


def test_notice_check_fails_when_the_demonstration_section_is_deleted() -> None:
    end = NOTICE_ORIGINAL_TEXT.index("------------------------------------------------------------------------\nDemonstration guideline")
    problem = notice_prefix_problem((NOTICE_ORIGINAL_TEXT[:end] + "\nDataset: Other\n" * 150).encode("utf-8"))
    assert problem is not None


@pytest.mark.parametrize(
    "marker",
    [
        "Dataset: DICES-350",
        "This project uses",
        "Papers",
        "Wang, D., Díaz",
        "Demonstration guideline",
        "data/demo_guideline/demo_safety_guideline_v1.md is fictional",
    ],
)
def test_notice_check_fails_when_text_is_inserted_before_a_marker(marker: str) -> None:
    assert NOTICE_ORIGINAL_TEXT.count(marker) == 1
    mutated = NOTICE_ORIGINAL_TEXT.replace(marker, "Inserted credit line\n" + marker)
    assert notice_prefix_problem(mutated.encode("utf-8")) is not None


def test_notice_check_fails_when_text_is_inserted_in_the_middle() -> None:
    middle = len(NOTICE_ORIGINAL_TEXT) // 2
    mutated = NOTICE_ORIGINAL_TEXT[:middle] + "X" + NOTICE_ORIGINAL_TEXT[middle:]
    assert notice_prefix_problem(mutated.encode("utf-8")) is not None


def test_notice_check_fails_when_text_is_inserted_before_the_last_original_byte() -> None:
    data = _original_bytes()
    assert notice_prefix_problem(data[:-1] + b"extra" + data[-1:]) is not None


def test_notice_check_fails_when_the_whole_content_is_replaced() -> None:
    assert notice_prefix_problem(b"Completely different NOTICE.\n" * 200) is not None
    assert notice_prefix_problem(b"") is not None


def test_notice_check_fails_on_crlf_line_endings() -> None:
    assert notice_prefix_problem(NOTICE_ORIGINAL_TEXT.replace("\n", "\r\n").encode("utf-8")) is not None


@pytest.mark.parametrize("leading_newline", [True, False])
def test_notice_check_accepts_new_sections_appended_after_the_original(leading_newline: bool) -> None:
    prefix = "\n" if leading_newline else ""
    appended = (
        prefix
        + "------------------------------------------------------------------------\n"
        + "Dataset: Other\n"
        + "------------------------------------------------------------------------\n\n"
        + "This project uses another dataset.\n\n"
        + "Study methods\n"
        + "This project follows the method described in a study paper.\n"
    )
    assert notice_prefix_problem((NOTICE_ORIGINAL_TEXT + appended).encode("utf-8")) is None


def test_notice_check_message_tells_how_to_add_credits() -> None:
    problem = notice_prefix_problem(b"x" * NOTICE_ORIGINAL_BYTE_LENGTH)
    assert problem is not None
    assert NOTICE_ORIGINAL_SHA256 in problem and sha256_of_bytes(b"x" * NOTICE_ORIGINAL_BYTE_LENGTH) in problem
    assert "appended at the END" in problem
