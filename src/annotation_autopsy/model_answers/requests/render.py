"""Prompt templates and the Rendered_Prompt (Requirement 5, criteria 1 and 5; design D3).

A Prompt_Template is one committed text file with a system part and a user part, named placeholders
in braces, and a version taken from the file name. It holds no dataset text. A placeholder is either a
payload slot whose source columns are all on the Allowlist, or a static slot filled from a committed
file (question texts, the label list, the item guide). Any other placeholder is refused. The
Rendered_Prompt is the system text, the user text and the Output_Schema text. Its Prompt_Hash is the
SHA-256 of their canonical JSON bytes. No network and no table access.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import Final

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.config import Allowlist, template_version_for
from annotation_autopsy.model_answers.mhs_mapping import item_guide, load_mapping_record
from annotation_autopsy.model_answers.questions import load_questions, question_list
from annotation_autopsy.model_answers.requests.builders import SLOT_COLUMNS, RequestPayload
from annotation_autopsy.model_answers.schemas import EMOTION_NAMES, MHS_TARGET_FIELDS, schema_json_text

PROMPT_DIR: Final[str] = "data/model_answers/prompts"
SYSTEM_MARK: Final[str] = "=== SYSTEM ==="
USER_MARK: Final[str] = "=== USER ==="

# Placeholders that are filled from committed files, not from the Case_Input.
STATIC_SLOTS: Final[dict[str, tuple[str, ...]]] = {
    "safety_rating": ("questions",),
    "emotion_labels": ("emotion_names",),
    "survey_answers": ("item_guide", "target_groups"),
    "pair_judgement": (),
}


class TemplateError(ValueError):
    """A template is malformed, or does not match its Allowlist or payload."""


@dataclass(frozen=True)
class PromptTemplate:
    task_type: str
    dataset_id: str
    version: str
    system: str
    user: str


@dataclass(frozen=True)
class RenderedPrompt:
    """The exact request text of one Case: system, user and the Output_Schema, with its hash."""

    system: str
    user: str
    schema: str
    prompt_sha256: str


def placeholders(text: str) -> frozenset[str]:
    """Names of the placeholders in ``text``. A brace that is not a plain ``{name}`` is refused."""
    names: set[str] = set()
    try:
        parsed = list(Formatter().parse(text))
    except ValueError as exc:
        raise TemplateError(f"unbalanced brace in template: {exc}") from exc
    for literal, field, spec, conversion in parsed:
        if "{" in literal or "}" in literal:
            raise TemplateError("a literal brace is not allowed in a template")
        if field is None:
            continue
        if not field.isidentifier() or spec or conversion:
            raise TemplateError(f"placeholder {field!r} must be a plain name")
        names.add(field)
    return frozenset(names)


def parse_template(text: str, task_type: str, dataset_id: str, version: str) -> PromptTemplate:
    """Split a template file into its system and user parts."""
    normal = text.replace("\r\n", "\n")
    head, sep, rest = normal.partition(f"{USER_MARK}\n")
    if not sep or not head.startswith(f"{SYSTEM_MARK}\n") or USER_MARK in rest or SYSTEM_MARK in head[len(SYSTEM_MARK):]:
        raise TemplateError(f"a template has one {SYSTEM_MARK} part followed by one {USER_MARK} part")
    template = PromptTemplate(task_type, dataset_id, version, head[len(SYSTEM_MARK) + 1 :].strip("\n"), rest.strip("\n"))
    placeholders(template.system)
    placeholders(template.user)
    return template


def template_path(dataset_id: str, task_type: str, version: str, root: Path = REPO_ROOT) -> Path:
    return root / PROMPT_DIR / dataset_id / task_type / f"{version}.txt"


def load_template(allowlist: Allowlist, version: str | None = None, root: Path = REPO_ROOT) -> PromptTemplate:
    """Read the committed template of the Allowlist's dataset and Task_Type, by default its approved version."""
    version = version if version is not None else template_version_for(allowlist.task_type)
    path = template_path(allowlist.dataset_id, allowlist.task_type, version, root)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateError(f"{path}: cannot read template: {exc}") from exc
    return parse_template(text, allowlist.task_type, allowlist.dataset_id, version)


def template_placeholders(template: PromptTemplate) -> frozenset[str]:
    return placeholders(template.system) | placeholders(template.user)


def template_problems(template: PromptTemplate, allowlist: Allowlist) -> list[str]:
    """Every placeholder that is not on the Allowlist or a static slot, and every payload slot left unused."""
    slots = SLOT_COLUMNS[template.task_type]
    static = STATIC_SLOTS[template.task_type]
    used = template_placeholders(template)
    problems: list[str] = []
    for name in sorted(used):
        if name in static:
            continue
        if name not in slots:
            problems.append(f"placeholder {name!r} is not on the Allowlist")
        else:
            problems += [
                f"placeholder {name!r} needs column {c!r}, which is not on the Allowlist"
                for c in slots[name]
                if c not in allowlist.field_columns
            ]
    problems += [f"slot {name!r} of the payload is not used by the template" for name in sorted(set(slots) - used)]
    return problems


def static_slots(task_type: str, root: Path = REPO_ROOT) -> dict[str, str]:
    """The static slot values of a Task_Type, read from the committed files."""
    if task_type == "safety_rating":
        return {"questions": question_list(load_questions(root))}
    if task_type == "emotion_labels":
        return {"emotion_names": ", ".join(EMOTION_NAMES)}
    if task_type == "survey_answers":
        groups = "\n".join(
            f"- {name}: the comment targets the {name.removeprefix('target_')} identity group" for name in MHS_TARGET_FIELDS
        )
        return {"item_guide": item_guide(load_mapping_record(root)), "target_groups": groups}
    return {}


def prompt_hash(system: str, user: str, schema: str) -> str:
    """SHA-256 of the canonical JSON bytes of the three parts of a Rendered_Prompt."""
    body = json.dumps({"schema": schema, "system": system, "user": user}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def render_prompt(
    template: PromptTemplate,
    payload: RequestPayload,
    allowlist: Allowlist,
    statics: Mapping[str, str] | None = None,
    root: Path = REPO_ROOT,
) -> RenderedPrompt:
    """Fill the template with the payload slots and the static slots, and attach the Output_Schema."""
    if not (template.task_type == payload.task_type == allowlist.task_type):
        raise TemplateError("template, payload and Allowlist are not for the same Task_Type")
    problems = template_problems(template, allowlist)
    if problems:
        raise TemplateError(problems[0])
    if set(payload.slots) != set(SLOT_COLUMNS[template.task_type]):
        raise TemplateError("the payload slots do not match the slots of the Task_Type")
    values = {**(static_slots(template.task_type, root) if statics is None else statics), **payload.slots}
    absent = [name for name in STATIC_SLOTS[template.task_type] if name not in values]
    if absent:
        raise TemplateError(f"static slot {absent[0]!r} has no value")
    system = template.system.format_map(values)
    user = template.user.format_map(values)
    schema = schema_json_text(template.task_type)
    return RenderedPrompt(system, user, schema, prompt_hash(system, user, schema))
