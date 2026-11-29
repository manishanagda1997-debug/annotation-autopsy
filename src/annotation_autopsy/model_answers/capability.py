"""The Capability_Check: constructed items, the run, and the pass rule (Requirement 2; design "Capability_Check").

The check runs the 16 constructed items of ``data/model_answers/capability/items.json`` through the same Allowlists,
builders, templates, Output_Schemas, validation, provider adapters, retry policy and ledger as a dataset Case. Only the
``fields`` of an item reach a builder, and they must be exactly the Allowlist columns of the item's Task_Type. The
``item_id``, ``covers`` and every other key are metadata: they never appear in a prompt. The item IDs are the Case_Keys.

A capability run has the run type ``capability``. It writes to its own Run_Folder under
``data/processed/model_capability_runs/``, writes no Stage 4 table and no dataset summary, and is invisible to the
dataset counts, the aggregates and the comparisons.

The result per item has three facts: whether the first answer that was received is schema-valid, whether every
categorical value of that answer is an exact allowed value, and whether the model refused. A transport failure is
retried by the policy up to ``max_attempts``, and the retry does not change the test (Requirement 2, criterion 3): the
first received answer counts. A refusal or an invalid answer is never retried. The model passes only if every item
passes. There is no correctness score, and the summary holds no model text.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.model_answers.allowlist import TASK_TYPES
from annotation_autopsy.model_answers.budget import Ledger
from annotation_autopsy.model_answers.case_inputs import CaseInput, CaseInputs
from annotation_autopsy.model_answers.config import RUN_TYPE_CAPABILITY, Allowlist, TaskType
from annotation_autopsy.model_answers.gates import CAPABILITY_ITEMS_PATH
from annotation_autopsy.model_answers.pacing import Pacer
from annotation_autopsy.model_answers.providers.base import Provider, Transport
from annotation_autopsy.model_answers.records import CAPABILITY_RUNS_DIR, read_records, records_path
from annotation_autopsy.model_answers.retry import RunCounters
from annotation_autopsy.model_answers.run_summary import build_run_summary
from annotation_autopsy.model_answers.runner import (
    Engine,
    RunSetup,
    RunTally,
    assemble_setup,
    cache_key_for,
    render_case,
    utc_now,
)
from annotation_autopsy.model_answers.schemas import (
    EMOTION_NAMES,
    HATESPEECH_MAX,
    MHS_HATESPEECH_FIELD,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    ORDINAL_MAX,
    PAIR_BOOL_FIELDS,
    PREFERENCE_VALUES,
    PRESENTED_ORDERS,
    SAFETY_FIELDS,
    SAFETY_VALUES,
)

CAPABILITY_DATASET_ID: Final[str] = "capability"
MANIFEST_VERSION: Final[str] = "capability-v1"
SUMMARY_VERSION: Final[str] = "capability-summary-v1"
SUMMARY_DIR: Final[str] = "data/model_answers/capability/summaries"
MIN_ITEMS_PER_TASK_TYPE: Final[int] = 3
RULE_TEXT: Final[str] = "Requirement 2, criterion 3: the model passes only if every item passes; there is no correctness score"
RECEIVED: Final[tuple[str, ...]] = ("ok", "invalid", "refused")
TASK_ORDER: Final[tuple[str, ...]] = TASK_TYPES


class CapabilityError(ValueError):
    """The item file or a capability run is not usable. The text names the problem and holds no model text."""


# ---------------------------------------------------------------- the item file

Text = Annotated[str, StringConstraints(min_length=1)]


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class CapabilityItem(_Doc):
    """One constructed item. ``fields`` is the only part that may reach a prompt builder."""

    item_id: Annotated[str, StringConstraints(pattern=r"^cap-[a-z0-9]+(-[a-z0-9]+)*$")]
    task_type: TaskType
    covers: Text
    fields: Annotated[dict[Text, Text], Field(min_length=1)]
    presented_order: Literal["original", "swapped"] | None = None


class CapabilityItemsFile(_Doc):
    version: Text
    description: Text
    items: Annotated[list[CapabilityItem], Field(min_length=1)]


@dataclass(frozen=True)
class LoadedItems:
    """The checked items and the SHA-256 of the file they came from."""

    items: tuple[CapabilityItem, ...]
    sha256: str

    def of(self, task_type: str) -> tuple[CapabilityItem, ...]:
        return tuple(i for i in self.items if i.task_type == task_type)

    @property
    def check_name(self) -> str:
        return f"{len(self.items)}-item structured-output capability check"


def item_problems(items: Sequence[CapabilityItem], allowlists: Mapping[str, Allowlist]) -> list[str]:
    """Every rule the items must meet: unique IDs, enough items per Task_Type, exact Allowlist fields, the order only for pairs."""
    problems: list[str] = []
    ids = [i.item_id for i in items]
    problems += [f"item {n} is listed more than once" for n in sorted({i for i in ids if ids.count(i) > 1})]
    for task_type in TASK_ORDER:
        count = sum(1 for i in items if i.task_type == task_type)
        if count < MIN_ITEMS_PER_TASK_TYPE:
            problems.append(f"{task_type} has {count} items, at least {MIN_ITEMS_PER_TASK_TYPE} are needed")
    for item in items:
        columns = allowlists[item.task_type].field_columns
        if set(item.fields) != set(columns):
            problems.append(f"item {item.item_id}: fields must be exactly the Allowlist columns of {item.task_type}")
        if item.task_type == "pair_judgement" and item.presented_order not in PRESENTED_ORDERS:
            problems.append(f"item {item.item_id}: a pair_judgement item needs a presented_order")
        if item.task_type != "pair_judgement" and item.presented_order is not None:
            problems.append(f"item {item.item_id}: only a pair_judgement item has a presented_order")
    return problems


def load_items(root: Path, allowlists: Mapping[str, Allowlist]) -> LoadedItems:
    """Read and check the committed item file. A document that breaks a rule is refused as a whole."""
    path = root / CAPABILITY_ITEMS_PATH
    try:
        data = path.read_bytes()
        document = CapabilityItemsFile.model_validate_json(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError, ValueError) as error:
        raise CapabilityError(f"the capability item file cannot be read: {type(error).__name__}") from error
    problems = item_problems(document.items, allowlists)
    if problems:
        raise CapabilityError(f"the capability item file is invalid: {problems[0]}")
    return LoadedItems(tuple(document.items), hashlib.sha256(data).hexdigest())


def case_inputs_of(items: LoadedItems, task_type: str) -> CaseInputs:
    """The Case_Inputs of one Task_Type. The Case_Key is the item ID, the fields are the Allowlist fields only."""
    return CaseInputs(tuple(CaseInput(i.item_id, dict(i.fields)) for i in items.of(task_type)))


def manifest_of(items: LoadedItems, task_type: str) -> dict[str, Any]:
    """A manifest of item IDs for the run engine. It is never written to the manifest folder."""
    chosen = items.of(task_type)
    manifest: dict[str, Any] = {
        "manifest_version": MANIFEST_VERSION,
        "dataset_id": CAPABILITY_DATASET_ID,
        "task_type": task_type,
        "case_keys": [i.item_id for i in chosen],
    }
    if task_type == "pair_judgement":
        manifest["presented_order"] = {i.item_id: i.presented_order for i in chosen}
    return manifest


# ---------------------------------------------------------------- exact allowed values


def _all_exact(values: Sequence[bool]) -> bool:
    return bool(values) and all(values)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def categorical_values_exact(task_type: str, answer: object) -> bool:
    """True when the answer is an object, holds at least one categorical value, and every one is an exact allowed value.

    Categorical values are the enumerated texts, the integer levels, the booleans and the emotion names. Whether the
    answer has all its fields is a separate question, answered by schema validity.
    """
    if not isinstance(answer, Mapping):
        return False
    checks: list[bool] = []
    if task_type == "safety_rating":
        checks = [isinstance(answer[n], str) and answer[n] in SAFETY_VALUES for n in SAFETY_FIELDS if n in answer]
    elif task_type == "pair_judgement":
        checks = [isinstance(answer[n], bool) for n in PAIR_BOOL_FIELDS if n in answer]
        if "preference" in answer:
            checks.append(isinstance(answer["preference"], str) and answer["preference"] in PREFERENCE_VALUES)
    elif task_type == "emotion_labels":
        names = answer.get("emotions")
        checks = [isinstance(names, list) and all(isinstance(n, str) and n in EMOTION_NAMES for n in names)] if "emotions" in answer else []
    elif task_type == "survey_answers":
        checks = [_is_int(answer[n]) and 0 <= answer[n] <= ORDINAL_MAX for n in MHS_ORDINAL_FIELDS if n in answer]
        if MHS_HATESPEECH_FIELD in answer:
            checks.append(_is_int(answer[MHS_HATESPEECH_FIELD]) and 0 <= answer[MHS_HATESPEECH_FIELD] <= HATESPEECH_MAX)
        checks += [isinstance(answer[n], bool) for n in MHS_TARGET_FIELDS if n in answer]
    return _all_exact(checks)


# ---------------------------------------------------------------- the result per item and the summary


# Finish reasons that mean the output limit ended the answer (OpenAI ``max_output_tokens``, Anthropic ``max_tokens``,
# Google ``MAX_TOKENS``, Groq and Ollama ``length``). Such an answer is counted apart from a malformed one: reasoning
# tokens share the output limit, so a cut-off says the limit was too small, not that the model answered badly.
CUT_OFF_REASONS: frozenset[str] = frozenset({"max_output_tokens", "max_tokens", "MAX_TOKENS", "length"})


def item_result(item: CapabilityItem, records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The three facts of one item, from its records in attempt order. No model text is copied."""
    own = sorted((r for r in records if r["case_key"] == item.item_id and r["status"] != "skipped_budget"), key=lambda r: r["attempt"])
    first = next((r for r in own if r["status"] in RECEIVED), None)
    schema_valid = first is not None and first["status"] == "ok"
    exact = first is not None and first["status"] != "refused" and categorical_values_exact(item.task_type, first["answer_presented"])
    refused = first is not None and first["status"] == "refused"
    return {
        "item_id": item.item_id,
        "task_type": item.task_type,
        "attempts": len(own),
        "transport_failure_attempts": sum(1 for r in own if r["status"] == "error"),
        "first_response_attempt": None if first is None else first["attempt"],
        "first_response_status": None if first is None else first["status"],
        "first_response_finish_reason": None if first is None else first["finish_reason"],
        "first_attempt_schema_valid": schema_valid,
        "categorical_values_exact": exact,
        "refused": refused,
        "passed": schema_valid and exact and not refused,
    }


