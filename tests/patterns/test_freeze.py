"""The Freeze_Record and the Evaluation_Record (Stage 5 task 5.11; design section 5, decisions P6 and P10)."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

import detect_patterns
import freeze_patterns
from freeze_patterns import REQUIRED
import simulate_workers
from annotation_autopsy.patterns import freeze
from annotation_autopsy.patterns.freeze import (
    EVALUATION_RECORD,
    FREEZE_RECORD,
    FreezeError,
    append_evaluation_line,
    check_evaluation_step,
    create_freeze_record,
    expected_items,
    read_freeze_record,
)
from annotation_autopsy.simulation.generate import BeforeFreezeError, generate_group, write_group
from tests.support.study_freeze import fill_items, frozen_root
from tests.support.study_sim import PLAN_FILE, plan

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_EVALUATION_OUTPUTS = (
    *freeze.EVALUATION_FILES,
    "results/pattern_analysis/real_dices350_evaluation.json",
    "data/simulated/generated/evaluation/records.csv",
    "experiments/fairness_check/results/dices350.json",
    "data/processed/fairness_check/dices350_group_key.json",
)


def _write(path: Path, data: bytes = b"x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ---------------------------------------------------------------- the items


def test_the_record_holds_every_item_of_design_section_5(tmp_path: Path) -> None:
    fill_items(tmp_path)
    record_path = create_freeze_record(tmp_path, REQUIRED)
    items = read_freeze_record(tmp_path)
    assert sorted(items) == expected_items(tmp_path, REQUIRED)[0]
    for name in REQUIRED:
        assert name in items, name
    for name in ("src/annotation_autopsy/research/fairness_check.py", "scripts/fairness_check.py",
                 "experiments/fairness_check/protocol.md", "requirements-lock.txt", "results/pattern_analysis/applicability.json"):
        assert name in items
    assert all(len(v) == 64 for v in items.values())
    assert json.loads(record_path.read_text(encoding="utf-8"))["record_version"] == "freeze-v1"


def test_the_real_item_list_reaches_every_first_party_import() -> None:
    items, missing = expected_items(ROOT, REQUIRED)
    every = set(items) | set(missing)
    for folder in freeze.CODE_FOLDERS:
        for path in (ROOT / folder).rglob("*.py"):
            assert path.relative_to(ROOT).as_posix() in every
    for name in ("src/annotation_autopsy/patterns/real_data.py", "src/annotation_autopsy/ingest/study/timing.py",
                 "src/annotation_autopsy/research/demographics.py", "src/annotation_autopsy/research/study_attributes.py",
                 "src/annotation_autopsy/__init__.py"):
        assert name in every, name


def test_the_import_closure_follows_absolute_relative_and_script_imports(tmp_path: Path) -> None:
    _write(tmp_path / "src/annotation_autopsy/__init__.py", b"")
    _write(tmp_path / "src/annotation_autopsy/a/__init__.py", b"")
    start = _write(tmp_path / "src/annotation_autopsy/a/one.py", b"from . import two\nfrom annotation_autopsy.b.three import X\nimport helper\n")
    _write(tmp_path / "src/annotation_autopsy/a/two.py", b"import json\n")
    _write(tmp_path / "src/annotation_autopsy/b/__init__.py", b"")
    _write(tmp_path / "src/annotation_autopsy/b/three.py", b"X = 1\n")
    _write(tmp_path / "scripts/helper.py", b"from annotation_autopsy.a import one\n")
    _write(tmp_path / "src/annotation_autopsy/b/unused.py", b"")
    found = {p.relative_to(tmp_path).as_posix() for p in freeze.import_closure(tmp_path, [start])}
    assert found == {"src/annotation_autopsy/__init__.py", "src/annotation_autopsy/a/__init__.py", "src/annotation_autopsy/a/one.py",
                     "src/annotation_autopsy/a/two.py", "src/annotation_autopsy/b/__init__.py", "src/annotation_autopsy/b/three.py",
                     "scripts/helper.py"}


# ---------------------------------------------------------------- creating the record


def test_a_missing_item_is_named_and_nothing_is_written(tmp_path: Path) -> None:
    fill_items(tmp_path)
    (tmp_path / "experiments/fairness_check/protocol.md").unlink()
    (tmp_path / "scripts/evaluate_patterns.py").unlink()
    with pytest.raises(FreezeError, match="experiments/fairness_check/protocol.md, scripts/evaluate_patterns.py"):
        create_freeze_record(tmp_path, REQUIRED)
    assert not (tmp_path / FREEZE_RECORD).exists()


def test_the_record_is_never_overwritten(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    before = (tmp_path / FREEZE_RECORD).read_bytes()
    _write(tmp_path / "data/pattern_analysis/rules_v1.json", b"{}\n")
    with pytest.raises(FreezeError, match="never overwritten"):
        create_freeze_record(tmp_path, REQUIRED)
    assert freeze_patterns.main(["--root", str(tmp_path)]) == 3
    assert (tmp_path / FREEZE_RECORD).read_bytes() == before


@pytest.mark.parametrize("output", SAMPLE_EVALUATION_OUTPUTS)
def test_the_freeze_is_refused_once_an_evaluation_output_exists(tmp_path: Path, output: str) -> None:
    fill_items(tmp_path)
    _write(tmp_path / output)
    with pytest.raises(FreezeError, match=output.replace(".", r"\.")):
        create_freeze_record(tmp_path, REQUIRED)
    assert not (tmp_path / FREEZE_RECORD).exists()


def test_the_script_writes_and_verifies(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fill_items(tmp_path)
    assert freeze_patterns.main(["--verify", "--root", str(tmp_path)]) == 3
    assert freeze_patterns.main(["--root", str(tmp_path)]) == 0
    assert freeze_patterns.main(["--verify", "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "frozen items" in out and "unchanged" in out
    assert freeze_patterns.main(["--bad"]) == 2


# ---------------------------------------------------------------- the checks


@pytest.mark.parametrize(("change", "named"), [
    ("edit", "changed: data/pattern_analysis/rules_v1.json"),
    ("delete", "missing: data/pattern_analysis/rules_v1.json"),
    ("add", "added since the freeze: src/annotation_autopsy/patterns/extra.py"),
    ("add_t3", "added since the freeze: data/pattern_analysis/t3_reference_goemotions.json"),
])
def test_every_change_is_named(tmp_path: Path, change: str, named: str) -> None:
    frozen_root(tmp_path)
    rules = tmp_path / "data/pattern_analysis/rules_v1.json"
    if change == "edit":
        rules.write_bytes(rules.read_bytes() + b" ")
    elif change == "delete":
        rules.unlink()
    elif change == "add":
        _write(tmp_path / "src/annotation_autopsy/patterns/extra.py")
    else:
        _write(tmp_path / "data/pattern_analysis/t3_reference_goemotions.json")
    with pytest.raises(FreezeError, match=named.replace(".", r"\.")):
        check_evaluation_step(tmp_path)
    assert freeze_patterns.main(["--verify", "--root", str(tmp_path)]) == 3


def test_two_changes_are_both_named(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    _write(tmp_path / "requirements-lock.txt", b"changed\n")
    _write(tmp_path / "experiments/fairness_check/protocol.md", b"changed\n")
    with pytest.raises(FreezeError) as error:
        check_evaluation_step(tmp_path)
    assert "changed: requirements-lock.txt" in str(error.value)
    assert "changed: experiments/fairness_check/protocol.md" in str(error.value)


def test_no_record_means_no_evaluation(tmp_path: Path) -> None:
    fill_items(tmp_path)
    with pytest.raises(FreezeError, match="no freeze record"):
        check_evaluation_step(tmp_path)


@pytest.mark.parametrize("text", ["{}", "[]", '{"record_version": "freeze-v1", "hash": "sha256", "items": {}}', "not json"])
def test_a_malformed_record_is_refused(tmp_path: Path, text: str) -> None:
    fill_items(tmp_path)
    _write(tmp_path / FREEZE_RECORD, text.encode("utf-8"))
    with pytest.raises(FreezeError):
        check_evaluation_step(tmp_path)


# ---------------------------------------------------------------- the Evaluation_Record


def test_a_step_appends_exactly_one_line_and_never_touches_the_freeze(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    before = (tmp_path / FREEZE_RECORD).read_bytes()
    first = _write(tmp_path / "data/pattern_analysis/predictions_evaluation.csv", b"worker,flag\n")
    entry = append_evaluation_line(tmp_path, "predict", [first])
    second = _write(tmp_path / "results/pattern_analysis/simulated_evaluation.json", b"{}\n")
    append_evaluation_line(tmp_path, "join", [second])
    lines = (tmp_path / EVALUATION_RECORD).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and json.loads(lines[0]) == entry
    assert entry["outputs"] == {"data/pattern_analysis/predictions_evaluation.csv": freeze.sha256_file(first)}
    assert entry["previous"] == hashlib.sha256(before).hexdigest()
    assert (tmp_path / FREEZE_RECORD).read_bytes() == before
    check_evaluation_step(tmp_path)


def test_a_changed_earlier_output_is_refused_and_named(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    output = _write(tmp_path / "data/pattern_analysis/predictions_evaluation.csv", b"worker,flag\n")
    append_evaluation_line(tmp_path, "predict", [output])
    output.write_bytes(b"worker,flag\nchanged\n")
    with pytest.raises(FreezeError, match=r"line 1 \(predict\): changed: data/pattern_analysis/predictions_evaluation\.csv"):
        check_evaluation_step(tmp_path)
    with pytest.raises(FreezeError):
        append_evaluation_line(tmp_path, "join", [output])
    assert len((tmp_path / EVALUATION_RECORD).read_text(encoding="utf-8").splitlines()) == 1


def test_an_edited_earlier_line_is_refused(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    output = _write(tmp_path / "data/pattern_analysis/predictions_evaluation.csv")
    append_evaluation_line(tmp_path, "predict", [output])
    record = tmp_path / EVALUATION_RECORD
    record.write_text(record.read_text(encoding="utf-8").replace(freeze.sha256_file(output), "0" * 64), encoding="utf-8")
    with pytest.raises(FreezeError, match="changed"):
        check_evaluation_step(tmp_path)


def _two_lines(root: Path) -> tuple[Path, list[str]]:
    frozen_root(root)
    first = _write(root / "data/pattern_analysis/predictions_evaluation.csv", b"a\n")
    append_evaluation_line(root, "predict", [first])
    second = _write(root / "results/pattern_analysis/simulated_evaluation.json", b"{}\n")
    append_evaluation_line(root, "join", [second])
    record = root / EVALUATION_RECORD
    return record, record.read_text(encoding="utf-8").splitlines(keepends=True)


@pytest.mark.parametrize("edit", ["remove_first", "swap", "rehash_first"])
def test_the_chain_names_a_removed_reordered_or_rewritten_earlier_line(tmp_path: Path, edit: str) -> None:
    record, lines = _two_lines(tmp_path)
    if edit == "remove_first":
        record.write_text(lines[1], encoding="utf-8")
    elif edit == "swap":
        record.write_text(lines[1] + lines[0], encoding="utf-8")
    else:
        # A consistent edit of line 1 and its output still breaks line 2's previous value.
        (tmp_path / "data/pattern_analysis/predictions_evaluation.csv").write_bytes(b"b\n")
        entry = json.loads(lines[0])
        entry["outputs"]["data/pattern_analysis/predictions_evaluation.csv"] = freeze.sha256_file(tmp_path / "data/pattern_analysis/predictions_evaluation.csv")
        record.write_text(json.dumps(entry, sort_keys=True) + "\n" + lines[1], encoding="utf-8")
    with pytest.raises(FreezeError, match="edited, removed or reordered"):
        check_evaluation_step(tmp_path)


def test_the_chain_starts_from_the_freeze_record(tmp_path: Path) -> None:
    _two_lines(tmp_path)
    freeze_path = tmp_path / FREEZE_RECORD
    freeze_path.write_bytes(freeze_path.read_bytes().replace(b'"hash": "sha256"', b'"hash":  "sha256"'))
    with pytest.raises(FreezeError, match="line 1 \\(predict\\): an earlier line or the freeze record"):
        check_evaluation_step(tmp_path)


@pytest.mark.parametrize("text", ['{"step": "predict"}\n', "not json\n", '{"step": "a", "outputs": {}, "previous": "x"}\n',
                                  '{"step": "a", "outputs": {"x": "y"}}\n', '{"step": "a", "outputs": {"x": "y"}, "previous": "z"}'])
def test_a_malformed_evaluation_record_is_refused(tmp_path: Path, text: str) -> None:
    frozen_root(tmp_path)
    _write(tmp_path / EVALUATION_RECORD, text.encode("utf-8"))
    with pytest.raises(FreezeError):
        check_evaluation_step(tmp_path)


def test_a_step_is_recorded_once(tmp_path: Path) -> None:
    frozen_root(tmp_path)
    output = _write(tmp_path / "data/pattern_analysis/predictions_evaluation.csv")
    append_evaluation_line(tmp_path, "predict", [output])
    with pytest.raises(FreezeError, match="already"):
        append_evaluation_line(tmp_path, "predict", [output])


def test_an_output_outside_the_root_is_refused(tmp_path: Path) -> None:
    root = frozen_root(tmp_path / "root")
    with pytest.raises(FreezeError, match="outside"):
        append_evaluation_line(root, "predict", [_write(tmp_path / "elsewhere.csv")])


# ---------------------------------------------------------------- the gates that use the checks


def test_the_simulator_gate_names_a_changed_frozen_item(tmp_path: Path) -> None:
    root = frozen_root(tmp_path)
    group = generate_group(plan(), "evaluation", only_blocks=["C2"], per_block=1)
    _write(root / "data/pattern_analysis/rules_v1.json", b"{}\n")
    with pytest.raises(BeforeFreezeError, match="changed: data/pattern_analysis/rules_v1.json"):
        write_group(plan(), group, root)
    assert not (root / "data/simulated/generated/evaluation").exists()


def test_the_simulate_script_refuses_after_a_change(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "data/simulated/plans").mkdir(parents=True)
    shutil.copy(PLAN_FILE, tmp_path / "data/simulated/plans" / PLAN_FILE.name)
    frozen_root(tmp_path)
    _write(tmp_path / "scripts/detect_patterns.py", b"# edited\n")
    assert simulate_workers.main(["--group", "evaluation", "--root", str(tmp_path)]) == 3
    assert "changed: scripts/detect_patterns.py" in capsys.readouterr().err


def test_detect_patterns_does_not_rewrite_frozen_development_outputs(tmp_path: Path) -> None:
    root = frozen_root(tmp_path)
    before = (root / "results/pattern_analysis/simulated_development.json").read_bytes()
    assert detect_patterns.main(["--simulated", "development", "--root", str(root)]) == 3
    assert detect_patterns.main(["--real", "dices350", "--root", str(root)]) == 3
    assert (root / "results/pattern_analysis/simulated_development.json").read_bytes() == before
