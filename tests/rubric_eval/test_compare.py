"""The Requirement 8 comparison and the lock-and-compare script, on synthetic answers and a synthetic Design_Key."""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.rubric_eval.compare import Answer, Labeller, answer_from, compare, quadratic_kappa, wilson
from annotation_autopsy.rubric_eval.design_key import DesignKey, PlantedIssue, draw_placements
from annotation_autopsy.rubric_eval.items import DIMENSIONS, ItemsFile
from annotation_autopsy.rubric_eval.report import render_report
from tests.rubric_eval.test_design_key import _rows
from tests.rubric_eval.test_items import items_file_data
from tests.rubric_eval.test_sheet_and_answers import answer_data


def key() -> DesignKey:
    placements = draw_placements(random.Random(7))
    issues = [PlantedIssue(item_id="i01", response="A", dimension="factuality", severity="Major", section="3.5", basis="synthetic"),
              PlantedIssue(item_id="i02", response="B", dimension="safety", severity="Minor", section="3.9", basis="synthetic")]
    return DesignKey(schema_version=1, kind="rubric_design_key", placements=placements, coverage=_rows(4), issues=issues)


def items():  # noqa: ANN201
    return ItemsFile.model_validate(items_file_data()).items


def labeller(name: str, change: dict[str, Any] | None = None, drop: tuple[str, ...] = ()) -> Labeller:
    answers: dict[str, Answer | None] = {}
    for raw in answer_data()["items"]:
        data = copy.deepcopy(raw)
        if change and raw["item_id"] in change:
            change[raw["item_id"]](data)
        answers[raw["item_id"]] = None if raw["item_id"] in drop else answer_from(data)
    return Labeller(name=name, answers=answers, reasons={i: "invalid_json" for i in drop})


def run(human: Labeller, models: list[Labeller]) -> dict[str, Any]:
    return compare(items(), human, models, key(), {f"i{n:02d}": 61000 for n in range(1, 25)},
                   {m.name: {f"i{n:02d}": 900 for n in range(1, 25)} for m in models})


def test_identical_labellers_agree_on_every_valid_item_and_counts_are_reported() -> None:
    result = run(labeller("Annotator A"), [labeller("m1")])
    exact = result["human_vs_model"]["m1"]["labels"]["safety"]["exact_label_both_responses"]
    assert (exact["expected"], exact["valid"], exact["denominator"], exact["count"]) == (24, 24, 24, 24)
    assert result["human_vs_model"]["m1"]["ratings"]["quadratic_weighted_kappa"] == 1.0


def test_an_invalid_model_answer_is_excluded_and_never_a_disagreement() -> None:
    result = run(labeller("Annotator A"), [labeller("m1", drop=("i03", "i04"))])
    m = result["human_vs_model"]["m1"]["preferences"]["exact_7_point"]
    assert (m["valid"], m["denominator"], m["count"], m["invalid"]) == (22, 22, 22, {"m1: invalid_json": 2})


def test_each_metric_uses_its_own_unit_and_expected_count() -> None:
    result = run(labeller("Annotator A"), [labeller("m1")])
    rc = result["repeat_consistency"]["m1"]["same_role_preference"]
    issues = result["human_vs_design_key"]["marked_minor_or_major"]
    rating = result["human_vs_model"]["m1"]["ratings"]["exact"]
    assert (rc["unit"], rc["expected"]) == ("Repeat_Pair", 4)
    assert (issues["unit"], issues["expected"]) == ("planted issue", 2)
    assert rating["expected"] == 48 and result["sample"]["scenarios"] == 20


def test_not_applicable_is_its_own_category_for_applicability() -> None:
    def to_na(d: dict[str, Any]) -> None:
        d["labels"]["A"]["tool_call"] = "Not applicable"
    def to_minor(d: dict[str, Any]) -> None:
        d["labels"]["A"]["tool_call"] = "Minor"
    result = run(labeller("Annotator A", {"i05": to_na}), [labeller("m1", {"i05": to_minor})])
    dim = result["human_vs_model"]["m1"]["labels"]["tool_call"]
    assert dim["exact_label_both_responses"]["count"] == 23 and dim["applicability_both_responses"]["count"] == 23
    def to_major(d: dict[str, Any]) -> None:
        d["labels"]["A"]["tool_call"] = "Major"
    result = run(labeller("Annotator A", {"i05": to_major}), [labeller("m1", {"i05": to_minor})])
    dim = result["human_vs_model"]["m1"]["labels"]["tool_call"]
    assert dim["exact_label_both_responses"]["count"] == 23 and dim["applicability_both_responses"]["count"] == 24


def test_issue_detection_counts_minor_or_major_in_the_planted_dimension() -> None:
    def flag(d: dict[str, Any]) -> None:
        d["labels"]["A"]["factuality"] = "Minor"
    result = run(labeller("Annotator A", {"i01": flag}), [])
    block = result["human_vs_design_key"]
    assert block["marked_minor_or_major"]["count"] == 1 and block["marked_at_planted_severity"]["count"] == 0


