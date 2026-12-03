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
