# Design Document: app-results (Stage 11)

## 1. Overview

Stage 11 adds read-only results pages, the Stage 6 outcome and feedback flow, the rule-review page and a theme to the existing Flask app. The existing layers stay: pure loaders and view models outside `app/web/`, thin routes and Jinja templates inside it, and fixed text from the message catalogue. No page computes a metric; every figure is copied from a validated Source_File.

## 2. Configuration

`AppConfig` gains two fields: `results: ResultsConfig | None` (default None) and `results_catalogue` (default the release results catalogue). `ResultsConfig` holds:

| Field | Default | Meaning |
|---|---|---|
| `repo_root` | repository root | base for committed result files |
| `engine_dev_record_folder` | None | folder holding the dev Run_Record folders (`<Run_ID>/run_record.json`, `<Run_ID>/cases/`) |
| `engine_dev_output_folder` | None | folder holding the dev dossier folders (`<Run_ID>/*.dossier.json`) |
| `heldout_record_folder` | None | folder holding the two frozen held-out Run_Record folders |
| `protected_store` | None | folder outside the repository for outcome, feedback and access-log records |
| `retention_days` | 30 | retention for outcome and feedback records |
| `access_log_retention_days` | 365 | retention for access-log records |
| `engine_v1_commit` | None | the commit of the `engine-v1` tag, supplied by the owner (the App runs no Git) |
| `engine_dev_published_summary` | False | turns on the Published_Summary_Page; `scripts/run_app.py` sets it only with `--demo` (section 10a) |

Constructing a `ResultsConfig` whose `protected_store` resolves inside `repo_root` raises `ResultsConfigError`.

The Protected_Store layout is fixed: `outcomes/`, `feedback/`, `rule_proposals/`, `rule_changes/`, `rule_declines/`, `rule_reversals/`, `access_log/` and `locks/`, one JSON file per record named `<ref>.json`. Stage 11 never creates proposal, change, decline or reversal records; the owner places them in their subfolders outside the App.

A None folder or commit makes the page that needs it show the Pending_State, or the incomplete line for a configuration. `demo_config(root, decisions_dir=None, import_name="demo", protected_store=None)` builds a `ResultsConfig` with `repo_root=root` and the given `protected_store`; every other folder and the commit stay None. Called without `protected_store`, as the tests do, it leaves recording off.

`results_config_from_env(repo_root)` in `app/results/config.py` reads `AA_ENGINE_DEV_RECORD_FOLDER`, `AA_ENGINE_DEV_OUTPUT_FOLDER`, `AA_HELDOUT_RECORD_FOLDER`, `AA_PROTECTED_STORE` and `AA_ENGINE_V1_COMMIT`, leaving unset or empty variables as None. The running App does not call it; its `ENV_FOLDERS` and `ENV_ENGINE_V1_COMMIT` names are reused by `scripts/run_app.py`.

`scripts/run_app.py` builds the configuration as follows:

