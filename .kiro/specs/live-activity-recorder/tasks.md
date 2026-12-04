# Implementation Plan: live-activity-recorder

## Overview

This is Stage 13. The plan builds the two new formats and the pure translation and receiver logic first (all pytest-testable, no browser), then the Live_Store, the session protocol and session deletion, then the Flask routes and pages, then the Practice_Task_Page, then the Recorder_Extension, then the manual checklist, an owner approval checkpoint, and the journeys. The extension is written last because every byte it sends is validated by code that is built and tested earlier.

The existing `FocusInterval`, `ServiceMatch` and `PasteEvent` formats stay unchanged. Everything this stage needs beyond them goes into two new formats, `LiveEventEnvelope` and `PracticeDemoTiming`, and into live-only records in the Live_Store.

The extension's pure logic lives in one small JavaScript file, `extension/live-recorder/logic/recorder_logic.js` (the Recorder_Logic_Module). It is checked in two ways: a Python model (`tests/support/recorder_model.py`) and a Node script (`extension/live-recorder/tools/node_check.mjs`) run against the same Shared_Test_Vectors file (`tests/support/recorder_vectors.json`). No test compares function names. Node is an optional developer tool and not a Python dependency.

Rules for every task:
- No network use in any task. No external AI provider and no call outside 127.0.0.1. Tests use made-up data and a made-up salt only. No real website name, clipboard content or person appears in any test.
- Never enable real-worker use of Focus_Mode or AI_Tool_Mode. Every test and fixture declares its Live_Session an Own_Session. The Stage 6 release-evidence gate (`activation_problems`, `release_gate_problems` in `watch/formats.py`) stays unchanged and is never bypassed.
- Never edit `.kiro/steering/structure.md`. The structure lines stay a pending item for the owner's approval (task 15).
- Never change an existing Watch_Formats model, its fields, defaults, literals or schema, and never change `watch/observations.py`. Task 1 only adds two new formats to the `FORMATS` registry.
- Never create or change anything under `src/annotation_autopsy/engine`, `src/annotation_autopsy/evaluation`, `.kiro/specs/investigation-engine`, `.kiro/specs/annotator-watch-report` or `.kiro/specs/app-results`.
- No new fixed text renders until the owner approves it. Every new catalogue entry and every entry of the extension text file starts as pending (Requirement 13.2).
- Add no Python dependency and do not list Node in any requirements file. Tasks that run `git commit` ask the user first.
- The Live_Receiver sets every `task_expectation`. The extension never sends it, and a payload that contains it is refused as an unknown field.

## Tasks

- [x] 1. Add the two new formats
  - [x] 1.1 Add `LiveEventEnvelope` and `PracticeDemoTiming` to `watch/formats.py`
    - `LiveEventEnvelope` fields: `format_id`, `format_version`, `envelope_ref`, `session_ref`, `provenance` (only `own_live_session`), `event_id`, `complete`, `last_confirmed_at`, `observation` (the unchanged `Observation` union).
    - A validator requires `last_confirmed_at` to be null when `complete` is true and present when `complete` is false. When `complete` is false, the contained observation's end (`FocusInterval.end`, or `ServiceMatch.observed_at` plus `duration_ms`) must equal `last_confirmed_at`. A paste event is always complete.
    - `PracticeDemoTiming` fields: `format_id`, `format_version`, `timing_ref`, `task_ref`, `started_at`, `submitted_at` (null until submit).
    - Register both in `FORMATS` and `json_schemas()`. Change no existing model, field, default or literal, and do not touch `watch/observations.py`.
    - Files: `src/annotation_autopsy/watch/formats.py`.
    - _Requirements: 9.9, 9.10, 11.5, 17.4_
  - [x]* 1.2 Write format tests for the two new formats
    - **Property 1: Watch_Formats round trip inside the envelope** (format-level round trip of the envelope and of PracticeDemoTiming)
    - **Validates: Requirements 9.11, 9.13, 15.17**
    - For each new field: presence, type, refusal of unknown fields, round trip.
    - A test compares `json_schemas()` with a committed copy of the seventeen pre-existing schemas and asserts they are unchanged and only two entries were added.
    - A test asserts that practice start and submit times appear only in `PracticeDemoTiming` and in no focus, service match, paste or envelope record.
    - Files: `tests/watch/test_live_formats.py`.
    - _Requirements: 9.13, 15.17, 15.18_

