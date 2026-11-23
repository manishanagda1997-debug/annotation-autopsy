"""Per-file model identifier: Scope_Decision ``model_id`` for model-evaluation files (design C5, R8.1, R21.4).

Synthetic data only. No network.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import docs, field_mapping
from annotation_autopsy.ingest.study.docs import ScopeDecision
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, LinkedTableSpec, StudyMapping
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import (
    Env,
    FileSpec,
    build_env,
    model_columns,
    toy_columns,
    toy_files,
)

GROUP = "model_evaluation"
MODEL_FILE_A = "data/claude_run.csv"  # a misleading name: the identifier is never taken from it
MODEL_FILE_B = "data/run_b.csv"
# Same layout for every declared-identifier file: no model column.
BODY_A = "item,score,annotator,c_task,c_resp\nt1,4,w01,note a1,resp a1\nt2,2,007,note a2,resp a2\n"
BODY_B = "item,score,annotator,c_task,c_resp\nt1,5,w01,note b1,resp b1\nt2,1,007,note b2,resp b2\n"
OUTPUT_FILES = ("model_evaluation.csv", "model_explanation.csv")


def _mapping(*, with_model_column: bool) -> StudyMapping:
    columns = [c for c in model_columns() if with_model_column or c.source_column != "model"]
    return StudyMapping(
        "toy",
        {"main": GroupMapping("main", tuple(toy_columns())), GROUP: GroupMapping(GROUP, tuple(columns))},
        {"extra": LinkedTableSpec("extra", "record")},
    )


def _env(
    root: Path,
    models: dict[str, str],
    declared: dict[str, str | None],
    *,
    with_model_column: bool,
) -> Env:
    files = [toy_files(with_models=False)[0], *(FileSpec(p, GROUP, t) for p, t in models.items())]
    env = build_env(root, mapping=_mapping(with_model_column=with_model_column), files=files)
    data = env.scope.model_dump(mode="json")
    for entry in data["files"]:
        if entry["path"] in declared:
            entry["model_id"] = declared[entry["path"]]
    return replace(env, scope=ScopeDecision.model_validate(data))


def _declared_env(root: Path) -> Env:
    return _env(root, {MODEL_FILE_A: BODY_A, MODEL_FILE_B: BODY_B},
                {MODEL_FILE_A: "gpt-5.4", MODEL_FILE_B: "gpt-5.4-mini"}, with_model_column=False)


def _col(columns: tuple[str, ...] | list[str], rows: list[Any], name: str) -> list[Any]:
    return [r[list(columns).index(name)] for r in rows]


# ------------------------------------------------------------------ loading


def test_two_identical_layout_files_get_their_own_identifiers(tmp_path: Path) -> None:
    out = _declared_env(tmp_path).load(output_dir=tmp_path / "out").output_dir
    columns, rows = read_table(out / "model_evaluation.csv")
    pairs = sorted(zip(_col(columns, rows, "source_file"), _col(columns, rows, "model_id"), strict=True))
    assert pairs == [
        (MODEL_FILE_A, "gpt-5.4"), (MODEL_FILE_A, "gpt-5.4"),
        (MODEL_FILE_B, "gpt-5.4-mini"), (MODEL_FILE_B, "gpt-5.4-mini"),
    ]
    # source_file keeps the real path; the model name never replaces it
    assert set(_col(columns, rows, "source_file")) == {MODEL_FILE_A, MODEL_FILE_B}


def test_explanation_rows_carry_the_identifier_of_their_file(tmp_path: Path) -> None:
    out = _declared_env(tmp_path).load(output_dir=tmp_path / "out").output_dir
    eval_columns, eval_rows = read_table(out / "model_evaluation.csv")
    expl_columns, expl_rows = read_table(out / "model_explanation.csv")
    by_file_eval = {(f, m) for f, m in zip(_col(eval_columns, eval_rows, "source_file"),
                                           _col(eval_columns, eval_rows, "model_id"), strict=True)}
    by_file_expl = {(f, m) for f, m in zip(_col(expl_columns, expl_rows, "source_file"),
                                           _col(expl_columns, expl_rows, "model_id"), strict=True)}
    assert by_file_expl == by_file_eval == {(MODEL_FILE_A, "gpt-5.4"), (MODEL_FILE_B, "gpt-5.4-mini")}
    assert len(expl_rows) == 8  # 2 files x 2 records x 2 explanation targets


def test_existing_source_column_fixture_still_loads_with_its_column_values(tmp_path: Path) -> None:
    out = build_env(tmp_path).load(output_dir=tmp_path / "out").output_dir
    columns, rows = read_table(out / "model_evaluation.csv")
    assert _col(columns, rows, "model_id") == ["gpt-x", "gpt-x"]
    assert set(_col(columns, rows, "source_file")) == {"data/models.csv"}
    expl_columns, expl_rows = read_table(out / "model_explanation.csv")
    assert set(_col(expl_columns, expl_rows, "model_id")) == {"gpt-x"}


# ------------------------------------------------------------------ loader refusals


def _both(root: Path) -> Env:
    return _env(root, {MODEL_FILE_A: "model," + BODY_A.replace("t1,", "gpt-x,t1,", 1).replace("t2,", "gpt-x,t2,", 1)},
                {MODEL_FILE_A: "gpt-5.4"}, with_model_column=True)


def _neither(root: Path) -> Env:
    return _env(root, {MODEL_FILE_A: BODY_A}, {}, with_model_column=False)


def _one_of_two_missing(root: Path) -> Env:
    return _env(root, {MODEL_FILE_A: BODY_A, MODEL_FILE_B: BODY_B}, {MODEL_FILE_A: "gpt-5.4"}, with_model_column=False)


@pytest.mark.parametrize(
    ("build", "reason"),
    [(_both, "given twice"), (_neither, "no model identifier"), (_one_of_two_missing, "no model identifier")],
    ids=["both", "neither", "one_file_neither"],
)
@pytest.mark.parametrize("before", ["absent", "present"])
def test_refusal_names_file_and_group_and_leaves_outputs_untouched(
    tmp_path: Path, build: Any, reason: str, before: str
) -> None:
    env = build(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    saved: dict[str, bytes] = {}
    if before == "present":
        for name in OUTPUT_FILES:
            saved[name] = f"previous content of {name}\r\n\x00\xff".encode("latin-1")
            (out / name).write_bytes(saved[name])
    with pytest.raises(LoadError) as caught:
        env.load(output_dir=out)
    message = str(caught.value)
    assert MODEL_FILE_A in message or MODEL_FILE_B in message
    assert f"group {GROUP}" in message and reason in message
    for name in OUTPUT_FILES:
        if before == "absent":
            assert not (out / name).exists(), f"{name} must stay absent"
        else:
            assert (out / name).read_bytes() == saved[name], f"{name} must be byte-for-byte unchanged"
    if before == "absent":
        assert sorted(p.name for p in out.iterdir()) == []


def test_refusal_names_the_file_without_the_identifier(tmp_path: Path) -> None:
    with pytest.raises(LoadError) as caught:
        _one_of_two_missing(tmp_path).load(output_dir=tmp_path / "out")
    assert MODEL_FILE_B in str(caught.value)


# ------------------------------------------------------------------ Scope_Decision validation


def _scope_with(**file_overrides: Any) -> ScopeDecision:
    return fx.scope_decision(files=[fx.scope_file_data(path="data/f.csv", **file_overrides)])


def test_scope_file_without_model_id_still_validates() -> None:
    scope = fx.scope_decision()
    assert all(f.model_id is None for f in scope.files)
    data = fx.scope_file_data()
    assert "model_id" not in data
    assert docs.ScopeFile.model_validate(data).model_id is None


def test_model_id_on_a_collected_model_file_validates_and_is_kept_as_written() -> None:
    scope = _scope_with(group=GROUP, model_id="gpt-5.4-mini")
    assert scope.files[0].model_id == "gpt-5.4-mini"


@pytest.mark.parametrize("group", ["main", "human_ratings", "synthetic-group-1", "documentation"])
def test_model_id_on_a_collected_file_in_another_group_is_refused(group: str) -> None:
    with pytest.raises(ValidationError, match="data/f.csv"):
        _scope_with(group=group, model_id="gpt-5.4")


@pytest.mark.parametrize("group", [GROUP, "main"])
def test_model_id_on_an_excluded_file_is_refused(group: str) -> None:
    with pytest.raises(ValidationError, match="data/f.csv"):
        _scope_with(role="exclude", licence_entries=[], reason="synthetic-reason", group=group, model_id="gpt-5.4")


@pytest.mark.parametrize("value", ["", " ", "   ", "\t", " gpt-5.4", "gpt-5.4 ", " gpt-5.4 ", "gpt-5.4\n"])
def test_empty_whitespace_only_and_padded_model_ids_are_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="data/f.csv"):
        _scope_with(group=GROUP, model_id=value)


def test_group_constant_in_docs_is_the_loader_constant() -> None:
    assert docs.MODEL_EVALUATION_GROUP_ID == field_mapping.MODEL_EVALUATION_GROUP_ID == GROUP


# ------------------------------------------------------------------ a declared model_id is never ignored


def _declaring_env(root: Path, mapping: StudyMapping, files: list[FileSpec], declared: dict[str, str]) -> Env:
    env = build_env(root, mapping=mapping, files=files)
    data = env.scope.model_dump(mode="json")
    for entry in data["files"]:
        if entry["path"] in declared:
            entry["model_id"] = declared[entry["path"]]
    return replace(env, scope=ScopeDecision.model_validate(data))


def _no_model_target_group_env(root: Path) -> Env:
    columns = (fx_column("item", "linked.extra"),)
    mapping = StudyMapping(
        "toy",
        {"main": GroupMapping("main", tuple(toy_columns())), GROUP: GroupMapping(GROUP, columns)},
        {"extra": LinkedTableSpec("extra", "record")},
    )
    files = [toy_files(with_models=False)[0], FileSpec(MODEL_FILE_A, GROUP, "item\nt1\n")]
    return _declaring_env(root, mapping, files, {MODEL_FILE_A: "gpt-5.4"})


def _group_absent_env(root: Path) -> Env:
    mapping = StudyMapping("toy", {"main": GroupMapping("main", tuple(toy_columns()))}, {"extra": LinkedTableSpec("extra", "record")})
    files = [toy_files(with_models=False)[0], FileSpec(MODEL_FILE_A, GROUP, BODY_A)]
    return _declaring_env(root, mapping, files, {MODEL_FILE_A: "gpt-5.4"})


def _non_tabular_env(root: Path) -> Env:
    files = [
        toy_files(with_models=False)[0],
        FileSpec(MODEL_FILE_B, GROUP, BODY_B),
        FileSpec("data/notes.md", GROUP, "# notes\n", format="md", delimiter=None),
    ]
    return _declaring_env(root, _mapping(with_model_column=False), files, {MODEL_FILE_B: "gpt-5.4", "data/notes.md": "gpt-5.4-mini"})


def fx_column(source: str, target: str) -> Any:
    from tests.support.study_mapping import make_column

    return make_column(source, field_class="linked", target=target)


@pytest.mark.parametrize(
    ("build", "path", "fragment"),
    [
        (_no_model_target_group_env, MODEL_FILE_A, "no model_eval or model_expl target"),
        (_group_absent_env, MODEL_FILE_A, "not in the Field_Mapping"),
        (_non_tabular_env, "data/notes.md", "not read by the loader"),
    ],
    ids=["no_model_target", "group_absent", "non_tabular"],
)
@pytest.mark.parametrize("before", ["absent", "present"])
def test_declared_model_id_without_a_model_route_is_refused(
    tmp_path: Path, build: Any, path: str, fragment: str, before: str
) -> None:
    env = build(tmp_path)
    out = tmp_path / "out"
    saved: dict[str, bytes] = {}
    if before == "present":
        out.mkdir()
        for name in OUTPUT_FILES:
            saved[name] = f"previous content of {name}\r\n\x00\xff".encode("latin-1")
            (out / name).write_bytes(saved[name])
    with pytest.raises(LoadError) as caught:
        env.load(output_dir=out)
    message = str(caught.value)
    assert path in message and f"group {GROUP}" in message and fragment in message
    if before == "absent":
        assert not out.exists(), "the output directory must not be created"
    else:
        for name in OUTPUT_FILES:
            assert (out / name).read_bytes() == saved[name], f"{name} must be byte-for-byte unchanged"
        assert sorted(p.name for p in out.iterdir()) == sorted(OUTPUT_FILES)


def test_declared_model_id_on_a_valid_file_with_zero_data_records_is_not_refused(tmp_path: Path) -> None:
    header_only = "item,score,annotator,c_task,c_resp\n"
    env = _env(tmp_path, {MODEL_FILE_A: header_only}, {MODEL_FILE_A: "gpt-5.4"}, with_model_column=False)
    out = env.load(output_dir=tmp_path / "out").output_dir
    _, rows = read_table(out / "model_evaluation.csv")
    assert rows == []
