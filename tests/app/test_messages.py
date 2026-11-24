"""Tasks 3.1 and 3.2: the message catalogue."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import CATALOGUE, DEVELOPMENT, ENTRIES, PENDING_SOURCE, BlockedMessageError, Catalogue, Entry, MessageError
from annotation_autopsy.report.dossier_format import REASON_CODES
from tests.support import expected_copy as copy

REPO = Path(__file__).resolve().parents[2]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


PRODUCT = normalise((REPO / ".kiro" / "steering" / "product.md").read_text(encoding="utf-8"))
DESIGN = (REPO / ".kiro" / "specs" / "investigation-app" / "design.md").read_text(encoding="utf-8")


def approved_from(source: str) -> list[Entry]:
    return [e for e in ENTRIES if e.status == "approved" and e.source == source]


# ---------------------------------------------------------------- steering sentences


@pytest.mark.parametrize("entry", approved_from("product.md"), ids=lambda e: e.key)
def test_steering_sentences_equal_product_md_word_for_word(entry: Entry) -> None:
    assert normalise(entry.text) in PRODUCT, entry.key


def test_qc_sidecar_missing_sentence_exact() -> None:
    assert CATALOGUE.render("qc_sidecar_missing") == copy.PRODUCT_SPOT_CHECKS["qc_sidecar_missing"]


def test_timing_data_unavailable_sentence_exact() -> None:
    assert CATALOGUE.render("timing_data_unavailable") == copy.PRODUCT_SPOT_CHECKS["timing_data_unavailable"]


def _design_56_rows() -> dict[str, str]:
    section = DESIGN.split("### 5.6", 1)[1].split("### 5.7", 1)[0]
    rows: dict[str, str] = {}
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        wording = cells[3]
        if wording.startswith('"') and wording.endswith('"'):
            rows[cells[0].strip("`")] = wording[1:-1]
    return rows


def test_each_approved_reason_code_sentence_equals_design_5_6() -> None:
    rows = _design_56_rows()
    assert len(rows) == 15
    for code, wording in rows.items():
        assert CATALOGUE.entry(code).text == wording, code


def test_every_reason_code_has_an_entry() -> None:
    for code in (*REASON_CODES, "decision_value_unmapped", "timing_elapsed_notice"):
        entry = CATALOGUE.entry(code)
        assert entry.status == "approved" and entry.text, code


# ---------------------------------------------------------------- outcomes and labels


def test_outcome_meanings_equal_product_md() -> None:
    rows = dict(re.findall(r"\| (supported|contradicted|conflicting_or_ambiguous|insufficient_evidence) \| ([^|]+?) \|", PRODUCT))
    assert set(rows) == {"supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence"}
    for label, meaning in rows.items():
        assert CATALOGUE.render(f"outcome.{label}.meaning") == meaning, label


def test_outcome_display_names_equal_design_6() -> None:
    for label, name in copy.OUTCOME_NAMES.items():
        assert CATALOGUE.render(f"outcome.{label}.name") == name
        assert name in DESIGN


def test_action_decision_and_role_labels_equal_design() -> None:
    for value, label in copy.ACTION_LABELS.items():
        assert CATALOGUE.render(f"action.{value}") == label
    for value, label in copy.DECISION_LABELS.items():
        assert CATALOGUE.render(f"decision.{value}") == label
    for value, label in copy.ROLE_LABELS.items():
        assert CATALOGUE.render(f"role.{value}") == label


def test_availability_labels_not_provided_step_names_and_headings_equal_design_6() -> None:
    for value, label in copy.AVAILABILITY_LABELS.items():
        assert CATALOGUE.render(f"availability.{value}") == label
    for value, label in copy.STEP_NAMES.items():
        assert CATALOGUE.render(f"step.{value}") == label
    for key, text in copy.FIXED.items():
        assert CATALOGUE.render(key) == text, key


def test_E1_to_E7_and_N1_to_N4_equal_design_5_9() -> None:
    for key, text in copy.MESSAGES.items():
        assert CATALOGUE.render(key) == text, key
    for key, (template, values, expected) in copy.TEMPLATES.items():
        assert CATALOGUE.entry(key).text == template, key
        assert CATALOGUE.render(key, **values) == expected, key


# ---------------------------------------------------------------- placeholders and blocked entries


def test_placeholders_are_filled_and_unfilled_placeholder_raises() -> None:
    assert "version 9.9 was not found" in CATALOGUE.render("guideline_version_not_found", version="9.9")
    with pytest.raises(MessageError, match="version"):
        CATALOGUE.render("guideline_version_not_found")
    assert CATALOGUE.entry("guideline_version_not_found").placeholders == ("version",)


def test_unknown_key_raises() -> None:
    with pytest.raises(MessageError):
        CATALOGUE.render("no.such.key")


def test_duplicate_keys_are_refused() -> None:
    entry = Entry("a", "x", "approved", "test", "nowhere")
    with pytest.raises(MessageError):
        Catalogue((entry, entry))


def test_blocked_entry_cannot_be_rendered() -> None:
    blocked = Catalogue((Entry("pending.example", "Proposed", "blocked", PENDING_SOURCE, "nowhere"),))
    with pytest.raises(BlockedMessageError):
        blocked.render("pending.example")
    assert Catalogue((Entry("pending.example", "Proposed", "blocked", PENDING_SOURCE, "nowhere"),), allow_blocked=True).render("pending.example") == "Proposed"


def test_release_catalogue_refuses_blocked_entries_and_development_mode_renders_them() -> None:
    assert "title.import" in CATALOGUE.blocked_keys()
    with pytest.raises(BlockedMessageError):
        CATALOGUE.render("title.import")
    assert DEVELOPMENT.render("title.import") == "Import"
    assert DEVELOPMENT.render("confirm.repeat", dossier_id="D-1", decision="Uphold") == "You are about to record this decision for dossier D-1: Uphold."

# ---------------------------------------------------------------- the Q20 gate (task 3.2)


def test_blocked_entries_are_exactly_the_pending_q20_entries() -> None:
    blocked = {e.key for e in ENTRIES if e.status == "blocked"}
    pending = {e.key for e in ENTRIES if e.source == PENDING_SOURCE}
    assert blocked == pending and blocked
    assert all(e.status == "approved" for e in ENTRIES if e.source != PENDING_SOURCE)
    assert set(CATALOGUE.blocked_keys()) == blocked


def test_every_entry_names_its_source_and_where_it_is_shown() -> None:
    assert all(e.source and e.shown_where and e.text for e in ENTRIES)


@pytest.mark.xfail(
    strict=True,
    reason="Q20: the proposed interface strings are blocked until the user approves them. Remove this mark when they are unblocked.",
)
def test_no_catalogue_entry_is_blocked() -> None:
    """The release-build test of requirement 14.6. It fails while any entry is blocked."""
    assert CATALOGUE.blocked_keys() == ()
