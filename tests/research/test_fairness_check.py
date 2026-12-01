"""Fairness check (pattern-analysis Requirement 8; design section 6; task 5.10). Synthetic attribute tables only."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from annotation_autopsy.research import fairness_check as fc

ROOT = Path(__file__).resolve().parents[2]


def outcomes(n: int, fired_every: int = 0, tasks: int = 20, prefix: str = "w") -> dict[str, fc.WorkerOutcome]:
    out = {}
    for i in range(n):
        status = "fires" if fired_every and i % fired_every == 0 else "does_not_fire"
        out[f"{prefix}{i:03d}"] = fc.WorkerOutcome(tasks, {"L1": status, "T1": "does_not_fire"})
    return out


def test_mhs_age_bands_and_missing_values() -> None:
    assert [fc.age_band(v) for v in ("18", "29.0", "30", "44.0", "45", "64", "65", "90")] == ["18 to 29", "18 to 29", "30 to 44", "30 to 44", "45 to 64", "45 to 64", "65 and over", "65 and over"]
    assert [fc.age_band(v) for v in ("", "abc", "17", "nan", "29.5")] == [fc.MISSING] * 5
    assert fc.attribute_value("measuring_hate_speech", "race_white", "true") == "true"
    assert fc.attribute_value("measuring_hate_speech", "race_white", "") == fc.MISSING
    assert fc.attribute_value("measuring_hate_speech", "race_white", "yes") == fc.MISSING
    assert fc.attribute_value("dices350", "gender", "  ") == fc.MISSING and fc.attribute_value("dices350", "gender", "Woman") == "Woman"
    assert fc.attribute_value("dices350", "age", None) == fc.MISSING


def test_opaque_codes_follow_the_sha256_order_and_hold_no_value() -> None:
    codes = fc.group_codes("dices350", "gender", ["Man", "Woman", fc.MISSING, "Man"])
    assert sorted(codes.values()) == ["G01", "G02", "G03"]
    assert codes == fc.group_codes("dices350", "gender", [fc.MISSING, "Woman", "Man"])


def test_output_columns_too_small_groups_and_eligible_denominators() -> None:
    work = {**outcomes(25, fired_every=5), **outcomes(10, prefix="s"), **outcomes(3, tasks=10, prefix="x")}
    attributes = {**{w: {"gender": "A"} for w in work if w.startswith(("w", "x"))}, **{w: {"gender": "B"} for w in work if w.startswith("s")}}
    rows, keys = fc.fairness_rows("dices350", "retained_104", work, attributes, ["gender"], ["T1", "L1"], 15)
    assert all(list(r) == list(fc.OUTPUT_COLUMNS) for r in rows)
    by_value = {keys["gender"][r["group_id"]]: r for r in rows if r["detector_id"] == "L1"}
    a, b = by_value["A"], by_value["B"]
    assert (a["status"], a["group_size"], a["insufficient_data"], a["fired"]) == ("assessed", 25, 3, 5)
    assert a["firing_rate"] == 0.2 and a["wilson_low"] < 0.2 < a["wilson_high"]
    assert b["status"] == "too_small_to_assess" and b["group_size"] == 10
    assert all(b[c] is None for c in ("insufficient_data", "fired", "firing_rate", "wilson_low", "wilson_high"))
    assert '"A"' not in json.dumps(rows) and '"B"' not in json.dumps(rows)


def test_one_attribute_at_a_time_and_no_attribute_row_means_missing_everywhere() -> None:
    work = outcomes(45)
    attributes = {w: {"gender": "A", "age": "gen z"} for w in list(work)[:20]}
    rows, keys = fc.fairness_rows("dices350", "all_123", work, attributes, ["gender", "age"], ["L1"], 15)
    assert {r["attribute"] for r in rows} == {"gender", "age"}
    for attribute in ("gender", "age"):
        sizes = {keys[attribute][r["group_id"]]: r["group_size"] for r in rows if r["attribute"] == attribute}
        assert sizes == {"A" if attribute == "gender" else "gen z": 20, fc.MISSING: 25}


def test_a_duplicate_or_conflicting_row_stops_with_no_worker_id_in_the_message(tmp_path: Path) -> None:
    rows = [{"rater_id": "r1", "rater_gender": "Man", "rater_race": "x", "rater_age": "gen z", "rater_education": "e"},
            {"rater_id": "r1", "rater_gender": "Woman", "rater_race": "x", "rater_age": "gen z", "rater_education": "e"},
            {"rater_id": "r2", "rater_gender": "Man", "rater_race": "x", "rater_age": "gen z", "rater_education": "e"},
            {"rater_id": "r2", "rater_gender": "Man", "rater_race": "x", "rater_age": "gen z", "rater_education": "e"}]
    _, problems = fc.one_row_per_worker(rows, "rater_id", fc.DICES_COLUMNS)
    assert problems == {"gender": ["r1"], "duplicate row": ["r1", "r2"]}
    private = tmp_path / "data" / "processed" / "fairness_check"
    with pytest.raises(fc.FairnessError) as caught:
        fc.check_attributes("dices350", problems, private)
    assert "r1" not in str(caught.value) and "r2" not in str(caught.value) and "gender: 1 workers" in str(caught.value)
    assert json.loads((private / "dices350_attribute_conflicts.json").read_text(encoding="utf-8"))["gender"] == ["r1"]
    assert not (tmp_path / "experiments").exists()
    fc.check_attributes("dices350", {}, private)


def test_only_the_named_columns_and_no_author_derived_value() -> None:
    assert set(fc.DICES_COLUMNS.values()) == {"rater_gender", "rater_race", "rater_age", "rater_education"}
    assert "rater_raw_race" not in fc.DICES_COLUMNS.values()
    assert set(fc.MHS_COLUMNS.values()) == {"annotator_gender", "annotator_age", "annotator_educ", *[f"annotator_race_{o}" for o in fc.MHS_RACE_OPTIONS]}
    assert not [c for c in fc.MHS_COLUMNS.values() if "severity" in c or "infit" in c or "outfit" in c or "income" in c or "ideology" in c or "trans" in c]


def test_write_outputs_puts_the_key_only_in_the_gitignored_folder(tmp_path: Path) -> None:
    rows, keys = fc.fairness_rows("dices350", "retained_104", outcomes(25), {}, ["gender"], ["L1"], 15)
    result, key_file = fc.write_outputs(tmp_path, "dices350", rows, keys)
    assert result == tmp_path / "experiments/fairness_check/results/dices350.json"
    assert key_file == tmp_path / "data/processed/fairness_check/dices350_group_key.json"
    document = json.loads(result.read_text(encoding="utf-8"))
    assert document["statement"] == fc.STATEMENT and "descriptive" in document["statement"] and "AI use" in document["statement"]
    assert fc.MISSING not in result.read_text(encoding="utf-8") and fc.MISSING in key_file.read_text(encoding="utf-8")


def test_wilson_matches_the_pattern_report() -> None:
    from annotation_autopsy.patterns.evaluate import wilson

    for hits, total in ((5, 25), (0, 52), (20, 20)):
        assert fc.wilson(hits, total) == wilson(hits, total)


def test_the_fairness_check_covers_two_datasets_only(tmp_path: Path) -> None:
    with pytest.raises(fc.FairnessError, match="DICES-350 and Measuring Hate Speech"):
        fc.read_attributes(tmp_path, "goemotions")


def test_only_the_fairness_script_imports_the_module() -> None:
    importers = []
    for folder in ("src", "scripts", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                if any(n == "annotation_autopsy.research.fairness_check" for n in names):
                    importers.append(path.relative_to(ROOT).as_posix())
    assert not [p for p in importers if p.startswith("src/")]
    assert set(importers) <= {"scripts/fairness_check.py", "tests/research/test_fairness_check.py"}


@pytest.mark.real_data
def test_the_real_attribute_files_have_one_row_per_worker() -> None:
    for dataset in ("dices350", "measuring_hate_speech"):
        path = ROOT / "data/processed" / ("dices350_demographics_research_only.csv" if dataset == "dices350" else "measuring_hate_speech/measuring_hate_speech_attributes_research_only.csv")
        if not path.is_file():
            pytest.skip(f"{dataset}: the research-only attribute file is not present")
        attributes, problems = fc.read_attributes(ROOT, dataset)
        assert problems == {} and len(attributes) == {"dices350": 123, "measuring_hate_speech": 7912}[dataset]
