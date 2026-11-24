"""View model, shared pieces. The parts live in ``vm_dossier``, ``vm_cards``, ``vm_decision`` and ``vm_screens``.

The view model turns a validated dossier, its decision summary and the import result into plain records.

Templates read only these records. Every fixed string comes from the message catalogue; every other
string comes from the dossier, the decision files or the import result. The view model applies no
investigation or evidence rule: it arranges what the dossier already states. This module imports no UI
library and no validator rule.
"""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.messages import Catalogue

# Display tokens per outcome and availability. Templates use these tokens and never branch on labels.
OUTCOME_STYLE: dict[str, tuple[str, str]] = {
    "supported": ("outcome-supported", "filled-circle"),
    "contradicted": ("outcome-contradicted", "hollow-circle"),
    "conflicting_or_ambiguous": ("outcome-conflicting", "overlapping-circles"),
    "insufficient_evidence": ("outcome-insufficient", "dashed-circle"),
}
AVAILABILITY_STYLE: dict[str, tuple[str, str]] = {
    "available": ("availability-available", "solid-square"),
    "partially_available": ("availability-partial", "half-square"),
    "unavailable": ("availability-unavailable", "dash"),
}


@dataclass(frozen=True)
class Text:
    """One piece of text and where it came from: ``catalogue`` (fixed copy) or ``data`` (from a file)."""

    value: str
    origin: str = "data"


def fixed(key: str, catalogue: Catalogue, **values: object) -> Text:
    return Text(catalogue.render(key, **values), "catalogue")


def data(value: str) -> Text:
    return Text(value, "data")


def optional(value: str | None, catalogue: Catalogue) -> Text:
    """The value, or the catalogue's "Not provided" when it is absent."""
    return data(value) if value is not None else fixed("not_provided", catalogue)


@dataclass(frozen=True)
class LabelledValue:
    label: Text
    value: Text


@dataclass(frozen=True)
class Notice:
    key: str
    heading: Text | None
    body: Text