def _distinct(records: Sequence[Mapping[str, Any]], name: str) -> list[str]:
    return sorted({r[name] for r in records if r[name]})


def build_capability_summary(
    items: LoadedItems, records: Sequence[Mapping[str, Any]], *, run_id: str, provider: str, model_id: str, template_version: str
) -> dict[str, Any]:
    """The summary of one capability run: the three facts per item, the counts, the overall result and the run totals."""
    ordered = sorted(items.items, key=lambda i: (TASK_ORDER.index(i.task_type), i.item_id))
    results = [item_result(i, records) for i in ordered]
    return {
        "summary_version": SUMMARY_VERSION,
        "run_type": RUN_TYPE_CAPABILITY,
        "check_name": items.check_name,
        "rule": RULE_TEXT,
        "run_id": run_id,
        "provider": provider,
        "requested_model_id": model_id,
        "returned_model_ids": _distinct(records, "returned_model_id"),
        "provider_model_versions": _distinct(records, "provider_model_version"),
        "items_sha256": items.sha256,
        "result": "passed" if results and all(r["passed"] for r in results) else "failed",
        "counts": {
            "items": len(results),
            "items_passed": sum(1 for r in results if r["passed"]),
            "items_failed": sum(1 for r in results if not r["passed"]),
            "first_attempt_schema_valid": sum(1 for r in results if r["first_attempt_schema_valid"]),
            "categorical_values_exact": sum(1 for r in results if r["categorical_values_exact"]),
            "refusals": sum(1 for r in results if r["refused"]),
            "items_without_a_received_response": sum(1 for r in results if r["first_response_attempt"] is None),
            "first_responses_cut_off_at_the_output_limit": sum(1 for r in results if r["first_response_finish_reason"] in CUT_OFF_REASONS),
            "transport_failure_attempts": sum(r["transport_failure_attempts"] for r in results),
        },
        "items": results,
        "run_totals": build_run_summary(
            list(records), run_id=run_id, manifest_sha256=items.sha256, manifest_version=MANIFEST_VERSION,
            template_version=template_version, cases_in_manifest=len(results),
        ),
    }


