# One point cannot be tested here. The PrivacyAlign test items are absent from Evaluation_B.
# Evaluation_B is defined in benchmark/protocol.md, outside this dataset, and the held-out set
# is outside the workspace. No test in this file can read either one, so this point is not checked.
"""Final_Comparison_Sample separation (task 13.11; R11.7, R11.11, R15.4, R15.10, R25.19).

Synthetic fixtures only. No real data, no network and no model call. The generator is run on the
synthetic group-level root of ``test_generator_scripts.py`` with a fake Git and a fixed clock.

Checks that already exist elsewhere are not repeated: ``test_privacyalign.py`` and
``test_privacyalign_synthetic.py`` show that the final items are the test items in source order, and
``test_static_scans.py`` shows that no study file names the held-out folder. The checks here are
the separation of the Final_Comparison_Sample from the stratified sampler, its content limits, the
bookkeeping role of ``has_human_reason``, the absence of a held-out or Evaluation_B reference, and
the static scan for ``annotation_autopsy.benchmark`` and ``benchmark/``.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.ingest.study import generation, sampling
from annotation_autopsy.ingest.study.docs import SamplingPlan
from annotation_autopsy.ingest.study.field_mapping import is_demographic_name
from annotation_autopsy.ingest.study.sampling import (
    FinalComparisonResult,
    SamplingPlanError,
    TaskRecord,
    TaskSampleResult,
    final_comparison_items,
    validate_plan_against_mapping,
)
from annotation_autopsy.ingest.study.tables import read_table, write_table
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import SAMPLING, build_root, run_sample
from tests.support import study_scans as scans
from tests.support.separation import Violation
from tests.support.study_mapping import make_column, make_mapping

DS = "privacyalign"
REPO_ROOT = Path(__file__).resolve().parents[2]
HELD_OUT = "autopsy" + "-heldout"  # built from two parts so this file does not name the folder
TASK_TEXT = "synthetic-task-text-"
REASON_TEXT = "synthetic-reason-text-"
FINAL_ITEM_KEYS = {"task_id", "author_split", "has_human_reason"}


# ---------------------------------------------------------------- helpers


def _sample_dir(root: Path) -> Path:
    return root / "data" / "samples" / DS / SAMPLING


def _plan_path(root: Path) -> Path:
    return root / "data" / "study_datasets" / DS / "plans" / SAMPLING / "sampling_plan.json"


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _task_number(task_id: str) -> int:
    return int(task_id[2:])


def prepared_root(root: Path, has_reason: Callable[[str], bool]) -> Path:
    """A group-level root whose Shared_Table has task text and reason text decided by ``has_reason``."""
    build_root(root, ds=DS, group_level=True)
    path = root / "data" / "processed" / DS / "shared_table.csv"
    columns, rows = read_table(path)
    task, text, reason = columns.index("task_id"), columns.index("human_response"), columns.index("reason")
    changed = []
    for row in rows:
        cells = list(row)
        cells[text] = TASK_TEXT + str(cells[task])
        cells[reason] = REASON_TEXT + str(cells[task]) if has_reason(str(cells[task])) else None
        changed.append(tuple(cells))
    write_table(path, columns, changed)
    return root


def generated(root: Path, has_reason: Callable[[str], bool]) -> tuple[dict[str, Any], dict[str, Any]]:
    prepared_root(root, has_reason)
    assert run_sample(root, ds=DS) == 0
    return _json(_sample_dir(root) / "task_sample.json"), _json(_sample_dir(root) / "final_comparison_sample.json")


def _walk(value: object) -> Iterator[tuple[str, str]]:
    """``("key", name)`` for every JSON key and ``("value", text)`` for every JSON string, at any depth."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield "key", str(key)
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)
    elif isinstance(value, str):
        yield "value", value


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t}


def _record(index: int, split: str, has_reason: bool = False) -> TaskRecord:
    return TaskRecord(f"{split[:2]}{index}", "pair", split, has_reason, True)


