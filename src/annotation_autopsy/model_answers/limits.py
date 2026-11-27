"""Output limits and the context size of the plan, derived by measurement (Requirement 9, criterion 5; Requirement 13, criterion 6).

``max_output_tokens`` is not a guess. For each Output_Schema the longest valid answer is built from the committed
JSON schema (every field at its longest allowed value, a rationale of the maximum length), printed with indentation,
and counted with the conservative bound of ``budget.estimate_tokens``. Clear headroom is added on top, so an answer
that is cut off at the limit is never the reason a model fails the Capability_Check.

``num_ctx`` is the largest request seen anywhere: every approved M5 Case and every Capability_Check item, counted
with the same function the local adapter uses to refuse an oversize request (``estimated_request_tokens``: system, user
and schema text, plus the output limit of the Task_Type). The result is rounded up and must not exceed the documented
context length of the local model. No network. The Case texts are read through the Key_Join (Allowlist columns only)
and are never written; the committed record holds counts, token numbers and IDs only.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.model_answers.allowlist import REPO_ROOT, TASK_TYPES, load_allowlists
from annotation_autopsy.model_answers.budget import ESTIMATE_METHOD, estimate_tokens
from annotation_autopsy.model_answers.capability import load_items
from annotation_autopsy.model_answers.case_inputs import CaseInput, build_case_inputs
from annotation_autopsy.model_answers.config import Allowlist, Settings
from annotation_autopsy.model_answers.providers.base import STRUCTURED_MODE, CallSpec, estimated_request_tokens
from annotation_autopsy.model_answers.local_model import LOCAL_APPROVED_PATH, ApprovedModel, load_approved_model
from annotation_autopsy.model_answers.requests.render import load_template, render_prompt, static_slots
from annotation_autopsy.model_answers.runner import build_payload, load_manifest
from annotation_autopsy.model_answers.schemas import json_schema, validate_answer

LIMITS_PATH: Final[str] = "data/model_answers/plan_limits.json"
LIMITS_VERSION: Final[str] = "plan-limits-v1"
HEADROOM_FACTOR: Final[float] = 1.5
OUTPUT_ROUNDING: Final[int] = 64
NUM_CTX_ROUNDING: Final[int] = 512
# A rationale of the maximum length is counted as characters that need four UTF-8 bytes each, the worst case of any script.
RATIONALE_FILL: Final[str] = "\U0001d11e"


class LimitsError(ValueError):
    """A limit cannot be derived or measured."""


# ---------------------------------------------------------------- the largest valid answer and max_output_tokens


def _longest_integer(prop: Mapping[str, Any]) -> int:
    return max(range(prop["minimum"], prop["maximum"] + 1), key=lambda n: (len(str(n)), n))


def _longest_array(prop: Mapping[str, Any]) -> list[str]:
    """The longest valid array of an enum: every item, minus the value that must stand alone, or that value alone."""
    names: list[str] = list(prop["items"]["enum"])
    alone = [c["if"]["contains"]["const"] for c in prop.get("allOf", [])]
    candidates = [[n for n in names if n not in alone], *([a] for a in alone)]
    return max(candidates, key=lambda c: len(json.dumps(c)))


def _longest_value(prop: Mapping[str, Any]) -> Any:
    if "enum" in prop:
        return max(prop["enum"], key=lambda v: (len(v), v))
    kind = prop["type"]
    if kind == "boolean":
        return False  # the JSON text false is longer than true
    if kind == "integer":
        return _longest_integer(prop)
    if kind == "array":
        return _longest_array(prop)
    if kind == "string":
        return RATIONALE_FILL * prop["maxLength"]
    raise LimitsError(f"no longest value for a property of type {kind!r}")


def largest_valid_answer(task_type: str) -> dict[str, Any]:
    """The longest answer the Output_Schema of ``task_type`` allows. It is checked by ``validate_answer``."""
    schema = json_schema(task_type)
    answer = {name: _longest_value(schema["properties"][name]) for name in schema["required"]}
    checked = validate_answer(task_type, answer)
    if not checked.valid:
        raise LimitsError(f"the largest answer of {task_type} is not valid: {checked.reason}")
    return answer


def largest_answer_text(task_type: str) -> str:
    """The answer printed with indentation, which is longer than the compact form a model usually writes."""
    return json.dumps(largest_valid_answer(task_type), indent=2, ensure_ascii=False)


def round_up(value: int, step: int) -> int:
    return math.ceil(value / step) * step


def derive_max_output_tokens(task_type: str) -> int:
    """The conservative token bound of the largest answer, times the headroom factor, rounded up to a multiple of 64."""
    bound = estimate_tokens(largest_answer_text(task_type))
    return round_up(math.ceil(bound * HEADROOM_FACTOR), OUTPUT_ROUNDING)


def output_derivation(task_type: str) -> dict[str, Any]:
    text = largest_answer_text(task_type)
    bound = estimate_tokens(text)
    return {
        "largest_answer_characters": len(text),
        "largest_answer_utf8_bytes": len(text.encode("utf-8")),
        "conservative_token_bound": bound,
        "headroom_factor": HEADROOM_FACTOR,
        "chosen_max_output_tokens": derive_max_output_tokens(task_type),
    }


# ---------------------------------------------------------------- the size of one request


def request_call(allowlist: Allowlist, case_input: CaseInput, presented_order: str | None, max_output_tokens: int, root: Path) -> CallSpec:
    """The call of one Case as the engine builds it, with a Settings value that carries only the output limit."""
    payload = build_payload(allowlist, case_input, allowlist.task_type, presented_order)
    template = load_template(allowlist, "v1", root)
    rendered = render_prompt(template, payload, allowlist, static_slots(allowlist.task_type, root), root)
    settings = Settings(
        temperature=0.0, max_output_tokens=max_output_tokens, structured_output_mode=STRUCTURED_MODE, reasoning_setting="provider_default",
        connect_timeout_s=1.0, read_timeout_s=1.0, max_attempts=1,
    )
    return CallSpec(allowlist.task_type, "measurement", rendered.system, rendered.user, json_schema(allowlist.task_type), settings)


def request_tokens(allowlist: Allowlist, case_input: CaseInput, presented_order: str | None, max_output_tokens: int, root: Path) -> int:
    """Conservative token count of one whole request: system, user and schema text plus the output limit."""
    return estimated_request_tokens(request_call(allowlist, case_input, presented_order, max_output_tokens, root))


@dataclass(frozen=True)
class SourceMaximum:
    """The largest request of one source (the items of a Task_Type, or the Cases of one manifest)."""

    count: int
    max_tokens: int
    case_key: str

    def as_dict(self) -> dict[str, Any]:
        return {"count": self.count, "max_estimated_total_tokens": self.max_tokens, "largest_case_key": self.case_key}


def _maximum(sizes: Mapping[str, int]) -> SourceMaximum:
    if not sizes:
        raise LimitsError("a source holds no request to measure")
    key = max(sorted(sizes), key=lambda k: sizes[k])
    return SourceMaximum(len(sizes), sizes[key], key)


def measure_inputs(
    allowlist: Allowlist, cases: Mapping[str, CaseInput], orders: Mapping[str, str | None], max_output_tokens: int, root: Path
) -> SourceMaximum:
    sizes = {key: request_tokens(allowlist, case, orders.get(key), max_output_tokens, root) for key, case in cases.items()}
    return _maximum(sizes)


def measure_items(root: Path, allowlists: Mapping[str, Allowlist], outputs: Mapping[str, int]) -> dict[str, SourceMaximum]:
    """The largest request of the committed Capability_Check items, by Task_Type."""
    items = load_items(root, allowlists)
    found: dict[str, SourceMaximum] = {}
    for task_type in TASK_TYPES:
        cases = {i.item_id: CaseInput(i.item_id, dict(i.fields)) for i in items.of(task_type)}
        orders = {i.item_id: i.presented_order for i in items.of(task_type)}
        found[task_type] = measure_inputs(allowlists[task_type], cases, orders, outputs[task_type], root)
    return found


def measure_m5(root: Path, allowlists: Mapping[str, Allowlist], outputs: Mapping[str, int]) -> dict[str, SourceMaximum]:
    """The largest request of every approved M5 manifest, by Task_Type. Reads the Allowlist columns of the real tables."""
    found: dict[str, SourceMaximum] = {}
    for task_type in TASK_TYPES:
        allowlist = allowlists[task_type]
        manifest, _ = load_manifest(root, allowlist.dataset_id, task_type)
        inputs = build_case_inputs(allowlist, root, case_keys=manifest["case_keys"])
        orders = {k: (manifest.get("presented_order") or {}).get(k) for k in manifest["case_keys"]}
        found[task_type] = measure_inputs(allowlist, {c.case_key: c for c in inputs.cases}, orders, outputs[task_type], root)
    return found


def approved_model(root: Path = REPO_ROOT) -> ApprovedModel:
    """The approved local model, whose documented context length bounds num_ctx."""
    model = load_approved_model(root / LOCAL_APPROVED_PATH)
    if not model.documented_context_tokens:
        raise LimitsError("the approved local model record has no documented context length")
    return model


def choose_num_ctx(max_tokens: int, documented_context_tokens: int) -> int:
    """The measured maximum rounded up to a multiple of 512. It must not exceed the documented context length."""
    chosen = round_up(max_tokens, NUM_CTX_ROUNDING)
    if chosen > documented_context_tokens:
        raise LimitsError(f"num_ctx {chosen} would exceed the documented context length {documented_context_tokens}")
    return chosen


def all_outputs() -> dict[str, int]:
    return {task_type: derive_max_output_tokens(task_type) for task_type in TASK_TYPES}


def limits_document(root: Path = REPO_ROOT, items_measured: Mapping[str, SourceMaximum] | None = None) -> dict[str, Any]:
    """The committed record of the derivation. ``items_measured`` is measured here from the committed item file."""
    allowlists = load_allowlists(root)
    outputs = all_outputs()
    items = dict(items_measured) if items_measured is not None else measure_items(root, allowlists, outputs)
    m5 = measure_m5(root, allowlists, outputs)
    labelled = [(f"capability items of {t}", items[t]) for t in TASK_TYPES] + [(f"M5 cases of {t}", m5[t]) for t in TASK_TYPES]
    source, top = max(labelled, key=lambda pair: (pair[1].max_tokens, pair[0]))
    biggest = top.max_tokens
    model = approved_model(root)
    documented = model.documented_context_tokens or 0
    chosen = choose_num_ctx(biggest, documented)
    return {
        "version": LIMITS_VERSION,
        "estimate_method": dict(ESTIMATE_METHOD),
        "max_output_tokens": {
            "method": (
                "For each Output_Schema the longest valid answer is built from the committed JSON schema: every enum field at its "
                "longest value, every boolean as false, every integer at its longest numeral, every array at its longest valid "
                "selection, and a rationale of the maximum length (400 characters, each counted as four UTF-8 bytes). The answer is "
                "printed with indentation and counted with the conservative token bound of estimate_method. The bound is multiplied "
                f"by {HEADROOM_FACTOR} and rounded up to a multiple of {OUTPUT_ROUNDING}."
            ),
            "per_task_type": {t: output_derivation(t) for t in TASK_TYPES},
        },
        "num_ctx": {
            "method": (
                "For every Capability_Check item and every approved M5 Case the whole request is counted with the function the local "
                "adapter uses to refuse an oversize request: the conservative token bound of the system text, the user text and the "
                "compact schema text, plus the max_output_tokens of the Task_Type. The largest value over all sources is rounded up to "
                f"a multiple of {NUM_CTX_ROUNDING}."
            ),
            "measured_capability_items": {t: items[t].as_dict() for t in TASK_TYPES},
            "measured_m5_cases": {t: m5[t].as_dict() for t in TASK_TYPES},
            "measured_maximum_tokens": biggest,
            "measured_maximum_source": source,
            "rounding": NUM_CTX_ROUNDING,
            "documented_context_tokens": documented,
            "chosen_num_ctx": chosen,
            "reason": (
                f"{chosen} is the measured maximum of {biggest} tokens rounded up to a multiple of {NUM_CTX_ROUNDING}. "
                "Every request of every approved M5 Case and every Capability_Check item fits it, so the local adapter excludes no Case "
                f"as oversize. It is far below the documented context length of {documented} tokens of {model.model_tag}, "
                "so the key-value cache on 16 GB of RAM stays small."
            ),
        },
    }


def limits_text(document: Mapping[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


__all__ = [
    "LIMITS_PATH",
    "SourceMaximum",
    "all_outputs",
    "choose_num_ctx",
    "derive_max_output_tokens",
    "largest_valid_answer",
    "limits_document",
    "limits_text",
    "measure_items",
    "measure_m5",
    "request_call",
    "request_tokens",
]
