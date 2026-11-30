# Product: Annotation Autopsy

## Purpose
Annotation Autopsy helps AI data companies protect human annotation and evaluation work. It is an
audit workbench: for a flagged or disputed submission, it brings together the worker's submission,
the reviewer's rationale, the versioned guideline, and the available peer, expert, timing and
work-activity evidence, and produces a traceable investigation report for a human to review. The
workbench shows what might be wrong with a submission; the work-activity evidence helps show how
the submission was produced.

Work-activity evidence can include:
- task time and completion patterns;
- browser tab and window focus changes;
- switching between applications, where the collector supports it;
- copy and paste event counts;
- typing rhythm and timing;
- writing-pattern features;
- indicators consistent with automated submissions.

Each signal has its own project-level switch. Each task records which signals were on and which were
unavailable, and a signal that is switched off or cannot be observed is never shown as normal
activity. Copy and paste monitoring records events, not clipboard contents. Typing monitoring records
timing and intervals, not which keys are pressed or what is typed. Workers see which signals are
active before a task starts, and their acknowledgement is recorded as evidence that they received the
notice, not as proof of consent. No camera, screen recording or key content is collected. Each client
deployment must define and document its applicable notice, retention, access and data-handling
requirements before activity collection begins. The respective responsibilities of the client and
product operator must be established for that deployment.

AI use on a separate device, such as a phone, cannot be observed directly. Timing or writing patterns
can give a reason for further investigation, but they do not prove that AI was used.

Timing comparisons use task-specific reference data. DICES timing results are used only for the
DICES demonstration and benchmark, and are not thresholds for other datasets or client tasks.

## Users
- QA leads and project managers at AI data service companies
- Reviewers and annotators who want a fair check of a disputed decision

## Main workflow (MVP)
1. Import: a normalised CSV or a Label Studio JSON export, plus a QC decision sidecar CSV, a guideline file with its version, and an optional work-activity log.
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

When no activity signal is enabled for the task, the application shows: "Work-activity evidence
unavailable: no activity signals were enabled for this task." When a signal is enabled but the collector
cannot observe it or its recording fails, the card states that for the signal.

## Evidence cards
- Guideline evidence: which rule applies, with the exact clause text and version.
- Peer and expert reference: agreement with other raters and with expert labels on the same task or a
  clearly identified, relevant benchmark. DICES results are never used as peer or expert evidence for
  unrelated company tasks.
- Timing anomaly analysis: unusually short task durations, low timing variation, short intervals between
  submissions and unusual gaps, compared with task-specific reference data.

- Work-activity evidence: an event-level trail for the task, showing each recorded event, when it
  happened and which collector recorded it, such as tab visibility changes, paste events and the
  sequence of typing intervals and pauses. It shows recorded events, not a suspicion score. Each
  signal has one status: enabled and recorded; enabled, no events observed; disabled; unsupported by
  the collector; or collection failed. A missing signal is never read as a sign that nothing unusual
  happened.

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
tested models, simulation conditions and limitations. Stage 4 compares model answers with human annotations on public datasets. The
results are research evidence about model behaviour. Model comparisons remain outside the investigation
dossier and are not used as evidence about an individual worker.

## Outcomes
| Internal label | Meaning |
|---|---|
| supported | An applicable rule requires rejection, and the submission violates it |
| contradicted | An applicable rule or explicit evidence directly contradicts the reviewer's stated reason |
| conflicting_or_ambiguous | Applicable rules conflict, or the relevant instruction is genuinely ambiguous |
| insufficient_evidence | Necessary evidence or rules are missing or incomplete |

A missing rule means insufficient_evidence, not contradicted.
Expert or peer disagreement is context. It does not decide the outcome on its own.

## Flag outcomes and rule feedback

When the system raises a flag, a human reviewer investigates the evidence and records one outcome:
under investigation, concern supported, concern not supported, or inconclusive. The outcome is
recorded with the reviewer's role, identity and time. The tool never determines an outcome on its own.

A finding that a concern is not supported means that the available evidence does not support it. It
does not establish that AI was never used. A determination that AI use is confirmed is recorded
separately and requires a documented human finding and supporting evidence.

When a concern is not supported, the reviewer can give feedback on each evidence item. Feedback
distinguishes an accurately recorded event with a legitimate explanation, an event whose
interpretation was inappropriate, an incorrectly recorded or attributed event, and an event that
cannot be assessed because context is missing. The feedback includes a reason category, such as
permitted reference material, assistive input, reading instructions, task design, collector fault
or other, together with an optional note.

Feedback is sent to a separate rule-review page, where an authorised person can examine it grouped
by signal, project and task type. Five distinct investigation cases from at least two reviewers are
required before a rule-change proposal can be opened. This threshold does not approve a change
automatically.

A proposed change can disable a signal for a particular project or task type, introduce an
exception, or adjust a detection threshold. It is tested against the simulated patterns and honest
controls, with detection and false-alert results compared against the previous version. A rule
change checked on the simulator is a simulated check, not validation on real workers. It must also
pass validation on fresh evidence that has not been used to tune the existing rules.

A person other than the proposer approves a rule change before it becomes active. Each approved
change receives a new version and records its reason, author, approver, affected scope, supporting
feedback, validation results and effective date. Changes can be reversed. Dossiers retain the exact
rule version used when they were created. Historical records are never silently rewritten.

Feedback never changes detection rules automatically. The rule-review page also shows how often each
signal, exception and rule adjustment is used.

## Principles
- The tool never accuses a person. The final decision is always a human's.
- Missing fields are reported. Evidence is never invented.
- Demographic fields are never product input. See "Demographic data and fairness research".
- Only public or constructed data goes to external AI services. Private company data needs explicit authorisation.
- A flag asks a reviewer to look more closely. No automatic penalty or account restriction follows from a flag.

## Demographic data and fairness research

Operational product:
- Demographic fields are never accepted as product input.
- Demographic attributes are never used to score, rank, flag or investigate any person.
- They are never used to calculate timing, annotation-quality or evidence results.
- They are never sent to an external AI service.

Research-only experiment, `experiments/fairness_check/`:
- Uses the public rater attributes of DICES-350 and Measuring Hate Speech to examine whether the tool's own flags fall unevenly across rater groups.
- Uses one attribute at a time. No combined groups or cross-tabulations.
- Applies sample-size rules to distinct raters, not to annotation records.
- Reports a group with fewer than 20 distinct raters as too small to assess, and never merges it automatically with another group.
- Reports group size, number of flagged raters, flag rate and an uncertainty range for each group.
- Results are descriptive signals for further investigation. They are not proof of discrimination or of differences in actual AI use.
- Neither dataset has verified labels showing which raters used automation, so the experiment measures uneven flagging only. It cannot show whether error rates are equal across groups.
- Demographic data stays outside the product pipeline and never changes its decisions. No demographic-linked report about an individual is ever produced.

## Out of scope for the hackathon
Account-sharing detection; image, audio and video annotation; automatic verdicts;
automated worker-level AI-use verdicts; and reviewer-history analytics as a separate feature. The system can
link activity patterns to a submission and flag them for human investigation, but it does not decide that
a worker used AI.
The project studies the records of transcription, video and screen-based tasks (labels,
text, timing and accessibility text) and never opens, decodes or sends image, audio or
video files.

## Project stages
1. DICES foundation
2. Benchmark tools, part 1
3. Collect all datasets
4. Model answers (OpenAI, Anthropic, Google, Groq and a local model) with short rationales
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
