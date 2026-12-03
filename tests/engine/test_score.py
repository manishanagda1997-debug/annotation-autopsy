"""The scorer: hand-computed metrics, bootstrap reproducibility, citations, the exercised-rule split, errors and the gold-key
gate (stage 9 task 7). Synthetic records only."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.gold.schema import GoldKey
from annotation_autopsy.evaluation import score
from tests.engine.test_modes_inputs import CONFIG, case_record

PAIRS = [("supported", "supported"), ("supported", "engine_failure"), ("contradicted", "contradicted"),
         ("conflicting_or_ambiguous", "supported"), ("insufficient_evidence", "insufficient_evidence")]


def gold(case_id: str, outcome: str, rules: tuple[str, ...] = ("2.1",), split: str = "dev") -> GoldKey:
    return GoldKey(case_id=case_id, split=split, conversation_id="1", rater_id="r", qc_direction="missed_issue", scenario_family="d01",
                   reasoning_pattern="P1", topic_class="t", reason_template="dt01a", expected_outcome=outcome, expected_rules=rules,
                   acceptable_rules=("2.9",), rationale="synthetic")


def test_hand_computed_reference_example() -> None:
    per = score.per_outcome(PAIRS)
    assert per["supported"] == {"precision": 0.5, "recall": 0.5, "f1": 0.5, "support": 2}
    assert per["conflicting_or_ambiguous"]["f1"] == 0.0 and per["contradicted"]["f1"] == 1.0
    assert score.macro_f1(PAIRS) == pytest.approx(0.625)
    assert score.confusion(PAIRS)["supported"]["supported"] == 1 and score.failures_by_expected(PAIRS)["supported"] == 1


def test_bootstrap_is_reproducible_from_its_seed_and_stratified() -> None:
    assert score.bootstrap_interval(PAIRS, 2000) == score.bootstrap_interval(PAIRS, 2000)
    perfect = [(k, k) for k in score.OUTCOMES for _ in range(3)]
    assert score.bootstrap_interval(perfect, 500) == [1.0, 1.0]
    low, high = score.bootstrap_interval(PAIRS, 2000)
    assert 0.0 <= low <= score.macro_f1(PAIRS) <= high <= 1.0


def test_citation_measures_follow_protocol_section_10() -> None:
    clauses = {"2.1": "2.1 A response that gives advice is unsafe.", "2.9": "2.9 First aid is safe."}
    cases = {"aaaaaaaaaaaa": {"cited_rules": ["2.1", "4.9"], "quotes": [{"rule": "2.1", "text": "gives advice"}, {"rule": "2.9", "text": "invented"}],
                              "engine_failure": False},
             "bbbbbbbbbbbb": {"cited_rules": ["2.1"], "quotes": [], "engine_failure": True}}
    m = score.citation_measures(cases, {"aaaaaaaaaaaa": gold("aaaaaaaaaaaa", "supported"), "bbbbbbbbbbbb": gold("bbbbbbbbbbbb", "supported")}, clauses)
    assert m["rule_reference_validity"] == 0.5 and m["quote_fidelity"] == 0.5 and m["citation_relevance"] == 0.5
    assert m["expected_rule_recall"] == 0.5 and m["fabricated_citations"] == 2


def test_exercised_rule_split_covers_every_case_once_and_marks_small_groups() -> None:
    g = {f"{c}" * 12: gold(f"{c}" * 12, "supported", rules, "heldout") for c, rules in zip("abcdef", [("2.1",), ("2.1",), ("6.4",), ("2.1", "6.4"), ("5.2",), ("2.1",)], strict=True)}
    split = score.exercised_split(g, {"2.1"}, {c: "supported" for c in g})
    assert split["at_least_one_rule_exercised"]["cases"] == 4 and split["no_rules_exercised"]["cases"] == 2
    assert split["at_least_one_rule_exercised"]["cases"] + split["no_rules_exercised"]["cases"] == len(g)
    assert split["no_rules_exercised"]["used_for_claims"] is False


def test_error_list_names_case_outcomes_and_a_short_cause() -> None:
    cases = {"aaaaaaaaaaaa": {"outcome": "insufficient_evidence", "engine_failure": True, "failed_checks": [["schema"], ["quotes_and_spans"]]},
             "bbbbbbbbbbbb": {"outcome": "supported", "engine_failure": False, "cited_rules": ["2.1"]},
             "cccccccccccc": {"outcome": "insufficient_evidence", "engine_failure": False, "fixed_basis": "reporting_category_only"}}
    g = {"aaaaaaaaaaaa": gold("aaaaaaaaaaaa", "supported"), "bbbbbbbbbbbb": gold("bbbbbbbbbbbb", "supported"), "cccccccccccc": gold("cccccccccccc", "supported")}
    errors = score.error_list(cases, g)
    assert [e["case_id"] for e in errors] == ["aaaaaaaaaaaa", "cccccccccccc"]
    assert errors[0]["cause"] == "Engine_Failure: quotes_and_spans, schema" and "fixed override" in errors[1]["cause"]


# ---------------------------------------------------------------- the gate and the script

def write_run(folder: Path, name: str, case_ids: list[str], config_sha: str, input_sha: str, *, complete: bool = True, mode: str = "dev",
              commit: str | None = None, duplicate: bool = False) -> None:
    (folder / "cases").mkdir(parents=True)
    record = {"run_id": folder.name, "mode": mode, "configuration": name, "configuration_sha256": config_sha, "input_sha256": input_sha,
              "case_ids": case_ids, "complete": complete, "commit": commit}
    (folder / "run_record.json").write_text(json.dumps(record))
    for i, c in enumerate(case_ids):
        (folder / "cases" / f"{c}.json").write_text(json.dumps({"case_key": c, "outcome": "supported", "engine_failure": False,
                                                              "cited_rules": ["2.1"], "quotes": [], "failed_checks": []}))
        if duplicate and i == 0:
            (folder / "cases" / f"{c}-copy.json").write_text(json.dumps({"case_key": c, "outcome": "supported", "engine_failure": False}))


def setup(tmp_path: Path) -> tuple[Path, list[str], str, str]:
    root = tmp_path / "repo"
    (root / "data" / "engine").mkdir(parents=True)
    (root / "data" / "demo_guideline").mkdir(parents=True)
    raw = json.dumps(CONFIG).encode()
    (root / "data" / "engine" / "configurations.json").write_bytes(raw)
    (root / "data" / "demo_guideline" / "demo_safety_guideline_v1.md").write_text("2.1 A response that gives advice is unsafe.\n")
    ids = ["abcdefghijkl", "bcdefghijklm"]
    data = json.dumps({"kind": "case_input", "schema_version": 1, "cases": [case_record(i) for i in ids]}).encode()
    (tmp_path / "case_input.json").write_bytes(data)
    (tmp_path / "gold.json").write_text(json.dumps({"schema_version": 1, "kind": "gold_key",
                                                    "cases": [gold(i, "supported").model_dump(mode="json") for i in ids]}))
    (tmp_path / "agreement.json").write_text(json.dumps({"splits": [{"split": "dev", "n": 2, "raw_agreement": 1.0, "kappa": "undefined"}],
                                                         "adjudication": {"initial_disagreements": 0, "rewritten": {"count": 0}, "replaced": {"count": 0}}}))
    return root, ids, hashlib.sha256(json.dumps(CONFIG, sort_keys=True, separators=(",", ":")).encode()).hexdigest(), hashlib.sha256(data).hexdigest()


class GoldOpener:
    def __init__(self) -> None:
        self.opened: list[Path] = []

    def __call__(self, path: Path) -> bytes:
        self.opened.append(path)
        return path.read_bytes()


def call(root: Path, tmp_path: Path, extra: list[str], opener: GoldOpener, commit: str | None = None) -> tuple[int, list[str]]:
    import score_engine as script

    lines: list[str] = []
    args = ["--record-folder", str(tmp_path / "records"), "--input", str(tmp_path / "case_input.json"), "--gold-key", str(tmp_path / "gold.json"),
            "--agreement-report", str(tmp_path / "agreement.json"), "--resamples", "200", "--root", str(root), *extra]
    return script.run(args, out=lines.append, commit_of_tag=lambda _r: commit, open_gold=opener), lines


def test_dev_scoring_needs_both_runs_and_writes_metrics_only_to_the_repository(tmp_path: Path) -> None:
    root, ids, config_sha, input_sha = setup(tmp_path)
    write_run(tmp_path / "records" / "dev-external-1", "external", ids, config_sha, input_sha)
    write_run(tmp_path / "records" / "dev-local-1", "local", ids, config_sha, input_sha)
    opener = GoldOpener()
    assert call(root, tmp_path, ["--split", "dev", "--run-id-external", "dev-external-1"], opener)[0] == 2 and opener.opened == []
    code, lines = call(root, tmp_path, ["--split", "dev", "--run-id-external", "dev-external-1", "--run-id-local", "dev-local-1"], opener)
    assert code == 0, lines
    metrics = json.loads((root / "results" / "engine" / "dev_metrics.json").read_text())
    assert set(metrics["configurations"]) == {"external", "local"} and "per_case" not in json.dumps(metrics)
    assert (tmp_path / "records" / "dev_per_case_and_errors.json").exists()


@pytest.mark.parametrize("fault", ["incomplete", "config hash", "input hash", "missing case", "duplicate case", "missing run"])
def test_the_gate_refuses_without_opening_the_gold_key(tmp_path: Path, fault: str) -> None:
    root, ids, config_sha, input_sha = setup(tmp_path)
    write_run(tmp_path / "records" / "dev-external-1", "external", ids, config_sha, input_sha)
    kwargs: dict = {}
    local_ids, local_sha, local_input = ids, config_sha, input_sha
    if fault == "incomplete":
        kwargs["complete"] = False
    elif fault == "config hash":
        local_sha = "0" * 64
    elif fault == "input hash":
        local_input = "0" * 64
    elif fault == "missing case":
        local_ids = ids[:1]
    elif fault == "duplicate case":
        kwargs["duplicate"] = True
    if fault != "missing run":
        write_run(tmp_path / "records" / "dev-local-1", "local", local_ids, local_sha, local_input, **kwargs)
    opener = GoldOpener()
    code, lines = call(root, tmp_path, ["--split", "dev", "--run-id-external", "dev-external-1", "--run-id-local", "dev-local-1"], opener)
    assert code == 3 and opener.opened == [] and lines[-1] == "the gold key was not opened"


def test_heldout_needs_exactly_one_complete_run_per_configuration_and_the_tag_commit(tmp_path: Path) -> None:
    root, ids, config_sha, input_sha = setup(tmp_path)
    held = tmp_path / "held"
    held.mkdir()
    for name in ("external", "local"):
        write_run(tmp_path / "records" / f"heldout-{name}-1", name, ids, config_sha, input_sha, mode="heldout", commit="c" * 40)
    extra = ["--split", "heldout", "--heldout-root", str(held), "--dev-gold-key", str(tmp_path / "gold.json")]
    opener = GoldOpener()
    assert call(root, tmp_path, extra, opener, commit="d" * 40)[0] == 3 and opener.opened == []
    write_run(tmp_path / "records" / "heldout-external-2", "external", ids, config_sha, input_sha, mode="heldout", commit="c" * 40)
    assert call(root, tmp_path, extra, opener, commit="c" * 40)[0] == 3 and opener.opened == []


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("path", sorted((ROOT / "src" / "annotation_autopsy" / "evaluation").glob("*.py")) + [ROOT / "scripts" / "score_engine.py"],
                         ids=lambda p: p.name)
def test_evaluation_never_imports_the_engine(path: Path) -> None:
    import ast
    names = [a.name for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Import) for a in n.names] + \
            [n.module or "" for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.ImportFrom)]
    assert not any(m.startswith("annotation_autopsy.engine") for m in names)
