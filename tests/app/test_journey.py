"""Task 9.1: the full journey Import, Select, Dossier for every sample, offline and without an engine."""

from __future__ import annotations

import re
import socket
import sys
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import CATALOGUE, OUTCOME_NAMES
from annotation_autopsy.app.provider import SampleProvider
from tests.app.conftest import NetworkBlocked
from tests.support.expected_matrix import MATRIX
from tests.support.journey_tools import OPENED_DIRECTLY, journey, visible_text
from tests.support.web_tools import esc


@pytest.mark.parametrize("sample_id", sorted(MATRIX))
def test_journey_for_each_sample_S01_to_S25(tmp_path: Path, sample_id: str) -> None:
    walk = journey(tmp_path, sample_id)
    assert set(walk.pages) == {"import", "select", "dossier"}
    assert "<h1>Import files</h1>" in walk.pages["import"] and "<h1>Select a submission</h1>" in walk.pages["select"]
    assert walk.case.split("/")[0] in walk.pages["dossier"]


def test_samples_without_a_review_record_are_opened_directly(tmp_path: Path) -> None:
    s09 = journey(tmp_path / "s09", "S09")
    assert "Annotation information imported. QC decision evidence unavailable." in s09.pages["import"]
    assert "No rejected or disputed submissions were found." in s09.pages["select"]
    record = s09.pages["dossier"].split('<section id="reviewer-record"', 1)[1].split("</section>", 1)[0]
    assert "Annotation information imported. QC decision evidence unavailable." in record
    s25 = journey(tmp_path / "s25", "S25")
    assert "QC decision evidence unavailable: no review record matches this annotation." in s25.pages["dossier"]
    assert set(OPENED_DIRECTLY) == {"S09", "S25"}


def test_journey_runs_with_no_engine_and_no_external_ai_provider(tmp_path: Path) -> None:
    """Only the modules the journey itself loads are checked; other tests may load research code earlier."""
    before = set(sys.modules)
    walk = journey(tmp_path, "S01")
    loaded = set(sys.modules) - before
    assert isinstance(walk.app.extensions["autopsy_state"]["config"].provider, SampleProvider)
    assert not {m for m in loaded if m.split(".")[0] in {"openai", "anthropic"} or m.startswith(("google.generativeai", "google.genai"))}
    assert not {m for m in loaded if m.startswith("annotation_autopsy.") and m.split(".")[1] in {"engine", "investigation", "research", "ingest"}}


def test_journey_makes_no_network_connection(tmp_path: Path) -> None:
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("example.org", 80), timeout=1)
    walk = journey(tmp_path, "S02")  # the whole journey runs while connections are refused
    assert walk.pages["dossier"]


@pytest.mark.parametrize("sample_id", sorted(MATRIX))
def test_journey_shows_the_expected_outcome_label_and_card_availability_for_each_sample(tmp_path: Path, sample_id: str) -> None:
    page = journey(tmp_path, sample_id).pages["dossier"]
    row = MATRIX[sample_id]
    assert f"<code>{row.outcome}</code>" in page and esc(OUTCOME_NAMES[row.outcome]) in page
    labels = [re.sub(r"<[^>]+>", "", part.split("</p>", 1)[0].split(">", 1)[1]).strip() for part in page.split('<p class="availability"')[1:]]
    assert labels == [CATALOGUE.render(f"availability.{state}") for state in row.cards]
    assert "Provisional outcome from the evidence (not a final decision)" in visible_text(page)