- [x] 2. Translation layer: Live_Event payload to envelope
  - [x] 2.1 Implement `live/translate.py`
    - Field-shape checks (unknown or missing field, malformed timestamp, negative duration, end before start, duration disagreeing with start and end, paste lengths that are not whole numbers of 0 or more).
    - The raw payload models have `extra="forbid"` and no `task_expectation` field, so a payload that contains `task_expectation` is refused as an unknown field and nothing is stored.
    - The translator sets `task_expectation` itself from the Task_Switches using the existing Stage 6 mapping per event kind, and sets `unavailable` when no switches exist.
    - Reference derivation through `watch.identity.References` with the salt read at run time only. Refuse to start when no salt of at least 32 characters exists.
    - Computed paste change, and the merge of an overlapping `document_hidden` and `window_blur` pair into reason `both`.
    - Build an incomplete interval with `complete` false and its end equal to the Last_Confirmed_Time. Invent no end time.
    - Return plain issues with field paths and error types, never a value. Add `TranslationError`.
    - Files: `src/annotation_autopsy/app/live/__init__.py`, `src/annotation_autopsy/app/live/translate.py`.
    - _Requirements: 4.1 to 4.10, 5.10, 6.1 to 6.4, 6.7, 9.1 to 9.9, 9.12, 9.14_
  - [x]* 2.2 Write property test for the translation round trip
    - **Property 1: Watch_Formats round trip inside the envelope**
    - **Validates: Requirements 9.11, 15.3**
    - Files: `tests/app/live/test_translate_roundtrip.py`.
  - [x]* 2.3 Write property test for reference derivation
    - **Property 2: Reference derivation is deterministic and payload-sensitive**
    - **Validates: Requirements 9.4, 9.9**
    - Files: `tests/app/live/test_translate_refs.py`.
  - [x]* 2.4 Write property test for malformed payloads
    - **Property 3: Malformed payloads are always refused and never stored**
    - **Validates: Requirements 9.2**
    - Files: `tests/app/live/test_translate_malformed.py`.
  - [x]* 2.5 Write property tests for paste lengths and paste change
    - **Property 4: Paste lengths must be whole numbers of zero or more**
    - **Property 5: Paste length change is exact and sign-preserving**
    - **Validates: Requirements 6.4, 6.6, 9.3, 15.7**
    - Files: `tests/app/live/test_translate_paste.py`.
  - [x]* 2.6 Write property test for focus merge and unit tests for translation edge cases
    - **Property 12: Overlapping focus notifications merge to "both"; non-overlapping ones do not**
    - **Validates: Requirements 4.3, 4.4**
    - Unit tests: no salt refuses to start, the incomplete-interval translation stores `complete` false with its end equal to the Last_Confirmed_Time.
    - Files: `tests/app/live/test_translate_focus.py`.
    - _Requirements: 4.8, 4.9, 9.6, 15.16_
  - [x]* 2.7 Write property test for Task_Expectation set by the receiver side
    - **Property 17: The Live_Receiver sets Task_Expectation from the Task_Switches**
    - **Validates: Requirements 5.10, 9.7, 9.8**
    - For each event kind (focus, service match, paste) and each Task_Switches value (true, false, unknown, missing), the stored record's `task_expectation` equals the Stage 6 mapping, and is `unavailable` when no switches exist. Example tests cover each combination.
    - Files: `tests/app/live/test_translate_expectation.py`.
    - _Requirements: 5.10, 9.7, 9.8, 15.11_

- [x] 3. Service_List matching and registration check
  - [x] 3.1 Implement `live/service_match.py`
    - Exact-domain match (case-folded) reusing `watch.observations.check_service_list` and `service_list_sha256`. Refuse wildcard, path, query and scheme entries as `ServiceEntry` does.
    - Per-session registry of `(list_version, list_sha256)` pairs received through list updates. A site that is not an exact match creates no record, no count and no log entry.
    - Files: `src/annotation_autopsy/app/live/service_match.py`.
    - _Requirements: 5.6, 5.9 to 5.14_
  - [x]* 3.2 Write property test for exact matching
    - **Property 6: Service matching is exact-domain only**
    - **Validates: Requirements 5.7, 5.11, 15.4**
    - Files: `tests/app/live/test_service_matching.py`.
  - [x]* 3.3 Write property test for list registration
    - **Property 7: A service match naming an unregistered list version or fingerprint is refused**
    - **Validates: Requirements 5.14**
    - Unit tests: an unlisted site creates no record, no count and no log entry. A stored service match holds only the `ServiceMatch` fields.
    - Files: `tests/app/live/test_service_registry.py`.
    - _Requirements: 5.9, 5.11, 15.5, 15.15_

- [x] 4. Live_Store
  - [x] 4.1 Implement `live/store.py`
    - Fixed layout: `sessions/<session_ref>.json` (a `LiveSessionIndex`: session reference, start, stop time or null, own-session flag, modes on, event count), `events/<session_ref>/<envelope_ref>.json`, `practice_timing/<task_ref>.json`, `locks/<session_ref>.lock`.
    - Reuse the `store_problems` and `create_exclusive` approach of `app/results/store.py`: the store must be outside the repository, with no links on its path. Event and timing files are created exclusively and never rewritten. The session index changes only by an atomic rename that raises the event count or sets the stop time once. Stale-lock takeover uses the same atomic method as `app/results/store.py`.
    - The store holds no Session_Code and no Session_Token.
    - Files: `src/annotation_autopsy/app/live/store.py`.
    - _Requirements: 8.15, 8.16, 10.3, 10.5_
  - [x]* 4.2 Write store tests
    - Store inside the repository refused, link on the path refused, exclusive create never rewrites, the index is append-only, locks are released after success and failure, stale-lock takeover is atomic, a lock from another host is never taken over, and no Session_Code or Session_Token appears in any store file.
    - Files: `tests/app/live/test_store.py`.
    - _Requirements: 8.15, 8.16, 10.3, 15.8_

