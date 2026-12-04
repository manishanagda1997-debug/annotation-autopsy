"""Task 4.4: the evidence card views."""

from __future__ import annotations

import copy

from annotation_autopsy.app.messages import CATALOGUE
from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE, minimal_valid_dossier, sha256_hex, with_changes
from tests.support.dossier_tools import make_partial, make_unavailable
from tests.support.vm_tools import all_strings, view_of

CLAUSE = ["evidence_cards", 0, "detail", "clauses", 0]


def test_cards_are_in_the_fixed_display_order() -> None:
    obj = minimal_valid_dossier()
    obj["evidence_cards"] = list(reversed(obj["evidence_cards"]))
    assert [c.card_type for c in view_of(obj).cards] == ["guideline", "peer_expert_reference", "timing_anomaly"]


def test_each_card_has_supports_and_cannot_establish_parts() -> None:
    for card in view_of(minimal_valid_dossier()).cards:
        assert card.supports_heading.value == "What this evidence supports" and card.supports
        assert card.cannot_establish_heading.value == "What it cannot establish" and card.cannot_establish


def test_unavailable_card_keeps_place_title_and_cannot_establish() -> None:
    cards = view_of(with_changes(make_unavailable(minimal_valid_dossier(), "timing_anomaly"), ["system_assessment", "provisional_outcome"], "insufficient_evidence")).cards
    timing = cards[2]
    assert timing.card_type == "timing_anomaly" and timing.unavailable and timing.title.value == "Timing anomaly analysis"
    assert timing.cannot_establish and timing.availability_label.value == "Unavailable" and timing.availability_class == "availability-unavailable"


def test_unavailable_card_shows_no_finding() -> None:
    timing = view_of(with_changes(make_unavailable(minimal_valid_dossier(), "timing_anomaly"), ["system_assessment", "provisional_outcome"], "insufficient_evidence")).cards[2]
    assert timing.findings == () and timing.summary is None and timing.detail_rows == ()


def test_partial_card_shows_findings_and_unavailable_parts_separately() -> None:
    peer = view_of(make_partial(minimal_valid_dossier(), "peer_expert_reference", "expert_reference", "expert_data_missing")).cards[1]
    assert peer.availability_label.value == "Partly available"
    assert [f.text.value for f in peer.findings] == ["Four of five other raters gave the same answer as the submission."]
    assert [p.part.value for p in peer.unavailable_parts] == ["Expert reference"]


def test_peer_agreement_reads_as_a_number_of_a_number_from_the_catalogue() -> None:
    peer = view_of(minimal_valid_dossier()).cards[1]
    values = {i.label.value: i.value for row in peer.detail_rows for i in row.items}
    agreeing = values["Agreeing with the submission"]
    assert agreeing.value == "4 of 5" and agreeing.origin == "catalogue"
    assert "4/5" not in [i.value.value for row in peer.detail_rows for i in row.items]


def test_unavailable_part_shows_catalogue_message_and_missing_inputs() -> None:
    peer = view_of(make_partial(minimal_valid_dossier(), "peer_expert_reference", "expert_reference", "expert_data_missing")).cards[1]
    part = peer.unavailable_parts[0]
    assert part.message.value == CATALOGUE.render("expert_data_missing") and part.message.origin == "catalogue"
    assert [i.value for i in part.missing_inputs] == ["fictional input"]


def test_guideline_version_message_names_the_requested_version() -> None:
    obj = make_unavailable(minimal_valid_dossier(), "guideline", "guideline_version_not_found")
    obj = with_changes(with_changes(obj, ["guideline_ref", "status"], "version_not_found"), ["guideline_ref", "requested_version"], "9.9")
    obj = with_changes(with_changes(obj, ["guideline_ref", "resolved_version"], None), ["system_assessment", "provisional_outcome"], "insufficient_evidence")
    message = view_of(obj).cards[0].unavailable_parts[0].message.value
    assert message == "Guideline evidence unavailable: version 9.9 was not found in the guideline manifest. No other version was used."


def test_clause_text_is_exact_and_unshortened() -> None:
    clause = view_of(minimal_valid_dossier()).cards[0].clauses[0]
    expected = minimal_valid_dossier()["evidence_cards"][0]["detail"]["clauses"][0]["text"]
    assert clause.text.value == expected and len(clause.text.value) > 300


def test_clause_block_shows_version_file_and_line_range() -> None:
    clause = view_of(minimal_valid_dossier()).cards[0].clauses[0]
    meta = {i.label.value: i.value.value for i in clause.meta}
    assert meta == {"Version": "1.0", "File": "data/demo_guideline/demo_safety_guideline_v1.md", "Lines": "36"}
    assert clause.role.value == "Applicable rule" and clause.clause_id.value == "2.1"


