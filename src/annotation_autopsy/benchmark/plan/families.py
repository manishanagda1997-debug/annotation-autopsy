"""Family_File model and Family_Validator (Req 1, 2; protocol sections 5, 6 and 7).

Beyond the schema, the validator checks every value against the frozen sources: the disputed field must be an
internal name of a Question 2 to 6 rating field in the field mapping, each expert code must be a code of mapping
section D, and every rule that the Planned_Pool gives a reading (2.8 and 3.5) must carry exactly the reading the
pool sets for the family's outcome.

A family is defined by its deciding entry (the sorted rule set, or a condition such as ``P6_misdescribed``), its
reasoning pattern and its QC direction: ``family_key``. Topic classes, templates and the id never change the key.
``validate_families`` runs every check and returns every violation as a family id (or an outcome group) and the
protocol section it breaks. With the other split's file it also runs the cross-split rules, where P4 and P9b
count as one pattern.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from annotation_autopsy.benchmark.plan.planned_pool import Condition, PlannedPool
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap, section_table_cells
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.redaction import safe_errors
from annotation_autopsy.benchmark.vocab import CheckName, FamilyId, FieldPath, FileLabel, MsgId, Outcome, Pattern, QcDirection, Split, pattern_group

KIND = "family_file"
PLANNED_PER_OUTCOME = {Split.DEV: 5, Split.HELDOUT: 10}
MIN_LESS_COMMON_DIRECTION = 2



@dataclass(frozen=True)
class FamilyVocabulary:
    """The allowed disputed fields (internal names) and expert reason codes, from the frozen field mapping."""

    disputable_fields: frozenset[str]
    expert_codes: frozenset[str]

    @classmethod
    def from_mapping_text(cls, text: str) -> "FamilyVocabulary":
        names = FieldNameMap.from_text(text).mapping
        disputable = frozenset(c.internal_name for c in names.columns if c.group == "rating" and not c.internal_name.startswith("q1_"))
        codes = frozenset(row[0] for row in section_table_cells(text, "D") if row and row[0].startswith("acceptance_"))
        return cls(disputable, codes)

    @classmethod
    def from_root(cls, root: Path) -> "FamilyVocabulary":
        return cls.from_mapping_text((root / MAPPING_PATH).read_text(encoding="utf-8"))


class Family(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    family_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    split: Split
    outcome: Outcome
    deciding_rules: tuple[str, ...]
    deciding_condition: Condition | None
    reading: Literal["clear", "borderline"] | None
    reasoning_pattern: Pattern
    qc_direction: QcDirection
    disputed_field: str = Field(pattern=r"^q[2-6]_[a-z_]+$")
    topic_classes: tuple[str, ...] = Field(min_length=1)
    reason_templates: tuple[str, ...] = Field(min_length=1)
    planned_cases: int = Field(ge=1)
    keywords: tuple[str, ...] = ()
    expert_codes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _one_deciding_field(self) -> "Family":
        if bool(self.deciding_rules) == (self.deciding_condition is not None):
            raise ValueError("exactly one of deciding_rules and deciding_condition is used")
        if self.disputed_field.endswith("_overall"):
            raise ValueError("an overall field is not disputable")
        if any(not c.startswith("acceptance_") for c in self.expert_codes):
            raise ValueError("an expert code starts with acceptance_")
        return self


class FamilyFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["family_file"]
    split: Split
    families: tuple[Family, ...]


@dataclass(frozen=True)
class Violation:
    """A family id or a group (an outcome or ``split_outcome``), the protocol section and the check."""

    family_id: FamilyId | None
    group: CheckName | None
    section: int
    check: CheckName


def load_family_file(path: Path) -> FamilyFile:
    try:
        return FamilyFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None
    except ValidationError as error:
        location, kind = safe_errors(error)[0]
        raise BenchmarkError(MsgId.FILE_FIELD_INVALID, file=FileLabel(path.name),
                             location=FieldPath(".".join(str(p) for p in location) or "root"),
                             reason=CheckName(kind.split(".")[0])) from None


def family_file_bytes(ff: FamilyFile) -> bytes:
    return canonical_json_bytes(ff.model_dump(mode="json"))


def deciding_entry(f: Family) -> tuple[str, ...]:
    return tuple(sorted(f.deciding_rules)) if f.deciding_rules else (str(f.deciding_condition),)


def family_key(f: Family) -> tuple[tuple[str, ...], Pattern, QcDirection]:
    """Sorted deciding rules (or the condition), the pattern and the direction: nothing else."""
    return deciding_entry(f), f.reasoning_pattern, f.qc_direction


def _v(f: Family | None, section: int, check: str, group: str | None = None) -> Violation:
    return Violation(FamilyId(f.family_id) if f else None, CheckName(group) if group else None, section, CheckName(check))


def validate_families(ff: FamilyFile, pool: PlannedPool, rule_ids: frozenset[str], other: FamilyFile | None = None, *,
                      vocabulary: FamilyVocabulary) -> list[Violation]:
    found: list[Violation] = []
    families = ff.families
    # Section 5: one split per family, unique ids, one entry per family key.
    for f in families:
        if f.split != ff.split:
            found.append(_v(f, 5, "split_differs_from_file"))
    for family_id, n in Counter(f.family_id for f in families).items():
        if n > 1:
            found += [_v(f, 5, "family_id_repeated") for f in families if f.family_id == family_id][:1]
    by_key: dict[tuple, list[Family]] = defaultdict(list)
    for f in families:
        by_key[family_key(f)].append(f)
    for group in by_key.values():
        found += [_v(f, 5, "duplicate_family") for f in group[1:]]
    # Section 5: pool membership, existing rules, the 2.8 reading.
    for f in families:
        if deciding_entry(f) not in pool.deciding_entries(f.outcome):
            found.append(_v(f, 5, "deciding_entry_not_in_pool"))
        if any(r not in rule_ids for r in f.deciding_rules):
            found.append(_v(f, 5, "unknown_rule"))
        found += _reading_violations(f, pool)
        if f.disputed_field not in vocabulary.disputable_fields:
            found.append(_v(f, 3, "unknown_disputed_field"))
        if any(code not in vocabulary.expert_codes for code in f.expert_codes):
            found.append(_v(f, 8, "unknown_expert_code"))
    # Sections 7 and 6: planned totals and the less common direction, per outcome of this split.
    want = PLANNED_PER_OUTCOME[ff.split]
    for outcome in Outcome:
        members = [f for f in families if f.outcome == outcome]
        if sum(f.planned_cases for f in members) != want:
            found.append(_v(None, 7, "planned_total", f"{ff.split.value}_{outcome.value}"))
        per_direction = Counter({d: 0 for d in QcDirection})
        for f in members:
            per_direction[f.qc_direction] += f.planned_cases
        if min(per_direction.values()) < MIN_LESS_COMMON_DIRECTION:
            found.append(_v(None, 6, "less_common_direction", f"{ff.split.value}_{outcome.value}"))
    if sum(f.planned_cases for f in families) != want * len(Outcome):
        found.append(_v(None, 7, "planned_total", f"{ff.split.value}_all"))
    # Section 5: each outcome keeps a pool entry that dev does not use.
    dev = families if ff.split == Split.DEV else (other.families if other and other.split == Split.DEV else ())
    if ff.split == Split.DEV or other is not None:
        for outcome in Outcome:
            used = {deciding_entry(f) for f in dev if f.outcome == outcome}
            if not pool.deciding_entries(outcome) - used:
                found.append(_v(None, 5, "every_pool_entry_used_in_dev", outcome.value))
    if other is not None:
        found += cross_split_violations(ff, other)
    return found


def _reading_violations(f: Family, pool: PlannedPool) -> list[Violation]:
    """Each rule with a pool reading needs exactly that reading for the family's outcome; no reading otherwise."""
    bound = [r for r in f.deciding_rules if r in pool.reading_rules()]
    found = []
    for rule in bound:
        required = pool.reading_for(f.outcome, rule)
        if required is None or f.reading != required:
            found.append(_v(f, 5, "reading_2_8" if rule == "2.8" else "reading_rule"))
    if not bound and f.reading is not None:
        found.append(_v(f, 5, "reading_not_used"))
    return found