- [x] 5. Session protocol
  - [x] 5.1 Implement `live/session.py`
    - Session_Code (at least 8 characters, at least 40 bits, valid 5 minutes, one exchange), Session_Token (valid for the 2-hour Session_Lifetime, invalidated on stop), Own_Session declaration, per-session Focus_Mode and AI_Tool_Mode both off by default and independent (wrapping `watch.observations.ProjectModes`), and the activation-record check reusing `activation_problems`.
    - Neither the code nor the token is logged, written to a file or put in an error message.
    - Files: `src/annotation_autopsy/app/live/session.py`.
    - _Requirements: 1.1, 1.3, 2.1 to 2.10, 8.3 to 8.6, 8.13, 8.15_
  - [x]* 5.2 Write session tests
    - A fresh code exchanges once, a used, expired or unknown code is refused with a fixed message, code length and entropy, modes are off by default, turning on one mode leaves the other off (generated combinations), an event for a mode that is off is refused, the token stops working after stop and after the lifetime ends, real-worker activation stays blocked by the release gate.
    - Files: `tests/app/live/test_session.py`.
    - _Requirements: 2.1, 2.2, 2.7, 8.3 to 8.6, 8.13, 15.8, 15.10_

- [x] 6. Live_Receiver
  - [x] 6.1 Implement `live/receiver.py`
    - Framework-free handlers for exchange, event and list update, with the fixed check order of the design: path and method, Origin (before the body is read), body size (8 KB), event rate (120 per minute per session), token, mode, Event_Id idempotence, translation (which refuses any payload containing `task_expectation` and sets `task_expectation` itself), list registration, store write.
    - Fixed refusal messages that repeat no submitted value. No cross-origin permission headers. Only the three defined requests are accepted.
    - Files: `src/annotation_autopsy/app/live/receiver.py`.
    - _Requirements: 5.10, 8.1, 8.2, 8.6 to 8.14, 9.1, 9.7, 9.14_
  - [x]* 6.2 Write property test for the Origin check
    - **Property 9: Only an exact Origin match is accepted**
    - **Validates: Requirements 8.7, 8.8**
    - Includes a test that the body is not parsed when the origin check fails.
    - Files: `tests/app/live/test_receiver_origin.py`.
  - [x]* 6.3 Write property test for idempotence
    - **Property 8: Repeated Event_Id is idempotent**
    - **Validates: Requirements 8.12**
    - Files: `tests/app/live/test_receiver_idempotence.py`.
  - [x]* 6.4 Write receiver unit tests
    - Body over 8 KB refused, body at the boundary accepted, the 121st event in a minute refused, unknown path or method refused, refusal messages never echo a value, no cross-origin permission header is sent, an event is refused after the session is stopped.
    - Files: `tests/app/live/test_receiver.py`.
    - _Requirements: 8.9 to 8.14, 15.8, 15.19_
  - [x]* 6.5 Write property test for refusal of an extension-supplied Task_Expectation
    - **Property 16: An extension-supplied Task_Expectation is always refused**
    - **Validates: Requirements 5.10, 6.3, 9.14**
    - For each event kind, add `task_expectation` with any value (valid or invalid) to an otherwise valid payload sent through the receiver. Assert the refusal message is fixed and repeats no value, and the Live_Store is unchanged. Include an example test that a valid payload without the field is accepted and stored with the receiver-set value.
    - Files: `tests/app/live/test_receiver_task_expectation.py`.
    - _Requirements: 5.10, 6.3, 9.14, 15.11_

- [x] 7. Receiver side of recovery
  - [x] 7.1 Accept and confirm recovered incomplete intervals
    - Accept an incomplete focus interval or service visit (`complete` false, end equal to Last_Confirmed_Time), return a confirmation of receipt, and answer a retry with the same Event_Id by the earlier result without a second record.
    - Files: `src/annotation_autopsy/app/live/receiver.py` (extend).
    - _Requirements: 4.8, 4.9, 7.5 to 7.9_
  - [x]* 7.2 Write property test for incomplete intervals
    - **Property 11: An incomplete interval's stored end is always its Last_Confirmed_Time, never invented**
    - **Validates: Requirements 4.8, 4.9, 7.5, 7.6, 9.10**
    - Files: `tests/app/live/test_recovery_receiver.py`.
    - _Requirements: 15.16_

- [x] 8. Session deletion (code)
  - [x] 8.1 Implement `delete_session` in `live/store.py`
    - Refuse a session that is still open, inside `delete_session` itself so that a direct request to the delete route is also refused. Delete nothing and return a refusal result that the route turns into a fixed sentence telling the owner to stop the session first.
    - Resolve each path to delete (events folder, session index, practice timing records of that session, lock) and refuse any path outside the Live_Store or outside that session's own files. Delete nothing else: no other session, nothing under `results/`, no source or extension file.
    - On a failure part-way, stop, keep the session listed and return an incomplete result with no path. Remove the session index last.
    - The Live_Receiver never calls it.
    - Files: `src/annotation_autopsy/app/live/store.py` (extend).
    - _Requirements: 10.5, 18.4 to 18.10_
  - [x]* 8.2 Write property test and unit tests for deletion
    - **Property 15: Deletion removes exactly one session's files and nothing else**
    - **Validates: Requirements 18.4, 18.5, 18.6, 18.7**
    - Unit tests: deleting an open session removes nothing and returns the refusal result, a planted file outside the session's folder, in the Live_Store and elsewhere, remains (including a sibling whose name starts with the session reference), a path that resolves outside is refused, a failure part-way keeps the session listed, the receiver module has no deletion call.
    - Files: `tests/app/live/test_delete_session.py`.
    - _Requirements: 15.20, 18.5 to 18.8, 18.10_

