"""Field classes, targets and markers of a study Field_Mapping (R5, design C4, D8).

``derived`` is a separate yes/no value of a column. It is never a Field_Class (R5.5, R5.14).
"""

from __future__ import annotations

import re

FIELD_CLASSES: tuple[str, ...] = ("shared", "linked", "research_only", "dropped")

# Targets written as "<kind>.<field>".
DOTTED_TARGET_KINDS: tuple[str, ...] = ("shared", "linked", "model_eval", "model_expl", "model_input")
# Targets written as a bare word.
PLAIN_TARGETS: tuple[str, ...] = ("research", "dropped")

# Which target kinds each Field_Class may use.
CLASS_TARGET_KINDS: dict[str, tuple[str, ...]] = {
    "shared": ("shared", "model_eval", "model_expl", "model_input"),
    "linked": ("linked", "model_eval", "model_expl", "model_input"),
    "research_only": ("research",),
    "dropped": ("dropped",),
}

LABEL_VALUE_TARGET = "shared.label_value"
REASON_TARGET = "shared.reason"
MARKER_CONTENT_TIME = "content_time"
MARKER_EVENT_PREFIX = "event:"
NONE_DOCUMENTED = "none documented"

MODEL_INPUT_KIND = "model_input"

_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def parse_derived(text: str) -> bool:
    """Exactly ``true`` or ``false``; anything else (including an empty cell) is refused."""
    if text == "true":
        return True
    if text == "false":
        return False
    raise ValueError(f"derived must be 'true' or 'false', got {text!r}")


def derived_text(value: bool) -> str:
    return "true" if value else "false"


def target_kind(target: str) -> str | None:
    """The kind of a well-formed target, or None when the target is malformed."""
    if target in PLAIN_TARGETS:
        return target
    kind, dot, field = target.partition(".")
    if not dot or kind not in DOTTED_TARGET_KINDS:
        return None
    if _NAME.match(field):
        return kind
    # ``model_input.<source_column>.<key>`` (design D29): the source column and the key are free text, so only
    # the shape is checked here. ``field_mapping.model_input_key`` checks the source column and the single key.
    if kind == MODEL_INPUT_KIND and "." in field and field == field.strip() and field.isprintable():
        return kind
    return None


def target_table(target: str) -> str | None:
    """The table name of a ``linked.<table>`` target, else None."""
    return target.partition(".")[2] if target_kind(target) == "linked" else None


def derived_target_forbidden(target: str) -> bool:
    """A derived column may not feed the label value or any model input (R5.5, R25.15, R25.20)."""
    return target == LABEL_VALUE_TARGET or target_kind(target) == "model_input"


def marker_problem(marker: str) -> str | None:
    """None for an allowed marker (empty, ``content_time`` or ``event:<name>``), else the reason."""
    if marker in ("", MARKER_CONTENT_TIME):
        return None
    if marker.startswith(MARKER_EVENT_PREFIX) and _NAME.match(marker[len(MARKER_EVENT_PREFIX):]):
        return None
    return f"marker {marker!r} is not empty, 'content_time' or 'event:<name>'"