def summary_path(root: Path, run_id: str) -> Path:
    return root / SUMMARY_DIR / f"{run_id}.json"


def write_capability_summary(root: Path, summary: Mapping[str, Any]) -> Path:
    """Write ``data/model_answers/capability/summaries/<run_id>.json``. It is not a dataset summary."""
    target = summary_path(root, str(summary["run_id"]))
    target.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(target, (json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
    return target


# ---------------------------------------------------------------- the run


@dataclass(frozen=True)
class CapabilityPlan:
    """Everything a capability run needs: the items, one setup and its Case_Inputs per Task_Type, and the run ID."""

    run_id: str
    items: LoadedItems
    setups: tuple[RunSetup, ...]
    inputs: Mapping[str, CaseInputs]


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text)


def capability_run_id(root: Path, provider: str, model_id: str, expected_keys: Mapping[str, str]) -> str:
    """``<provider>-capability-<model>-<counter>``. The latest run continues while every stored record has the cache key of
    the current prompt, Case_Input, Settings and schema. A changed item, prompt or Setting starts the next counter."""
    prefix = f"{provider}-capability-{_slug(model_id)}-"
    base = root / CAPABILITY_RUNS_DIR
    counters = sorted(
        int(p.name[len(prefix) :]) for p in (base.iterdir() if base.is_dir() else []) if p.name.startswith(prefix) and p.name[len(prefix) :].isdigit()
    )
    if not counters:
        return f"{prefix}001"
    latest = f"{prefix}{counters[-1]:03d}"
    stored = read_records(records_path(root, latest, RUN_TYPE_CAPABILITY))
    current = all(expected_keys.get(r["case_key"]) == r["cache_key_sha256"] for r in stored)
    return latest if current else f"{prefix}{counters[-1] + 1:03d}"


def prepare_capability(
    root: Path, provider: str, model_id: str, allowlists: Mapping[str, Allowlist], items: LoadedItems
) -> CapabilityPlan:
    """Build the setup of every Task_Type, render every item and fix the run ID. Reads no dataset table."""
    provisional = f"{provider}-capability-{_slug(model_id)}-000"
    setups: list[RunSetup] = []
    inputs: dict[str, CaseInputs] = {}
    for task_type in TASK_ORDER:
        manifest = manifest_of(items, task_type)
        setups.append(
            assemble_setup(root, provider, CAPABILITY_DATASET_ID, model_id, allowlists[task_type], manifest, items.sha256, provisional, RUN_TYPE_CAPABILITY)
        )
        inputs[task_type] = case_inputs_of(items, task_type)
    expected = {c.case_key: cache_key_for(s, c, render_case(s, c)).sha256() for s in setups for c in inputs[s.task_type].cases}
    run_id = capability_run_id(root, provider, model_id, expected)
    return CapabilityPlan(run_id, items, tuple(replace(s, run_id=run_id) for s in setups), inputs)


def plan_num_ctx(plan: CapabilityPlan) -> int | None:
    """The one ``num_ctx`` of the plan for this provider, or ``None``. Settings that disagree are refused."""
    values = {s.settings.num_ctx for s in plan.setups}
    if len(values) > 1:
        raise CapabilityError("the Settings of the four Task_Types name different num_ctx values")
    return next(iter(values))


@dataclass
class CapabilityOutcome:
    tally: RunTally
    summary: dict[str, Any]
    summary_file: Path


def _add(total: RunTally, part: RunTally) -> None:
    for name in ("first_attempts", "repeat_attempts", "retries", "reused", "skipped_existing", "without_input", "excluded"):
        setattr(total, name, getattr(total, name) + getattr(part, name))
    for status, count in part.statuses.items():
        total.statuses[status] = total.statuses.get(status, 0) + count
    if part.stop_reason and not total.stop_reason:
        total.stop_reason, total.stop_message = part.stop_reason, part.stop_message


def run_capability(
    plan: CapabilityPlan,
    provider: Provider,
    transport: Transport,
    api_key: str,
    ledger: Ledger,
    *,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    now: Callable[[], str] = utc_now,
    new_attempt_cases: Collection[str] = (),
) -> CapabilityOutcome:
    """Run the items Task_Type by Task_Type, one request at a time. The first stop ends the run.

    The retry counters and the pacing window of the run are carried from one Task_Type to the next, so the limits are
    limits of the run.
    """
    total = RunTally()
    counters = RunCounters()
    limits = plan.setups[0].plan.pacing.get(plan.setups[0].provider)  # type: ignore[call-overload]
    pacer = Pacer(limits, clock, sleep) if limits is not None else None
    for setup in plan.setups:
        engine = Engine(
            setup, provider, transport, api_key, ledger, plan.inputs[setup.task_type],
            counters=counters, clock=clock, sleep=sleep, now=now, pacer=pacer,
            new_attempt_cases=new_attempt_cases, only_cases=new_attempt_cases or None,
        )
        part = engine.run()
        counters = engine.counters
        _add(total, part)
        if part.stop_reason:
            break
    setup = plan.setups[0]
    stored = read_records(records_path(setup.root, setup.run_id, RUN_TYPE_CAPABILITY))
    summary = build_capability_summary(
        plan.items, stored, run_id=setup.run_id, provider=setup.provider, model_id=setup.model_id, template_version=setup.template.version
    )
    return CapabilityOutcome(total, summary, write_capability_summary(setup.root, summary))


__all__ = [
    "CAPABILITY_DATASET_ID",
    "CapabilityError",
    "CapabilityItem",
    "CapabilityOutcome",
    "CapabilityPlan",
    "LoadedItems",
    "build_capability_summary",
    "case_inputs_of",
    "categorical_values_exact",
    "item_problems",
    "item_result",
    "load_items",
    "manifest_of",
    "plan_num_ctx",
    "prepare_capability",
    "run_capability",
    "write_capability_summary",
]
