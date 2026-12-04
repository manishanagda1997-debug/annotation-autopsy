# Requirements Document

## Introduction

Stage 11 is the final round of the investigation app. The app already imports disputes, lists them and shows dossiers. Stage 11 adds read-only pages that show the results of the later stages in one place: the annotator watch report of Stage 6, the engine results on the dev split of Stage 9, the rubric comparison of Stage 8B and the held-out result of Stage 10. It adds the Stage 6 flag outcome form, evidence feedback and the rule-review page that the Stage 6 contract assigns to Stage 11, a visual theme for the whole app, and closes open app task 9.

The project owner is the only user. Annotator A never uses the app and never sees engine output. The pages read committed or locally produced result files; they never run a model, the engine or the scorer, and they cost no provider money. The engine, the scorer and the Stage 6 generator are unchanged.

Pages that appear in the demonstration video come first: the watch report, the engine dev results and the rubric comparison. They are built in the order rubric, engine dev, watch report, because the watch report's real source arrives last. A page whose source does not exist yet shows a pending state with no numbers.

## Glossary

- **App**: the investigation app under `src/annotation_autopsy/app/` and its web layer under `app/web/`.
- **Results_Pages**: the four new read-only pages: Watch_Report_Page, Engine_Dev_Page, Rubric_Page and Heldout_Page.
- **Source_File**: a file a Results_Page reads: a Stage 6 report file, an engine Run_Record, per-case record, dossier or scorer metrics file, or a Stage 8B comparison file.
- **Pending_State**: the state of a Results_Page whose Source_Files are absent: a fixed sentence naming what is pending, no number, no chart and no sample value.
- **Source_Error_State**: the state of a Results_Page or Validation_Unit whose Source_Files fail a check: a fixed sentence naming each failed file and check, and no figure from the unit.
- **Validation_Unit**: the set of Source_Files that must all pass before any figure of a page part is shown: the Shared_Sources of a page, and on the Engine_Dev_Page and Heldout_Page each configuration's own sources.
- **Shared_Source**: a Source_File that every part of a page depends on, such as a metrics file or a comparison file.
- **Rule_Use_Record**: a record showing that a rule, exception or rule adjustment was actually applied. No Rule_Use_Record format exists yet.
- **Outcome_Form**: the form that records a Stage 6 flag outcome as a new append-only record.
- **Feedback_Box**: the part of the Outcome_Form that opens when the outcome is `concern_not_supported` and records one evidence feedback record per evidence item.
- **Feedback_Page**: the page that lists evidence feedback records.
- **Rule_Review_Page**: the page that counts how often each signal, exception and rule adjustment is used, grouped by signal, project and task type (Stage 6 design section 4.5).
- **Protected_Store**: the folder outside the repository, named in the app configuration, that holds outcome, feedback and access-log records.
- **Theme**: the visual style of every App page.
- **Mascot**: an original ghost drawing used only in empty, loading and pending states.
- **Published_Summary_Page**: the `--demo` page that shows the recorded aggregate figures of `results/engine/dev_metrics.json` without the run records behind them (Requirement 12).

## Requirements

### Requirement 1: Scope and boundaries

**User Story:** As the project owner, I want the results of every stage in one app, so that the whole project can be reviewed and shown in one place.

#### Acceptance Criteria

