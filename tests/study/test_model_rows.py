"""Property 12: Model rows are never workers (task 6.16)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, StudyMapping
from annotation_autopsy.ingest.study.tables import read_shared_table, read_table
from tests.support.study_loader_env import RATINGS, FileSpec, build_env, toy_files, toy_mapping
from tests.support.study_mapping import make_column

TOKEN = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=4, max_size=8)


def _models(model_ids: list[str], annotators: list[str], comments: list[str]) -> str:
    lines = ["model,item,score,annotator,c_task,c_resp"]
    for i, (m, a, c) in enumerate(zip(model_ids, annotators, comments, strict=True)):
        lines.append(f"{m},t{i},3,{a},{c}-task,{c}-resp")
    return "\n".join(lines) + "\n"


@settings(max_examples=20, deadline=None)
@given(
    models=st.lists(TOKEN.map(lambda t: "MODEL" + t), min_size=1, max_size=4),
    comments=st.lists(TOKEN.map(lambda t: "MTXT" + t), min_size=4, max_size=4),
    annotator=st.sampled_from(["w01", "007", " 007 ", "unknown"]),
)
def test_model_rows_are_never_workers(models: list[str], comments: list[str], annotator: str) -> None:
    """**Validates: Requirements 8.1, 8.2, 8.3, 8.5, 21.4, 21.5, 21.6, 21.8**"""
    comments = comments[: len(models)] + ["x"] * (len(models) - len(comments))
    text = _models(models, [annotator] * len(models), comments[: len(models)])
    files = [toy_files()[0], FileSpec("data/models.csv", "model_evaluation", text)]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        env = build_env(root, files=files)
        summary = env.load(attributes_path=root / "attrs" / "toy_attributes.csv")
        out = summary.output_dir
        columns, rows = read_shared_table(out / "shared_table.csv")
        human_lines = RATINGS.count("\n") - 1
        assert len(rows) == human_lines
        worker_index, reason_index = columns.index("worker_id"), columns.index("reason")
        workers = {r[worker_index] for r in rows}
        assert not workers & set(models)
        shared_text = (out / "shared_table.csv").read_text(encoding="utf-8")
        research_text = (root / "attrs" / "toy_attributes.csv").read_text(encoding="utf-8")
        for model_id in models:
            assert model_id not in shared_text and model_id not in research_text
        for comment in comments[: len(models)]:
            assert comment not in shared_text and comment not in research_text
            assert all(r[reason_index] is None or comment not in r[reason_index] for r in rows)
        eval_columns, eval_rows = read_table(out / "model_evaluation.csv")
        assert "worker_id" not in eval_columns and "corresponding_annotator_ref" in eval_columns
        assert [r[eval_columns.index("model_id")] for r in eval_rows] == models
        expl_columns, expl_rows = read_table(out / "model_explanation.csv")
        assert len(expl_rows) == 2 * len(models)
        assert {r[expl_columns.index("tied_to")] for r in expl_rows} == {"task", "response"}
        assert {r[expl_columns.index("response_ref")] for r in expl_rows} == {None, "a"}


def test_model_group_with_shared_target_is_refused(tmp_path: Path) -> None:
    columns = [*toy_mapping().groups["model_evaluation"].columns, make_column("extra", target="shared.label_value")]
    mapping = StudyMapping("toy", {**toy_mapping().groups, "model_evaluation": GroupMapping("model_evaluation", tuple(columns))}, {})
    files = toy_files()
    files[1] = FileSpec(files[1].path, files[1].group, files[1].text.replace("c_resp\n", "c_resp,extra\n").replace(",resp note\n", ",resp note,x\n").replace("task note 2,\n", "task note 2,,x\n"))
    env = build_env(tmp_path, mapping=mapping, files=files)
    with pytest.raises(LoadError, match="model evaluation group"):
        env.load()


def test_explanation_target_without_known_tie_is_refused(tmp_path: Path) -> None:
    bad = [make_column("c_task", field_class="linked", target="model_expl.comment")]
    mapping = StudyMapping("toy", {"main": toy_mapping().groups["main"], "model_evaluation": GroupMapping("model_evaluation", tuple(bad))}, {})
    files = [toy_files()[0], FileSpec("data/models.csv", "model_evaluation", "c_task\nhello\n")]
    with pytest.raises(LoadError, match="tie is known"):
        build_env(tmp_path, mapping=mapping, files=files).load()


def test_no_source_reads_annotator_reference_as_worker() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy"
    offenders = [str(p) for p in root.rglob("*.py") if "corresponding_annotator" in p.read_text(encoding="utf-8")]
    assert offenders == []
