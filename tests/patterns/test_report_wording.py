"""Wording check of the Stage 5 report (pattern-analysis task 5.15; Requirements 1.1, 5.3 and 10.2)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT = REPO_ROOT / "results" / "pattern_analysis" / "report.md"
APPLICABILITY = REPO_ROOT / "results" / "pattern_analysis" / "applicability.json"
FORBIDDEN = re.compile(r"\b(bots?|cheaters?|spammers?|ai users?|caught)\b", re.IGNORECASE)
LIMITS = ("Simulated results show whether the detectors find constructed patterns. They are not real-world detection rates, "
          "and simulated workers carry no demographic information.")

pytestmark = pytest.mark.skipif(not REPORT.is_file(), reason="results/pattern_analysis/report.md is not written yet")


def _text() -> str:
    return REPORT.read_text(encoding="utf-8")


def test_no_forbidden_term_for_any_worker() -> None:
    assert FORBIDDEN.findall(_text()) == []


def test_the_simulated_result_limits_are_stated() -> None:
    assert LIMITS in _text()


def test_no_verdict_on_fairness_or_accuracy() -> None:
    text = _text().lower()
    for claim in ("detectors are fair", "detection rate of", "accuracy of", "false-alert rate of"):
        assert claim not in text


NAMES = {"dices350": "DICES-350", "judgmentbench": "JudgmentBench", "goemotions": "GoEmotions",
         "measuring_hate_speech": "Measuring Hate Speech", "crowdspeech": "CrowdSpeech", "privacyalign": "PrivacyAlign"}


def _mentions(cell: str, definition: str) -> bool:
    if re.search(rf"\b{definition}\b", cell):
        return True
    ranges = re.findall(r"\b([A-Z])(\d) to \1(\d)\b", cell)
    return any(definition[0] == letter and int(low) <= int(definition[1:]) <= int(high) for letter, low, high in ranges)


def test_every_not_applicable_definition_is_listed_with_its_dataset() -> None:
    record = json.loads(APPLICABILITY.read_text(encoding="utf-8"))
    section = _text().split("### Patterns that do not apply", 1)[1].split("\n## ", 1)[0]
    rows = {cells[0]: cells[1] for line in section.splitlines() if line.startswith("| ") and "---" not in line
            for cells in [[c.strip() for c in line.strip("|").split("|")]]}
    for dataset, definitions in record.items():
        missing = [d for d, row in definitions.items() if row["status"] != "applicable"]
        own = " ".join(cell for name, cell in rows.items() if NAMES[dataset] in name)
        shared = rows.get("All five", "") if dataset != "privacyalign" else ""
        for definition in missing:
            if dataset == "privacyalign":
                assert "every pattern" in own, definition
            else:
                assert _mentions(own, definition) or _mentions(shared, definition), (dataset, definition)
        for definition in [d for d, row in definitions.items() if row["status"] == "applicable"]:
            assert not _mentions(own, definition) and not _mentions(shared, definition), (dataset, definition)


def test_insufficient_data_counts_are_given() -> None:
    text = _text()
    assert "Insufficient data" in text and "insufficient data" in text
    for dataset in ("dices350", "judgmentbench", "goemotions", "measuring_hate_speech", "crowdspeech"):
        counts = json.loads((REPO_ROOT / "results" / "pattern_analysis" / f"real_{dataset}_evaluation.json").read_text(encoding="utf-8"))
        for cohort in counts["evaluation"]["counts"].values():
            for row in cohort.values():
                assert f"{row['insufficient_data']:,}" in text