1. THE App SHALL add the Watch_Report_Page, Engine_Dev_Page, Rubric_Page, Heldout_Page, Feedback_Page and Rule_Review_Page. Each of these top-level results pages SHALL be reachable from the home page in at most two steps (nested views such as an Engine_Dev case page, and forms such as the Outcome_Form, are reached from their top-level page and need no section-navigation link of their own): the home page links to both product sections (Requirement 10), and the section navigation of the section that owns a page links to it (Engine_Dev_Page, Rubric_Page and Heldout_Page in Annotation Autopsy; Watch_Report_Page, the constructed timeline, Feedback_Page and Rule_Review_Page in AI and Behaviour Watch). Every page SHALL link back to the home page.
2. THE Results_Pages SHALL only read Source_Files; opening any Results_Page SHALL write no file, start no process and make no network connection.
3. THE App SHALL import no module of `engine`, `evaluation`, `benchmark.gold`, the model provider adapters or the Stage 6 detector, and SHALL read their outputs as files only.
4. THE App SHALL never show Annotator A's identity beyond the label `Annotator A`, and SHALL show no worker ID, rater ID, rater pseudonym or demographic value on any page.
5. THE dossier format SHALL remain 1.0 with its three evidence cards; no Stage 11 change SHALL add a card or a field to it.

### Requirement 2: Source checks and states

**User Story:** As the project owner, I want every page to show only checked results, so that the video never shows a wrong or invented number.

#### Acceptance Criteria

1. WHEN a Results_Page opens, THE App SHALL locate its Source_Files from the App configuration, run every check of every Validation_Unit in a fixed order, and decide each unit's state only after all its checks have run.
2. A Validation_Unit SHALL be in the Source_Error_State when any of its Source_Files fails validation, a recorded hash or a cross-file consistency check; otherwise in the Pending_State when any required Source_File is absent; otherwise loaded. An invalid file SHALL take precedence over a missing one, so the state never depends on loader order.
3. IF a Shared_Source is in error or pending, THEN THE whole page SHALL take that state and show no figure. IF only one configuration's unit is in error or pending, THEN THE page SHALL hide every figure and case of that configuration, including its figures in the Shared_Source, and SHALL state that the result is incomplete and which configuration is not shown.
4. THE Source_Error_State SHALL list every failed check by file and check name, and SHALL show no source content.
5. THE App SHALL never show a placeholder, sample, constructed or default number on a Results_Page; constructed fixtures appear only in tests.
6. Every figure SHALL be shown with its numerator, denominator and unit as recorded in its Source_File, and every interval with its level.

### Requirement 3: Watch report page

**User Story:** As the project owner, I want the Stage 6 watch report in the app, so that its aggregate results can be reviewed inside the Stage 6 privacy boundary.

#### Acceptance Criteria

1. THE Watch_Report_Page SHALL read `results/watch_report/manifest.json`, and then only the files it lists (`watch_report.json` and `constructed_observations.json`), checking each file's SHA-256 and provenance against the manifest before showing anything.
2. THE page SHALL show each signal separately with a visible text label, and SHALL keep unavailable and expected states visible; a missing or non-firing signal SHALL never be shown as a conclusion.
3. THE page SHALL show the exact limitation statement from the Stage 6 message catalogue.
4. Real cohorts SHALL appear as aggregate coverage only; flagged entries SHALL appear only for simulated annotators, by keyed reference.
5. Constructed observations SHALL be shown only from the manifest-listed file with provenance `constructed_example`, in their own panel; THE loader SHALL refuse the page (Source_Error_State) if any constructed reference equals or is linked to a simulated annotator reference.
6. THE page SHALL use only Stage 6 view models and fixed text; it SHALL contain no detector, percentile, focus or AI-domain logic.

### Requirement 4: Flag outcomes, evidence feedback and rule review

**User Story:** As the project owner, I want to record what happened to a flag and why a tool was wrong, so that feedback is kept and rule changes stay deliberate.

#### Acceptance Criteria

