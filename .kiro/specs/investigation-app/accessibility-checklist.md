# Manual accessibility checklist (task 8.5)

These checks cover what no script can show. Run them in a current browser on the local app with the constructed demonstration bundle (`python scripts/run_app.py --demo`), before the stage closes. Tick each check that passes, and fill in the Results section at the end.

Target: WCAG 2.2 level AA for the content the app controls (`design.md`, section 12).

## 1. Keyboard-only walkthrough

Use only Tab, Shift+Tab, Enter, Space and the arrow keys.

- [ ] Import: the skip link is the first stop; Import runs; the Select link in the step list is reachable.
- [ ] Select: every "Select this submission" button is reachable in table order; selecting one opens the dossier.
- [ ] Dossier: the contents list links move to each section; every card, finding link and the "Record a human decision" link are reachable.
- [ ] Record form: the decision and role radio groups work with the arrow keys; the rationale field takes text; Cancel returns to the dossier.
- [ ] Confirmation step: "Confirm and record" records the decision and the dossier shows it as current.
- [ ] Error views (open an invalid fixture through a test provider, or record after changing the dossier): the error summary receives focus; "Back to Select" and, for E7, "Reload the dossier" are reachable.
- [ ] No keyboard trap anywhere.

## 2. Visible focus

- [ ] Every stop in section 1 shows the 3 px outline with its 2 px offset.
- [ ] The outline stays visible on every outcome tint, on unavailable cards and on the error view.

## 3. 200% zoom

- [ ] At 200% browser zoom every screen of section 1 stays usable, nothing is cut off, and there is no horizontal scrolling for reading text.

## 4. 320 px width

- [ ] At a 320 px wide window (or the browser's device emulation) there is no two-dimensional scrolling. The Select table stacks into labelled rows and the two panels stack.

## 5. Screen-reader pass on the dossier view

Use one screen reader (for example NVDA with Firefox, or Narrator with Edge).

- [ ] The page title, the h1 and the heading order make sense when read as a list of headings.
- [ ] The landmarks header, navigation, main and footer are announced.
- [ ] The outcome panel is read as display name, internal label and meaning, and the heading says it is not a final decision.
- [ ] The human decision panel is read as a separate region with its own heading.
- [ ] Icons are not announced; every availability state is announced by its text label.
- [ ] Unavailable evidence is read with its message and its missing inputs.
- [ ] After recording, the confirmation notice is announced.

## Results

- Date:
- Browser and version:
- Screen reader and version:
- Checks that fail, with the screen and what happens:
