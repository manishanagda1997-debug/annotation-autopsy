# Manual accessibility checklist (task 8.5)

These checks cover what no script can show. Run them in a current browser on the local app with the constructed demonstration bundle (`python scripts/run_app.py --demo`), before the stage closes. Tick each check that passes, and fill in the Results section at the end.

Target: WCAG 2.2 level AA for the content the app controls (`design.md`, section 12).

## 1. Keyboard-only walkthrough

Use only Tab, Shift+Tab, Enter, Space and the arrow keys.

- [x] Import: the skip link is the first stop; Import runs; the Select link in the step list is reachable.
- [x] Select: every "Select this submission" button is reachable in table order; selecting one opens the dossier.
- [x] Dossier: the contents list links move to each section; every card, finding link and the "Record a human decision" link are reachable.
- [x] Record form: the decision and role radio groups work with the arrow keys; the rationale field takes text; Cancel returns to the dossier.
- [x] Confirmation step: "Confirm and record" records the decision and the dossier shows it as current.
- [x] Error views (open an invalid fixture through a test provider, or record after changing the dossier): the error summary receives focus; "Back to Select" and, for E7, "Reload the dossier" are reachable.
- [x] No keyboard trap anywhere.

## 2. Visible focus

- [x] Every stop in section 1 shows the 3 px outline with its 2 px offset.
- [x] The outline stays visible on every outcome tint, on unavailable cards and on the error view.

## 3. 200% zoom

- [x] At 200% browser zoom every screen of section 1 stays usable, nothing is cut off, and there is no horizontal scrolling for reading text.

## 4. 320 px width

- [x] At a 320 px wide window (or the browser's device emulation) there is no two-dimensional scrolling. The Select table stacks into labelled rows and the two panels stack.

## 5. Screen-reader pass on the dossier view

Use one screen reader (for example NVDA with Firefox, or Narrator with Edge).

- [x] The page title, the h1 and the heading order make sense when read as a list of headings.
- [x] The landmarks header, navigation, main and footer are announced.
- [x] The outcome panel is read as display name, internal label and meaning, and the heading says it is not a final decision.
- [x] The human decision panel is read as a separate region with its own heading.
- [x] Icons are not announced; every availability state is announced by its text label.
- [x] Unavailable evidence is read with its message and its missing inputs.
- [x] After recording, the confirmation notice is announced.

## Results

- Date: 27 November 2026
- Browser and version: Microsoft Edge 158.0.4370.45 on Windows 11 Pro, version 25H2 (build 26200.9974)
- Screen reader and version: Narrator, Windows 11 version 25H2 (build 26200.9974)
- Checks that fail, with the screen and what happens: none

## Stage 11 results pages and theme (app-results task 5)

- Keyboard-only walk through `/results/rubric`, `/results/engine-dev`, one engine case page and `/results/watch`: every link, table and expandable signal is reachable, in reading order.
- Visible focus at every stop with the dark theme (amber focus ring on every panel and outcome tint).
- 200% zoom and 320 px width on each results page: tables and panels stay readable without sideways scrolling of the page.
- One screen-reader pass on the rubric page and the watch page: each figure reads with its count, denominator and interval; the ghost reads its alternative text only in a pending state.
- Pending and error states are announced by their text, not by colour or the ghost alone.

## Stage 11 home, section, How it works and results pages (app-results task 10)

Run with `python scripts/run_app.py --demo`. For the Engine dev, single-case and held-out pages, also set the result folders and commit through their environment variables, so the loaded state can be checked as well as the pending state.

### Keyboard-only walkthrough

- [x] Home: the skip link is the first stop; the main navigation (Home, Annotation Autopsy, AI and Behaviour Watch) and both product cards are reachable, and each card opens its section.
- [x] Annotation Autopsy section: each navigation card (Import, Engine dev results, Rubric comparison, Held-out result, How it works) is one stop and opens its page.
- [x] AI and Behaviour Watch section: each navigation card (Watch report, Example activity timeline, How it works, Feedback, Rule Review) is one stop and opens its page.
- [x] How it works (Annotation Autopsy): the steps and the list of decision options are read in order; there is no interactive element apart from the navigation.
- [x] How it works (AI and Behaviour Watch): the six steps, the settings and expectations tables, and the worked-example table are reached in reading order; the illustration label is read before the worked-example rows.
- [x] Engine dev results: the case links in the case table are reachable; the citation, per-outcome and confusion tables are read row by row; a wide confusion table scrolls inside its own box.
- [x] Engine single-case page: the back link, rules, quotes and spans are reachable in reading order.
- [x] Held-out result: each configuration's tables and subgroup lines are read in order; pending and incomplete states are read as text.
- [x] Rubric comparison: the comparison table is read with each figure followed by its interval.
- [x] Watch report: every signal group opens with Enter or Space; within an alert card, the four outcome links are reachable in order.
- [x] Example activity timeline: each event is read as time, event and task expectation, in time order.
- [x] Feedback: the feedback table is read row by row; no name is shown.
- [x] Rule Review: the three sections (feedback counts, rule proposals, rule use) are read in order.
- [x] No keyboard trap on any of these pages.

### Visible focus

- [x] Every stop above shows the amber focus ring, including the product cards, the navigation cards (with their green glow) and the main navigation links.

### 200% zoom and 320 px width

- [x] At 200% zoom every page above stays usable and its reading text does not need sideways scrolling.
- [x] At 320 px width the product and navigation cards stack to one per row, the main navigation wraps, and only wide tables (rubric, confusion matrix) scroll inside their own box.

### Screen-reader pass

- [x] Home and both section pages: the h1, the card headings and the main navigation landmark are announced, and the current section is announced as the current page.
- [x] How it works (AI and Behaviour Watch): the label "Illustration of a company integration, not recorded data" is announced as the caption of the worked-example table.
- [x] Engine dev and held-out: the headline figures are read with their labels (Macro-F1, 95 percent interval, Cases, No engine answer), and each table has its column headers announced.
- [x] Watch report and timeline: each expectation and outcome status is announced by its text, not by colour.

### Results

- Date: 5 December 2026
- Browser and version: Google Chrome (device view for the 320 px check); version not recorded
- Screen reader and version: Narrator; version not recorded
- Checks run by the owner and passed: keyboard only (Tab, Shift+Tab, Enter); no keyboard trap; the amber focus ring always visible; 200% zoom without sideways scrolling; 320 px width in Chrome's device view; Narrator reads headings, labelled figures and statuses as text; on Home and the section pages Narrator announces the navigation landmark and the current page; on the AI and Behaviour Watch How it works page it announces the illustration label as the table caption; on the Engine dev and held-out pages it announces the table column headers.
- Checks that fail, with the screen and what happens: none. One finding: there was no one-step way back from a page inside a section to the section card page. It is fixed by the back link of app-results task 12.
