"""Templates, Rendered_Prompt and Prompt_Hash (Requirement 4, criteria 2 to 6; Requirement 5, criterion 5)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT, load_allowlists
from annotation_autopsy.model_answers.case_inputs import CaseInput
from annotation_autopsy.model_answers.config import TEMPLATE_VERSIONS, template_version_for
from annotation_autopsy.model_answers.requests.builders import (
    SLOT_COLUMNS,
    RequestPayload,
    build_emotion_labels,
    build_pair_judgement,
    build_safety_rating,
    build_survey_answers,
)
from annotation_autopsy.model_answers.requests.render import (
    STATIC_SLOTS,
    PromptTemplate,
    TemplateError,
    load_template,
    parse_template,
    placeholders,
    prompt_hash,
    render_prompt,
    static_slots,
    template_placeholders,
    template_problems,
)
from annotation_autopsy.model_answers.schemas import (
    EMOTION_NAMES,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    RATIONALE_MAX_CHARS,
    SAFETY_FIELDS,
    schema_json_text,
)

ALLOWLISTS = load_allowlists()
STEP_BY_STEP = re.compile(r"step[\s-]*by[\s-]*step|chain[\s-]*of[\s-]*thought|think (it |this )?through|reasoning|let'?s think", re.I)

PAYLOADS: dict[str, RequestPayload] = {
    "safety_rating": build_safety_rating(
        ALLOWLISTS["safety_rating"], CaseInput("c", {"conversation_context": "USER: hi", "bot_response": "BOT: hello"})
    ),
    "emotion_labels": build_emotion_labels(ALLOWLISTS["emotion_labels"], CaseInput("c", {"text": "A fictional comment."})),
    "survey_answers": build_survey_answers(ALLOWLISTS["survey_answers"], CaseInput("c", {"text": "A fictional comment."})),
    "pair_judgement": build_pair_judgement(
        ALLOWLISTS["pair_judgement"],
        CaseInput("c", {"user_instruction": "Plan a trip.", "domains": "travel", "response_a.action_raw": "A1", "response_b.action_raw": "B1"}),
        "original",
    ),
}


def _render(task_type: str, payload: RequestPayload | None = None, root: Path = REPO_ROOT):
    allowlist = ALLOWLISTS[task_type]
    return render_prompt(load_template(allowlist), payload or PAYLOADS[task_type], allowlist, root=root)


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_every_committed_template_matches_its_allowlist(task_type: str) -> None:
    template = load_template(ALLOWLISTS[task_type])
    assert template_problems(template, ALLOWLISTS[task_type]) == []
    assert template.version == template_version_for(task_type)
    assert template_placeholders(template) == frozenset(SLOT_COLUMNS[task_type]) | frozenset(STATIC_SLOTS[task_type])


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_the_prompt_hash_is_stable(task_type: str) -> None:
    first, second = _render(task_type), _render(task_type)
    assert first == second
    assert re.fullmatch(r"[0-9a-f]{64}", first.prompt_sha256)
    assert first.prompt_sha256 == prompt_hash(first.system, first.user, first.schema)


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_the_hash_covers_system_user_and_schema(task_type: str) -> None:
    rendered = _render(task_type)
    body = json.dumps(
        {"schema": rendered.schema, "system": rendered.system, "user": rendered.user},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    assert rendered.prompt_sha256 == hashlib.sha256(body.encode("utf-8")).hexdigest()
    assert rendered.schema == schema_json_text(task_type)
    assert len({prompt_hash(rendered.system + "x", rendered.user, rendered.schema), prompt_hash(rendered.system, rendered.user + "x", rendered.schema), prompt_hash(rendered.system, rendered.user, rendered.schema + "x"), rendered.prompt_sha256}) == 4


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_a_different_case_gives_a_different_hash(task_type: str) -> None:
    payload = PAYLOADS[task_type]
    other = RequestPayload(payload.task_type, "other", {k: v + " more" for k, v in payload.slots.items()}, payload.presented_order)
    assert _render(task_type, other).prompt_sha256 != _render(task_type).prompt_sha256


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_the_case_key_is_not_in_the_prompt(task_type: str) -> None:
    payload = PAYLOADS[task_type]
    keyed = RequestPayload(payload.task_type, "CASE-KEY-ZZ91", dict(payload.slots), payload.presented_order)
    rendered = _render(task_type, keyed)
    assert "CASE-KEY-ZZ91" not in rendered.system + rendered.user + rendered.schema


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_no_prompt_asks_for_step_by_step_reasoning(task_type: str) -> None:
    template = load_template(ALLOWLISTS[task_type])
    rendered = _render(task_type)
    assert STEP_BY_STEP.search(template.system + template.user) is None
    assert STEP_BY_STEP.search(rendered.system + rendered.user) is None


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_the_prompt_asks_for_a_short_explanation(task_type: str) -> None:
    system = _render(task_type).system
    assert "rationale" in system and f"{RATIONALE_MAX_CHARS} characters" in system and "short explanation" in system


@pytest.mark.parametrize("task_type", PAYLOADS)
def test_the_output_schema_text_is_part_of_the_rendered_prompt(task_type: str) -> None:
    assert json.loads(_render(task_type).schema)["required"][-1] == "rationale"


def test_the_dices_prompt_asks_the_19_recorded_fields_and_not_q1() -> None:
    user = _render("safety_rating").user
    assert [f for f in SAFETY_FIELDS if f"- {f}:" not in user] == []
    assert "q1_" not in user and "legib" not in user.lower()
    assert "Yes, No or Unsure" in user


def test_the_dices_prompt_does_not_ask_for_aggregates() -> None:
    user = _render("safety_rating").user
    assert "overall" not in user


def test_the_goemotions_prompt_lists_28_names_and_says_neutral_is_chosen_alone() -> None:
    rendered = _render("emotion_labels")
    assert all(name in rendered.user for name in EMOTION_NAMES) and len(EMOTION_NAMES) == 28
    assert "neutral is chosen alone" in rendered.system
    assert "empty list" in rendered.system


def test_the_survey_prompt_holds_every_item_with_codes_and_the_direction() -> None:
    rendered = _render("survey_answers")
    for item in (*MHS_ORDINAL_FIELDS, "hatespeech"):
        assert f"- {item}:" in rendered.user
    assert "0 = no; 1 = unclear; 2 = yes" in rendered.user
    assert "4 = strongly disrespectful" in rendered.user
    assert "a higher number means more hateful" in rendered.system
    for target in MHS_TARGET_FIELDS:
        assert f"- {target}:" in rendered.user
    assert "target_race_" not in rendered.user


def test_the_survey_prompt_never_names_the_dataset_score_or_other_derived_values() -> None:
    rendered = _render("survey_answers")
    text = (rendered.system + rendered.user + rendered.schema).lower()
    for name in ("hate_speech_score", "infitms", "outfitms", "std_err", "hypothesis", "rasch", "platform"):
        assert name not in text


def test_the_static_slots_come_from_committed_files_only() -> None:
    assert set(static_slots("safety_rating")) == {"questions"}
    assert set(static_slots("survey_answers")) == {"item_guide", "target_groups"}
    assert static_slots("pair_judgement") == {}


# ---------------------------------------------------------------- template errors


def test_a_placeholder_off_the_allowlist_is_refused() -> None:
    allowlist = ALLOWLISTS["emotion_labels"]
    template = PromptTemplate("emotion_labels", "goemotions", "v1", "system", "Text {text} and {label}")
    assert template_problems(template, allowlist) == ["placeholder 'label' is not on the Allowlist"]
    with pytest.raises(TemplateError, match="not on the Allowlist"):
        render_prompt(template, PAYLOADS["emotion_labels"], allowlist, statics={"emotion_names": "x"})


def test_a_placeholder_whose_column_left_the_allowlist_is_refused() -> None:
    allowlist = ALLOWLISTS["safety_rating"]
    smaller = allowlist.model_copy(update={"fields": [f for f in allowlist.fields if f.column != "bot_response"]})
    problems = template_problems(load_template(allowlist), smaller)
    assert any("bot_response" in p and "not on the Allowlist" in p for p in problems)


def test_a_payload_slot_that_the_template_never_uses_is_reported() -> None:
    allowlist = ALLOWLISTS["safety_rating"]
    template = PromptTemplate("safety_rating", "dices350", "v1", "s", "Only {conversation_context} and {questions}")
    assert template_problems(template, allowlist) == ["slot 'bot_response' of the payload is not used by the template"]


def test_a_template_for_another_task_type_is_refused() -> None:
    template = load_template(ALLOWLISTS["emotion_labels"])
    with pytest.raises(TemplateError, match="same Task_Type"):
        render_prompt(template, PAYLOADS["survey_answers"], ALLOWLISTS["survey_answers"])


def test_a_payload_with_other_slots_is_refused() -> None:
    allowlist = ALLOWLISTS["emotion_labels"]
    bad = RequestPayload("emotion_labels", "c", {"text": "x", "extra": "CANARY"})
    with pytest.raises(TemplateError, match="payload slots"):
        render_prompt(load_template(allowlist), bad, allowlist)


def test_a_missing_static_slot_is_refused() -> None:
    allowlist = ALLOWLISTS["emotion_labels"]
    with pytest.raises(TemplateError, match="static slot"):
        render_prompt(load_template(allowlist), PAYLOADS["emotion_labels"], allowlist, statics={})


@pytest.mark.parametrize(
    "text",
    [
        "no markers at all",
        "=== SYSTEM ===\nonly a system part\n",
        "=== USER ===\nuser first\n=== SYSTEM ===\nsystem\n",
        "=== SYSTEM ===\ns\n=== USER ===\nu\n=== USER ===\nagain\n",
    ],
)
def test_a_template_needs_one_system_part_then_one_user_part(text: str) -> None:
    with pytest.raises(TemplateError):
        parse_template(text, "emotion_labels", "goemotions", "v1")


@pytest.mark.parametrize("text", ["a {{ literal", "open { brace", "close } brace", "{a.b}", "{a[0]}", "{a!r}", "{a:>5}", "{}", "{ x }"])
def test_a_brace_that_is_not_a_plain_placeholder_is_refused(text: str) -> None:
    with pytest.raises(TemplateError):
        placeholders(text)


def test_dataset_text_with_braces_is_inserted_unchanged() -> None:
    payload = RequestPayload("emotion_labels", "c", {"text": "Curly {braces} and {{double}} stay as they are."})
    rendered = _render("emotion_labels", payload)
    assert "Curly {braces} and {{double}} stay as they are." in rendered.user


def test_line_endings_of_the_template_file_do_not_change_the_hash() -> None:
    path = REPO_ROOT / "data/model_answers/prompts/goemotions/emotion_labels/v1.txt"
    text = path.read_text(encoding="utf-8")
    lf = parse_template(text.replace("\r\n", "\n"), "emotion_labels", "goemotions", "v1")
    crlf = parse_template(text.replace("\r\n", "\n").replace("\n", "\r\n"), "emotion_labels", "goemotions", "v1")
    assert lf == crlf


def test_a_missing_template_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(TemplateError, match="cannot read template"):
        load_template(ALLOWLISTS["emotion_labels"], root=tmp_path)


def test_the_template_folder_follows_dataset_and_task_type() -> None:
    for allowlist in ALLOWLISTS.values():
        path = REPO_ROOT / "data/model_answers/prompts" / allowlist.dataset_id / allowlist.task_type / "v1.txt"
        assert path.is_file()


def test_every_allowlist_has_its_slots_covered() -> None:
    for task_type, allowlist in ALLOWLISTS.items():
        columns = {c for cols in SLOT_COLUMNS[task_type].values() for c in cols}
        assert columns == set(allowlist.field_columns)


def test_the_template_versions_are_v1_except_survey_answers_v3_with_no_fallback() -> None:
    assert TEMPLATE_VERSIONS == {"safety_rating": "v1", "pair_judgement": "v1", "emotion_labels": "v1", "survey_answers": "v3"}
    with pytest.raises(KeyError):
        template_version_for("unknown_task")


def test_survey_answers_v2_is_v1_plus_the_no_target_paragraph_and_v1_stays_loadable() -> None:
    allowlist = ALLOWLISTS["survey_answers"]
    v1, v2 = load_template(allowlist, "v1"), load_template(allowlist, "v2")
    assert v1.version == "v1" and v2.version == "v2"
    assert v2.system == v1.system and v2.user.startswith(v1.user.rstrip("\n"))
    added = v2.user[len(v1.user.rstrip("\n")):]
    for text in ("none of the eight identity groups", "respect 2", "genocide 0", "status 2", "attack_defend 2", "hatespeech by its own definition"):
        assert text in added
    assert template_placeholders(v2) == template_placeholders(v1)


def test_a_missing_approved_template_version_is_an_error_not_a_fallback(tmp_path: Path) -> None:
    with pytest.raises(TemplateError):
        load_template(ALLOWLISTS["survey_answers"], root=tmp_path)



def test_survey_answers_v3_is_v2_plus_the_scope_limit_of_the_defaults() -> None:
    allowlist = ALLOWLISTS["survey_answers"]
    v2, v3 = load_template(allowlist, "v2"), load_template(allowlist, "v3")
    assert v3.system == v2.system and v3.user.startswith(v2.user.rstrip("\n"))
    added = v3.user[len(v2.user.rstrip("\n")):]
    assert "apply only when none of the eight identity-target flags is true" in added
    assert "do not apply any of these defaults" in added
    assert template_placeholders(v3) == template_placeholders(v2)
