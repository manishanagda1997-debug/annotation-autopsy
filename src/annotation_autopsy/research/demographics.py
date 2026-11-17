"""Research-only access to the rater attribute file.

This is the only module allowed to read the file
``data/processed/dices350_demographics_research_only.csv``. It is for the
separate fairness experiment only. Operational code never imports this module,
and a static test enforces that.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from annotation_autopsy.ingest.loader import load_text_csv
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS

DEMOGRAPHICS_COLUMNS: tuple[str, ...] = ("rater_id", *DEMOGRAPHIC_FIELDS)


def read_demographics(path: Path) -> pd.DataFrame:
    """Read the research-only attribute file with every value as text."""
    return load_text_csv(path, DEMOGRAPHICS_COLUMNS)