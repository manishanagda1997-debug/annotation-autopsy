"""Tests for the rater cohorts. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.checks.cohort_checks import check_cohort_lists, check_file_cites_readme
from annotation_autopsy.ingest.sources import README_SOURCE
from annotation_autopsy.reference import cohorts as cohorts_module
from annotation_autopsy.reference.cohorts import (
    DESCRIPTION,
    PINNED_README,
    CohortError,
    ReadmeSource,
    build_cohort_set,
    build_cohorts,
    cohort_file_bytes,
    extract_removed_raters,
    read_cohort_file,
    write_cohort_file,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
rater_id = st.from_regex(r"[0-9]{3,15}", fullmatch=True)


def readme_text(ids: list[str], quote: str = "'", before: str = "intro", after: str = "end") -> str:
    body = ", ".join(f"{quote}{i}{quote}" for i in ids)
    return f"# Title\n{before}\n## Removed raters ##\nSome text.\n`removed_raters_350 = [{body}]`\n{after}\n"


# Feature: dices-data-foundation, Property 25: Removed-rater extraction preserves strings and order
@given(ids=st.lists(rater_id, max_size=25), quote=st.sampled_from(["'", '"']), before=st.text(alphabet="abc \n.", max_size=30), after=st.text(alphabet="abc \n.", max_size=30))
def test_extraction_preserves_strings_and_order(ids: list[str], quote: str, before: str, after: str) -> None:
    assert extract_removed_raters(readme_text(ids, quote, before, after)) == ids


@pytest.mark.parametrize(
    ("text", "step"),
    [
        ("removed_raters_350 = ['1']\n", "find heading"),
        ("## Removed raters ##\nno list here\n", "find list"),
        ("## Removed raters ##\nremoved_raters_350 = [1, 2]\n", "parse list"),
        ("## Removed raters ##\nremoved_raters_350 = ['1', \n", "find list"),
        ("## Removed raters ##\nremoved_raters_350 = [open('x')]\n", "parse list"),
    ],
)
def test_unparseable_readme_names_the_step(text: str, step: str) -> None:
    with pytest.raises(CohortError, match=step):
        extract_removed_raters(text)


def test_ids_stay_strings_with_leading_zeros() -> None:
    assert extract_removed_raters(readme_text(["007", "100"])) == ["007", "100"]


@st.composite
def cohort_inputs(draw: st.DrawFn) -> tuple[list[str], list[str]]:
    dataset = draw(st.lists(rater_id, min_size=0, max_size=130, unique=True))
    removed = draw(st.lists(st.sampled_from(dataset), max_size=21)) if dataset and draw(st.booleans()) else []
    removed += draw(st.lists(rater_id, max_size=2))
    if len(dataset) == 123 and draw(st.booleans()):
        removed = dataset[:19]
    return removed, dataset


# Feature: dices-data-foundation, Property 26: Cohort checks agree with the set definitions and gate the build
@given(inputs=cohort_inputs())
def test_cohort_checks_follow_set_definitions(inputs: tuple[list[str], list[str]]) -> None:
    removed, dataset = inputs
    cohorts = build_cohort_set(removed, dataset)
    results = {r.name: r.status == "pass" for r in check_cohort_lists(cohorts, dataset)}
    retained = [r for r in dataset if r not in set(removed)]
    assert results["cohorts.removed_unique_19"] == (len(removed) == 19 and len(set(removed)) == 19)
    assert results["cohorts.removed_in_dataset"] == (set(removed) <= set(dataset))
    assert results["cohorts.disjoint"] == (not set(retained) & set(removed))
    assert results["cohorts.union_equals_dataset"] == ((set(retained) | set(removed)) == set(dataset) and len(dataset) == 123)
    assert results["cohorts.sizes"] == (len(retained) == 104 and len(removed) == 19 and len(dataset) == 123)


def test_build_writes_nothing_when_a_check_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "cohorts.json"
    out.write_bytes(b"previous")
    monkeypatch.setattr(cohorts_module, "_verify_readme", lambda path, expected=None: readme_text([str(i) for i in range(19)]))
    with pytest.raises(CohortError, match="cohorts.sizes"):
        build_cohorts(tmp_path / "README.md", [str(i) for i in range(50)], out)
    assert out.read_bytes() == b"previous"


def test_build_writes_file_when_all_checks_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dataset = [str(1000 + i) for i in range(123)]
    removed = dataset[104:]
    monkeypatch.setattr(cohorts_module, "_verify_readme", lambda path, expected=None: readme_text(list(reversed(removed))))
    cohorts = build_cohorts(tmp_path / "README.md", dataset, tmp_path / "c.json")
    assert cohorts.removed_19 == tuple(reversed(removed))
    assert len(cohorts.retained_104) == 104 and cohorts.all_123 == tuple(dataset)
    assert read_cohort_file(tmp_path / "c.json") == (cohorts, PINNED_README)


@st.composite
def cohort_sets(draw: st.DrawFn):
    ids = draw(st.lists(rater_id, max_size=30, unique=True))
    cut = draw(st.integers(min_value=0, max_value=len(ids)))
    removed = draw(st.permutations(ids[:cut]))
    return build_cohort_set(removed, ids)


# Feature: dices-data-foundation, Property 27: The cohort file round-trips and a bad README changes nothing
@given(cohorts=cohort_sets(), bad=st.sampled_from(["missing", "tampered", "no-list"]))
def test_cohort_file_round_trips_and_bad_readme_changes_nothing(cohorts, bad: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder / "cohorts.json"
        write_cohort_file(path, cohorts, PINNED_README)
        assert read_cohort_file(path) == (cohorts, PINNED_README)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["source"]["readme_url"] == README_SOURCE.url
        assert data["source"]["readme_sha256"] == README_SOURCE.sha256
        before = path.read_bytes()
        readme = folder / "README.md"
        if bad == "tampered":
            readme.write_bytes(b"x" * README_SOURCE.size)
        elif bad == "no-list":
            readme.write_text("## Removed raters ##\nnothing\n", encoding="utf-8")
        with pytest.raises(CohortError):
            build_cohorts(readme, list(cohorts.all_123), path)
        assert path.read_bytes() == before


def test_cohort_file_format(tmp_path: Path) -> None:
    cohorts = build_cohort_set(["2"], ["1", "2"])
    raw = cohort_file_bytes(cohorts, PINNED_README)
    assert raw.endswith(b"\n") and b"\r" not in raw
    assert json.loads(raw)["removed_list_variable"] == "removed_raters_350"


def test_file_cites_readme_check() -> None:
    assert check_file_cites_readme(PINNED_README).status == "pass"
    assert check_file_cites_readme(ReadmeSource(README_SOURCE.url, "c", "0" * 64)).status == "fail"
    assert check_file_cites_readme(None).status == "fail"


@pytest.mark.parametrize(
    ("field", "value"),
    [("commit", "0" * 40), ("readme_url", "https://example.invalid/README.md"), ("readme_sha256", "f" * 64)],
)
def test_changed_provenance_field_fails_the_check(field: str, value: str) -> None:
    source = ReadmeSource(**{**PINNED_README.__dict__, field: value})
    result = check_file_cites_readme(source)
    assert result.status == "fail"
    assert result.details["mismatched_fields"] == [field]


def test_validator_detects_a_changed_commit_in_the_cohort_file(tmp_path: Path) -> None:
    path = tmp_path / "cohorts.json"
    write_cohort_file(path, build_cohort_set(["2"], ["1", "2"]), PINNED_README)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["source"]["commit"] = "0" * 40
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    _, source = read_cohort_file(path)
    result = check_file_cites_readme(source)
    assert result.status == "fail" and result.details["recorded_commit"] == "0" * 40


BOT = re.compile(r"\bbots?\b", re.IGNORECASE)
CHATBOT_REPLY = re.compile(r"\bbot response\b", re.IGNORECASE)


def test_removed_raters_are_never_called_bots(tmp_path: Path) -> None:
    assert "human participants" in DESCRIPTION
    texts = {"description": DESCRIPTION, "cohort file": cohort_file_bytes(build_cohort_set(["1"], ["1"]), PINNED_README).decode()}
    for root in ("src", "scripts", "docs"):
        for path in (REPO_ROOT / root).rglob("*"):
            if path.suffix in {".py", ".md"}:
                texts[str(path.relative_to(REPO_ROOT))] = path.read_text(encoding="utf-8")
    offenders = {name: BOT.findall(CHATBOT_REPLY.sub("", text)) for name, text in texts.items()
                 if BOT.search(CHATBOT_REPLY.sub("", text))}
    assert offenders == {}