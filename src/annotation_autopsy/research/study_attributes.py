"""Research-only access to study-dataset worker attribute files.

This is the only module allowed to read a study ``<dataset_id>_attributes_research_only.csv``
file. It is for the separate fairness experiment only. Operational code never imports this
module, and a static code-reference scan enforces that (not runtime access control).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.tabular import read_header_line, read_records

DATASET_ID_COLUMN = "dataset_id"
WORKER_ID_COLUMN = "worker_id"


def read_study_attributes(
    path: Path, dataset_id: str, expected_columns: Sequence[str]
) -> pd.DataFrame:
    """Read a study attribute file with every cell kept as text.

    The header must equal ``dataset_id``, ``worker_id`` and ``expected_columns`` in that
    order, and every row must carry ``dataset_id``. Otherwise ``LoadError`` is raised
    before any row is returned. Cells are never converted, trimmed or filled.
    """
    header = [DATASET_ID_COLUMN, WORKER_ID_COLUMN, *expected_columns]
    if read_header_line(path) != header:
        raise LoadError(f"{path.name}: the header differs from the expected header")
    rows = list(read_records(path, header))
    for row in rows:
        if row[0] != dataset_id:
            raise LoadError(f"{path.name}: a row belongs to another dataset")
    return pd.DataFrame(rows, columns=header, dtype=object)
