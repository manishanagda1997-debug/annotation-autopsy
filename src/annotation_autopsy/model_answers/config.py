"""Configuration documents of the model-answers feature.

Every model is frozen, strict and rejects unknown fields. A document that breaks a rule is
refused as a whole. No model holds a key value: ``ProvidersFile`` holds environment variable
names only.
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Text = Annotated[str, StringConstraints(min_length=1)]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
DateText = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]

LOCAL_PROVIDER = "ollama_local"
ProviderName = Literal["anthropic", "google", "groq", "openai", "ollama_local"]
TaskType = Literal["safety_rating", "pair_judgement", "emotion_labels", "survey_answers"]
GateName = Literal["M2", "M3", "M3R", "M4", "M5", "M6", "M7"]

# The kind of a run. Every Run_Record and every ledger line names it. A capability run uses the constructed items of
# the Capability_Check and never enters a Stage 4 table, a dataset count, an aggregate or a comparison.
RUN_TYPE_DATASET = "dataset"
RUN_TYPE_CAPABILITY = "capability"
RUN_TYPES: tuple[str, ...] = (RUN_TYPE_DATASET, RUN_TYPE_CAPABILITY)

HARD_CAP_USD: float = 10.0
# The Prompt_Template version of each Task_Type. survey_answers uses v3: v2 added the project-defined values for a
# comment that targets none of the eight identity groups, and v3 limits them to that case. No fallback: an unknown Task_Type raises KeyError.
TEMPLATE_VERSIONS: dict[str, str] = {
    "safety_rating": "v1",
    "pair_judgement": "v1",
    "emotion_labels": "v1",
    "survey_answers": "v3",
}
PLANNED_BUDGET_USD: float = 8.0
# Providers whose plan relies on published per-minute limits (the Google unpaid tier and the Groq free plan). A plan
# that sets their Settings without a pacing entry is refused (Requirement 10, criterion 14).
PACED_PROVIDERS: tuple[str, ...] = ("google", "groq")
CONTINGENCY_RESERVE_USD: float = 2.0

_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
_KEY_VALUE_PREFIXES: tuple[str, ...] = ("sk-", "AIza", "sk_", "gsk_")


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Settings(_Doc):
    """Every request parameter that is set, with its fixed value (Requirement 9, criterion 5)."""

    # ``None`` leaves the sampling temperature to the provider: the adapter sends none and reports it in
    # ``omitted_settings``. The external models run on their provider defaults (Requirement 2).
    temperature: Annotated[float, Field(ge=0.0, le=2.0)] | None = None
    max_output_tokens: Annotated[int, Field(gt=0)]
    structured_output_mode: Text
    reasoning_setting: Text
    connect_timeout_s: Annotated[float, Field(gt=0)]
    read_timeout_s: Annotated[float, Field(gt=0)]
    max_attempts: Annotated[int, Field(ge=1)]
    # Only the local provider sets it (Requirement 13, criterion 6). Every other provider leaves it out.
    num_ctx: Annotated[int, Field(gt=0)] | None = None


class Pacing(_Doc):
    """Request pacing for one provider, sized to its published per-minute limits (Requirement 10, criterion 14).

    Before each request the run waits until the requests and the tokens of the last 60 seconds, plus the
    estimate of the next request, stay within these limits. The estimate of a sent request is replaced by the
    usage the provider reports, once it is known.
    """

    requests_per_minute: Annotated[int, Field(gt=0)]
    tokens_per_minute: Annotated[int, Field(gt=0)]
    # A local ceiling below a published tokens-per-day limit that has no remaining-tokens header (Groq). The run counts a
    # rolling 24-hour window of reported tokens and does not send a request that would pass it.
    tokens_per_day_ceiling: Annotated[int, Field(gt=0)] | None = None


class Plan(_Doc):
    """The plan: seed, cost limits, retry limits and the Settings per provider and Task_Type."""

    plan_version: Text
    seed: int
    max_cases_per_task_type: Annotated[int, Field(gt=0)]
    hard_cap_usd: Annotated[float, Field(gt=0)]
    planned_budget_usd: Annotated[float, Field(gt=0)]
    contingency_reserve_usd: Annotated[float, Field(ge=0)]
    max_retries_per_run: Annotated[int, Field(ge=0)]
    max_consecutive_errors: Annotated[int, Field(ge=1)]
    backoff_seconds: Annotated[list[Annotated[float, Field(ge=0)]], Field(min_length=1)]
    retry_after_cap_seconds: Annotated[float, Field(ge=0)]
    settings: dict[ProviderName, dict[TaskType, Settings]]
    # Required for every provider of ``PACED_PROVIDERS`` that has Settings (Requirement 10, criterion 14).
    pacing: dict[ProviderName, Pacing] = {}

    @model_validator(mode="after")
    def _budget_rules(self) -> Plan:
        if not math.isclose(self.planned_budget_usd + self.contingency_reserve_usd, self.hard_cap_usd, abs_tol=1e-9):
            raise ValueError("planned budget plus contingency reserve must equal the hard cap")
        if not math.isclose(self.contingency_reserve_usd, self.planned_budget_usd * 0.25, abs_tol=1e-9):
            raise ValueError("contingency reserve must be 25 percent of the planned budget")
        if self.hard_cap_usd > HARD_CAP_USD:
            raise ValueError(f"hard cap must not exceed {HARD_CAP_USD} US dollars")
        unpaced = sorted(p for p in self.settings if p in PACED_PROVIDERS and p not in self.pacing)
        if unpaced:
            raise ValueError(f"the plan sets {', '.join(unpaced)} without a pacing entry; their published per-minute limits need one")
        return self


class PriceRecord(_Doc):
    """One price record, filled from the provider's pricing page with its URL and date."""

    provider: ProviderName
    model_id: Text
    input_usd_per_million_tokens: Annotated[float, Field(ge=0)]
    output_usd_per_million_tokens: Annotated[float, Field(ge=0)]
    context_window_tokens: Annotated[int, Field(gt=0)]
    source_url: Text
    checked_on: DateText
    # For a model used on a free tier the prices above are 0 (what the budget counts). The provider's standard paid
    # rates and the evidence of the free tier are kept here as text, for reference only.
    reference_note: Text | None = None