def _plan(size: int = 3, seed: int = 7) -> SamplingPlan:
    base = fx.sampling_plan_data()
    task_sample = {**base["task_sample"], "seed": seed, "sample_size": size, "strata_fields": [], "development_splits": ["train"]}
    return fx.sampling_plan(dataset_id=DS, task_sample=task_sample, final_comparison_sample={"enabled": True, "final_splits": ["test"]})


# ---------------------------------------------------------------- 1. own function, not the stratified sampler (R11.11)


def test_the_final_comparison_sample_is_built_by_final_comparison_items(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    draw_inputs: list[tuple[TaskRecord, ...]] = []
    final_results: list[FinalComparisonResult] = []
    real_draw, real_final = generation.draw_task_sample, generation.final_comparison_items

    def draw_spy(tasks: Any, plan: SamplingPlan) -> TaskSampleResult:
        draw_inputs.append(tuple(tasks))
        return real_draw(tasks, plan)

    def final_spy(tasks: Any, plan: SamplingPlan) -> FinalComparisonResult:
        final_results.append(real_final(tasks, plan))
        return final_results[-1]

    monkeypatch.setattr(generation, "draw_task_sample", draw_spy)
    monkeypatch.setattr(generation, "final_comparison_items", final_spy)
    sample, final = generated(tmp_path, lambda task: _task_number(task) % 2 == 0)
    assert len(final_results) == 1 and len(draw_inputs) == 1  # one call each: the stratified sampler makes the development sample only
    assert final["items"] == [
        {"task_id": t.task_id, "author_split": t.author_split, "has_human_reason": t.has_human_reason} for t in final_results[0].items
    ]
    final_ids = {i["task_id"] for i in final["items"]}
    assert final_ids == {"te0", "te1", "te2", "te3"}
    assert {t.task_id for t in draw_inputs[0]}.isdisjoint(final_ids)  # the sampler never sees a final item
    assert {t.author_split for t in draw_inputs[0]} == {"train"}
    assert {t["task_id"] for t in sample["tasks"]} <= {t.task_id for t in draw_inputs[0]}


def test_the_final_file_does_not_depend_on_the_stratified_sampler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, normal = generated(tmp_path / "normal", lambda task: _task_number(task) % 2 == 0)
    calls: list[int] = []

    def empty_draw(tasks: Any, plan: SamplingPlan) -> TaskSampleResult:
        calls.append(len(tuple(tasks)))
        return TaskSampleResult((), (), plan.task_sample.sample_size)

    monkeypatch.setattr(generation, "draw_task_sample", empty_draw)
    sample, replaced = generated(tmp_path / "replaced", lambda task: _task_number(task) % 2 == 0)
    assert calls and sample["tasks"] == []  # the replacement was used and drew nothing
    assert replaced == normal  # the Final_Comparison_Sample is the same without the stratified sampler


def test_final_comparison_items_never_calls_the_stratified_sampler_and_ignores_the_sample_size(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("draw_task_sample must not be called for the Final_Comparison_Sample")

    monkeypatch.setattr(sampling, "draw_task_sample", refuse)
    monkeypatch.setattr(generation, "draw_task_sample", refuse)
    tasks = [_record(i, "train") for i in range(8)] + [_record(i, "test") for i in range(10)]
    result = final_comparison_items(tasks, _plan(size=1))  # sample_size 1 would cap a stratified draw
    assert [t.task_id for t in result.items] == [f"te{i}" for i in range(10)]


def test_a_disabled_final_comparison_sample_gives_no_items_and_no_file(tmp_path: Path) -> None:
    assert final_comparison_items([_record(0, "test")], fx.sampling_plan(final_comparison_sample={"enabled": False, "final_splits": []})).items == ()
    build_root(tmp_path, ds="ds1")  # the route with no final comparison sample
    assert run_sample(tmp_path, ds="ds1") == 0
    assert not (tmp_path / "data" / "samples" / "ds1" / SAMPLING / "final_comparison_sample.json").exists()


# ---------------------------------------------------------------- 2. content limits of R11.7


def test_plan_and_final_file_hold_no_task_reason_model_or_demographic_content(tmp_path: Path) -> None:
    sample, final = generated(tmp_path, lambda task: _task_number(task) % 2 == 0)
    plan = _json(_plan_path(tmp_path))
    texts = {
        "plan": _plan_path(tmp_path).read_text(encoding="utf-8"),
        "final": (_sample_dir(tmp_path) / "final_comparison_sample.json").read_text(encoding="utf-8"),
    }
    for name, text in texts.items():
        assert TASK_TEXT not in text and REASON_TEXT not in text, name
    # the sentinel text is in the Shared_Table, so a leak into the development file would show here too
    assert TASK_TEXT not in json.dumps(sample) and REASON_TEXT not in json.dumps(sample)
    assert set(final) == {
        "dataset_id", "method", "plan_version", "plan_sha256", "final_splits", "author_count_available",
        "author_count_comparisons", "item_count", "items",
    }
    assert all(set(item) == FINAL_ITEM_KEYS for item in final["items"])
    forbidden = {"text", "reason", "reasons", "explanation", "response", "responses", "model", "models", "answer", "prompt",
                 "instruction", "instructions", "label", "gold", "demographic", "demographics"}
    demographic = {"gender", "sex", "race", "ethnicity", "age", "education", "income", "ideology", "religion", "nationality", "occupation"}
    for name, content in (("plan", plan), ("final", final)):
        for kind, text in _walk(content):
            assert not _tokens(text) & demographic, (name, kind, text)
            assert not is_demographic_name(text, frozenset()), (name, kind, text)
            if kind == "key" and text != "has_human_reason":  # the flag is the one allowed key that holds the word "reason"
                assert not _tokens(text) & forbidden, (name, text)


def test_the_task_record_holds_no_text_field() -> None:
    assert {f.name for f in dataclasses.fields(TaskRecord)} == {"task_id", "stratum", "author_split", "has_human_reason", "required_present"}


# ---------------------------------------------------------------- 3. has_human_reason is bookkeeping only (R11.11)

POLICIES: dict[str, Callable[[str], bool]] = {
    "even": lambda task: _task_number(task) % 2 == 0,
    "odd": lambda task: _task_number(task) % 2 == 1,
    "all": lambda task: True,
    "none": lambda task: False,
}


def test_changing_every_has_human_reason_value_changes_neither_selection(tmp_path: Path) -> None:
    runs = {name: generated(tmp_path / name, rule) for name, rule in POLICIES.items()}
    flags = {name: tuple(i["has_human_reason"] for i in final["items"]) for name, (_, final) in runs.items()}
    assert flags["even"] == tuple(not v for v in flags["odd"])  # every value is flipped by the change
    assert set(flags["all"]) == {True} and set(flags["none"]) == {False}
    assert len({tuple(t["has_human_reason"] for t in sample["tasks"]) for sample, _ in runs.values()}) > 1
    reference_sample, reference_final = runs["even"]
    selected = [(t["task_id"], t["stratum"]) for t in reference_sample["tasks"]]
    final_ids = [i["task_id"] for i in reference_final["items"]]
    assert selected and final_ids
    for name, (sample, final) in runs.items():
        assert [(t["task_id"], t["stratum"]) for t in sample["tasks"]] == selected, name
        assert [i["task_id"] for i in final["items"]] == final_ids, name
        assert sample["shortfalls"] == reference_sample["shortfalls"] and sample["unallocated"] == reference_sample["unallocated"], name


@pytest.mark.parametrize("seed", [0, 1, 7, 12345])
@pytest.mark.parametrize("size", [0, 1, 3, 6, 20])
def test_the_draw_and_the_eligible_set_ignore_has_human_reason(size: int, seed: int) -> None:
    plan = _plan(size, seed)
    tasks = [dataclasses.replace(_record(i, "train"), has_human_reason=i % 3 == 0) for i in range(12)]
    flipped = [dataclasses.replace(t, has_human_reason=not t.has_human_reason) for t in tasks]
    ids = lambda result: [t.task_id for t in result.selected]  # noqa: E731
    assert ids(sampling.draw_task_sample(tasks, plan)) == ids(sampling.draw_task_sample(flipped, plan))
    both = [*tasks, *(_record(i, "test", i % 2 == 0) for i in range(5))]
    swapped = [dataclasses.replace(t, has_human_reason=not t.has_human_reason) for t in both]
    assert final_comparison_items(both, plan).items == tuple(t for t in both if t.author_split == "test")
    assert [t.task_id for t in final_comparison_items(both, plan).items] == [t.task_id for t in final_comparison_items(swapped, plan).items]


def _mapping_and_record() -> tuple[Any, Any]:
    return make_mapping([make_column("task_type")], dataset_id=DS), fx.dataset_record(dataset_id=DS)


@pytest.mark.parametrize("where", ["strata_fields", "require_fields"])
def test_has_human_reason_is_refused_as_a_stratum_and_as_an_eligibility_filter(where: str) -> None:
    mapping, record = _mapping_and_record()
    base = fx.sampling_plan_data()["task_sample"]
    task_sample = {**base, "strata_fields": ["task_type"], "eligible_rule": {"require_fields": []}, "development_splits": ["train"]}
    validate_plan_against_mapping(fx.sampling_plan(dataset_id=DS, task_sample=task_sample), mapping, record)  # the plan itself is valid
    if where == "strata_fields":
        task_sample["strata_fields"] = ["task_type", "has_human_reason"]
    else:
        task_sample["eligible_rule"] = {"require_fields": ["has_human_reason"]}
    with pytest.raises(SamplingPlanError, match="has_human_reason"):
        validate_plan_against_mapping(fx.sampling_plan(dataset_id=DS, task_sample=task_sample), mapping, record)


def test_the_generated_plan_does_not_name_has_human_reason(tmp_path: Path) -> None:
    generated(tmp_path, POLICIES["even"])
    assert "has_human_reason" not in _plan_path(tmp_path).read_text(encoding="utf-8")


# ---------------------------------------------------------------- 4. no held-out or Evaluation_B reference, no shared item (R15.4, R25.19)

HELD_OUT_WORDS = (HELD_OUT, "heldout", "held-out", "held_out", "held out", "evaluation_b", "evaluation-b", "evaluation b", "evaluationb", "benchmark")
ABSOLUTE_OR_PARENT = re.compile(r"(?i)(^|\s)([a-z]:[\\/]|[\\/]|\.\.)|file://")


def test_plan_and_final_file_name_no_held_out_folder_path_or_evaluation_b_file(tmp_path: Path) -> None:
    _, final = generated(tmp_path, POLICIES["even"])
    for path in (_plan_path(tmp_path), _sample_dir(tmp_path) / "final_comparison_sample.json"):
        text = path.read_text(encoding="utf-8").lower()
        assert not [w for w in HELD_OUT_WORDS if w in text], path.name
        for kind, value in _walk(json.loads(text)):
            assert not ABSOLUTE_OR_PARENT.search(value), (path.name, kind, value)
    assert set(final["items"][0]) == FINAL_ITEM_KEYS  # an item holds an ID, a split name and a flag, not a file or path


def test_the_final_comparison_sample_shares_no_item_with_the_development_sample(tmp_path: Path) -> None:
    sample, final = generated(tmp_path, POLICIES["even"])
    plan = _json(_plan_path(tmp_path))
    development = {t["task_id"] for t in sample["tasks"]}
    final_ids = [i["task_id"] for i in final["items"]]
    assert development and final_ids and len(final_ids) == len(set(final_ids)) == final["item_count"]
    assert development.isdisjoint(final_ids)
    assert set(plan["final_comparison_sample"]["final_splits"]).isdisjoint(plan["task_sample"]["development_splits"])
    assert {i["author_split"] for i in final["items"]} == set(final["final_splits"]) == set(plan["final_comparison_sample"]["final_splits"])
    assert all(t.startswith("tr") for t in development)  # development items come from the train split only


# ---------------------------------------------------------------- 5. static scan: no study module reads benchmark (R15.10, R25.19)

STUDY_FOLDER = scans.STUDY_PACKAGE
BENCHMARK_PACKAGE = "annotation_autopsy.benchmark"
BENCHMARK_SEGMENT = re.compile(r"(^|[\\/])benchmark([\\/]|$)")


def _docstring_values(tree: ast.AST) -> set[int]:
    """``id`` of each string node that is a module, class or function docstring."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    found: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None) if isinstance(node, owners) else None
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            found.add(id(body[0].value))
    return found


def study_files(root: Path) -> list[tuple[str, Path]]:
    """Every module of the study package and every study script of ``root``."""
    return sorted({*scans.code_files(root, (STUDY_FOLDER,)), *scans.study_scripts(root)})


def scan_benchmark_access(root: Path) -> list[Violation]:
    """A study module must not import ``annotation_autopsy.benchmark`` or name a path under ``benchmark/``.

    Docstrings and comments are documents and may name ``benchmark/protocol.md`` (R15.10). A path built at
    run time from separate pieces is not seen, in line with the other static scans.
    """
    out: list[Violation] = []
    for rel, path in study_files(root):
        out += [Violation(rel, f"imports {name}") for name in scans._imports(root, path) if scans._under(name, (BENCHMARK_PACKAGE,))]
        tree = ast.parse(path.read_text(encoding="utf-8"))
        documents = _docstring_values(tree)
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documents:
                if node.value == "benchmark":
                    parent = parents.get(node)
                    if isinstance(parent, ast.Subscript) and parent.slice is node:
                        continue
                    if isinstance(parent, (ast.Tuple, ast.List)):
                        owner = parents.get(parent)
                        target = owner.target if isinstance(owner, ast.AnnAssign) else owner.targets[0] if isinstance(owner, ast.Assign) else None
                        if isinstance(target, ast.Name) and target.id == "ANNOTATION_ID_FIELDS":
                            continue
                if BENCHMARK_SEGMENT.search(node.value):
                    out.append(Violation(rel, f"names the path {node.value!r}"))
                elif scans._under(node.value, (BENCHMARK_PACKAGE,)):
                    out.append(Violation(rel, f"names the module {node.value!r}"))
    return out


def _plant(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    return root


def test_no_study_module_imports_benchmark_or_opens_a_path_under_it() -> None:
    files = study_files(REPO_ROOT)
    assert len(files) > 20 and any(rel.startswith("scripts/") for rel, _ in files)  # the scan sees the study code
    assert scan_benchmark_access(REPO_ROOT) == []


@pytest.mark.parametrize(
    "source",
    [
        "from annotation_autopsy.benchmark.vocab import CaseId\n",
        "from annotation_autopsy import benchmark\n",
        "import annotation_autopsy.benchmark.tools.redaction\n",
        "text = open('benchmark/protocol.md').read()\n",
        "from pathlib import Path\nfolder = Path('x') / 'benchmark' / 'dev'\n",
        "folder = 'data\\\\..\\\\benchmark\\\\dev'\n",
        "import importlib\nmodule = importlib.import_module('annotation_autopsy.benchmark.vocab')\n",
    ],
)
def test_the_scan_flags_a_planted_benchmark_access_in_a_study_module_and_a_study_script(tmp_path: Path, source: str) -> None:
    rel = f"{STUDY_FOLDER}/planted.py"
    script = "scripts/sample_study_planted.py"
    root = _plant(tmp_path, {rel: source, script: source})
    flagged = {v.module for v in scan_benchmark_access(root)}
    assert rel in flagged and script in flagged


def test_the_scan_allows_a_document_that_names_benchmark_protocol(tmp_path: Path) -> None:
    clean = (
        '"""The held-out rules are in benchmark/protocol.md and are not read here."""\n'
        "# See benchmark/protocol.md for the case rules.\n\n\n"
        "def build() -> str:\n"
        '    """Names benchmark/protocol.md in a docstring only."""\n'
        '    return "benchmarks are not read"\n'
    )
    root = _plant(tmp_path, {f"{STUDY_FOLDER}/documented.py": clean})
    assert scan_benchmark_access(root) == []
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("The cases are defined in benchmark/protocol.md.\n", encoding="utf-8")
    assert scan_benchmark_access(tmp_path) == []  # a Markdown document is not a study module


def test_the_scan_judges_study_code_only(tmp_path: Path) -> None:
    root = _plant(tmp_path, {"src/annotation_autopsy/report/other.py": "from annotation_autopsy.benchmark.vocab import CaseId\n"})
    assert scan_benchmark_access(root) == []