1. THE Outcome_Form SHALL record one of the four Stage 6 outcomes as a new Stage 6 outcome record in the Protected_Store, validated by the Stage 6 formats before it is written, with the flag and evidence references checked against the loaded, validated watch report.
2. Every POST SHALL carry the App's existing CSRF token and a one-time submission key; a repeated submission key SHALL write nothing new and show the stored result.
3. Submissions for one investigation case SHALL be serialised by an exclusive per-case lock, released after success or failure. A submission SHALL abort without writing once it has held the lock for 30 seconds, and SHALL confirm before every write that the lock still carries its own token. A lock older than 60 seconds whose holder process is no longer running SHALL be taken over atomically, so that two submissions never hold the same case lock, and the takeover SHALL be logged; a submission that would create a second final outcome or a conflicting transition SHALL be refused with a fixed message.
4. All records of one submission SHALL be validated before the first is written. IF a later record of the submission fails to write, THEN THE App SHALL show exactly which records were saved and which were not, by reference, and resubmitting the same submission key SHALL write only the missing records.
5. THE Outcome_Form SHALL require a written reason for concern supported, concern not supported and inconclusive, and for every correction, and SHALL never overwrite a final outcome; a correction is a new record referring to the corrected one.
6. WHEN the selected outcome is `concern_not_supported`, THE Feedback_Box SHALL open and record one evidence feedback record per chosen evidence item, with one of the four case types and one of the six reason categories.
7. THE Feedback_Page SHALL list each feedback record with its evidence link, case type, reason category and keyed references only, and SHALL never show a person's name.
8. THE Rule_Review_Page SHALL show three separately labelled sections grouped by signal, project and task type: evidence feedback counts (from feedback records), proposal and reversal counts (from rule-proposal and rule-reversal records), and rule use. Proposal, rule-change, rule-decline and rule-reversal records SHALL be read only from the `rule_proposals/`, `rule_changes/`, `rule_declines/` and `rule_reversals/` subfolders of the Protected_Store through the Stage 6 loader `load_rule_records`, which validates every record and reference; THE page SHALL show three separate proposal states, approved, not_approved and proposed, exactly as the loader derives them, SHALL never infer approval from a proposal's existence and SHALL never treat a reversal as a decline; reversals SHALL be grouped by the signal, project and task type of the rule-change record they reverse; a missing subfolder SHALL show that section as unavailable and any invalid record SHALL put that section in the Source_Error_State, never as zero. Feedback, proposals and reversals SHALL never be counted or labelled as rule use. While no Rule_Use_Record format exists, the rule-use section SHALL show unavailable with no number. Feedback SHALL never change a rule automatically.
9. Every read and export of outcome, feedback, rule-proposal, rule-change, rule-decline or rule-reversal records SHALL first append an access-log record (actor reference, action, record reference, timestamp, export scope) to the Protected_Store; IF that append fails, THEN THE App SHALL show and export nothing from those records (fail closed).
10. THE App SHALL refuse to read or write the Protected_Store when it is missing, resolves (after following links) inside the repository, contains a link, is not writable, or (where the platform reports it) is writable by other users, and SHALL show a fixed message. New records SHALL be created with an exclusive create that never overwrites an existing file.
11. Outcome and feedback records SHALL follow `retention_days`; access-log records SHALL follow a separate `access_log_retention_days`. The cleanup command SHALL run only when the owner runs it with an explicit confirmation flag. It SHALL first write a cleanup-started access-log record listing every reference it will remove, and SHALL remove nothing if that write fails; it SHALL then remove the listed records and write a cleanup-completed record. IF the completed record cannot be written, THEN the next cleanup run SHALL find the started record without a completed record, check which listed files are gone, and write the completed record before any new removal. A started record without its completed record SHALL never be removed by retention.

### Requirement 5: Engine dev results page

**User Story:** As the project owner, I want the engine's dev results in the app, so that the judges can see how each dispute was decided.

#### Acceptance Criteria

