"""Counts, Wilson intervals and the block report (pattern-analysis Requirement 5; task 5.9)."""
from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.patterns.detectors import DOES_NOT_FIRE, FIRES, INSUFFICIENT, UNAVAILABLE, DetectorResult
from annotation_autopsy.patterns.evaluate import block_report, count, read_blocks, real_counts, wilson
from tests.support.study_sim import plan

# The committed freeze and evaluation files of the project. These development-time tests start from the state
# before the freeze, so the copied folder leaves them out.
FROZEN_STATE = ("freeze_record.json", "evaluation_record.jsonl", "predictions_evaluation.csv")


@pytest.mark.parametrize(("hits", "total", "expected"), [(0, 52, (0.0, 0.0688)), (6, 6, (0.6097, 1.0)), (5, 10, (0.2366, 0.7634)), (2, 9, (0.0632, 0.5474))])
def test_wilson_interval(hits: int, total: int, expected: tuple[float, float]) -> None:
    assert wilson(hits, total) == expected


def test_wilson_with_no_workers_is_none_and_counts_carry_their_denominator() -> None:
    assert wilson(0, 0) is None
    assert count(3, 8) == {"count": 3, "of": 8, "wilson95": list(wilson(3, 8))}


def _r(worker: str, definition: str, status: str) -> DetectorResult:
    return DetectorResult(worker, definition, status, {})


def test_block_report_counts_each_block_apart_with_its_denominator() -> None:
    blocks = {"w1": "T1", "w2": "T1", "w3": "C2", "w4": "H8", "w5": "K1"}
    results = [_r("w1", "T1", FIRES), _r("w2", "T1", FIRES), _r("w3", "T1", DOES_NOT_FIRE), _r("w4", "T1", FIRES), _r("w5", "T1", FIRES)]
    report = block_report(results, blocks, plan().common.signals)["T1"]
    assert report["own_pattern"]["T1"]["count"] == 2 and report["own_pattern"]["T1"]["of"] == 2
    assert report["controls"]["C2"] == {"count": 0, "of": 1, "wilson95": list(wilson(0, 1)), "intended": False}
    assert report["hard_cases"]["H8"]["count"] == 1 and report["hard_cases"]["H8"]["intended"]
    assert report["combinations"]["K1"]["intended"]
    assert "overall" not in str(report) and "accuracy" not in str(report)


def test_real_counts_keep_insufficient_and_unavailable_out_of_the_rate_and_cohorts_apart() -> None:
    results = [_r("a", "L1", FIRES), _r("b", "L1", DOES_NOT_FIRE), _r("c", "L1", INSUFFICIENT), _r("d", "L1", UNAVAILABLE), _r("e", "L1", FIRES)]
    out = real_counts(results, {"a": "retained_104", "b": "retained_104", "c": "retained_104", "d": "retained_104", "e": "removed_19"})
    retained = out["retained_104"]["L1"]
    assert retained["eligible_workers"] == 2 and retained["insufficient_data"] == 1 and retained["unavailable"] == 1
    assert retained["firing_rate"]["count"] == 1 and retained["firing_rate"]["of"] == 2
    assert out["removed_19"]["L1"]["firing_rate"]["count"] == 1
    assert set(real_counts(results)) == {"all"}


def test_the_ground_truth_is_read_for_the_development_group_only(tmp_path: Path) -> None:
    folder = tmp_path / "evaluation"
    folder.mkdir()
    with pytest.raises(ValueError, match="Development_Group"):
        read_blocks(folder)


def test_the_simulated_development_report_from_the_script(tmp_path: Path) -> None:
    import json
    import shutil

    import detect_patterns
    from annotation_autopsy.simulation.generate import generate_group, write_group
    from tests.support.study_sim import ROOT

    shutil.copytree(ROOT / "data/simulated/plans", tmp_path / "data/simulated/plans")
    shutil.copytree(ROOT / "data/pattern_analysis", tmp_path / "data/pattern_analysis", ignore=shutil.ignore_patterns("t3_reference_*", *FROZEN_STATE))
    write_group(plan(), generate_group(plan(), "development", per_block=1), tmp_path)
    assert detect_patterns.main(["--simulated", "development", "--root", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "results/pattern_analysis/simulated_development.json").read_text(encoding="utf-8"))
    assert "not real-world detection rates" in report["note"]
    assert report["detectors"]["T3"]["own_pattern"]["T3"]["count"] == 1 and report["detectors"]["T3"]["hard_cases"]["H1"]["count"] == 1
    assert all(v["count"] == 0 for d in report["detectors"].values() for v in d["controls"].values())
    assert "SIM-D-" not in json.dumps(report)
