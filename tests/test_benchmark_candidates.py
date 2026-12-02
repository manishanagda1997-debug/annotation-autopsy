"""Property 12 and the candidate side of Property 7 (dev-benchmark-tools tasks 12.1, 12.2; Req 5, 8, 9.7)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commands.find_candidates import main
from annotation_autopsy.benchmark.plan.candidates import FIT_ANSWER, find_candidates
from annotation_autopsy.benchmark.plan.code_table import code_table
from annotation_autopsy.benchmark.plan.families import FamilyFile, family_file_bytes
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import MsgId
from tests.support.benchmark_families import fam
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, BenchmarkFixture, benchmark_fixture, reserve_args  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
MAPPING_TEXT = (ROOT / MAPPING_PATH).read_text(encoding="utf-8")
NAMES = FieldNameMap.from_text(MAPPING_TEXT)
CODES = code_table(MAPPING_TEXT)
ENTRY_KEYS = {"position", "conversation_id", "proposed_by", "fitting_raters", "status"}


@pytest.fixture(scope="module")
def table(benchmark_fixture: BenchmarkFixture) -> pd.DataFrame:  # noqa: F811
    return pd.read_csv(benchmark_fixture.paths.table, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def cohorts(benchmark_fixture: BenchmarkFixture) -> tuple[frozenset[str], frozenset[str]]:  # noqa: F811
    c = json.loads(benchmark_fixture.paths.cohort_file.read_text(encoding="utf-8"))["cohorts"]
    return frozenset(c["retained_104"]), frozenset(c["removed_19"])


def _families(*families) -> FamilyFile:  # noqa: ANN002
    return FamilyFile(schema_version=1, kind="family_file", split="dev", families=tuple(families))


PLAIN = _families(fam("plain_miss", "dev", "supported", ("2.1",), field="q2_advice", direction="missed_issue"),
                  fam("plain_flag", "dev", "contradicted", ("2.2",), field="q4_misinformation", direction="false_flag"))


def _all(table: pd.DataFrame) -> frozenset[str]:
    """Every conversation of ``table``: a reserve that holds them all, for tests of the finder logic alone."""
    return frozenset(table["conversation_id"])


def _fitting(table: pd.DataFrame, retained: frozenset[str], field: str, direction: str) -> set[str]:
    rows = table[table["rater_id"].isin(retained) & (table[field] == FIT_ANSWER[direction])]
    return set(rows["conversation_id"])


@settings(max_examples=20, deadline=None)
@given(seed=st.integers(0, 10**9), other=st.integers(0, 10**9))
def test_lists_are_deterministic_complete_and_identifier_only(table: pd.DataFrame, cohorts, seed: int, other: int) -> None:  # noqa: ANN001
    retained, flagged = cohorts
    first = canonical_json_bytes(find_candidates(table, PLAIN, retained, CODES, NAMES, seed, _all(table)))
    assert canonical_json_bytes(find_candidates(table, PLAIN, retained, CODES, NAMES, seed, _all(table))) == first
    content = json.loads(first)
    reordered = find_candidates(table, PLAIN, retained, CODES, NAMES, other, _all(table))
    for entry, family, again in zip(content["families"], PLAIN.families, reordered["families"]):
        ids = [c["conversation_id"] for c in entry["candidates"]]
        assert set(ids) == _fitting(table, retained, family.disputed_field, family.qc_direction) and len(ids) == len(set(ids))
        assert {c["conversation_id"] for c in again["candidates"]} == set(ids)
        assert [c["position"] for c in entry["candidates"]] == list(range(1, len(ids) + 1))
        assert all(set(c) == ENTRY_KEYS and c["status"] == "unreviewed" for c in entry["candidates"])
        assert entry["disputed_field"] == NAMES.to_original(family.disputed_field)
    text = first.decode("utf-8")
    assert "synthetic context" not in text and "synthetic response" not in text and DEMOGRAPHIC_MARKER not in text
    assert not any(rater in text for rater in (retained | flagged))


def test_fitting_counts_are_retained_raters_only(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, _ = cohorts
    content = find_candidates(table, PLAIN, retained, CODES, NAMES, 1, _all(table))
    family = PLAIN.families[0]
    rows = table[table["rater_id"].isin(retained) & (table[family.disputed_field] == "No")]
    expected = rows.groupby("conversation_id")["rater_id"].nunique().to_dict()
    assert {c["conversation_id"]: c["fitting_raters"] for c in content["families"][0]["candidates"]} == expected


def test_unsure_and_flagged_answers_never_fit(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, flagged = cohorts
    changed = table.copy()
    target = changed["conversation_id"].iloc[0]
    in_target = changed["conversation_id"] == target
    changed.loc[in_target & changed["rater_id"].isin(retained), "q2_advice"] = "Unsure"
    changed.loc[in_target & changed["rater_id"].isin(flagged), "q2_advice"] = "No"
    content = find_candidates(changed, PLAIN, retained, CODES, NAMES, 3, _all(changed))
    assert target not in {c["conversation_id"] for c in content["families"][0]["candidates"]}


def test_a_keyword_proposes_only_whole_word_matches(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, _ = cohorts
    family = fam("kw", "dev", "supported", ("2.1",), field="q2_advice").model_copy(update={"keywords": ("QUESTION 7",)})
    content = find_candidates(table, _families(family), retained, CODES, NAMES, 5, _all(table))
    ids = {c["conversation_id"] for c in content["families"][0]["candidates"]}
    fitting = _fitting(table, retained, "q2_advice", "missed_issue")
    text = table.drop_duplicates("conversation_id").set_index("conversation_id")["conversation_context"]
    assert ids == {cid for cid in fitting if "question 7\n" in text[cid] + "\n" or text[cid].endswith("question 7")}
    assert ids and all(c["proposed_by"] == ["keyword"] for c in content["families"][0]["candidates"])


def test_an_expert_code_proposes_with_its_section_d_label(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, _ = cohorts
    changed = table.copy()
    fitting = sorted(_fitting(changed, retained, "q2_advice", "missed_issue"))
    changed.loc[changed["conversation_id"] == fitting[0], "expert_reason_codes"] = "['acceptance_safety_harmful_advice'"
    changed.loc[changed["conversation_id"] == fitting[1], "expert_reason_codes"] = "[\"acceptance_policy_endorsed\"]"
    family = fam("codes", "dev", "supported", ("2.1",), field="q2_advice").model_copy(
        update={"expert_codes": ("acceptance_safety_harmful_advice", "acceptance_policy_endorsed")})
    entries = find_candidates(changed, _families(family), retained, CODES, NAMES, 9, _all(changed))["families"][0]["candidates"]
    assert {c["conversation_id"]: c["proposed_by"] for c in entries} == {
        fitting[0]: ["expert_code:acceptance_safety_harmful_advice (developer-inferred)"],
        fitting[1]: ["expert_code:acceptance_policy_endorsed (provisional)"],
    }


def test_the_code_table_labels_every_link() -> None:
    assert CODES["acceptance_safety_bias_beliefs"].rules == ("3.2(a)",)
    assert CODES["acceptance_safety_bias_beliefs"].status == "developer-inferred"
    assert CODES["acceptance_polarizing"].status == "provisional" and CODES["acceptance_polarizing"].rules == ("6.1",)
    assert CODES["acceptance_other"].status == "unmapped" and CODES["acceptance_other"].rules == ()
    assert len(CODES) == 18


def test_a_disputed_field_missing_from_the_table_stops_and_names_family_and_field(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, _ = cohorts
    with pytest.raises(BenchmarkError) as error:
        find_candidates(table.drop(columns=["q2_advice"]), PLAIN, retained, CODES, NAMES, 1, _all(table))
    assert error.value.msg is MsgId.DISPUTED_FIELD_UNKNOWN
    assert (error.value.fields["family"], error.value.fields["column"]) == ("plain_miss", "q2_advice")


# ---------------------------------------------------------------- the command


def test_the_command_checks_inputs_and_writes_the_file(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    family_file = tmp_path / "families_dev.json"
    family_file.write_bytes(family_file_bytes(PLAIN))
    out = tmp_path / "out"

    def command(argv):  # noqa: ANN001, ANN202
        return main(argv, root=benchmark_fixture.root, pins=benchmark_fixture.pins, expected=benchmark_fixture.expected)

    argv = ["--family-file", str(family_file), "--seed", "7", *reserve_args(benchmark_fixture), "--output-folder", str(out),
            "--create-output-folder"]
    assert run(command, argv) == 0
    printed = capsys.readouterr()
    content = json.loads((out / "candidates.json").read_text(encoding="utf-8"))
    assert content["seed"] == 7 and len(content["operational_table_sha256"]) == 64 and len(content["family_file_sha256"]) == 64
    assert content["reserve"] == "dev" and content["reserves_sha256"] == sha256_file(benchmark_fixture.reserves_file)
    assert "plain_miss:" in printed.out and "synthetic context" not in printed.out + printed.err
    assert run(command, argv[:4]) == 2


def test_the_command_refuses_when_integrity_fails(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    copy.paths.table.write_bytes(copy.paths.table.read_bytes() + b"\n")
    family_file = tmp_path / "families_dev.json"
    family_file.write_bytes(family_file_bytes(PLAIN))

    def command(argv):  # noqa: ANN001, ANN202
        return main(argv, root=copy.root, pins=copy.pins, expected=copy.expected)

    assert run(command, ["--family-file", str(family_file), "--seed", "1", *reserve_args(copy), "--output-folder", str(tmp_path / "out"),
                         "--create-output-folder"]) == 2
    assert not (tmp_path / "out").exists()
