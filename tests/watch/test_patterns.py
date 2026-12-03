"""Stage 6 task 4: pattern flags (synthetic rows only)."""

from __future__ import annotations

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch.formats import METRIC_ALLOWLIST
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.input import PredictionRow
from annotation_autopsy.watch.patterns import build_pattern_flags
from tests.fixtures.watch_pattern_rows import SECRET_REASON, rows

REFS = References(Salt("made-up-test-salt-pppppppppppppppppppppppppppp"), "v1")


def result():  # noqa: ANN201
    return build_pattern_flags(rows(), REFS, "rules-v1")


def dumped() -> str:
    r = result()
    return json.dumps([a.model_dump() for a in r.annotator_reports] + [r.simulation_coverage.model_dump()])


def test_each_firing_row_creates_one_flag() -> None:
    reports = result().annotator_reports
    assert sum(len(a.flags) for a in reports) == 4
    assert all(f.outcome_status == "awaiting_human_outcome" for a in reports for f in a.flags)
    assert len({f.flag_ref for a in reports for f in a.flags}) == 4


def test_nonfiring_and_insufficient_states_stay_distinct() -> None:
    r = result()
    flagged = {a.annotator_ref for a in r.annotator_reports}
    assert REFS.person("synworker003") not in flagged and REFS.person("synworker004") not in flagged
    fig = r.simulation_coverage.figures
    assert fig["unavailable_rows"] == 2 and fig["W2.unavailable_rows"] == 1 and fig["T3.unavailable_rows"] == 1
    assert fig["firing_rows"] == 4 and fig["prediction_rows"] == 7


def test_pattern_metrics_follow_allowlist() -> None:
    for a in result().annotator_reports:
        for f in a.flags:
            assert set(f.evidence_metrics) <= set(METRIC_ALLOWLIST[f.signal_code])
            assert all(not isinstance(v, bool) for v in f.evidence_metrics.values())


def test_reason_and_frame_text_never_enter_output() -> None:
    text = dumped()
    assert SECRET_REASON not in text and "frame" not in text and "never" not in text and "flagged" not in text


def test_source_ids_never_enter_output() -> None:
    assert "synworker" not in dumped()


def test_order_follows_first_flag_row_and_signal_code() -> None:
    reports = result().annotator_reports
    assert [a.annotator_ref for a in reports] == [REFS.person("synworker002"), REFS.person("synworker001")]
    assert [f.signal_code for f in reports[0].flags] == ["T1", "W2"]
    assert [f.signal_code for f in reports[1].flags] == ["A1", "L2"]


def test_order_does_not_depend_on_the_salt() -> None:
    other = build_pattern_flags(rows(), References(Salt("made-up-test-salt-qqqqqqqqqqqqqqqqqqqqqqqqqqqq"), "v1"), "rules-v1")
    shape = lambda res: [[(f.signal_code, f.evidence_metrics) for f in a.flags] for a in res.annotator_reports]  # noqa: E731
    assert shape(other) == shape(result())


@settings(max_examples=60, deadline=None)
@given(statuses=st.lists(st.sampled_from(["fires", "does_not_fire", "insufficient_data", "unavailable"]), min_size=1, max_size=14))
def test_property_missing_signals_never_become_no_flag(statuses: list[str]) -> None:
    codes = ["A1", "A2", "A3", "A4", "L1", "L2", "L3", "T1", "T2", "T3", "T4", "T5", "W1", "W2"]
    data = [PredictionRow(i + 2, "synworker001", codes[i], s, {"records": 5}) for i, s in enumerate(statuses)]
    r = build_pattern_flags(data, REFS, "rules-v1")
    missing = sum(s in ("insufficient_data", "unavailable") for s in statuses)
    assert r.simulation_coverage.figures["unavailable_rows"] == missing
    flags = [f for a in r.annotator_reports for f in a.flags]
    assert len(flags) == statuses.count("fires")  # a missing signal never becomes a flag or a no-flag conclusion
