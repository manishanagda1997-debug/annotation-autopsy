"""The Hidden_Field names: every gold-key field except ``case_id``, kept in one place (design Mechanism 1).

Names only. The gold key schema imports this module; nothing in ``case`` imports the gold schema.
"""
from __future__ import annotations

from annotation_autopsy.benchmark.vocab import HIDDEN_GOLD_FIELD_NAMES

HIDDEN_FIELD_NAMES: tuple[str, ...] = HIDDEN_GOLD_FIELD_NAMES
