"""Fixed Stage 6 text: the single source for report and app wording (design section 7; Requirement 17).

Every sentence describes only what was observed. None names a rule ID or a machine status in a worker-facing
sentence, and none states intent, misconduct, AI use, the source of text or a final decision.
"""

from __future__ import annotations

from annotation_autopsy.watch.formats import LIMITATION_STATEMENT

PATTERN_SUPPORT = {
    "A": "The recorded activity matched an activity pattern in this simulated cohort.",
    "L": "The recorded labels matched a labelling pattern in this simulated cohort.",
    "T": "The recorded timings matched a timing pattern in this simulated cohort.",
    "W": "The written reasons matched a writing pattern in this simulated cohort.",
}
CANNOT_ESTABLISH = ("This signal does not establish intent, misconduct, AI use, the source of any text or a final "
                    "decision, and legitimate behaviour can match it.")
FIRING_RATE_NOTE = ("Firing rates on real datasets have no ground truth, so they are neither detection rates nor "
                    "false-flag rates.")
AGGREGATE_ONLY_NOTE = "Real datasets are shown as aggregate coverage only; no individual result is derived from them."
PRIVACYALIGN_NOTE = "PrivacyAlign has no worker IDs, so individual coverage is unavailable."
NO_FLAG_NOTE = "An annotator without a flag is not listed, and having no flag is not a conclusion about anyone."
STAGE5_LIMITS = [FIRING_RATE_NOTE, AGGREGATE_ONLY_NOTE, PRIVACYALIGN_NOTE, NO_FLAG_NOTE,
                 "Stage 5 hard cases remain a product limit: legitimate behaviour can match a detector pattern."]

__all__ = ["AGGREGATE_ONLY_NOTE", "CANNOT_ESTABLISH", "FIRING_RATE_NOTE", "LIMITATION_STATEMENT", "NO_FLAG_NOTE",
           "PATTERN_SUPPORT", "PRIVACYALIGN_NOTE", "STAGE5_LIMITS"]


def support_sentence(signal_code: str) -> str:
    return PATTERN_SUPPORT[signal_code[0]]

NOTICE_NOT_CONSENT = ("Notice is not consent, and neither notice nor consent establishes a lawful basis. The release "
                      "gate checks that required documents are present; it does not assess their legal sufficiency.")
STAGE11_ENFORCEMENT = ("The Stage 11 app and its storage enforce access controls, access and export logging, retention "
                       "and cleanup. Stage 6 defines and validates the record contracts only.")
PROHIBITED_SECONDARY_USES = ("attendance", "productivity", "pay_calculation", "ranking")


def secondary_use_allowed(purpose: str) -> bool:
    """Attendance, productivity, pay calculation and ranking are refused uses of any watch record."""
    return purpose.strip().lower().replace(" ", "_") not in PROHIBITED_SECONDARY_USES