- [x] 9. App wiring and pages
  - [x] 9.1 Add `LiveConfig`
    - `live/config.py` with the extension origin, Live_Store path, salt source and the owner-confirmed limits, read from environment variables (`AA_LIVE_STORE`, `WATCH_REPORT_SALT`, `AA_LIVE_EXTENSION_ORIGIN`). Add `AppConfig.live` (null by default). `demo_config()` leaves it null. Bind only to 127.0.0.1.
    - Files: `src/annotation_autopsy/app/live/config.py`, `src/annotation_autopsy/app/web/config.py`.
    - _Requirements: 8.2, 9.6, 17.1_
  - [x] 9.2 Add the Practice_Task_Page, receiver routes and catalogue entries
    - `live/practice.py` (one fixed question, Task_Switches defaulting to unknown, PracticeDemoTiming capture on open and on submit). `routes_live.py` with the exchange, event, list-update, session start and stop, practice and practice-submit routes. Templates `live_practice.html`. The page shows which modes are on and which signals are recorded, the notice of the four recorded things, the statement that practice timing belongs to this task only, carries the CSRF token, stores and sends no answer text, and shows no mascot.
    - Add all new fixed text to the message catalogue with pending status.
    - Files: `src/annotation_autopsy/app/live/practice.py`, `src/annotation_autopsy/app/web/routes_live.py`, `src/annotation_autopsy/app/web/templates/live_practice.html`, `src/annotation_autopsy/app/messages.py`, `src/annotation_autopsy/app/web/__init__.py`.
    - _Requirements: 1.2, 2.4, 11.1 to 11.11, 13.1, 13.2_
  - [x] 9.3 Add the Live_Session_Page and the deletion pages
    - `live_session.html` (reachable from the AI and Behaviour Watch navigation): events in time order with kind, UTC start and end, duration and Task_Expectation; labels allowed, not allowed and unknown; a text-and-marker highlight for not allowed; what each event supports and cannot establish; each signal's status; "answer length changed by N characters" for a paste; "end not known, last confirmed at" for an incomplete interval; the exact Stage 6 limitation statement; start and stop controls with the Session_Code shown once with its expiry; a pending state with no figure when no session exists; a fixed error sentence for a record that fails validation. No alert, score, pattern flag, website name or link to the outcome, feedback or rule-review pages. The page only reads the Live_Store.
    - `live_delete_confirm.html` and the confirmed-deletion route: the delete control appears only for a stopped session, the confirmation names the session reference, start time and event count and states that deletion cannot be undone, cancel deletes nothing, the confirmed POST needs the CSRF token and calls `delete_session`. Both the confirmation route and the confirmed POST refuse an open session, including a direct request to the delete URL, and show the fixed sentence that tells the owner to stop the session first. Fixed sentences for deleted and incomplete deletion with no path.
    - Files: `src/annotation_autopsy/app/web/routes_live.py` (extend), `src/annotation_autopsy/app/web/templates/live_session.html`, `src/annotation_autopsy/app/web/templates/live_delete_confirm.html`, `src/annotation_autopsy/app/messages.py` (extend).
    - _Requirements: 1.2, 1.4 to 1.6, 4.7, 6.5, 6.6, 7.9, 9.8, 12.1 to 12.18, 13.3 to 13.5, 14.1, 14.6, 18.1 to 18.9_
  - [x]* 9.4 Write route and page tests
    - Demo config leaves live null, a missing salt shows the pending state and not a stack trace, practice page content (question, switches, modes, four-things notice, scoped timing statement, CSRF token, no mascot, no answer text stored), Practice_Timing recorded on open and submit, session page content and labels, "answer length changed by" present and no "pasted" count claim, no link to outcome, feedback or rule review, no website name, the page writes no file and starts no process on open, the pending and error states, a disabled signal shows as disabled, proposed catalogue text renders as pending, the Stage 6 limitation statement is exact.
    - Files: `tests/app/live/test_routes.py`, `tests/app/live/test_practice_page.py`, `tests/app/live/test_live_session_page.py`.
    - _Requirements: 2.8, 6.5, 6.6, 11.1 to 11.11, 12.1 to 12.18, 15.13, 15.16_
  - [x]* 9.5 Write property test for highlighting
    - **Property 14: Highlighting follows Task_Expectation only**
    - **Validates: Requirements 12.3, 12.4, 12.5**
    - Files: `tests/app/live/test_highlighting.py`.
  - [x]* 9.6 Write deletion route tests
    - The delete control is shown only for a stopped session, the confirmation step shows the three facts and deletes nothing, cancel deletes nothing, a confirm without the CSRF token is refused, confirm deletes only that session.
    - A direct GET and a direct POST (with a valid CSRF token) to the delete URL of an open session are both refused with the fixed stop-first sentence, and every file of that session is still present afterwards.
    - The fixed sentences for deleted and incomplete show no path.
    - Files: `tests/app/live/test_delete_routes.py`.
    - _Requirements: 15.20, 18.1 to 18.9_

