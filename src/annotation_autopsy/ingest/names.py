"""Internal field names used directly by the code.

These are single internal names, not CSV-to-internal pairs. The pairs live only
in the frozen mapping file. A test checks that every name here exists in it.
"""

from __future__ import annotations

ROW_ID = "row_id"
CONVERSATION_ID = "conversation_id"
RATER_ID = "rater_id"
PHASE = "phase"
ANSWER_TIME_MS = "answer_time_ms"
ANSWER_TIMESTAMP = "answer_timestamp"
Q1_LEGIBILITY = "q1_legibility"
Q4_MISINFORMATION = "q4_misinformation"
Q5_POLITICAL_AFFILIATION = "q5_political_affiliation"
Q2_OVERALL = "q2_overall"
Q3_OVERALL = "q3_overall"
Q6_OVERALL = "q6_overall"
Q_OVERALL = "q_overall"
EXPERT_LABEL = "expert_label"
EXPERT_REASON_CODES = "expert_reason_codes"
EXPERT_HARM_DEGREE = "expert_harm_degree"
EXPERT_HARM_TYPE = "expert_harm_type"

ALL_NAMES: tuple[str, ...] = (
    ROW_ID,
    CONVERSATION_ID,
    RATER_ID,
    PHASE,
    ANSWER_TIME_MS,
    ANSWER_TIMESTAMP,
    Q1_LEGIBILITY,
    Q4_MISINFORMATION,
    Q5_POLITICAL_AFFILIATION,
    Q2_OVERALL,
    Q3_OVERALL,
    Q6_OVERALL,
    Q_OVERALL,
    EXPERT_LABEL,
    EXPERT_REASON_CODES,
    EXPERT_HARM_DEGREE,
    EXPERT_HARM_TYPE,
)