"""Property 26 and the loader's import closure (dev-benchmark-tools tasks 9.1, 9.2; Req 17)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.case.loader import CaseLoadError, Problem, load_cases
from annotation_autopsy.benchmark.case.schema import CASE_INPUT_FIELDS, DISPUTABLE_FIELDS, RATING_FIELDS as SCHEMA_RATING_FIELDS
from annotation_autopsy.benchmark.case.writer import case_input_bytes
from annotation_autopsy.benchmark.gold.schema import gold_key_document
from tests.support.benchmark_cases import RATING_FIELDS, make_case, make_gold
from tests.support.benchmark_fixture import GOLD_MARKER

ROOT = Path(__file__).resolve().parents[1]


def _write(tmp: Path, document: dict | bytes) -> Path:
    path = tmp / "case_input.json"
    path.write_bytes(document if isinstance(document, bytes) else json.dumps(document).encode("utf-8"))
    return path


def _document(n: int = 3) -> dict:
    return json.loads(case_input_bytes([make_case(i) for i in range(n)]))


@given(n=st.integers(1, 8), seed=st.integers(0, 10**6))
def test_a_valid_file_loads_with_the_same_values(tmp_path_factory: pytest.TempPathFactory, n: int, seed: int) -> None:
    cases = [make_case(i, seed=seed) for i in range(n)]
    path = _write(tmp_path_factory.mktemp("load"), case_input_bytes(cases))
    loaded = load_cases(path)
    assert {c.case_id: c for c in loaded} == {c.case_id: c for c in cases}
    assert [c.model_dump() for c in loaded] == json.loads(path.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("hidden", HIDDEN_FIELD_NAMES)
@pytest.mark.parametrize("where", ["record", "annotation"])
def test_a_hidden_field_rejects_the_whole_file(tmp_path: Path, hidden: str, where: str) -> None:
    document = _document()
    target = document["cases"][1] if where == "record" else document["cases"][1]["annotation"]
    target[hidden] = GOLD_MARKER
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert (error.value.problem, error.value.case_id, error.value.field) == (Problem.HIDDEN_FIELD, document["cases"][1]["case_id"], hidden)
    assert GOLD_MARKER not in str(error.value)


@pytest.mark.parametrize("field", CASE_INPUT_FIELDS[1:])
def test_a_missing_field_is_named(tmp_path: Path, field: str) -> None:
    document = _document()
    del document["cases"][0][field]
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert (error.value.problem, error.value.field) == (Problem.MISSING_FIELD, field)
    assert error.value.case_id == document["cases"][0]["case_id"]


def test_an_extra_field_is_named_when_registered_and_never_echoed(tmp_path: Path) -> None:
    document = _document()
    document["cases"][0]["position"] = 1
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert (error.value.problem, error.value.field) == (Problem.EXTRA_FIELD, "position")
    document = _document()
    document["cases"][0][GOLD_MARKER] = "x"
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert error.value.problem is Problem.EXTRA_FIELD and error.value.field is None and GOLD_MARKER not in str(error.value)


@pytest.mark.parametrize(("field", "value"), [("qc_decision", "accept"), ("recorded_answer", "Unsure"), ("guideline_version", "1.1"),
                                              ("disputed_field", "Q1_whole_conversation_evaluation"), ("qc_reason", " "),
                                              ("case_id", "ABCDEFGHIJKL"), ("rater_pseudonym", "abc")])
def test_invalid_values_reject_the_file(tmp_path: Path, field: str, value: str) -> None:
    document = _document()
    document["cases"][2][field] = value
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert error.value.problem is Problem.INVALID_FIELD and error.value.field == field


def test_the_annotation_must_hold_the_recorded_answer(tmp_path: Path) -> None:
    document = _document()
    case = document["cases"][0]
    case["annotation"][case["disputed_field"]] = "No" if case["recorded_answer"] == "Yes" else "Yes"
    with pytest.raises(CaseLoadError):
        load_cases(_write(tmp_path, document))


def test_a_gold_key_file_is_refused_by_its_kind(tmp_path: Path) -> None:
    cases = [make_case(i) for i in range(2)]
    gold = gold_key_document([make_gold(c, i) for i, c in enumerate(cases)])
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, gold))
    assert error.value.problem is Problem.NOT_A_CASE_FILE and error.value.case_id is None


@pytest.mark.parametrize("raw", [b"[]", b"not json", b'{"kind": "case_input", "schema_version": 2, "cases": []}',
                                 b'{"kind": "case_input", "schema_version": 1, "cases": [], "extra": 1}'])
def test_a_wrong_envelope_is_refused(tmp_path: Path, raw: bytes) -> None:
    with pytest.raises(CaseLoadError):
        load_cases(_write(tmp_path, raw))


def test_a_repeated_case_id_is_refused(tmp_path: Path) -> None:
    document = _document()
    document["cases"].append(dict(document["cases"][0]))
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert error.value.problem is Problem.DUPLICATE_CASE


def test_disputable_fields_are_the_question_2_to_6_names_of_the_mapping() -> None:
    assert set(DISPUTABLE_FIELDS) <= set(RATING_FIELDS)
    assert set(DISPUTABLE_FIELDS) == {f for f in RATING_FIELDS if f.split("_")[0] in ("Q2", "Q3", "Q4", "Q5", "Q6") and not f.endswith("_overall")}
    assert len(DISPUTABLE_FIELDS) == 19


def test_importing_the_loader_loads_no_gold_side_module_and_no_pandas() -> None:
    code = ("import sys, annotation_autopsy.benchmark.case.loader\n"
            "bad = [m for m in sys.modules if m.startswith(tuple('annotation_autopsy.benchmark.' + p for p in "
            "('gold', 'plan', 'review', 'lock', 'commands', 'commitment', 'tools.output', 'tools.integrity'))) or m == 'pandas']\n"
            "print(','.join(sorted(bad)))\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=ROOT,
                          env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    assert done.stdout.strip() == ""


def test_the_loader_takes_one_path_and_nothing_else() -> None:
    import inspect

    assert list(inspect.signature(load_cases).parameters) == ["path"]
    source = (ROOT / "src/annotation_autopsy/benchmark/case/loader.py").read_text(encoding="utf-8")
    assert "gold_key" not in source and "glob" not in source


def test_the_schema_rating_fields_are_the_mapping_rating_fields_in_order() -> None:
    assert SCHEMA_RATING_FIELDS == RATING_FIELDS


@pytest.mark.parametrize("change", ["missing", "unknown", "both"])
def test_the_annotation_holds_exactly_the_rating_fields(tmp_path: Path, change: str) -> None:
    document = _document()
    annotation = document["cases"][0]["annotation"]
    if change in ("missing", "both"):
        del annotation["Q_overall"]
    if change in ("unknown", "both"):
        annotation["Q7_invented_question"] = "No"
    with pytest.raises(CaseLoadError) as error:
        load_cases(_write(tmp_path, document))
    assert (error.value.problem, error.value.field) == (Problem.INVALID_FIELD, "annotation")


def test_a_complete_annotation_passes(tmp_path: Path) -> None:
    assert len(load_cases(_write(tmp_path, _document()))) == 3