1. THE Engine_Dev_Page SHALL read the dev scorer metrics `results/engine/dev_metrics.json` and, for each configuration, the dev Run_Record, per-case records and dossiers from the folders named in the App configuration.
2. THE page SHALL refuse a Run_Record that is incomplete or whose configuration hash or input SHA-256 differs from the metrics file, using the Source_Error_State.
3. THE page SHALL show, per configuration, the scorer's figures as recorded (macro-F1 with its interval, per-outcome figures, citation measures, Engine_Failures counted as errors) and a table of cases with case ID, expected outcome where the metrics file records it, returned outcome and path.
4. THE case route SHALL resolve a case ID only through the validated case index of a loaded configuration; an unknown case ID, or a resolved file outside the configured folder, SHALL give a not-found page and no file read from the route value.
5. Each case SHALL open a Judgement view showing the outcome and basis, the deciding rules, each rule quote with its direction, and each response and conversation span with its text, highlighted in the dossier's existing text view.
6. THE page SHALL show the QC reason and the spans, never whole conversations or other dossier fields, and SHALL show no rater or worker ID. A span SHALL be highlighted only when its offsets and text match the dossier source text exactly; otherwise its text is listed without highlighting and marked unmatched. All source-derived text SHALL be escaped by the template engine.
7. An Engine_Failure SHALL be shown as a failure with its failed check names, never as an outcome.

### Requirement 6: Rubric comparison page

**User Story:** As the project owner, I want the Stage 8B comparison in the app, so that the annotator and model comparison can be shown with its limits.

#### Acceptance Criteria

1. THE Rubric_Page SHALL read `results/rubric_eval/comparison.json` and `report.md`, and SHALL check that the locked answer file `data/rubric_eval/answers_r1_v1.json` still has the SHA-256 recorded in the lock record `data/rubric_eval/answers_r1_v1.lock.json` (the comparison file itself records no answer hash).
2. THE page SHALL show "planted issue marked Minor or Major" and "at the planted severity" as separate figures, each with its denominator.
3. THE page SHALL show the Amendment A2 counts, the repeat-pair consistency with its note, and the two timing measures with the statement that they are not a speed comparison.
4. THE page SHALL state that the comparison does not detect AI use and says nothing about other workers.

### Requirement 7: Held-out page

**User Story:** As the project owner, I want the held-out result shown once it exists, so that the final score is visible without exposing held-out cases.

#### Acceptance Criteria

1. THE Heldout_Page SHALL read only `results/engine/heldout_metrics.json` and the two frozen held-out Run_Records from the folder named in the App configuration.
2. THE page SHALL show figures and counts only, and SHALL never show a held-out case ID, conversation, QC reason, Judgement or dossier.
3. THE page SHALL check that each Run_Record is complete, carries the `engine-v1` commit and matches the metrics file's configuration hash, and SHALL show both configurations' results.
4. WHILE no held-out metrics file exists, THE page SHALL show the Pending_State stating that the held-out run is pending.

### Requirement 8: Theme

**User Story:** As the project owner, I want a distinctive, professional look, so that the app fits the contest theme and still reads as a real product.

#### Acceptance Criteria

1. THE Theme SHALL be a dark "lab" style with stitched-seam borders on panels and green accents on evidence elements, applied to every App page.
2. THE Mascot SHALL be an original drawing in the App's static files, shown only in empty, loading and Pending_States, with alternative text.
3. THE Theme SHALL use no logo, mascot or artwork of Kiro or any other brand.
4. Every text and state colour SHALL keep the contrast ratios of the existing accessibility requirements (4.5:1 for text), and colour or icon alone SHALL never identify a state.
5. THE existing accessibility checklist SHALL be extended to the new pages, and the keyboard order and visible focus SHALL hold on every new page.

### Requirement 9: Close app task 9 and the Stage 6 handoff

**User Story:** As the project owner, I want the open app work closed, so that the app is complete before submission.

#### Acceptance Criteria

1. THE open sub-tasks of investigation-app task 9 SHALL be completed and ticked, including the full journey tests.
2. Journey tests SHALL cover each new page in its Pending_State, Source_Error_State and loaded state on constructed fixtures, with sockets blocked.
3. THE Stage 6 handoff items (schemas, the constructed report contract and the rule-review page) SHALL be consumed as published, and any Stage 6 item that Stage 11 does not implement SHALL be listed in the design with its reason.
4. THE full suite SHALL pass before Stage 11 is closed.

