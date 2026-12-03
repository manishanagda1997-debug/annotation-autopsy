"""Stage 6 task 4: aggregate-only coverage (synthetic results only)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.watch.coverage import CoverageError, build_coverage, disclosure_review_problems
from annotation_autopsy.watch.input import read_stage5_inputs
from annotation_autopsy.watch.messages import FIRING_RATE_NOTE, STAGE5_LIMITS
from tests.fixtures.watch_aggregate_results import AGGREGATE, review_for, write_stage5


def built(tmp_path: Path):  # noqa: ANN201
    root = write_stage5(tmp_path)
    return build_coverage(read_stage5_inputs(root), review_for(root))


def test_real_coverage_has_no_person_ref(tmp_path: Path) -> None:
    records = built(tmp_path)
    text = json.dumps([r.model_dump() for r in records])
    assert "annotator_ref" not in text and "synworker" not in text
    assert all(r.individual_status == "unavailable" for r in records)


def test_privacyalign_has_no_individual_record(tmp_path: Path) -> None:
    pa = [r for r in built(tmp_path) if r.dataset_code == "privacyalign"]
    assert len(pa) == 1 and pa[0].reason_code == "no_worker_ids" and pa[0].figures == {}


def test_coverage_figures_match_committed_stage5_sources(tmp_path: Path) -> None:
    dices = [r for r in built(tmp_path) if r.dataset_code == "dices350"]
    source = AGGREGATE["evaluation"]["counts"]["retained_10"]["L1"]
    assert len(dices) == 1 and dices[0].cohort_code == "retained_10" and dices[0].reason_code == "aggregate_only"
    fig = dices[0].figures
    assert fig["retained_10.L1.eligible_workers"] == source["eligible_workers"]
    assert fig["retained_10.L1.firing_count"] == source["firing_rate"]["count"]
    assert fig["retained_10.L1.firing_of"] == source["firing_rate"]["of"]
    assert [fig["retained_10.L1.wilson95_low"], fig["retained_10.L1.wilson95_high"]] == source["firing_rate"]["wilson95"]
    assert dices[0].applicable_pattern_codes == ["L1"]


def test_aggregate_only_adds_no_individual_record_or_breakdown(tmp_path: Path) -> None:
    records = built(tmp_path)
    keys = {k for r in records for k in r.figures}
    assert not any("group" in k or "breakdown" in k for k in keys)
    assert keys <= {f"retained_10.L1.{k}" for k in ("eligible_workers", "insufficient_data", "unavailable", "firing_count",
                                                    "firing_of", "wilson95_low", "wilson95_high")}


def test_disclosure_boundary_review_reopens_after_source_level_or_frequency_change(tmp_path: Path) -> None:
    root = write_stage5(tmp_path)
    review = review_for(root)
    inputs = read_stage5_inputs(root)
    assert disclosure_review_problems(inputs, review) == []
    changed = {**review, "files": {**review["files"], "results/pattern_analysis/real_dices350_evaluation.json": "0" * 64}}
    with pytest.raises(CoverageError, match="disclosure-boundary review"):
        build_coverage(inputs, changed)
    with pytest.raises(CoverageError):
        build_coverage(inputs)  # the committed review does not match synthetic sources


def test_firing_rate_is_not_detection_or_false_flag_rate() -> None:
    assert "neither detection rates nor false-flag rates" in FIRING_RATE_NOTE and FIRING_RATE_NOTE in STAGE5_LIMITS