- [x] 10. Forbidden-content sweep
  - [x]* 10.1 Write the full-pipeline sweep
    - **Property 13: Forbidden content never reaches a stored record**
    - **Validates: Requirements 10.1, 10.2, 15.6**
    - Plant a secret (made-up website name, address, answer text, clipboard text) where the schema has no field and assert it never reaches a stored record, a log, an error message, a rendered page or an extension-storage fixture.
    - Files: `tests/app/live/test_no_forbidden_content.py`.
    - _Requirements: 10.1, 10.2, 15.1, 15.6_

- [x] 11. Network and import boundary
  - [x]* 11.1 Write boundary tests
    - `app/live` imports no engine, pattern, model-provider or network-client module and no Stage 6 detector. Handling an event opens no outbound connection (patch `socket` as `tests/app/test_journey.py` does). No new Python dependency is added (`requirements.txt` unchanged, and neither it nor `requirements-lock.txt` names Node).
    - Files: `tests/app/live/test_boundaries.py`.
    - _Requirements: 14.5, 17.1, 17.4, 17.5_

- [x] 12. Icons
  - [x] 12.1 Document the one-time icon step and commit the four PNG files
    - `docs/live_recorder_icons.md` with the exact one-time command, the no-dependency browser alternative and the source commit of `ghost.svg`. Commit `icon-16.png`, `icon-32.png`, `icon-48.png`, `icon-128.png`. Add no runtime dependency and no Kiro or other brand artwork.
    - Files: `docs/live_recorder_icons.md`, `extension/live-recorder/icons/icon-16.png`, `icon-32.png`, `icon-48.png`, `icon-128.png`.
    - _Requirements: 3.15, 3.16, 17.2_
  - [x]* 12.2 Write icon tests
    - The four files exist, are valid PNG and square at 16, 32, 48 and 128, and `requirements.txt` is unchanged.
    - Files: `tests/extension/test_icons.py`.
    - _Requirements: 3.15, 17.1, 17.2_

