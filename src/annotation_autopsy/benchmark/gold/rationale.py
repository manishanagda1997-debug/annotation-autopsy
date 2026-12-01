"""The rationale label check (Req 15.12 to 15.14; design "Authoring checks").

A rationale holds ``Main explanation:`` and ``Not <outcome>:`` for each of the three other outcomes, each exactly
once, each at the start of a line and followed by some text (on its line or the lines after, up to the next label).
The case's own ``Not <outcome>:`` label must not occur. The content and the number of sentences are never judged.
Every defect gives one answer, False: no message may name a label, because naming one would tell which outcomes
the case is not.
"""
from __future__ import annotations

import re

from annotation_autopsy.benchmark.vocab import Outcome

MAIN = "Main explanation:"


def not_label(outcome: Outcome) -> str:
    return f"Not {outcome.value}:"


_ALL_LABELS = (MAIN, *(not_label(o) for o in Outcome))
_LABEL_AT_START = re.compile(r"^(" + "|".join(re.escape(label) for label in _ALL_LABELS) + r")", re.MULTILINE)


def rationale_ok(text: str, outcome: Outcome) -> bool:
    required = [MAIN, *(not_label(o) for o in Outcome if o != outcome)]
    found = list(_LABEL_AT_START.finditer(text))
    labels = [m.group(1) for m in found]
    if not_label(outcome) in labels or sorted(labels) != sorted(required):
        return False
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(text)
        if not text[match.end():end].strip():
            return False
    return True
