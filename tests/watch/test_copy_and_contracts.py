"""Stage 6 task 9: fixed copy and safeguard contracts."""

from __future__ import annotations

import pytest

from annotation_autopsy.watch import formats as f
from annotation_autopsy.watch.messages import (
    NOTICE_NOT_CONSENT, PROHIBITED_SECONDARY_USES, STAGE11_ENFORCEMENT, secondary_use_allowed,
)
from tests.watch.test_formats import release


@pytest.mark.parametrize("name", [n for n in f.RELEASE_EVIDENCE_FIELDS if n != "consultation_ref"])
def test_real_use_blocked_for_each_missing_release_evidence_field(name: str) -> None:
    assert name in f.release_gate_problems(f.validate_record(release(**{name: None})))


def test_notice_is_not_consent_or_lawful_basis() -> None:
    assert NOTICE_NOT_CONSENT.startswith("Notice is not consent") and "does not assess" in NOTICE_NOT_CONSENT


def test_stage11_owns_access_logging_retention_and_cleanup() -> None:
    for word in ("access controls", "logging", "retention", "cleanup"):
        assert word in STAGE11_ENFORCEMENT
    assert "Stage 11 enforces access controls" in " ".join(f.__doc__.split())


def test_release_evidence_contains_retention_deletion_and_access_controls() -> None:
    assert {"retention_duration", "deletion_procedure_ref", "access_controls_ref", "export_controls_ref"} <= set(f.RELEASE_EVIDENCE_FIELDS)


@pytest.mark.parametrize("use", ["attendance", "productivity", "pay calculation", "ranking"])
def test_four_secondary_uses_are_refused(use: str) -> None:
    assert not secondary_use_allowed(use)
    assert len(PROHIBITED_SECONDARY_USES) == 4 and secondary_use_allowed("investigation")