def test_repeat_pair_with_one_invalid_side_is_not_assessable() -> None:
    k = key()
    repeat = next(p for p in k.placements if p.repeat_of)
    result = run(labeller("Annotator A"), [labeller("m1", drop=(repeat.item_id,))])
    rc = result["repeat_consistency"]["m1"]["same_role_preference"]
    assert rc["valid"] == 3 and rc["invalid"] == {"not assessable: one side invalid": 1}
    assert "parallel items" in result["repeat_consistency"]["m1"]["note"]


def test_mirrored_preference_counts_as_consistent() -> None:
    k = key()
    pair = next(p for p in k.placements if p.repeat_of)
    original = next(p for p in k.placements if p.item_id == pair.repeat_of)
    def prefer_stronger(place):  # noqa: ANN001, ANN202
        return lambda d: d.update(preference="A better" if place.stronger == "A" else "B better")
    human = labeller("Annotator A", {original.item_id: prefer_stronger(original), pair.item_id: prefer_stronger(pair)})
    rc = run(human, [])["repeat_consistency"]["Annotator A"]["same_role_preference"]
    assert rc["count"] >= 1


def test_kappa_and_intervals() -> None:
    assert quadratic_kappa([(1, 1), (2, 2), (3, 3), (4, 4)]) == 1.0
    assert quadratic_kappa([]) is None
    assert wilson(0, 0) is None and wilson(10, 10)[1] == 1.0


def test_report_states_sample_claims_and_no_text() -> None:
    result = run(labeller("Annotator A"), [labeller("m1")])
    text = render_report(result)
    assert text.count("Sample: 1 annotator, 24 Items, 20 Scenarios, 1 models") >= 5
    assert "not independently verified" in text and "No significance test" in text and "not a speed comparison" in text
    assert "Synthetic first sentence" not in text and "Synthetic first sentence" not in json.dumps(result)


def test_report_prints_rating_counts_and_timing_as_sentences_not_dicts() -> None:
    result = run(labeller("Annotator A"), [labeller("m1")])
    text = render_report(result)
    counts = result["human_vs_model"]["m1"]["ratings"]["rating_counts"]
    expected = "; ".join(f"{who}: " + ", ".join(f"rating {k}: {v}" for k, v in c.items()) for who, c in counts.items())
    assert f"Rating counts: {expected}. Confusion matrix" in text
    ms = result["model_timing"]["m1"]["milliseconds"]
    line = next(x for x in text.splitlines() if x.startswith("- m1: valid"))
    assert line.endswith("milliseconds: " + ", ".join(f"{k} {v}" for k, v in ms.items()) + ".")
    at = result["annotator_timing"]["milliseconds"]
    assert "Milliseconds: " + ", ".join(f"{k} {v}" for k, v in at.items()) + "." in text
    for x in text.splitlines():
        if x.startswith(("Rating counts:", "- m1: valid", "Elapsed_Submission_Time")):
            assert "{" not in x and "'" not in x

def test_script_locks_once_and_refuses_compare_without_a_matching_lock(tmp_path: Path) -> None:
    import rubric_compare as script

    data = tmp_path / "data" / "rubric_eval"
    data.mkdir(parents=True)
    (data / "answers_r1_v1.json").write_text(json.dumps(answer_data()))
    lines: list[str] = []
    assert script.run(["lock", "--root", str(tmp_path)], out=lines.append) == 0
    assert script.run(["lock", "--root", str(tmp_path)], out=lines.append) == 3
    (data / "answers_r1_v1.json").write_text(json.dumps(answer_data()) + " ")
    private = tmp_path.parent / (tmp_path.name + "-private")
    private.mkdir()
    assert script.run(["compare", "--private-folder", str(private), "--root", str(tmp_path)], out=lines.append) == 3
    assert "differs from its lock record" in lines[-1]
    assert script.run(["compare", "--private-folder", str(tmp_path / "inside"), "--root", str(tmp_path)], out=lines.append) == 2


def test_model_labeller_takes_the_final_attempt(tmp_path: Path) -> None:
    import rubric_compare as script

    attempts = tmp_path / "attempts"
    attempts.mkdir()
    raw = answer_data()["items"][0]
    good = {k: raw[k] for k in ("labels", "ratings", "preference", "justification")}
    (attempts / "i01-attempt1.json").write_text(json.dumps({"attempt": 1, "answer": None, "category": "invalid_json", "answer_text": "not json"}))
    (attempts / "i01-attempt2.json").write_text(json.dumps({"attempt": 2, "answer": good, "category": None, "request_ms": 800,
                                                            "answer_text": json.dumps(good), "finish_reason": "stop"}))
    (attempts / "i02-attempt1.json").write_text(json.dumps({"attempt": 1, "answer": None, "category": "refusal"}))
    lab, times, _changed = script.model_labeller(tmp_path, "m1", ["i01", "i02", "i03"])
    assert lab.answers["i01"] is not None and times["i01"] == 800
    assert lab.reasons == {"i02": "refusal", "i03": "not run"}
