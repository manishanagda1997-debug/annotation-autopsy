"""Property 31: Human reasons and explanations stay apart (task 6.17)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.docs import SamplingPlan
from annotation_autopsy.ingest.study.model_input import ModelInputError, build_model_input
from annotation_autopsy.ingest.study.sampling import Table, build_task_records
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures.study_synthetic import sampling_plan_data
from tests.support.study_loader_env import FileSpec, build_env, toy_files

TOKEN = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=3, max_size=8)
REASON = st.one_of(st.just("NA"), st.just(""), st.just("   "), TOKEN.map(lambda t: "HREASON" + t))


def _plan() -> SamplingPlan:
    base = sampling_plan_data(dataset_id="toy")
    base["task_sample"] = {**base["task_sample"], "strata_fields": []}
    return SamplingPlan.model_validate(base)


def _ratings(reasons: list[str]) -> str:
    lines = ["rater,item,kind,answer,label,why,secs,gender,severity,author,meta"]
    for i, reason in enumerate(reasons):
        lines.append(f'w{i},t{i // 2},qa,a,yes,"{reason}",1,F,D,x,m')
    return "\n".join(lines) + "\n"


def _human(reason: str) -> bool:
    return reason not in ("NA", "") and reason.strip() != ""


@settings(max_examples=25, deadline=None)
@given(reasons=st.lists(REASON, min_size=1, max_size=6), comment=TOKEN.map(lambda t: "MEXPL" + t))
def test_human_reasons_and_model_explanations_stay_apart(reasons: list[str], comment: str) -> None:
    """**Validates: Requirements 21.1, 21.2, 21.7, 21.8**"""
    models = f"model,item,score,annotator,c_task,c_resp\nm1,t0,1,w0,{comment}-t,{comment}-r\n"
    files = [FileSpec("data/ratings.csv", "main", _ratings(reasons)), FileSpec("data/models.csv", "model_evaluation", models)]
    with tempfile.TemporaryDirectory() as folder:
        out = build_env(Path(folder), files=files).load().output_dir
        columns, rows = read_table(out / "shared_table.csv")
        reason_i, task_i = columns.index("reason"), columns.index("task_id")
        stored = [r[reason_i] for r in rows]
        assert stored == [None if r == "NA" else r for r in reasons]
        assert not any(comment in (cell or "") for r in rows for cell in r)
        shared = Table(columns, tuple(rows))
        flags = {t.task_id: t.has_human_reason for t in build_task_records(shared, {}, _plan())}
        for task in {r[task_i] for r in rows}:
            expected = any(_human(reasons[i]) for i in range(len(reasons)) if f"t{i // 2}" == task)
            assert flags[str(task)] == expected
        _, expl = read_table(out / "model_explanation.csv")
        assert {r[7] for r in expl} == {f"{comment}-t", f"{comment}-r"}


def test_model_input_builder_cannot_receive_a_reason_or_explanation() -> None:
    row = {"task_info": "t", "response_a": "a", "response_b": "b", "reason": "HREASON", "explanation_text": "MEXPL"}
    fields = ("task_info", "response_a", "response_b")
    built = build_model_input(fields, [row])
    assert dict(built[0]) == {"task_info": "t", "response_a": "a", "response_b": "b"}
    try:
        build_model_input(fields, [{"task_info": "t"}])
    except ModelInputError:
        pass
    else:  # pragma: no cover
        raise AssertionError("a missing field must fail")
