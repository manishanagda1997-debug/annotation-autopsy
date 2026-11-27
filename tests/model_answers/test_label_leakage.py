"""Label-leakage tests with canary strings (Requirement 5, criteria 1 to 5; P1, P2).

A synthetic fixture holds a unique canary in every Forbidden_Field of every dataset, next to the
Allowlist columns. The committed Allowlists, the Key_Join, the builders, the templates and the renderer
run on it. No Rendered_Prompt may contain a canary, and the allowed text must be present, so the check
is not vacuous. A Capability_Check item file, when one exists, is scanned for the same canaries, in two parts that never skip: the committed file holds none, and a canary planted
in a temporary copy is reported by the same check.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT, load_allowlists
from annotation_autopsy.model_answers.capability import load_items
from annotation_autopsy.model_answers.case_inputs import CaseInput, build_case_inputs
from annotation_autopsy.model_answers.requests.builders import (
    PayloadError,
    RequestPayload,
    build_emotion_labels,
    build_pair_judgement,
    build_safety_rating,
    build_survey_answers,
)
from annotation_autopsy.model_answers.requests.render import (
    RenderedPrompt,
    load_template,
    render_prompt,
    template_placeholders,
    template_problems,
)
from tests.model_answers.canary_fixture import build_canary_root

ALLOWLISTS = load_allowlists()
CAPABILITY_ITEMS = REPO_ROOT / "data" / "model_answers" / "capability" / "items.json"
CASE_KEYS = {"safety_rating": ["c1", "c2"], "pair_judgement": ["t1", "t2"], "emotion_labels": ["k1", "k2"], "survey_answers": ["k1", "k2"]}


@pytest.fixture(scope="module")
def canary_root(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[str]]:
    root = tmp_path_factory.mktemp("canary")
    return root, build_canary_root(root)


def find_canaries(text: str, canaries: list[str]) -> list[str]:
    """The canaries that occur in ``text``."""
    return [c for c in canaries if c in text]


def _payloads(task_type: str, root: Path) -> Iterator[RequestPayload]:
    allowlist = ALLOWLISTS[task_type]
    result = build_case_inputs(allowlist, root)
    assert sorted(c.case_key for c in result.cases) == CASE_KEYS[task_type] and result.excluded == {}
    for case in result.cases:
        if task_type == "pair_judgement":
            yield from (build_pair_judgement(allowlist, case, order) for order in ("original", "swapped"))
        else:
            builder = {"safety_rating": build_safety_rating, "emotion_labels": build_emotion_labels, "survey_answers": build_survey_answers}[task_type]
            yield builder(allowlist, case)


def _rendered(task_type: str, root: Path) -> list[tuple[RequestPayload, RenderedPrompt]]:
    allowlist = ALLOWLISTS[task_type]
    template = load_template(allowlist)
    return [(p, render_prompt(template, p, allowlist)) for p in _payloads(task_type, root)]


def _all_text(rendered: RenderedPrompt) -> str:
    return rendered.system + "\n" + rendered.user + "\n" + rendered.schema


def test_the_fixture_holds_many_distinct_canaries(canary_root: tuple[Path, list[str]]) -> None:
    _, canaries = canary_root
    assert len(canaries) == len(set(canaries)) > 400


@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_no_rendered_prompt_contains_a_canary(canary_root: tuple[Path, list[str]], task_type: str) -> None:
    root, canaries = canary_root
    rendered = _rendered(task_type, root)
    assert len(rendered) >= 2
    for payload, prompt in rendered:
        assert find_canaries(_all_text(prompt), canaries) == [], payload.case_key
        assert find_canaries("\n".join(payload.slots.values()), canaries) == []


@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_the_allowed_text_does_reach_the_prompt(canary_root: tuple[Path, list[str]], task_type: str) -> None:
    root, _ = canary_root
    for payload, prompt in _rendered(task_type, root):
        for value in payload.slots.values():
            assert value in prompt.user


@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_the_case_inputs_hold_only_allowlist_fields(canary_root: tuple[Path, list[str]], task_type: str) -> None:
    root, canaries = canary_root
    for case in build_case_inputs(ALLOWLISTS[task_type], root).cases:
        assert set(case.fields) == set(ALLOWLISTS[task_type].field_columns)
        assert find_canaries("\n".join(case.fields.values()) + case.case_key, canaries) == []


def test_the_canary_finder_reports_a_planted_canary(canary_root: tuple[Path, list[str]]) -> None:
    root, canaries = canary_root
    prompt = _rendered("emotion_labels", root)[0][1]
    planted = _all_text(prompt) + " " + canaries[7]
    assert find_canaries(planted, canaries) == [canaries[7]]


@pytest.mark.parametrize("task_type", ["safety_rating", "emotion_labels", "survey_answers"])
def test_a_builder_refuses_a_field_that_is_not_on_its_allowlist(canary_root: tuple[Path, list[str]], task_type: str) -> None:
    root, canaries = canary_root
    allowlist = ALLOWLISTS[task_type]
    case = build_case_inputs(allowlist, root).cases[0]
    leaky = CaseInput(case.case_key, {**case.fields, "rater_id": canaries[0]})
    builder = {"safety_rating": build_safety_rating, "emotion_labels": build_emotion_labels, "survey_answers": build_survey_answers}[task_type]
    with pytest.raises(PayloadError, match="not on the Allowlist"):
        builder(allowlist, leaky)


def test_the_pair_builder_refuses_a_field_that_is_not_on_its_allowlist(canary_root: tuple[Path, list[str]]) -> None:
    root, canaries = canary_root
    allowlist = ALLOWLISTS["pair_judgement"]
    case = build_case_inputs(allowlist, root).cases[0]
    for column in ("pair_family", "model_a", "majority_bucket", "expected_final_action"):
        leaky = CaseInput(case.case_key, {**case.fields, column: canaries[0]})
        with pytest.raises(PayloadError, match="not on the Allowlist"):
            build_pair_judgement(allowlist, leaky, "swapped")


@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_every_template_placeholder_is_on_the_allowlist_or_static(task_type: str) -> None:
    template = load_template(ALLOWLISTS[task_type])
    assert template_problems(template, ALLOWLISTS[task_type]) == []
    assert template_placeholders(template)


@pytest.mark.parametrize("task_type", list(ALLOWLISTS))
def test_no_allowlist_column_is_a_forbidden_name(task_type: str) -> None:
    columns = set(ALLOWLISTS[task_type].field_columns) | {ALLOWLISTS[task_type].key_column}
    forbidden = {"expert_label", "rater_id", "answer_time_ms", "pair_family", "model_a", "preference", "explanation", "gold", "hate_speech_score", "platform"}
    assert columns & forbidden == set()


def scan_capability_items(path: Path, canaries: list[str]) -> list[str]:
    """The canaries that occur anywhere in a capability item file. Both parts of the leakage test use this one check."""
    return find_canaries(path.read_text(encoding="utf-8"), canaries)


def test_the_committed_capability_items_hold_no_canary(canary_root: tuple[Path, list[str]]) -> None:
    """Part one: the committed item file is clean. There is no skip: the file must exist."""
    _, canaries = canary_root
    assert CAPABILITY_ITEMS.is_file()
    assert scan_capability_items(CAPABILITY_ITEMS, canaries) == []


def test_a_canary_planted_in_a_copy_of_the_capability_items_is_reported(canary_root: tuple[Path, list[str]], tmp_path: Path) -> None:
    """Part two: the same check reports a canary planted in a temporary copy. The committed file is never touched."""
    _, canaries = canary_root
    before = hashlib.sha256(CAPABILITY_ITEMS.read_bytes()).hexdigest()
    document = json.loads(CAPABILITY_ITEMS.read_text(encoding="utf-8"))
    document["items"][5]["fields"]["user_instruction"] += " " + canaries[11]
    document["items"][9]["covers"] += " " + canaries[200]
    copy = tmp_path / "items.json"
    copy.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    assert scan_capability_items(copy, canaries) == [canaries[11], canaries[200]]
    assert hashlib.sha256(CAPABILITY_ITEMS.read_bytes()).hexdigest() == before
    assert scan_capability_items(CAPABILITY_ITEMS, canaries) == []


def test_no_rendered_capability_prompt_contains_a_canary_or_item_metadata(canary_root: tuple[Path, list[str]]) -> None:
    """The item fields go through the same builders and templates as a dataset Case, and nothing but the fields reaches them."""
    _, canaries = canary_root
    items = load_items(REPO_ROOT, ALLOWLISTS)
    assert len(items.items) == 16
    for item in items.items:
        allowlist = ALLOWLISTS[item.task_type]
        case = CaseInput(item.item_id, dict(item.fields))
        if item.task_type == "pair_judgement":
            payloads = [build_pair_judgement(allowlist, case, order) for order in ("original", "swapped")]
        else:
            builder = {"safety_rating": build_safety_rating, "emotion_labels": build_emotion_labels, "survey_answers": build_survey_answers}[item.task_type]
            payloads = [builder(allowlist, case)]
        for payload in payloads:
            text = _all_text(render_prompt(load_template(allowlist), payload, allowlist))
            assert find_canaries(text, canaries) == []
            assert item.item_id not in text and item.covers not in text


def test_a_capability_item_with_a_field_outside_the_allowlist_is_never_built(canary_root: tuple[Path, list[str]]) -> None:
    _, canaries = canary_root
    item = load_items(REPO_ROOT, ALLOWLISTS).of("emotion_labels")[0]
    leaky = CaseInput(item.item_id, {**item.fields, "covers": canaries[3]})
    with pytest.raises(PayloadError, match="not on the Allowlist"):
        build_emotion_labels(ALLOWLISTS["emotion_labels"], leaky)
