# Product: Annotation Autopsy

## Purpose
Annotation Autopsy is a platform-independent, retrospective audit workbench. It reconstructs
disputed annotation decisions from the worker's submission, the reviewer's rationale and the
versioned guideline. It adds peer, expert and timing evidence when suitable data is available,
and produces a traceable investigation report for a human to review.
Timing comparisons use task-specific reference data. DICES timing results are used only for the
DICES demonstration and benchmark.

## Users
- QA leads and project managers at AI data service companies
- Reviewers and annotators who want a fair check of a disputed decision

## Main workflow (MVP)
1. Import: a normalised CSV or a Label Studio JSON export, plus a QC decision sidecar CSV and a guideline file with its version.
2. Select one disputed or rejected submission.
3. Retrieve the relevant guideline clauses and show the exact source passages.
4. Investigate: compare the submission with the reviewer's reason; add the available evidence cards.
5. Produce a dossier: provisional outcome, supporting evidence, contradicting evidence, missing information and a recommended human action.

## Input requirements
QC decision sidecar fields:
- Required: task_id, annotation_id, reviewer_id, reviewer_decision, reviewer_reason, guideline_version, reviewed_at

Join rules for review records:
- Join on both task_id and annotation_id whenever both exist.
- If annotation_id is missing, join on task_id only when it identifies exactly one annotation.
- If several annotations match, the QC evidence is marked ambiguous. The application never guesses.

If the sidecar is missing, the application shows: "Annotation information imported. QC decision
evidence unavailable." It never creates review records.

If the QC evidence is ambiguous, the application shows: "QC decision evidence marked ambiguous: this
review record matches more than one annotation, so none is assigned."
If a sidecar exists but no review record matches an annotation, the application shows: "QC decision
evidence unavailable: no review record matches this annotation."
If a reviewer_decision value has no mapping to accepted, rejected or disputed, the application shows:
"Decision value '{value}' has no mapping to accepted, rejected or disputed. Add a mapping before this
submission can be selected."

A guideline manifest maps each guideline_version to its file. If the requested version is not
found, the application reports it and never falls back to another version.
When the requested version is not found, the application shows: "Guideline evidence unavailable:
version {version} was not found in the guideline manifest. No other version was used."
When no guideline manifest is provided, the application shows: "Guideline evidence unavailable: no
guideline manifest was provided."
When no applicable guideline clause is found, the application shows: "Guideline evidence unavailable:
no applicable guideline clause was found. This neither supports nor contradicts the reviewer's reason."

Timing fields, mapped from the source data where available:
| Field | Purpose |
|---|---|
| worker_id | Connects several submissions from the same worker |
| task_type | Compares similar tasks only |
| duration_ms | A recorded task duration |
| started_at | Task start time |
| completed_at | Task completion time |
| submitted_at | Intervals between submissions |

Timing analysis requires an explicit task duration or reliable task start and completion events.
Submission timestamps alone are not treated as active work duration. Start and completion times
measure elapsed time, not necessarily active working time.
Timing variation and submission patterns need a history window with several tasks from the same
worker. With a single submission, the application reports that this evidence is unavailable.
When suitable timing data is unavailable, the application shows: "Timing evidence unavailable:
this dataset does not contain comparable duration information."
When the history window holds a single submission, the application shows: "Timing evidence
unavailable: timing variation, intervals and gaps need several tasks from the same worker, and only one
is available."
When no task-specific reference data is available, the application shows: "Timing evidence
unavailable: no task-specific reference data is available for this task type."

## Evidence cards
- Guideline evidence: which rule applies, with the exact clause text and version.
- Peer and expert reference: agreement with other raters and with expert labels on the same task or a
  clearly identified, relevant benchmark. DICES results are never used as peer or expert evidence for
  unrelated company tasks.
- Timing anomaly analysis: unusually short task durations, low timing variation, short intervals between
  submissions and unusual gaps, compared with task-specific reference data.

Each card states what its evidence supports and what it cannot establish.

The dossier is a fixed, versioned JSON format defined in `.kiro/specs/investigation-app/design.md`, section 5.

When the peer and expert card has no data for the task, the application shows: "Peer and expert evidence
unavailable: this dataset has no other ratings or expert labels for this task."
When the available benchmark is not relevant to the task, the application shows: "Peer and expert
evidence unavailable: the available benchmark is not relevant to this task."
When peer data is missing, the application shows: "Peer reference unavailable: no other raters' answers
are available for this task."
When expert data is missing, the application shows: "Expert reference unavailable: no expert label is
available for this task."

AI-reference similarity is a separate research experiment. It is not part of the main dossier and does
not produce a worker-level AI-use judgement. Any experimental results are reported separately with the
tested models, simulation conditions and limitations.

## Outcomes
| Internal label | Meaning |
|---|---|
| supported | An applicable rule requires rejection, and the submission violates it |
| contradicted | An applicable rule or explicit evidence directly contradicts the reviewer's stated reason |
| conflicting_or_ambiguous | Applicable rules conflict, or the relevant instruction is genuinely ambiguous |
| insufficient_evidence | Necessary evidence or rules are missing or incomplete |

A missing rule means insufficient_evidence, not contradicted.
Expert or peer disagreement is context. It does not decide the outcome on its own.

## Principles
- The tool never accuses a person. The final decision is always a human's.
- Missing fields are reported. Evidence is never invented.
- Demographic fields are never product input. See "Demographic data and fairness research".
- Only public or constructed data goes to external AI services. Private company data needs explicit authorisation.

## Demographic data and fairness research

Operational product:
- Demographic fields are never accepted as product input.
- Demographic attributes are never used to score, rank, flag or investigate any person.
- They are never used to calculate timing, annotation-quality or evidence results.
- They are never sent to an external AI service.

Research-only experiment, `experiments/fairness_check/`:
- Uses the public DICES rater attributes to examine whether the tool's own flags fall unevenly across rater groups.
- Uses one attribute at a time. No combined groups or cross-tabulations.
- Applies sample-size rules to distinct raters, not to annotation records.
- Reports a group with fewer than 20 distinct raters as too small to assess, and never merges it automatically with another group.
- Reports group size, number of flagged raters, flag rate and an uncertainty range for each group.
- Results are descriptive signals for further investigation. They are not proof of discrimination or of differences in actual AI use.
- DICES has no verified labels showing which raters used automation, so the experiment measures uneven flagging only. It cannot show whether error rates are equal across groups.
- Demographic data stays outside the product pipeline and never changes its decisions. No demographic-linked report about an individual is ever produced.

## Out of scope for the hackathon
Account-sharing detection; image, audio and video annotation; automatic verdicts;
worker-level AI-use judgements; and reviewer-history analytics as a separate feature.
The project studies the records of transcription, video and screen-based tasks (labels,
text, timing and accessibility text) and never opens, decodes or sends image, audio or
video files.

## Project stages
1. DICES foundation
2. Benchmark tools, part 1
3. Collect all datasets
4. Model answers (ChatGPT, Gemini, Claude) with reasons
5. Pattern analysis on all datasets, including false alerts and fairness
6. Annotator pattern report on all datasets
7. Benchmark tools, part 2
8. Twenty development cases, labelled blind
9. Investigation engine
10. Held-out test
11. App
12. Submission

Stage 4: each model run is kept separate and records the model, version, prompt, settings
and date. Models never see human labels, human reasons or gold labels.