class ProviderTerms(_Doc):
    """The owner's record of one provider's paid-tier terms (Requirement 3, criterion 1)."""

    provider: ProviderName
    access_tier: Text
    paid_tier: bool
    trains_on_submitted_data: bool
    retention: Text
    abuse_monitoring: Text
    human_review: Text
    deletion: Text
    source_url: Text
    checked_on: DateText


class ProviderEntry(_Doc):
    provider: ProviderName
    key_env: Text

    @field_validator("key_env")
    @classmethod
    def _name_only(cls, value: str) -> str:
        if not _ENV_NAME.fullmatch(value) or value.startswith(_KEY_VALUE_PREFIXES):
            raise ValueError("key_env must be an environment variable name in capitals, never a key value")
        return value

    @field_validator("provider")
    @classmethod
    def _no_local_key(cls, value: str) -> str:
        if value == LOCAL_PROVIDER:
            raise ValueError("the local provider needs no key and has no entry here")
        return value


class ProvidersFile(_Doc):
    """``providers.json``: the environment variable name of each provider, and nothing else."""

    providers: Annotated[list[ProviderEntry], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique(self) -> ProvidersFile:
        names = [p.provider for p in self.providers]
        envs = [p.key_env for p in self.providers]
        if len(set(names)) != len(names):
            raise ValueError("a provider is listed twice")
        if len(set(envs)) != len(envs):
            raise ValueError("two providers share one key variable name")
        return self


class Approval(_Doc):
    """``approvals/<gate>.json``: SHA-256 values of the approved artefacts and the owner's date."""

    gate: GateName
    approved_on: DateText
    artefact_sha256: Annotated[dict[Text, Sha256Hex], Field(min_length=1)]


class AllowlistField(_Doc):
    """One field that may be copied into a request.

    ``column`` is the column of the table that is read. ``source_column`` is the column of the
    source file in the Field_Mapping. ``target`` is the Field_Mapping target of that column
    (``model_input.<field>``), or ``dices_e.<internal name>`` for DICES-350.
    """

    column: Text
    source_column: Text
    target: Text


class Allowlist(_Doc):
    """The committed list of source fields that may be sent for one Task_Type."""

    dataset_id: Text
    task_type: TaskType
    version: Text
    description: Text
    source_kind: Literal["study_mapping", "dices_mapping"]
    mapping_path: Text
    table_path: Text
    grain: Literal["task", "record"]
    key_column: Text
    key_source_column: Text
    key_target: Text
    table_key_column: Text
    shared_table_path: Text | None = None
    fields: Annotated[list[AllowlistField], Field(min_length=1)]

    @model_validator(mode="after")
    def _shape(self) -> Allowlist:
        columns = [f.column for f in self.fields]
        if len(set(columns)) != len(columns):
            raise ValueError("a column is listed twice")
        if self.key_column in columns:
            raise ValueError("the key column is not a payload field")
        if self.grain == "record" and (self.shared_table_path is None or self.table_key_column == self.key_column):
            raise ValueError("a record-grain allowlist needs a shared table and a record key column")
        if self.grain == "task" and (self.shared_table_path is not None or self.table_key_column != self.key_column):
            raise ValueError("a task-grain allowlist reads one table keyed by the key column")
        return self

    @property
    def field_columns(self) -> tuple[str, ...]:
        return tuple(f.column for f in self.fields)


def template_version_for(task_type: str) -> str:
    """The approved Prompt_Template version of ``task_type``. Raises ``KeyError`` for an unknown Task_Type."""
    return TEMPLATE_VERSIONS[task_type]
