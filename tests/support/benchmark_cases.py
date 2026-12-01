"""Synthetic case-input and gold-key records for the benchmark tests (only synthetic values and markers)."""
from __future__ import annotations

from hypothesis import strategies as st

from annotation_autopsy.benchmark.case.ids import case_id_for, pseudonym_for
from annotation_autopsy.benchmark.case.schema import DISPUTABLE_FIELDS, CaseInput
from annotation_autopsy.benchmark.gold.schema import GoldKey
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap
from tests.support.benchmark_fixture import GOLD_MARKER, REPO

RATING_FIELDS = FieldNameMap.from_file(REPO / MAPPING_PATH).rating_fields()
FREE_TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=30)


def make_case(index: int, seed: int = 7, disputed: str | None = None, answer: str = "Yes", context: str = "synthetic context",
              reason: str = "synthetic reason") -> CaseInput:
    conversation = str(1000 + index)
    field = disputed or DISPUTABLE_FIELDS[index % len(DISPUTABLE_FIELDS)]
    annotation = {name: ("No" if name != field else answer) for name in RATING_FIELDS}
    return CaseInput(case_id=case_id_for(seed, conversation, 1), rater_pseudonym=pseudonym_for(seed, conversation, 1),
                     conversation_context=context, bot_response="synthetic response", annotation=annotation, disputed_field=field,
                     recorded_answer=answer, qc_decision="reject", qc_reason=reason, guideline_version="1.0")


def make_gold(case: CaseInput, index: int) -> GoldKey:
    return GoldKey(case_id=case.case_id, split="dev", conversation_id=str(1000 + index), rater_id=str(800000000 + index),
                   qc_direction="missed_issue", scenario_family=f"famsynthetic{index % 3}", reasoning_pattern="P1",
                   topic_class=f"topicsynthetic{index % 2}", reason_template=f"templatesynthetic{index % 4}",
                   expected_outcome="supported", expected_rules=("2.1",), acceptable_rules=(),
                   rationale=f"Main explanation: {GOLD_MARKER} {index}")


def case_record(case: CaseInput) -> dict:
    return case.model_dump()
