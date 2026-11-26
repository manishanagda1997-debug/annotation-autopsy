"""Price records and the context-window exclusion (Requirement 6, criterion 4; Requirement 9, criterion 4).

``prices.json`` holds ``{"prices": [PriceRecord, ...]}``. The window sizes come from those records. A Case is
excluded when the estimated input tokens of its Rendered_Prompt plus the maximum output tokens would
exceed the context window of at least one of the three models. The result feeds ``select.select_cases``
through its ``excluded`` parameter. No network and no table access.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.model_answers.budget import BudgetError, estimate_tokens
from annotation_autopsy.model_answers.config import PriceRecord, ProviderName
from annotation_autopsy.model_answers.requests.render import RenderedPrompt

PRICES_FILE_NAME = "prices.json"


def prompt_text(prompt: RenderedPrompt) -> str:
    """The full request text that is estimated: system, user and Output_Schema."""
    return "\n".join((prompt.system, prompt.user, prompt.schema))


def load_prices(path: Path) -> list[PriceRecord]:
    """Read a price file. A document that breaks a rule of ``PriceRecord`` is refused as a whole."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or set(document) != {"prices"} or not isinstance(document["prices"], list):
        raise BudgetError(f"{path.name}: expected an object with one key, 'prices', holding a list")
    return [PriceRecord.model_validate(entry) for entry in document["prices"]]


def price_for(prices: Iterable[PriceRecord], provider: ProviderName, model_id: str) -> PriceRecord:
    """The price record of a model. A model without one is not run (R9.4)."""
    found = [p for p in prices if p.provider == provider and p.model_id == model_id]
    if len(found) != 1:
        raise BudgetError(f"{len(found)} price records for {provider} model {model_id!r}; exactly one is needed")
    return found[0]


@dataclass(frozen=True)
class ContextExclusions:
    """The Cases left out because a prompt would not fit, in sorted order, with the count per provider."""

    case_keys: tuple[str, ...]
    per_provider: Mapping[str, int]

    @property
    def count(self) -> int:
        return len(self.case_keys)


def context_exclusions(
    prompts: Mapping[str, str],
    models: Mapping[ProviderName, str],
    prices: Iterable[PriceRecord],
    max_output_tokens: Mapping[ProviderName, int],
) -> ContextExclusions:
    """Case_Keys whose prompt text does not fit the window of at least one model (R6.4).

    ``prompts`` maps each Case_Key to its request text. ``models`` names one model per provider,
    and ``max_output_tokens`` holds the output limit per provider.
    """
    records = list(prices)
    windows = {p: price_for(records, p, m).context_window_tokens for p, m in models.items()}
    if set(max_output_tokens) != set(models):
        raise BudgetError("an output limit is needed for every provider")
    excluded: set[str] = set()
    counts = dict.fromkeys(sorted(models), 0)
    for key, text in prompts.items():
        needed = estimate_tokens(text)
        misfits = [p for p, window in windows.items() if needed + max_output_tokens[p] > window]
        if misfits:
            excluded.add(key)
            for provider in misfits:
                counts[provider] += 1
    return ContextExclusions(tuple(sorted(excluded)), counts)
