"""Task 6.2: current decision, history and ties. Only the stored recorded_at decides."""

from __future__ import annotations

import shutil
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.app.decision_file import current_decision, scan_decisions, sha256_of_bytes, summarise
from annotation_autopsy.app.decision_summary import AmbiguousDecision, CurrentDecision, DecisionRecord
from annotation_autopsy.app.vm_decision import build_human_decision_panel
from annotation_autopsy.report.sample_dossiers import sample
from annotation_autopsy.report.sample_fixtures import dossier_bytes
from tests.support.decision_tools import place, set_mtime
from tests.support.vm_tools import CAT


def summary_for(folder: Path, sample_id: str):
    return summarise(scan_decisions(folder, sample(sample_id)["dossier_id"], sha256_of_bytes(dossier_bytes(sample_id))))


def test_current_is_the_latest_recorded_at_whatever_the_file_name_order(tmp_path: Path) -> None:
    placed = place(tmp_path, "D02", "D11")
    # rename so that the older decision sorts last by name; the stored time still decides
    shutil.move(placed["D11"], tmp_path / "zzz-last.decision.json")
    summary = summary_for(tmp_path, "S01")
    assert summary.current.record.decision_id == "DEMO-DECISION-002"


def test_file_modification_time_is_ignored(tmp_path: Path) -> None:  # D14 with D02
    placed = place(tmp_path, "D02", "D14")
    set_mtime(placed["D14"], 1_000_000)  # D14 looks oldest on disk
    set_mtime(placed["D02"], 2_000_000_000)
    assert summary_for(tmp_path, "S01").current.record.decision_id == "DEMO-DECISION-014"
    set_mtime(placed["D14"], 2_000_000_000)
    set_mtime(placed["D02"], 1_000_000)
    assert summary_for(tmp_path, "S01").current.record.decision_id == "DEMO-DECISION-014"


def test_creation_time_and_folder_order_are_ignored(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    place(first, "D14", "D02", "D11")  # written newest first
    place(second, "D11", "D02", "D14")  # written oldest first
    assert summary_for(first, "S01") == summary_for(second, "S01")


def test_older_matching_files_are_history_newest_first(tmp_path: Path) -> None:  # D11 under D02
    place(tmp_path, "D02", "D11", "D14")
    summary = summary_for(tmp_path, "S01")
    assert summary.current.record.decision_id == "DEMO-DECISION-014"
    assert [r.decision_id for r in summary.history] == ["DEMO-DECISION-002", "DEMO-DECISION-011"]


def test_tie_with_the_same_decision_is_current_and_lists_all_tied_files(tmp_path: Path) -> None:  # D13 with D03
    place(tmp_path, "D03", "D13")
    summary = summary_for(tmp_path, "S02")
    assert summary.state == "current" and summary.current.record.decision == "need_more_information"
    assert sorted(r.decision_id for r in summary.current.tied) == ["DEMO-DECISION-003", "DEMO-DECISION-013"]


def test_tie_with_different_decisions_is_ambiguous_and_chooses_none(tmp_path: Path) -> None:  # D12 with D03
    place(tmp_path, "D03", "D12")
    summary = summary_for(tmp_path, "S02")
    assert summary.state == "ambiguous" and summary.current is None
    assert sorted(r.decision_id for r in summary.ambiguous.tied) == ["DEMO-DECISION-003", "DEMO-DECISION-012"]


def test_a_later_file_resolves_an_ambiguity(tmp_path: Path) -> None:
    place(tmp_path, "D03", "D12")
    later = DecisionRecord("DEMO-DECISION-099", "x", "uphold_reviewer_decision", "2026-01-18T09:00:00Z", "qa_lead", None)
    matching = [*scan_decisions(tmp_path, sample("S02")["dossier_id"], sha256_of_bytes(dossier_bytes("S02"))).matching, later]
    state, history = current_decision(matching)
    assert isinstance(state, CurrentDecision) and state.record.decision_id == "DEMO-DECISION-099" and len(history) == 2


def test_no_matching_file_gives_no_decision(tmp_path: Path) -> None:
    assert summary_for(tmp_path, "S01").state == "none"


def test_nonmatching_file_never_changes_the_current_decision(tmp_path: Path) -> None:  # D15
    place(tmp_path, "D15M")
    alone = summary_for(tmp_path, "S05")
    place(tmp_path, "D15", "D05")
    together = summary_for(tmp_path, "S05")
    assert alone.current == together.current and together.history == ()
    assert sorted(n.decision_id for n in together.not_applying) == ["DEMO-DECISION-005", "DEMO-DECISION-015"]


def test_scan_result_feeds_the_view_model_decision_panel(tmp_path: Path) -> None:
    place(tmp_path, "D02", "D11", "D07", "D08")
    panel = build_human_decision_panel(summary_for(tmp_path, "S01"), CAT)
    assert panel.state == "current" and panel.current.decision.value == "Overturn the reviewer's decision"
    assert [e.decision_id for e in panel.history] == ["DEMO-DECISION-011"]
    assert [i.file_name for i in panel.invalid] == ["DEMO-DECISION-008.decision.json"]


RECORDS = st.lists(
    st.builds(
        DecisionRecord,
        decision_id=st.from_regex(r"D[0-9]{3}", fullmatch=True),
        file_name=st.just("f"),
        decision=st.sampled_from(["uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review"]),
        recorded_at=st.sampled_from(["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z"]),
        decided_by_role=st.just("qa_lead"),
        rationale=st.none(),
    ),
    max_size=8,
    unique_by=lambda r: r.decision_id,
)


@given(records=RECORDS, order=st.randoms(use_true_random=False))
def test_property_current_is_independent_of_input_order(records: list[DecisionRecord], order) -> None:
    shuffled = list(records)
    order.shuffle(shuffled)
    first, second = current_decision(records), current_decision(shuffled)
    assert first == second
    state, history = first
    if records:
        latest = max(r.recorded_at for r in records)
        assert all(r.recorded_at < latest for r in history)
        tied = [r for r in records if r.recorded_at == latest]
        assert isinstance(state, AmbiguousDecision) == (len({r.decision for r in tied}) > 1)
    else:
        assert state is None and history == ()
