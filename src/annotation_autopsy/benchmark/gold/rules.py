"""The rule-number set of Guideline_V1 (design "Rule numbers").

A rule is a line that starts with ``N.M `` (for example the heading line of rule 2.10). A lettered
item directly under a rule, written ``- (x) ...``, is the rule ``N.M(x)``; in Guideline_V1 these are the four
groups under 3.2. Nothing else counts: a number inside running text is not a rule.
"""
from __future__ import annotations

import re
from pathlib import Path

GUIDELINE_PATH = Path("data") / "demo_guideline" / "demo_safety_guideline_v1.md"
_RULE = re.compile(r"^(\d+\.\d+) ")
_ITEM = re.compile(r"^- \(([a-z])\) ")


def rule_ids_from_text(text: str) -> frozenset[str]:
    rules: set[str] = set()
    current: str | None = None
    for line in text.splitlines():
        rule = _RULE.match(line)
        if rule:
            current = rule.group(1)
            rules.add(current)
            continue
        item = _ITEM.match(line)
        if item and current is not None:
            rules.add(f"{current}({item.group(1)})")
        elif line.startswith("#"):
            current = None
    return frozenset(rules)


def rule_ids(path: Path) -> frozenset[str]:
    return rule_ids_from_text(path.read_text(encoding="utf-8"))