### Requirement 10: Home page with two products

**User Story:** As the project owner, I want the two products of the project presented separately, so that the judges see Annotation Autopsy and the AI and behaviour watch as two clear tools in one app.

#### Acceptance Criteria

1. THE App SHALL open on a home page with two large cards: "Annotation Autopsy" (QC dispute investigation: import, select, dossier, decision and the engine and rubric results) and "AI and Behaviour Watch" (the watch report, the constructed annotator timeline, flag outcomes, feedback and rule review).
2. Each card SHALL lead to its own section landing page, and each section SHALL have its own navigation; the existing Import, Select and Dossier flow SHALL stay unchanged inside the Annotation Autopsy section.
3. Each card SHALL carry an original inline drawing (no brand artwork), a title and one short description, and SHALL be a single link reachable by keyboard.
4. WHEN a card is hovered or receives keyboard focus, THE card SHALL rise and its accent SHALL brighten; the change SHALL be instant unless the user's system allows motion (`prefers-reduced-motion: no-preference`), where a short transition of at most 150 milliseconds MAY apply. Focus SHALL keep the visible focus ring.
5. All new fixed text introduced by Requirements 10 and 11 SHALL come from the results catalogue: card titles and descriptions, landing-page text, section navigation labels, timeline labels and event descriptions, the constructed-example notice, alert-card headings, evidence explanations, outcome labels and action labels. A proposed entry SHALL never appear in a rendered page; until it is approved its place SHALL show the pending state.
6. THE Mascot MAY float gently only under `prefers-reduced-motion: no-preference`: a vertical drift of at most 6 pixels peak to peak, with a full cycle of at least 3 seconds, The animation uses `transform` only and does not affect document flow; the Mascot's container reserves enough clearance that the moving drawing never overlaps neighbouring content and is never clipped. When reduced motion is requested or the preference is unavailable, the Mascot SHALL stay completely still.
7. THE stylesheets SHALL contain no animation, keyframes or transition except the two permitted motions: the card transition of 10.4 (at most 150 milliseconds) and the Mascot float of 10.6, both inside one `@media (prefers-reduced-motion: no-preference)` block. Outside it the card change SHALL be instant and the Mascot still. A test SHALL check each motion separately and SHALL fail on any other animation, keyframes or transition declaration.

### Requirement 11: Constructed annotator timeline and alert cards

**User Story:** As the project owner, I want two separate demonstration views in the watch section, a constructed timeline that shows an artificial example of activity events and simulated alert cards that show how a flag is reviewed, so that both parts of the watch can be shown without presenting any real person. Neither view is presented as the source, explanation or cause of the other; criterion 11.4 is the controlling boundary.

#### Acceptance Criteria

1. THE AI and Behaviour Watch section SHALL show a timeline page built only from `results/watch_report/constructed_observations.json`, labelled on the page as a constructed example that is not observed from any person and is not linked to any simulated Stage 5 annotator.
2. THE timeline SHALL list each constructed event in time order with its kind (focus interval with "window lost focus while the task page remained visible", listed AI-service match by service identifier, paste with its character-count change), its time and its task expectation, and SHALL never show a URL, page title, domain or clipboard text.
3. THE watch report page SHALL show each simulated flag as an alert card that lists its evidence metrics, what the signal supports and what it cannot establish, its outcome status as published by Stage 6 (awaiting a human outcome or one of the four Stage 6 outcomes), and one action for each of the four Stage 6 outcomes of Requirement 4: `under_investigation`, `concern_supported`, `concern_not_supported` and `inconclusive`. Each value keeps its own label; no value is shown as another.
4. THE App SHALL never present a constructed event as an observation of a simulated or real annotator and SHALL never join constructed events and simulated flags into one conclusion.
5. A video-watch-time signal is not part of Stage 6 or Stage 11; the App SHALL NOT show one.
6. Each alert-card action SHALL be a plain link (GET) that opens the existing Outcome_Form for that flag with the matching outcome preselected. An action SHALL never submit an outcome itself; every submission goes through the Outcome_Form with its written-reason, CSRF, one-time submission key, lock and validation rules of Requirement 4. A preselection value that is not one of the four Stage 6 outcomes SHALL be ignored, and the form SHALL then show no outcome preselected. Opening an action link SHALL write and change nothing in the Protected_Store. When the flag already has a final outcome, the action SHALL NOT bypass Requirement 4.3 and 4.5: a conflicting new final outcome is refused, and any change is made only as a correction, a new record referring to the corrected one with its written reason.