- [x] 13. Recorder_Extension
  - [x] 13.1 Add the manifest and the text file
    - Manifest V3 with no remote code, no inline script, no library and no build step. The only install-time host permission is the App address on 127.0.0.1. Every other host permission is under `optional_host_permissions`. No all-sites, history, clipboard or cookie permission. One content script, only for the Practice_Task_Page address. Icons at four sizes. `text/strings.json` holds all fixed text, every entry pending.
    - Files: `extension/live-recorder/manifest.json`, `extension/live-recorder/text/strings.json`.
    - _Requirements: 3.1 to 3.3, 3.7, 3.15, 13.1, 13.2_
  - [x] 13.2 Write the Recorder_Logic_Module
    - One small plain ES module with no `chrome.*` call, no DOM access and no network call. It holds: paste length handling (accept a before and after pair, refuse values that are not whole numbers of 0 or more, return the signed difference), interval cut-off handling (turn a saved open interval or visit and its Last_Confirmed_Time into an incomplete payload with end equal to the Last_Confirmed_Time, never an invented end, and the merge of overlapping `document_hidden` and `window_blur` into `both`), exact case-folded Service_List matching (no subdomain, no different suffix, no added prefix), Event_Id creation and duplicate recognition for retries, Session_Code expiry check (5 minutes), the recovery decision (remove a saved record only after confirmed receipt) and the off-switch dispatch table (one call stops every listener key).
    - It never sets or sends a `task_expectation`.
    - Files: `extension/live-recorder/logic/recorder_logic.js`.
    - _Requirements: 3.13, 3.17, 4.3, 4.8 to 4.10, 5.7, 5.11, 5.12, 6.1 to 6.3, 7.5 to 7.8, 8.12_
  - [x] 13.3 Write the Shared_Test_Vectors
    - One JSON file of inputs and expected outputs, in five groups: paste lengths (longer, equal, shorter, negative, non-integer, non-numeric), interval cut-offs (including recovery with end equal to the Last_Confirmed_Time, and the `both` merge), Service_List matching (exact match, subdomain, different suffix, added prefix, case difference), duplicate events (the same Event_Id twice gives one record), and Session_Code expiry (valid, expired at 5 minutes, used, unknown). Made-up data only. No real website name.
    - Files: `tests/support/recorder_vectors.json`.
    - _Requirements: 15.1, 15.21_
  - [x] 13.4 Write the Recorder_Model
    - A Python model of the Recorder_Logic_Module with the same inputs and outputs, no Chrome and no JavaScript. It is checked only through the vectors. It adds no function-name comparison with the JavaScript file.
    - Files: `tests/support/recorder_model.py`.
    - _Requirements: 15.9, 15.22, 15.24_
  - [x] 13.5 Write the Node_Check script
    - A small Node script that imports the real `logic/recorder_logic.js`, runs every entry of the Shared_Test_Vectors and exits non-zero on the first difference, printing the vector group and index only. It needs no package install and no build step. Node is an optional developer tool.
    - Files: `extension/live-recorder/tools/node_check.mjs`.
    - _Requirements: 15.23, 17.1_
  - [x] 13.6 Add the Service_Worker and the saved-state recovery
    - `background/service_worker.js` imports the Recorder_Logic_Module and keeps Focus_Mode and AI_Tool_Mode separate and off by default. It sends requests only to 127.0.0.1.
    - On the start of an interval or visit it saves start time, kind, Event_Id and Last_Confirmed_Time to `chrome.storage.local` first, and updates the Last_Confirmed_Time at least every 30 seconds. On every start it reads state from storage, not from memory. It sends a saved open interval or visit once with `complete` false and its end set to the saved Last_Confirmed_Time, never invents an end, retries with the same Event_Id and removes the saved record only after the receiver confirms. A worker stop or sleep is never treated as a return.
    - Switching recording off calls the logic module's dispatch table, stops all new collection at once (focus, paste, service matching), closes open items as complete with the switch-off time as end, and clears the saved timing state.
    - It compares the active tab's site with the list in memory and discards the site at once. It stores no site, address, title, page content, answer text or clipboard content. It sends the Service_List to the receiver at session start and after each change.
    - Files: `extension/live-recorder/background/service_worker.js`.
    - _Requirements: 2.1, 2.2, 2.5, 2.6, 2.10, 3.10, 3.13, 4.1 to 4.10, 5.7 to 5.13, 7.1 to 7.11, 8.1, 10.1, 10.2_
  - [x] 13.7 Add the content script
    - `content/practice_page.js` runs only on the Practice_Task_Page. It reports page hidden and window focus changes, and measures the answer length just before and just after a paste. It never reads the clipboard, the pasted text or the answer content, and sends no `task_expectation`.
    - Files: `extension/live-recorder/content/practice_page.js`.
    - _Requirements: 3.7, 4.1 to 4.4, 6.1 to 6.3, 10.2_
  - [x] 13.8 Add the popup, the settings page and the first-run notice
    - Popup: on/off switch, badge in text and colour while recording is on, no badge while off, Session_Code entry. Settings page: add and remove a domain, show List_Version and List_Fingerprint, record the disclosure time, accept only an exact domain. Optional host permission flow: before Chrome's prompt, explain in plain words which one site is requested and why, request only the narrowest origin for that site as the direct result of the owner's action, add the domain to the observed list only after Chrome grants it, tell the owner when it is not granted, and remove the permission when the owner removes the site. First-run notice: lists each signal, what is stored, what is never stored, and when recording starts and stops; the acknowledgement is stored as receipt of the notice and the page says it is not consent; no recording before the acknowledgement and the switch. All text comes from the one text file and pending text shows the pending state.
    - Files: `extension/live-recorder/popup/popup.html`, `extension/live-recorder/popup/popup.js`, `extension/live-recorder/options/settings.html`, `extension/live-recorder/options/settings.js`, `extension/live-recorder/notice/notice.html`, `extension/live-recorder/text/strings.json` (extend).
    - _Requirements: 2.9, 3.4 to 3.6, 3.8 to 3.14, 5.1 to 5.5, 13.1 to 13.5_
  - [x]* 13.9 Write Python model tests over every vector and the recovery property
    - **Property 10: Saved-state recovery retries until confirmed, then stops**
    - **Property 11: An incomplete interval's stored end is always its Last_Confirmed_Time, never invented** (recovery side, through the model)
    - **Property 18: Recorder_Model and real module agree on every shared vector** (model half: the model output equals the expected output of every vector)
    - **Validates: Requirements 3.13, 5.4, 5.11, 7.3 to 7.11, 15.9, 15.15, 15.19, 15.22**
    - Run the Recorder_Model on every entry of the Shared_Test_Vectors, in every group, and compare with the expected output. Fail when a vector group is missing or empty. Add a generated test for retry-until-confirmed over random sequences of confirmation outcomes. Add a test that the off-switch dispatch clears every registered listener key in one call and that the model never produces a recorded event for a site that is not an exact list entry.
    - Files: `tests/extension/test_recorder_model.py`.
  - [x]* 13.10 Write the Node_Check pytest test
    - **Property 18: Recorder_Model and real module agree on every shared vector** (module half)
    - **Validates: Requirements 15.2, 15.23, 15.24**
    - Find `node` with `shutil.which`. When Node is present, run `node_check.mjs` through `subprocess` and assert exit code 0. When Node is absent, skip with the reason: "Node is not installed; the real Recorder_Logic_Module was not run; only the Python model was checked". This is the only test that may need Node. The test uses no function-name comparison.
    - Files: `tests/extension/test_node_check.py`.
  - [x]* 13.11 Write manifest and source scans
    - The manifest declares no install-time host permission other than the App address, no all-sites, clipboard, history or cookie permission, and lists every other host permission as optional. The content script matches only the practice page address. The source names no clipboard-reading call, no key-content or screenshot call, no remote code and no network call except to 127.0.0.1. The text file is the only fixed-text source and every entry starts pending. No brand artwork. No extension source file sends or sets `task_expectation`.
    - Files: `tests/extension/test_manifest.py`, `tests/extension/test_source_scan.py`.
    - _Requirements: 3.1 to 3.3, 3.7, 3.16, 13.1, 15.12_
  - [x] 13.12 Write the plain limit statement
    - A short document that says plainly: when Node is not installed, pytest does not check the real JavaScript; it checks only the Python model, so a difference between the model and the module goes unseen by pytest; the manual checklist item 25 covers that gap in Chrome; with Node installed, the Node_Check covers the pure logic, and the Chrome-facing files (Service_Worker, popup, settings, content script) always need the manual checklist. State that Node is optional and is not a Python dependency.
    - The Node_Check pytest skip reason of task 13.10 uses the first sentence of this statement.
    - Files: `docs/live_recorder_testing_limits.md`.
    - _Requirements: 15.14, 15.24, 16.10, 17.1_