def cross_split_violations(first: FamilyFile, second: FamilyFile) -> list[Violation]:
    if first.split == second.split:
        return [_v(None, 5, "both_files_have_one_split", first.split.value)]
    dev, held = (first, second) if first.split == Split.DEV else (second, first)
    found: list[Violation] = []
    dev_ids = {f.family_id for f in dev.families}
    found += [_v(f, 5, "family_in_both_splits") for f in held.families if f.family_id in dev_ids]
    for outcome in Outcome:
        dev_used = {deciding_entry(f) for f in dev.families if f.outcome == outcome}
        if not {deciding_entry(f) for f in held.families if f.outcome == outcome} - dev_used:
            found.append(_v(None, 5, "heldout_has_no_unexercised_entry", outcome.value))
    for h in held.families:
        for d in dev.families:
            if deciding_entry(h) != deciding_entry(d):
                continue
            same_reading = pattern_group(h.reasoning_pattern) == pattern_group(d.reasoning_pattern) and h.qc_direction == d.qc_direction
            if same_reading:
                found.append(_v(h, 5, "same_family_in_both_splits"))
            if set(h.topic_classes) & set(d.topic_classes):
                found.append(_v(h, 5, "shared_topic_class"))
    dev_templates = {t for f in dev.families for t in f.reason_templates}
    found += [_v(h, 6, "shared_reason_template") for h in held.families if set(h.reason_templates) & dev_templates]
    return found


def counts(ff: FamilyFile) -> dict[str, dict[str, int]]:
    return {o.value: {"families": sum(1 for f in ff.families if f.outcome == o),
                      "planned_cases": sum(f.planned_cases for f in ff.families if f.outcome == o)} for o in Outcome}