### Requirement 12: Published development summary in the demo
**User Story:** As a visitor to a fresh clone of the public repository, I want to see the recorded development results of the engine, so that the demo shows the published figures even though the run records behind them are not in the repository.

#### Acceptance Criteria
1. WHEN the App is started with `--demo`, THE App SHALL offer a Published_Summary_Page at `/results/engine-dev/published`. Without `--demo` the route SHALL give a not-found page. The setting that turns it on SHALL be one field of the App configuration, `engine_dev_published_summary`, whose default is off.
2. THE Published_Summary_Page SHALL read only `results/engine/dev_metrics.json`. It SHALL read no Run_Record, per-case record, dossier, call record, case input or configurations file, and SHALL need no record or output folder in the App configuration.
3. THE page SHALL show each configuration's recorded aggregate figures in the existing readable figure layout of the Engine_Dev_Page, with the existing approved labels. Every figure shown SHALL equal the value in the metrics file, with no rounding, no recomputation and no added figure.
4. THE page SHALL be labelled as showing published development results, SHALL state that the supporting run records and per-case audit details are not included in the public demo, and SHALL state that the demo has not checked those records and does not independently verify the figures.
5. THE page SHALL show no case table, case ID, case link, Judgement view, dossier, QC reason or span, and SHALL NOT show a Run_ID or a configuration hash.
6. IF the metrics file is absent, THEN THE page SHALL show the Pending_State. IF it is unreadable or does not follow the metrics format, THEN THE page SHALL show the Source_Error_State with the file and check name only. Neither state shows a figure.
7. WHILE any entry of the page's wording is not approved, THE route SHALL give a not-found page and THE Engine_Dev_Page SHALL show no link to it.
8. THE Engine_Dev_Page SHALL carry one link to the Published_Summary_Page only when the setting of 12.1 is on and the wording is approved. With the setting off, the Engine_Dev_Page output SHALL be unchanged. Requirements 5.1 to 5.7, the folder configuration and every Run_Record, hash and input check SHALL be unchanged. The Published_Summary_Page is not the Engine_Dev_Page and does not claim the checks of Requirement 5.
9. Opening the page SHALL write no file, start no process and make no network connection.

### Requirement 13: Back link to the section page
**User Story:** As a user inside one of the two products, I want a link at the top of every page back to that product's card page, so that I can always return to the section without using the browser.

#### Acceptance Criteria
1. THE App SHALL show, at the top of the main content of every page that sits inside a section, one ordinary link to the card page of that section: "Back to Annotation Autopsy" (`/autopsy`) on Annotation Autopsy pages, including Import, Select, the dossier and decision pages and the engine, rubric, held-out, Published_Summary and How it works pages of that section; and "Back to AI and Behaviour Watch" (`/watch`) on Watch pages, including the live session and practice pages.
2. THE link SHALL NOT appear on the home page or on the two section card pages.
3. THE link SHALL be a plain `<a href>` reachable with Tab and opened with Enter, with the existing focus ring. THE App SHALL add no keyboard shortcut and SHALL NOT use the Backspace key.
4. THE two link texts SHALL come from the results catalogue as proposed wording. WHILE a text is not approved, THE link SHALL be left out and never shown as proposed wording.
5. THE link SHALL use the existing styles and add no colour.