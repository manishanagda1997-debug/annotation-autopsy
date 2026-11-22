"""Check names of the study catalogues are unique (task 7.3, R17.2)."""

from __future__ import annotations

import pytest

from annotation_autopsy.ingest.study.checks import catalogue
from annotation_autopsy.ingest.study.checks.catalogue import (
    build_full_catalogue,
    catalogue_names,
    dataset_module_name,
    dataset_module_names,
    duplicate_names,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import generic_specs

GENERIC_NAMES = [
    "files.present",
    "files.pins_match",
    "mapping.complete",
    "header.matches_mapping",
    "rows.source_count",
    "tables.row_counts",
    "missing.counts_by_field",
    "missing.reason_recorded",
    "timing.rules",
    "research.consistent_per_worker",
    "worker_ids.counts",
    "quality.model_rows_not_workers",
]


def _spec(*names: str) -> StudyCheckSpec:
    return StudyCheckSpec(names, ("10.1",), lambda ctx: [])


def test_generic_names_are_listed_and_unique() -> None:
    names = catalogue_names(generic_specs())
    assert names == GENERIC_NAMES
    assert duplicate_names(generic_specs()) == []


def test_duplicate_name_is_found() -> None:
    assert duplicate_names([_spec("a.one", "a.two"), _spec("a.one")]) == ["a.one"]


def test_full_catalogue_fails_on_a_duplicate_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(catalogue.CATALOGUES, "dup-set", lambda: [_spec("files.present")])
    with pytest.raises(ValueError, match="files.present"):
        build_full_catalogue("dup-set")


def test_every_dataset_module_has_unique_names_across_generic() -> None:
    import importlib

    for module_name in dataset_module_names():
        module = importlib.import_module(f"{catalogue.__package__}.{module_name}")
        specs = (*generic_specs(), *module.build_catalogue())
        assert duplicate_names(specs) == [], module_name


def test_dataset_module_is_found_by_file_name() -> None:
    assert dataset_module_name("mhs").endswith(".checks.mhs")  # type: ignore[union-attr]
    assert dataset_module_name("synthetic-dataset").endswith(".checks.synthetic_dataset")  # type: ignore[union-attr]
    assert dataset_module_name("generic") is None
    assert build_full_catalogue("no-such-dataset") == generic_specs()