def test_clause_warning_W2_is_shown_on_that_clause() -> None:
    text = minimal_valid_dossier()["evidence_cards"][0]["detail"]["clauses"][0]["text"] + " (edited)"
    obj = with_changes(with_changes(minimal_valid_dossier(), [*CLAUSE, "text"], text), [*CLAUSE, "text_sha256"], sha256_hex(text.encode("utf-8")))
    lines = DEMO_GUIDELINE.read_text(encoding="utf-8").split("\n")
    clause = view_of(obj, guideline_lookup=lambda version: lines).cards[0].clauses[0]
    assert clause.warning is not None and clause.warning.value.startswith("Warning: the stored text differs")
    assert view_of(minimal_valid_dossier(), guideline_lookup=lambda version: lines).cards[0].clauses[0].warning is None


def test_timing_card_shows_the_defined_timing_sentence() -> None:
    obj = with_changes(make_unavailable(minimal_valid_dossier(), "timing_anomaly", "timing_data_unavailable"), ["system_assessment", "provisional_outcome"], "insufficient_evidence")
    messages = [p.message.value for p in view_of(obj).cards[2].unavailable_parts]
    assert set(messages) == {"Timing evidence unavailable: this dataset does not contain comparable duration information."}


def test_timing_card_shows_elapsed_notice_only_for_start_completion_events() -> None:
    assert view_of(minimal_valid_dossier()).cards[2].notices == ()
    obj = with_changes(minimal_valid_dossier(), ["evidence_cards", 2, "detail", "duration_basis"], "start_completion_events")
    notices = [n.value for n in view_of(obj).cards[2].notices]
    assert notices == ["Start and completion times measure elapsed time, not necessarily active working time."]


def test_timing_card_never_states_ai_use_honesty_or_intent() -> None:
    fixed_strings = [t for t in all_strings(view_of(minimal_valid_dossier()).cards[2])]
    catalogue_text = " ".join(fixed_strings).lower()
    for phrase in ("used ai", "ai use", "dishonest", "intended to"):
        assert phrase not in catalogue_text


def test_peer_card_never_shows_figures_for_a_not_relevant_benchmark() -> None:
    obj = make_unavailable(minimal_valid_dossier(), "peer_expert_reference", "peer_expert_benchmark_not_relevant")
    obj["evidence_cards"][1]["detail"] = {
        "reference_kind": "identified_benchmark",
        "benchmark": {"benchmark_id": "DEMO-BENCH-001", "name": "Fictional benchmark", "relevance_statement": "Covers another kind of task.", "relevant_to_task": False},
        "peer": None,
        "expert": None,
    }
    peer = view_of(obj).cards[1]
    labels = [i.label.value for row in peer.detail_rows for i in row.items]
    assert labels == ["Benchmark", "Relevance to this task"] and peer.findings == ()
    assert {p.message.value for p in peer.unavailable_parts} == {CATALOGUE.render("peer_expert_benchmark_not_relevant")}


def _dossier_values(value: object, found: set[str]) -> set[str]:
    if isinstance(value, dict):
        for v in value.values():
            _dossier_values(v, found)
    elif isinstance(value, list):
        for v in value:
            _dossier_values(v, found)
    elif value is not None:
        found.add(str(value))
    return found


def test_view_model_shows_no_number_or_sentence_absent_from_dossier_and_catalogue() -> None:
    import re

    from annotation_autopsy.app.display import MONTHS, format_duration
    from tests.support.vm_tools import texts

    obj = minimal_valid_dossier()
    values = _dossier_values(obj, set())
    numbers = {n for v in values for n in re.findall(r"\d+", v)}
    numbers |= {n for v in values for n in re.findall(r"\d+", format_duration(v))}  # a millisecond value shown as minutes and seconds
    words = {w for v in values for w in re.findall(r"[A-Za-z]+", v)} | {"of", "ms", "s", "min", "h", "UTC", *MONTHS}  # display formats
    for text in texts(view_of(copy.deepcopy(obj))):
        if text.origin == "catalogue":
            continue  # fixed copy, rendered from an approved or proposed entry
        if text.value in values:
            continue
        # a value composed from several dossier values, for example "5 (Yes: 4, No: 1)" or "95000 ms"
        assert set(re.findall(r"\d+", text.value)) <= numbers, text.value
        assert set(re.findall(r"[A-Za-z]+", text.value)) <= words, text.value