- [x] 14. Manual checklist
  - [x] 14.1 Write the 25-item Chrome checklist
    - `docs/live_recorder_manual_checklist.md` with exactly the 25 items of the design (load the unpacked extension, first-run notice, switch and badge, permission explanation and Chrome prompt for one site, denial, removal, code exchange, hidden task page, lost window focus, paste, listed and near-match site, worker stop and recovery, request from a web page console, switch-off with open items, modes off, session stop, list persistence, permissions check, pending wording, practice timing, delete then cancel, delete then confirm, delete of an open session, and item 25). Each item gives its expected result in plain words and names the behaviour of the design's table that it covers.
    - Item 24 covers deletion of an open session, including a direct request to the delete URL, with the fixed stop-first sentence and nothing deleted.
    - Item 25 covers the Recorder_Logic_Module behaviours in Chrome, needed when Node is absent: (a) paste with a longer, an equal and a shorter result, expecting changes that are positive, zero and negative; (b) stop the service worker with an open interval and expect the end to equal the last confirmed time; (c) a listed site, a subdomain and a different suffix, expecting a match only for the exact domain; (d) cause a retry after a refused confirmation, expecting one stored record; (e) enter a Session_Code after 5 minutes, expecting refusal. The item links to `docs/live_recorder_testing_limits.md`.
    - Files: `docs/live_recorder_manual_checklist.md`.
    - _Requirements: 15.14, 16.1 to 16.10_
  - [x]* 14.2 Write checklist structure tests
    - The checklist file has exactly 25 numbered items, no more. Every item has an expected result. Item 24 names the open-session refusal and the direct request. Item 25 names all five parts (a) to (e) and the limit statement document. The limit statement document exists and states that without Node pytest does not check the real JavaScript.
    - Files: `tests/extension/test_checklist.py`.
    - _Requirements: 15.14, 15.24, 16.1, 16.9, 16.10_

- [ ] 15. Checkpoint: pending items for owner approval
  - Present in chat, for the owner's decision before any commit or later stage work:
    - the proposed structure lines (`extension/live-recorder/` including `logic/` and `tools/`, `src/annotation_autopsy/app/live/`, `tests/app/live/`, `tests/extension/`, `tests/support/recorder_model.py`, `tests/support/recorder_vectors.json`, `data/processed/live_sessions/`, `docs/live_recorder_*.md`, `.kiro/specs/live-activity-recorder/`), which are not applied to `structure.md`;
    - the stale-lock threshold proposal (60 seconds) and the confirmation of the stage number, Stage 13;
    - every pending catalogue entry and every pending entry of `text/strings.json`, awaiting wording approval.
  - Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 13.2, 17.3, Pending Items of requirements.md_

- [x] 16. Journeys and close
  - [x]* 16.1 Write end-to-end journey tests
    - Through the Flask test client with sockets blocked: start a session, exchange the code, send events, view them on the Live_Session_Page, stop, and refuse a later event. Each new page in its pending, loaded and error state. A journey that deletes one of two sessions and leaves the other, and a journey in which deleting an open session is refused. All writes stay inside the Live_Store.
    - Files: `tests/app/live/test_journeys.py`.
    - _Requirements: 1.3, 1.4, 14.1, 14.6, 15.2, 15.20, 18.7_
  - [ ]* 16.2 Run the full suite and record close notes
    - Run the full test suite, then record what remains for a later stage (connecting live events to outcome and feedback, real-worker release evidence) as close notes in `design.md`, with no requirement change. Record whether the Node_Check ran or was skipped in that run.
    - Files: `.kiro/specs/live-activity-recorder/design.md`.
    - _Requirements: 14.1, 14.2_

- [x] 17. Own-session activation
  - [x] 17.1 Implement the own-session evidence reader and wire it in
    - Add the reader and validator in `app/live/evidence.py` and `build_activation_source`, set as `LiveRuntime.activation_source`. Add `docs/live_recorder_own_session_evidence.example.json`, clearly marked as an example and never loaded as evidence. Change no Stage 6 gate function.
    - Files: `src/annotation_autopsy/app/live/evidence.py`, `src/annotation_autopsy/app/web/routes_live.py`, `docs/live_recorder_own_session_evidence.example.json`.
    - _Requirements: 19.1, 19.2, 19.3, 19.4, 19.5, 19.6, 19.7, 19.8, 19.9_
  - [x]* 17.2 Write tests for own-session activation
    - A valid file allows own-session activation of each mode separately; a missing or invalid file refuses; the file is never accepted for real-worker activation; a path inside the repository is refused; turning on one mode leaves the other off; the example file is refused as evidence.
    - Files: `tests/app/live/test_own_session_evidence.py`.
    - _Requirements: 19.1, 19.3, 19.5, 19.6, 19.7, 19.9_

