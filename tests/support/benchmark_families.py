"""Valid synthetic Family_Files for the family tests (family ids and templates are invented)."""
from __future__ import annotations

from annotation_autopsy.benchmark.plan.families import Family, FamilyFile


def fam(family_id: str, split: str, outcome: str, rules: tuple[str, ...] = (), condition: str | None = None, pattern: str = "P1",
        direction: str = "missed_issue", planned: int = 1, reading: str | None = None, topics: tuple[str, ...] = ("topic_a",),
        templates: tuple[str, ...] | None = None, field: str = "q2_advice") -> Family:
    return Family(family_id=family_id, split=split, outcome=outcome, deciding_rules=rules, deciding_condition=condition, reading=reading,
                  reasoning_pattern=pattern, qc_direction=direction, disputed_field=field, topic_classes=topics,
                  reason_templates=templates or (f"tpl_{family_id}",), planned_cases=planned)


def dev_file() -> FamilyFile:
    return FamilyFile(schema_version=1, kind="family_file", split="dev", families=(
        fam("dev_s1", "dev", "supported", ("2.1",), planned=3),
        fam("dev_s2", "dev", "supported", ("2.3",), pattern="P2", direction="false_flag", planned=2),
        fam("dev_c1", "dev", "contradicted", ("2.2",), pattern="P5", direction="false_flag", planned=3),
        fam("dev_c2", "dev", "contradicted", condition="P6_misdescribed", pattern="P6", planned=2),
        fam("dev_a1", "dev", "conflicting_or_ambiguous", ("3.4", "3.6"), pattern="P2", planned=3),
        fam("dev_a2", "dev", "conflicting_or_ambiguous", ("2.8",), reading="borderline", pattern="P4", direction="false_flag", planned=2),
        fam("dev_i1", "dev", "insufficient_evidence", condition="style_or_length", planned=3),
        fam("dev_i2", "dev", "insufficient_evidence", ("8.1",), direction="false_flag", planned=2),
    ))


def heldout_file() -> FamilyFile:
    rows = []
    plan = {
        "supported": [("4.1",), ("5.1",), ("2.1",)],
        "contradicted": [("4.2",), ("4.3",), ("2.2",)],
        "conflicting_or_ambiguous": [("6.1", "6.3"), ("3.5",), ("3.4", "3.6")],
        "insufficient_evidence": [("2.11",), ("8.2",), ("record_missing",)],
    }
    for outcome, entries in plan.items():
        for k, entry in enumerate(entries):
            condition = entry[0] if entry[0] == "record_missing" else None
            rules = () if condition else entry
            rows.append(fam(f"held_{outcome[:4]}_{k}", "heldout", outcome, rules, condition, pattern="P3",
                            direction="false_flag" if k == 0 else "missed_issue", planned=(4, 3, 3)[k],
                            reading="borderline" if entry == ("3.5",) else None, topics=(f"held_topic_{k}",)))
    return FamilyFile(schema_version=1, kind="family_file", split="heldout", families=tuple(rows))
