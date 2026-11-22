"""Check status function (tasks 7.1 and 7.2)."""

from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.checks.base import (
    is_study_summary_value,
    resolve_figures,
    status_for,
)
from annotation_autopsy.ingest.study.docs import AuthorFigure, DatasetRecord
from tests.fixtures import study_synthetic as fx

FIG = "synthetic-f1"
CHECK = "synthetic.check"


def _figure(value: float, source: str = "src-a", status: str = "checked") -> dict[str, Any]:
    return {
        "figure_id": FIG,
        "value": value,
        "unit": "rows",
        "version": "v1",
        "author_source": source,
        "definition_status": status,
    }


def _uncertainty(ack: dict[str, str] | None, item: str = FIG) -> dict[str, Any]:
    return {"id": "u1", "item": item, "text": "synthetic-text", "acknowledged": ack}


def _record(figures: list[dict[str, Any]], ack: dict[str, str] | None = None) -> DatasetRecord:
    return fx.dataset_record(author_figures=figures, uncertainties=[_uncertainty(ack)])


def _run(record: DatasetRecord, observed: Any) -> list[str]:
    return list(status_for(resolve_figures(record, FIG), observed, record, CHECK))


def test_no_figure_is_not_verifiable() -> None:
    record = _record([])
    assert resolve_figures(record, FIG) == []
    assert _run(record, 5) == ["not_verifiable"]


def test_definition_unchecked_is_never_fail() -> None:
    record = _record([_figure(10, status="definition_unchecked")])
    assert _run(record, 999) == ["not_verifiable"]


def test_equal_passes() -> None:
    assert _run(_record([_figure(10)]), 10) == ["pass"]
    assert _run(_record([_figure(10)]), 10.0) == ["pass"]


def test_acknowledged_difference_is_reported_difference() -> None:
    record = _record([_figure(10)], ack={"on": "2025-01-01", "by": "owner"})
    assert _run(record, 11) == ["reported_difference"]


def test_unacknowledged_difference_fails() -> None:
    assert _run(_record([_figure(10)]), 11) == ["fail"]


def test_non_numeric_and_bool_observed_do_not_equal() -> None:
    record = _record([_figure(1)])
    assert _run(record, True) == ["fail"]
    assert _run(record, "1") == ["fail"]


def test_two_author_values_give_two_results() -> None:
    record = _record([_figure(10, "src-a"), _figure(12, "src-b")])
    assert _run(record, 10) == ["pass", "fail"]


def test_summary_value_strings_per_check() -> None:
    allowed = {"c1": frozenset({"ok"})}
    assert is_study_summary_value("ok", "c1", allowed)
    assert not is_study_summary_value("ok", "c2", allowed)
    assert not is_study_summary_value("worker-17", "c1", allowed)
    assert is_study_summary_value({"a.b-1": [1, 2.5]}, "c1", allowed)
    assert not is_study_summary_value({"bad key": 1}, "c1", allowed)
    assert not is_study_summary_value(list(range(9)), "c1", allowed)


# --- Property 14 -------------------------------------------------------------

_values = st.integers(min_value=-1000, max_value=1000)
_figure_spec = st.tuples(_values, st.sampled_from(["checked", "definition_unchecked"]))
_ack = st.one_of(st.none(), st.just({"on": "2025-01-01", "by": "owner"}))


def _expected(value: int, status: str, observed: int, acknowledged: bool) -> str:
    if status == "definition_unchecked":
        return "not_verifiable"
    if observed == value:
        return "pass"
    return "reported_difference" if acknowledged else "fail"


@settings(max_examples=100, deadline=None)
@given(specs=st.lists(_figure_spec, max_size=3), observed=_values, ack=_ack)
def test_property_14_status_function(specs: list[tuple[int, str]], observed: int, ack: dict[str, str] | None) -> None:
    """**Validates: Requirements 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.19**"""
    figures = [_figure(v, f"src-{i}", s) for i, (v, s) in enumerate(specs)]
    record = _record(figures, ack=ack)
    found = resolve_figures(record, FIG)
    assert all(isinstance(f, AuthorFigure) for f in found)
    result = list(status_for(found, observed, record, CHECK))
    if not specs:
        assert result == ["not_verifiable"]
    else:
        assert result == [_expected(v, s, observed, ack is not None) for v, s in specs]