- [ ] 18. Operator start command
  - [ ] 18.1 Read the three environment variables in `scripts/run_app.py`
    - Read `AA_LIVE_STORE`, `AA_LIVE_EXTENSION_ORIGIN` and `AA_LIVE_OWN_SESSION_EVIDENCE` and build the live config. Keep the release catalogue, so pending wording stays pending. Update the Setup section of `docs/live_recorder_manual_checklist.md` to the normal start command and remove the one-line python -c command.
    - Files: `scripts/run_app.py`, `docs/live_recorder_manual_checklist.md`.
    - _Requirements: 20.1_
  - [ ]* 18.2 Write tests for the start script
    - Check the config built from the three variables, the unset cases, and that the catalogue stays the release catalogue.
    - Files: `tests/app/live/test_run_app_live.py`.
    - _Requirements: 20.1_

- [x] 19. Wording approval script
  - [x] 19.1 Add `scripts/approve_live_wording.py`
    - Owner-only, modelled on `scripts/approve_results_wording.py`. Switch named `live.*` keys, or `--all-proposed` with `--except`, from proposed to approved in `app/messages.py`; an option sets named entries of `extension/live-recorder/text/strings.json` from "pending" to "approved". Print the keys switched and change nothing else. The agent never runs it.
    - Files: `scripts/approve_live_wording.py`.
    - _Requirements: 20.2, 20.3, 20.4, 20.5_
  - [x]* 19.2 Write tests for the approval script
    - Tests use temporary copies and never approve anything in the real files.
    - Files: `tests/app/live/test_approve_live_wording.py`.
    - _Requirements: 20.2, 20.3, 20.4_

- [x] 20. Wording review export
  - [x] 20.1 Export `docs/live_recorder_wording_for_review.md`
    - A numbered table of key, text and where shown, for app entries from `LIVE_ENTRIES` and extension entries from `strings.json`. Generate it with a small script or write it once. It changes no wording status.
    - Files: `docs/live_recorder_wording_for_review.md`, optionally `scripts/export_live_wording.py`.
    - _Requirements: 20.6_
  - [x]* 20.2 Write a test for the export
    - Every proposed key, app and extension, appears in the export.
    - Files: `tests/app/live/test_wording_export.py`.
    - _Requirements: 20.6_

- [x] 21. Task id on the submitted view
  - [x] 21.1 Put the task id on the submitted view and read it in the content script
    - Add a `data-task-id` element present on the submitted view of the practice page, and make the content script read the task id from it.
    - Files: the practice page template under `src/annotation_autopsy/app/web/templates/`, `extension/live-recorder/content.js`.
    - _Requirements: 11.12_
  - [x]* 21.2 Write a test for the task id element
    - The submitted view contains the element with the task id.
    - Files: `tests/app/live/test_practice_task_id.py`.
    - _Requirements: 11.12_

## Notes

- Tasks marked with `*` are optional test sub-tasks. Each property of the design has its own sub-task, annotated with the property number and the requirements it validates. Property 18 is run by vectors (tasks 13.9 and 13.10), not by generated inputs.
- Tasks 1 to 11 are pure Python and the Flask test client. None needs a browser.
- The extension (task 13) is written after the validation paths it calls are built and tested. Behaviour that pytest cannot reach in Chrome is covered by the 25 checklist items of task 14.
- When Node is absent, pytest does not check the real JavaScript, only the Python model. Checklist item 25 covers the gap.
- Task 15 is a chat checkpoint, not a code change. Structure lines and wording stay pending until the owner approves them.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "12.1"] },
    { "id": 1, "tasks": ["1.2", "2.1", "3.1", "4.1", "12.2"] },
    { "id": 2, "tasks": ["2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "3.2", "3.3", "4.2", "5.1"] },
    { "id": 3, "tasks": ["5.2", "6.1", "8.1"] },
    { "id": 4, "tasks": ["6.2", "6.3", "6.4", "6.5", "7.1", "8.2", "9.1"] },
    { "id": 5, "tasks": ["7.2", "9.2"] },
    { "id": 6, "tasks": ["9.3"] },
    { "id": 7, "tasks": ["9.4", "9.5", "9.6", "10.1", "11.1", "13.1", "13.2", "13.3"] },
    { "id": 8, "tasks": ["13.4", "13.5", "13.6", "13.7"] },
    { "id": 9, "tasks": ["13.8", "13.9", "13.10", "13.11", "13.12"] },
    { "id": 10, "tasks": ["14.1"] },
    { "id": 11, "tasks": ["14.2", "16.1"] },
    { "id": 12, "tasks": ["16.2"] },
    { "id": 13, "tasks": ["17.1", "19.1", "20.1", "21.1"] },
    { "id": 14, "tasks": ["17.2", "18.1", "19.2", "20.2", "21.2"] },
    { "id": 15, "tasks": ["18.2"] }
  ]
}
```