- With `--demo` it creates a temporary folder (`autopsy-demo-*` in the user's temporary folder), copies the bundle's decision files into `decisions/` and creates an empty `protected_store/` beside it. The store must pass `store_problems` and `Store.check()`; otherwise the script prints the error, starts nothing and exits with code 1, and never falls back to another folder. It then calls `demo_config` with that decisions folder and store.
- Without `--demo` it calls `demo_config(root)`: decision files go to `data/processed/decisions/` and no protected store is configured, so recording is off.
- In both cases it then reads `AA_ENGINE_DEV_RECORD_FOLDER`, `AA_ENGINE_DEV_OUTPUT_FOLDER`, `AA_HELDOUT_RECORD_FOLDER` and `AA_ENGINE_V1_COMMIT`, and sets each one that is set and non-empty on the `ResultsConfig`. It does not read `AA_PROTECTED_STORE`, so the store stays the demo store or none.

Setting these values changes no check: the Engine_Dev_Page and Heldout_Page show figures only after their Run_Record, hash and commit checks pass.

## 3. Modules

| Module | Role |
|---|---|
| `app/results/sources.py` | `SourceState` (`pending`, `error`, `loaded`), `load_json_checked(path, model)`, `sha256_file`; every loader returns a state, never raises to a route. |
| `app/results/watch.py` | Loads the Stage 6 report and manifest through the Stage 6 published schemas (`watch/formats.py` as data contract), checks manifest hashes, builds `WatchView`. |
| `app/results/engine_dev.py` | Loads `results/engine/dev_metrics.json`, the dev Run_Record of each configuration named in it, its per-case records and dossiers; checks completeness, configuration hash and input SHA-256; builds `EngineDevView` and `JudgementView`. |
| `app/results/engine_dev_summary.py` | Loads only `results/engine/dev_metrics.json` for the Published_Summary_Page (section 10a); reads no record, case or dossier file. |
| `app/results/rubric.py` | Loads `results/rubric_eval/comparison.json` and `report.md`, checks that the locked answer file still has the SHA-256 in the lock record, builds `RubricView`. |
| `app/results/heldout.py` | Loads `results/engine/heldout_metrics.json` and the two frozen Run_Records (counts only), checks completeness, `engine-v1` commit and configuration hash; builds `HeldoutView` with no case IDs. |
| `app/results/feedback.py` | Writes outcome and evidence feedback records through the Stage 6 strict models into the Protected_Store (append-only, one file per record, atomic create), appends access-log records, lists feedback, counts rule-review groups, and runs retention cleanup. |
| `app/web/routes_results.py` | Routes: `/results/watch`, `/results/engine-dev`, `/results/engine-dev/<case>`, `/results/rubric`, `/results/heldout`, `/results/feedback`, `/results/rule-review`, and POST `/results/watch/<flag>/outcome`. |
| `app/web/templates/results_*.html` | One template per page; shared macros for Pending_State, Source_Error_State, figure with denominator, and span highlighting. |
| `app/web/static/theme.css`, `static/ghost.svg` | The Theme and the original Mascot. |
| `scripts/feedback_cleanup.py` | Retention cleanup of the Protected_Store, with an access-log entry per removal. |

Import rules (static scan): `app/results` imports no `engine`, `evaluation`, `benchmark.gold`, provider or detector module. It may import the Stage 6 `watch.formats` models (data contracts only) and `report.dossier_validate` to validate dossiers.

## 4. Page content

**Watch report.** The loader reads `manifest.json` first and then only the files it lists; each file's SHA-256 and provenance must match the manifest, and `constructed_observations.json` must carry `constructed_example`. The loader refuses the page if any constructed reference equals a simulated annotator reference or appears in a simulated flag. Header with the limitation statement. One panel per signal with its text label, status (including unavailable and expected) and keyed references for simulated flags only. Aggregate coverage table for real cohorts. A separate "constructed examples" panel. Each simulated flag has a "Record outcome" action opening the Outcome_Form.

**Engine dev.** Dossier format 1.0 holds no spans, so a case's spans come from its last answered call record in the run's `calls/` folder and are highlighted only when their offsets and text match `benchmark/dev/case_input.json`; a case with no answered call record shows spans as unavailable. The metrics file records no per-case expected outcome, so the case table shows the returned outcome and path. A Run_Record must be complete, carry the Run_ID named in the metrics file, the current configuration hash and the SHA-256 of the dev case input. Per configuration (external, local): the scorer figures as recorded, with denominators and intervals; Engine_Failures shown and counted as errors; a case table (case ID, expected outcome where the metrics file records it, returned outcome, path). The case view shows outcome, basis, deciding rules, quotes with directions and the spans highlighted inside the QC reason and the bot response text of the dossier, never the whole conversation. An Engine_Failure shows its failed check names.

**Rubric.** Annotator A vs design key (the four measures, separate columns as in the report), the four models vs design key, Amendment A2 counts, repeat-pair consistency with its note, label counts, and the two timing measures with the timing note. Fixed statement: the comparison does not detect AI use and says nothing about other workers.

**Held-out.** Both configurations' metrics and counts only, plus the at-least-one-rule-exercised and no-rules-exercised groups with their case counts and the "not used for any claim" mark for groups under five. Pending_State until the metrics file exists.

**Feedback and rule review.** Feedback list with evidence link, case type, reason category and keyed references; no names. Rule review counts grouped by signal, project and task type.

## 5. States and errors

Every loader returns `SourceState`. Validation_Units: the Engine_Dev_Page has one shared unit (the dev metrics file) and one unit per configuration (its Run_Record, per-case records and dossiers); the Heldout_Page has one shared unit (the held-out metrics file) and one unit per configuration (its frozen Run_Record); the Rubric_Page has one unit (comparison, report and lock record); the Watch_Report_Page has one unit (the manifest and its listed files). All checks of a unit run in a fixed order and every failure is collected. Unit state: error if any check fails, else pending if any required file is absent, else loaded. A shared unit in error or pending sets the whole page to that state. A configuration unit in error or pending hides that configuration's figures (including its rows in the shared metrics file) and cases; the page shows the other configuration with a fixed "incomplete: <configuration> not shown" line. Pending: fixed catalogue sentence plus the Mascot. Error: fixed sentence with the file's repository-relative path (or folder label for folders outside it) and the check name; no figure and no file content is shown. Errors never echo source text.

## 6. Safety of routes, text and submissions

The case route never builds a path from its value: the loader builds a case index (case ID to per-case record and dossier path) from the validated Run_Record's case IDs, each path resolved and checked to stay inside the configured folder; the route looks the value up in that index and returns not found otherwise. Jinja autoescaping stays on for every results template; no `|safe` filter is used on source-derived text. Spans are highlighted by slicing the dossier source string at validated offsets whose slice equals the span text; any other span is listed as unmatched text.

POST routes use the App's existing CSRF check. Each form carries a one-time submission key; record references are derived from it, so a repeat writes nothing new and shows the stored result. A per-case lock file `locks/<case ref>.lock`, holding a random token, the host name, the process ID and the creation time, is created with an exclusive create and removed in a `finally` block after success or failure, only if it still holds the submission's own token. A submission has a hard limit of 30 seconds: before every write it checks that the limit has not passed and that the lock file still holds its token, and otherwise aborts without writing (any records already written are reported as in a partial write). A second submission for the case waits up to 5 seconds and is then refused. A lock is stale only when it is older than 60 seconds (twice the hard limit) and, on the same host, its process is no longer running. Takeover is atomic: the App renames the stale lock to `locks/<case ref>.stale.<random>`; only the one process whose rename succeeds continues, creates a new lock with exclusive create, appends a `stale_lock_taken_over` access-log record and proceeds. A lock from another host is never taken over and the submission is refused. All records of a submission are validated together; they are then written in order (outcome, then each feedback record) with exclusive create. On a write failure the page lists saved and unsaved references; resubmitting the same key writes only the unsaved ones.

## 7. Protected_Store

Checks before every read or write: the configured path is absolute, exists, is a directory, contains no symbolic link on its path, resolves outside the repository, is writable, and, on POSIX, has mode 0700 or stricter (the App creates subfolders with 0700); on Windows, where permissions cannot be checked portably, the App requires the folder to lie under the user's profile and records this limitation in `docs/`. Files are created with `os.open(..., O_CREAT | O_EXCL)` and never rewritten. Reads and exports append the access-log record first and stop if the append fails. `scripts/feedback_cleanup.py --confirm` works in three steps: (1) write a `cleanup_started` access-log record (exclusive create) listing every expired reference (outcome and feedback records older than `retention_days`, access-log records older than `access_log_retention_days`, never a started record without its completed record); if this write fails, nothing is removed; (2) remove the listed files; (3) write a `cleanup_completed` record naming the started record and the counts. At start, any started record without a completed record is resolved first: the listed files still present are reported, and a completed record is written for the files that are gone. Without `--confirm` the script only lists what it would remove.

Corrections (Requirement 4.5): the Outcome_Form has a "this corrects the latest outcome" box. Only the POST reads the case's outcome history (after its access-log record); opening the form reads and writes nothing in the store. Because records are files named by reference, the history is put in append order before it is checked, as a dependency order (each correction depends on the record it corrects, through whole chains) whose ready records are taken by `recorded_at`, then `under_investigation` before a final outcome, then reference as a deterministic tie-breaker. A duplicate reference, a correction of an unknown record, a correction dated before the record it corrects, or a loop of corrections is refused as an invalid history and nothing is saved. Moving from `under_investigation` to a final outcome is an ordinary step and needs no correction box. With the box ticked, the new record carries `correction_of_ref` set to the latest valid outcome and needs a written reason; with no earlier outcome nothing is saved. Without the box, a new outcome after a final one is refused with a fixed message and nothing is written. The earlier record is never changed.

## 8. Rule review

Sources: Stage 6 evidence feedback records from `feedback/` (counts by signal, project and task type, and by case type and reason category); Stage 6 proposal, rule-change, rule-decline and rule-reversal records. Boundary: Stage 11 first runs the Protected_Store checks on the root and the four subfolders and appends one access-log record per file it will expose; if any check or log append fails, the loader is not called and the section shows the Source_Error_State. Only then does Stage 11 call the Stage 6 loader `watch.review.load_rule_records(root)` on that checked root, which validates every record and every reference and derives each proposal's status (proposed, approved, not_approved). Counts by change kind, signal, project and task type, in three separate states, approved, not_approved and proposed, taken only from the loader's derived status (a proposal's existence never implies approval, and a reversal is never a decline); reversals are grouped by the signal, project and task type of the rule-change record they reverse, as the loader returns them. Stage 11 does no relationship checking of its own. Feedback and the rule-record set are separate Validation_Units: a missing subfolder shows unavailable, any invalid file shows the Source_Error_State; a section is never shown as zero for a missing or invalid source. These sections are labelled as feedback and as proposed or reversed changes. No Rule_Use_Record format exists, so the rule-use section shows unavailable with no number; it is never derived from feedback or proposals.

## 9. Theme

Dark background with lab panels: a dashed "stitched seam" border on panels, a green glow on evidence elements (quotes, spans, deciding rules), and the existing outcome colours re-tuned for the dark background. All colours go through the existing contrast helper; the existing contrast tests are extended to the new palette. The Mascot is an original small ghost SVG drawn for the project, with `alt` text, shown only in empty, loading and pending states. No brand logo or artwork.

## 9a. Home page, sections and timeline (Requirements 10 and 11)

`/` becomes the home page with two product cards; `/autopsy` is the Annotation Autopsy landing page (its navigation: Import, Select, Dossier, Engine dev results, Rubric comparison, Held-out result) and `/watch` the AI and Behaviour Watch landing page (its navigation: Watch report, Constructed timeline, Feedback, Rule review). Every page carries a Home link; each results page sits in exactly one section and shows that section's navigation, which satisfies Requirement 1.1 (home → section → page). The existing Import, Select and Dossier routes and the step list are unchanged.

Cards are `<a>` elements with an inline original SVG drawing (a magnifier over a dossier for Annotation Autopsy; an eye inside a shield for the watch). On `:hover` and `:focus-visible` a card rises with `transform: translateY(-4px)` and its thin border brightens from grey to near-white; `:focus-visible` keeps the app's focus ring (`outline`), which the card rule never removes. The palette is neutral black with dark grey panels and a thin stitched seam; green is kept only for highlighted evidence.

Motion: one `@media (prefers-reduced-motion: no-preference)` block in `theme.css` holds the only two motions, `transition: transform 150ms, border-color 150ms` on `.product-card` and `animation: ghost-float 3.6s ease-in-out infinite` on `.ghost`, whose keyframes move between `translateY(0)` and `translateY(-6px)` (6 pixels peak to peak). The animation uses `transform` only and does not affect document flow; the ghost's box reserves at least 6 pixels of clearance above the drawing, so the moving drawing is never clipped and never overlaps neighbouring content. Outside the block there is no transition and no animation. `tests/app/test_stylesheet.py` parses every stylesheet file under `static/`, allows exactly these two declarations inside that block and fails on any other `@keyframes` or any `animation`/`transition` declaration in shorthand or longhand form (`animation-*`, `transition-*`).

The mascot is an original drawing: a small friendly ghost with a black outline and blush cheek, peering through a magnifying glass held over one eye, which looks larger through the lens.

Two separate demonstration views (Requirement 11): `/watch/timeline` reads `constructed_observations.json` through the watch loader (manifest-checked) and lists events by time, under a constructed-example notice; it carries no flag reference, no annotator reference and no link to the watch report. On the watch report page each simulated flag is an alert card with its metrics, supports and cannot-establish sentences, its Stage 6 outcome status and four action links, one per Stage 6 outcome, each `GET /results/watch/<flag_ref>/outcome?choice=<outcome>`. The form route preselects `choice` only when it is one of the four outcomes; an unknown `choice` preselects nothing; the GET writes nothing to the Protected_Store; a flag with a final outcome still goes through the existing refusal and correction rules; and saving still needs the form's POST with CSRF token, submission key and written reason. The outcome list comes from `watch.formats.Outcome` through `app/results/feedback.py`, so the app cannot drift from the published Stage 6 values. All new fixed text is in the results catalogue; proposed entries render as pending.

## 10. Stage 6 handoff

Consumed from Stage 6, as published and without changes to it:

- `results/watch_report/manifest.json`: read first, validated with `watch.formats.validate_record`; only the files it lists are read.
- `results/watch_report/watch_report.json`: validated as `WatchReport`; its flags, coverage records, model-match availability and limitations are shown as recorded.
- `results/watch_report/constructed_observations.json`: validated as `ConstructedObservations`; its focus intervals, service matches and paste events drive `/watch/timeline` only.
- `results/watch_report/readable_summary.md`: checked against the manifest hash and provenance; not shown.
- The limitation statement and Stage 5 limits: taken from the report's `limitations` block, not from the Stage 6 message catalogue.
- The flag format (`Flag`): signal code, evidence metrics, supports, cannot establish, task expectation and outcome status fill each alert card.
- The four outcomes (`watch.formats.Outcome`) and the final outcomes (`FINAL_OUTCOMES`): the outcome form and alert actions use them directly.
- The outcome record format (`OutcomeRecord`): every outcome is built and validated with it before it is written.
- The evidence-feedback record format (`EvidenceFeedback`): every feedback record is built and validated with it before it is written.
- The outcome transition rules (`watch.review.outcome_history_problems`): checked on the history plus the new record before any write.
- The rule-record loader (`watch.review.load_rule_records`): the only source of proposal, rule-change, rule-decline and rule-reversal records and their derived status on the Rule_Review_Page.
- The access-log record layout (`annotation-autopsy-watch-access-log`, version 1.0): followed for every read, write, cleanup and stale-lock record.
- The case types and reason categories of evidence feedback: offered in the feedback box with the published values.

Not implemented in Stage 11:

- Rule-proposal approval, decline and reversal workflows: owner-only process; the app never creates those records and shows counts only.
- Rule use: no Rule_Use_Record format exists, so the rule-use section shows unavailable with no number.
- Activation and release-evidence records for real-worker use: real-worker use stays blocked by the Stage 6 release gate.
- The task-switches record (`TaskSwitches`): not read; task expectations come only from the flag and observation records.
- The service list (`ServiceList`): not read; the timeline shows the service identifier only, never a domain.
- The Stage 6 message catalogue (`watch/messages.py`): not imported; all app text comes from the results catalogue.
- Feedback or record export: no export route exists, so no access-log record carries an export scope.
- Model-match flags: none exist in the report; the page shows only the recorded model-match availability.
- Task start and submission times, keystroke timing, tab, website or application identity and application switching: not in the Stage 6 constructed format; they appear only in the labelled illustration on the How it works page.

## 10a. Published development summary and section back link (Requirements 12 and 13)

**Summary page.** `ResultsConfig` gains `engine_dev_published_summary: bool = False`. `build_config` in `scripts/run_app.py` sets it to True only when `--demo` is used; `demo_config`, the folder environment variables and every check of the Engine_Dev_Page stay as they are. The route `GET /results/engine-dev/published` (`results_pages.engine_dev_published`, section `autopsy`) gives a not-found page when the setting is off or when any entry of its wording is still proposed. The loader `app/results/engine_dev_summary.py` is one Validation_Unit over `results/engine/dev_metrics.json` only: absent gives the Pending_State; unreadable, `split` other than `dev`, no configurations, or a block that does not have the shape the figure layout needs gives the Source_Error_State. It returns each configuration's block without `run_id`, and the page passes it with the file's `scoring_amendment` to the existing `engine_figures` macro and approved labels. Nothing is computed, rounded or relabelled. The page shows no case table, case link, Run_ID or configuration hash, and states that it has not checked the run records. The Engine_Dev_Page gets one conditional link, on the same line as its heading so that its output is unchanged when the link is absent. The page is a separate, labelled display; it does not claim the Run_Record, hash and input checks of section 4 and Requirement 5.

**Back link.** `layout.navigation()` returns `back_link` (label and target) for every endpoint whose section is known and that is not the section's own landing page; the home page has no section. `base.html` prints it as the first element of `<main>`, a plain `<p><a href>` with no class, key handler or `tabindex`. The labels are the proposed entries `results.nav.back.autopsy` and `results.nav.back.watch`; an unapproved label leaves the link out, like the main navigation.

## 11. Testing

Constructed fixtures only, under `tests/fixtures/results/`. For each page: pending, error (each check), loaded. Property tests: no number appears in a pending page; a changed byte in a Source_File gives the error state; no held-out page output contains a case ID from its fixture. Route tests: traversal strings, unknown IDs and links outside the folder give not found; hostile dossier text renders escaped; mismatched spans are unmatched. Precedence tests: missing plus invalid gives error regardless of loader order; one failed configuration hides all its figures. Submission tests: CSRF refused, repeat key writes nothing, concurrent submission refused, partial write reported and completed by resubmission. Store tests: link in path, path inside repository, POSIX mode, access-log failure shows nothing, lock released after success and failure, stale lock removed and logged, cleanup started-record failure removes nothing, interrupted cleanup completed by the next run. Rule review tests: missing subfolder unavailable, invalid proposal or reversal gives error, never zero. Feedback tests: outcome transitions through the Stage 6 validator, feedback opens only for `concern_not_supported`, no name rendered, access-log record per read and export, refusal when the Protected_Store is inside the repository, retention cleanup. Boundary scan for imports. Contrast tests for the Theme. Journey tests with sockets blocked. Summary page tests: every figure shown equals the recorded value; not found without the setting and while wording is proposed; no case ID, Run_ID or hash; works with no record folders; pending and error states; escaping; the Engine_Dev_Page output unchanged with the setting off. Back link tests: present with the right target on every in-section page, absent on the home page and both section card pages, a plain keyboard-reachable link, left out while its wording is proposed.
