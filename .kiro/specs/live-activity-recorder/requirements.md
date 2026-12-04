# Requirements Document

## Introduction

Today the AI and Behaviour Watch shows only constructed observations. This stage, Stage 13, adds a live activity recorder, so the project owner can see the watch work on real events from the owner's own browser. While the owner works on a practice task page served by the App, a small Chrome extension notices four things: the task page is hidden, the browser window loses focus, the answer grows suddenly (a paste), and the active tab shows a site from an editable list of AI services. The App shows these real events on a timeline. Each event is labelled with what the task allows, and a person decides.

This stage records the owner's own session only. It does not enable observation of real workers. The Stage 6 release gate for real-worker use stays in force and unchanged. The stage follows the rules of the annotator-watch-report spec (Stage 6) and reuses the existing `FocusInterval`, `ServiceMatch` and `PasteEvent` formats in `src/annotation_autopsy/watch/formats.py` without change. It adds no combined alert, no automatic pattern flag, and no link to the existing outcome or feedback forms.

New fixed wording follows the wording-approval route of the app-results spec: proposed text does not appear in a rendered page or in the extension until the owner approves it.

The owner has also decided that the Live_Receiver, and never the Recorder_Extension, sets the Task_Expectation of each event when it stores the event, and that Node.js is an optional developer tool only. The owner has confirmed these limits: a Session_Code is valid for 5 minutes, a Live_Session lasts 2 hours, a request body is at most 8 kilobytes, a Live_Session accepts at most 120 events per minute, and the Recorder_Extension saves its timing state at least every 30 seconds.

This specification contains 218 numbered criteria.

## Glossary

- **Recorder_Extension**: the Manifest V3 Chrome extension of this stage, loaded unpacked in the owner's Chrome.
- **Service_Worker**: the background script of the Recorder_Extension, which Chrome can stop at any time.
- **App**: the investigation app under `src/annotation_autopsy/app/` and its web layer, extended by this stage.
- **Live_Receiver**: the part of the App that accepts events from the Recorder_Extension on 127.0.0.1.
- **Practice_Task_Page**: the App page that shows one practice annotation question, an answer box, a Submit button and the task settings.
- **Live_Session_Page**: the App page in the AI and Behaviour Watch section that shows the events of one live session on a timeline.
- **Live_Session**: one period during which the owner has started recording from the App, identified by a session reference, ending when the owner stops it or when the Session_Lifetime ends.
- **Own_Session**: a Live_Session declared by the owner as recorded on the owner's own browser, with the owner as the only person observed.
- **Own_Session_Evidence_File**: a JSON file outside the repository that holds the owner's release evidence for Focus_Mode and AI_Tool_Mode for the owner's own practice session only.
- **Session_Code**: a one-time, short-lived code that the App creates when the owner starts a Live_Session and that the owner enters into the Recorder_Extension.
- **Session_Token**: the secret the Live_Receiver gives the Recorder_Extension in exchange for a valid Session_Code, used on every later request of that Live_Session.
- **Session_Lifetime**: 2 hours from the exchange of the Session_Code.
- **Live_Event**: one event sent by the Recorder_Extension: a focus interval, a service match or a paste event.
- **Event_Id**: a random identifier created by the Recorder_Extension for one Live_Event and sent with it.
- **Service_List**: the editable, versioned list of approved AI-service domains, in the `ServiceList` format of the Stage 6 formats. It is the only place where a domain is stored.
- **List_Fingerprint**: the SHA-256 of the canonical JSON of the Service_List entries, as defined by `service_list_sha256` in `watch/observations.py`. It is stored as `list_sha256` in the `ServiceMatch` format.
- **Focus_Mode**: the Stage 6 project-level mode that allows focus recording.
- **AI_Tool_Mode**: the Stage 6 project-level mode that allows service-match recording.
- **Paste_Measurement**: the pair of answer lengths taken just before and just after a paste.
- **Task_Switches**: the three task settings (AI tools part of the task, copy and paste expected, outside editor allowed), each true, false or unknown, in the `TaskSwitches` format.
- **Task_Expectation**: the label of an event against the Task_Switches: allowed, not allowed or unknown. These map to the Stage 6 values expected, not_expected and unknown or unavailable. The existing `FocusInterval`, `ServiceMatch` and `PasteEvent` formats each require a `task_expectation` field.
- **Last_Confirmed_Time**: the latest time at which the Recorder_Extension actually confirmed that an open interval or service visit was still going, taken from its saved timing state.
- **Incomplete_Interval**: a focus interval or service visit that ended without a reliable end event, stored with its end set to the Last_Confirmed_Time.
- **Optional_Host_Permission**: a Chrome host permission that the Recorder_Extension declares as optional and that Chrome grants at runtime, for one site, after a clear owner action.
- **Live_Event_Envelope**: a new wrapper record, approved by the owner as designed, that holds one unchanged `FocusInterval`, `ServiceMatch` or `PasteEvent` record together with the session reference, the provenance value and, for a service match, a completeness flag. Each of its fields is named and explained in the design.
- **PracticeDemoTiming**: a new, demo-only record that holds the start time and submit time of one practice task. It is never part of a focus, service match or paste record.
- **Recorder_Logic_Module**: the one small JavaScript file of the Recorder_Extension that holds its pure logic: paste length handling, interval cut-off handling, Service_List matching, Event_Id handling and Session_Code expiry checks.
- **Recorder_Model**: the Python model of the Recorder_Logic_Module in `tests/support/recorder_model.py`.
- **Shared_Test_Vectors**: one JSON file of inputs and expected outputs for paste lengths, interval cut-offs, Service_List matching, duplicate events and Session_Code expiry, used by both the Recorder_Model tests and the Node_Check.
- **Node_Check**: a small Node script that runs the Shared_Test_Vectors against the real Recorder_Logic_Module. Node is an optional developer tool.
- **Live_Store**: the folder, named in the App configuration and outside the repository, that holds Live_Session records. Each Live_Session has its own folder inside it.
- **Practice_Timing**: the start time and submit time that the Practice_Task_Page records for itself, stored as a PracticeDemoTiming record.
- **Watch_Formats**: the strict record formats of `src/annotation_autopsy/watch/formats.py`.

## Requirements

### Requirement 1: Scope and own-session boundary

**User Story:** As the project owner, I want the live recorder limited to my own session, so that the demonstration shows real events without observing anyone else.

#### Acceptance Criteria

1. THE App SHALL accept Live_Events only inside a Live_Session that the owner has declared as an Own_Session.
2. THE App SHALL mark every Live_Session, every Live_Event and every Live_Session_Page view as recorded from the owner's own session.
3. THE App SHALL keep real-worker use of Focus_Mode and AI_Tool_Mode blocked, with the Stage 6 release-evidence gate unchanged.
4. THE App SHALL write no Live_Event into `results/watch_report/` and SHALL leave `constructed_observations.json`, the Stage 6 manifest and the Stage 6 report unchanged.
5. THE App SHALL keep Live_Events separate from the simulated Stage 5 flags and SHALL NOT link a Live_Event to any simulated annotator reference.
6. THE App SHALL keep dossier format 1.0 with its three evidence cards.
7. THE Recorder_Extension SHALL record only these four things: task page hidden, browser window lost focus, answer length change on the Practice_Task_Page, and an active-tab match with the Service_List.
8. THE Recorder_Extension SHALL record no typing intervals, no key content, no screenshot, no camera or audio data and no desktop application activity.

### Requirement 2: Separate, off-by-default modes

**User Story:** As the project owner, I want Focus Mode and AI-Tool Mode switched on separately after a notice, so that the extension follows the Stage 6 rules.

#### Acceptance Criteria

1. THE Recorder_Extension SHALL start with Focus_Mode off and AI_Tool_Mode off.
2. WHEN the owner turns on one mode, THE Recorder_Extension SHALL leave the other mode unchanged.
3. THE App SHALL hold one activation record in the `ActivationRecord` format for each mode that is on, referencing the notice version and a release-evidence reference.
4. WHEN the owner starts a Live_Session, THE App SHALL show which modes are on, before any event is accepted.
5. THE Live_Receiver SHALL accept a focus interval or a paste event only while Focus_Mode is on for the Live_Session.
6. THE Live_Receiver SHALL accept a service match only while AI_Tool_Mode is on for the Live_Session.
7. IF an event arrives for a mode that is off, THEN THE Live_Receiver SHALL refuse it and store nothing.
8. WHEN a mode is off, THE Live_Session_Page SHALL show that signal as disabled, not as an absence of events.
9. WHEN the owner turns a mode on, THE Recorder_Extension SHALL record the acknowledgement of the notice as evidence that the notice was received, and SHALL state on screen that this is not consent.
10. WHERE paste measurement is part of Focus_Mode, THE Recorder_Extension SHALL measure answer length only while Focus_Mode is on.

### Requirement 3: Extension footprint, switch, badge, notice, permissions and icon

**User Story:** As the project owner, I want a small, clearly visible extension that asks for access to one site at a time and tells me when recording is on, so that I always know what it can see.

#### Acceptance Criteria

1. THE Recorder_Extension SHALL be a Manifest V3 extension with no remote code, no inline script, no third-party library, no build step and no Node requirement to load or run it.
2. THE Recorder_Extension SHALL declare exactly one install-time host permission, for the App address on 127.0.0.1, and SHALL declare every other host permission as an Optional_Host_Permission that Chrome grants at runtime only.
3. THE Recorder_Extension SHALL request no permission for all sites, no history permission, no clipboard permission and no cookie permission.
4. WHEN the owner chooses to add a site to the Service_List, THE Recorder_Extension SHALL explain in plain words which one site it asks to access and why, before Chrome shows its permission prompt.
5. THE Recorder_Extension SHALL request an Optional_Host_Permission only as the direct result of a clear owner action on its settings page, and SHALL request the narrowest origin pattern that covers the added site.
6. WHEN the owner removes a site from the Service_List, THE Recorder_Extension SHALL remove the Optional_Host_Permission for that site.
7. THE Recorder_Extension SHALL contain a content script only for the Practice_Task_Page address on 127.0.0.1.
8. THE Recorder_Extension SHALL show an on/off switch in its popup.
9. WHILE recording is on, THE Recorder_Extension SHALL show a badge on its toolbar icon that states the recording state in text and colour.
10. WHILE recording is off, THE Recorder_Extension SHALL show no recording badge and SHALL record no event.
11. WHEN the Recorder_Extension runs for the first time, THE Recorder_Extension SHALL show a notice page that lists, in plain words, each signal, what is stored for it, what is never stored, and when recording starts and stops.
12. THE Recorder_Extension SHALL record no event before the owner has acknowledged the first-run notice and has turned recording on.
13. WHEN the owner switches recording off, THE Recorder_Extension SHALL stop all new collection at once, including focus listeners, paste measurement and service matching.
14. THE Recorder_Extension SHALL explain, in plain words on the permission screen and the settings page, that it asks only for the sites in the list, one site at a time, and never for all websites.
15. THE Recorder_Extension SHALL use the ghost drawing of `app/web/static/ghost.svg` as its icon, supplied as PNG files at the sizes Chrome requires (16, 32, 48 and 128 pixels).
16. THE Recorder_Extension SHALL carry no logo, mascot or artwork of Kiro or any other brand.
17. THE Recorder_Extension SHALL keep its pure logic in the one Recorder_Logic_Module and SHALL keep all Chrome interface calls outside that module.

### Requirement 4: Focus recording

**User Story:** As a QC lead, I want a focus record that says only that the page was hidden or the window lost focus, so that no one is shown where a person went.

#### Acceptance Criteria

1. WHEN the Practice_Task_Page becomes hidden, THE Recorder_Extension SHALL start a focus interval with reason document_hidden.
2. WHEN the browser window loses focus while the Practice_Task_Page remains visible, THE Recorder_Extension SHALL start a focus interval with reason window_blur.
3. WHEN document_hidden and window_blur notifications cover the same interval, THE Recorder_Extension SHALL send one focus interval with reason both.
4. WHEN the page becomes visible again and the window regains focus, THE Recorder_Extension SHALL end the interval and send its start time, end time and monotonic duration.
5. THE Recorder_Extension SHALL send a focus interval that carries only start, end, monotonic duration, reason and completeness, and THE stored focus interval SHALL carry only the fields of the existing `FocusInterval` format, with the task reference and Task_Expectation added by the Live_Receiver.
6. THE Recorder_Extension SHALL NOT record the title, address, site or application of any tab or window the person went to.
7. THE Live_Session_Page SHALL describe a focus interval as "window lost focus while the task page remained visible" or "task page was hidden", and SHALL NOT say "switched to another application" or name a destination.
8. IF a focus interval ends without a reliable end event, THEN THE Recorder_Extension SHALL send it with completeness set to false and with its end set to the Last_Confirmed_Time.
9. THE Recorder_Extension SHALL set the monotonic duration of an Incomplete_Interval to the time from its start to its Last_Confirmed_Time.
10. THE Recorder_Extension SHALL leave the `FocusInterval` format unchanged and SHALL NOT invent or assume an end time.

### Requirement 5: AI-service list, matching and permissions

**User Story:** As the project owner, I want to edit the list of AI services and have only exact matches on that list recorded, so that nothing outside the list is observed.

#### Acceptance Criteria

1. THE Recorder_Extension SHALL provide a settings page where the owner adds a domain to the Service_List, removes a domain and sees the current List_Version and List_Fingerprint.
2. WHEN the owner changes the Service_List, THE Recorder_Extension SHALL create a new list version and a new List_Fingerprint.
3. WHEN the owner adds a domain, THE Recorder_Extension SHALL request the Optional_Host_Permission for that domain and SHALL add the domain to the observed list only after Chrome grants the permission.
4. IF the owner denies the permission or Chrome does not grant it, THEN THE Recorder_Extension SHALL leave the domain out of the observed list, SHALL observe no visit to that site, and SHALL tell the owner in plain words that the site is not observed.
5. WHEN the owner adds a domain, THE Recorder_Extension SHALL record its disclosure time in the list entry and show the new domain to the owner before any collection for it.
6. THE Recorder_Extension SHALL accept only an exact domain as a list entry, as defined by the `ServiceEntry` format, and SHALL refuse a wildcard, a path, a query and a scheme.
7. WHILE AI_Tool_Mode is on, WHEN the active tab's site equals a Service_List domain exactly, THE Recorder_Extension SHALL start a service visit for that service identifier.
8. WHEN the active tab changes, the window loses focus, the tab navigates away or recording stops, THE Recorder_Extension SHALL end the service visit and send its start, end and duration.
9. THE Recorder_Extension SHALL send a service match that carries only the service identifier, the start time, the duration, the list version and the List_Fingerprint, and THE stored service match SHALL hold only the fields of the existing `ServiceMatch` format: the task reference when one is available and otherwise null, the service identifier, the start time as `observed_at`, the duration, the list version, the List_Fingerprint and the Task_Expectation that the format requires and the Live_Receiver sets.
10. WHEN THE Live_Receiver stores a service match, THE Live_Receiver SHALL set its Task_Expectation from the Task_Switches of the Practice_Task_Page, and SHALL set it to unavailable when no Task_Switches are available; THE Recorder_Extension SHALL NOT set or send a Task_Expectation.
11. WHEN the active tab's site is not an exact Service_List domain, THE Recorder_Extension SHALL create no record at all, no count and no log entry for that site.
12. THE Recorder_Extension SHALL compare the active tab's site with the Service_List in memory and SHALL discard the site value immediately after the comparison.
13. THE Recorder_Extension SHALL send the current Service_List to the Live_Receiver when a Live_Session starts and after every change, so that the App can check each service match against the list version and List_Fingerprint it names.
14. IF a service match names a list version or List_Fingerprint that the Live_Receiver has not received, THEN THE Live_Receiver SHALL refuse the event.

### Requirement 6: Paste measurement

**User Story:** As a QC lead, I want the answer length before and after a paste, so that the record shows a size change and never the pasted text.

#### Acceptance Criteria

1. THE Recorder_Extension SHALL NOT read the clipboard, the pasted text or the content of the answer box.
2. WHEN a paste occurs in the answer box of the Practice_Task_Page, THE Recorder_Extension SHALL measure the answer length just before and just after the paste.
3. THE Recorder_Extension SHALL send the length before, the length after, the time and the practice task identifier, and SHALL NOT send a Task_Expectation.
4. THE Live_Receiver SHALL compute the length change as the length after minus the length before, as the `PasteEvent` format requires.
5. THE Live_Session_Page SHALL show a paste as "answer length changed by N characters", with N the computed change, and SHALL NOT say that N characters were pasted.
6. WHEN the length change is negative or zero, THE Live_Session_Page SHALL show the signed change as recorded.
7. THE Live_Receiver SHALL accept a paste event only when its task reference names the Practice_Task_Page of the current Live_Session.

### Requirement 7: Saved timing state and Service_Worker recovery

**User Story:** As the project owner, I want an interval cut off by Chrome stopping the extension to be stored as unfinished with the last time it was confirmed, so that a stop is never shown as a normal return and no time is invented.

#### Acceptance Criteria

1. WHEN an interval or a service visit starts, THE Recorder_Extension SHALL save its start time, kind, Event_Id and Last_Confirmed_Time to extension storage before any further work.
2. THE saved timing state SHALL hold no site, address, title, page content, answer text or clipboard content, apart from the service identifier of an open service visit.
3. WHEN the Service_Worker starts, THE Recorder_Extension SHALL read its recording state and open intervals and visits from extension storage and SHALL NOT rely on memory alone.
4. THE Recorder_Extension SHALL update the Last_Confirmed_Time of an open interval or visit in extension storage at least every 30 seconds while it is open.
5. WHEN the Service_Worker starts and finds a saved interval or visit that has no end, THE Recorder_Extension SHALL send it once as an Incomplete_Interval, with completeness set to false and its end set to the Last_Confirmed_Time from the saved state.
6. THE Recorder_Extension SHALL NOT invent, estimate or assume an end time for an Incomplete_Interval.
7. WHEN a saved interval or visit is sent after recovery, THE Recorder_Extension SHALL remove it from extension storage only after the Live_Receiver confirms receipt.
8. IF the Live_Receiver does not confirm receipt, THEN THE Recorder_Extension SHALL keep the record in extension storage and retry with the same Event_Id.
9. THE Live_Session_Page SHALL show an Incomplete_Interval as "end not known, last confirmed at" followed by the Last_Confirmed_Time in UTC.
10. THE Recorder_Extension SHALL NOT treat a Service_Worker stop, a browser termination or a device sleep as a return to the task.
11. WHEN recording is switched off, THE Recorder_Extension SHALL close open intervals and visits as complete, with the switch-off time as their end, and clear the saved timing state.

### Requirement 8: Transport and security boundary

**User Story:** As the project owner, I want only my extension to send events to my App, so that a website cannot write false events.

#### Acceptance Criteria

1. THE Recorder_Extension SHALL send network requests only to the App on 127.0.0.1 and SHALL make no other network call.
2. THE Live_Receiver SHALL listen only on 127.0.0.1.
3. WHEN the owner starts a Live_Session in the App, THE App SHALL create a Session_Code of at least 8 random characters with at least 40 bits of randomness, valid for 5 minutes and for one exchange.
4. WHEN a valid Session_Code is presented, THE Live_Receiver SHALL give the Recorder_Extension a Session_Token and mark the Session_Code as used.
5. IF a Session_Code is expired, used or unknown, THEN THE Live_Receiver SHALL refuse the exchange with a fixed message and no detail.
6. THE Live_Receiver SHALL accept a Live_Event only with a valid Session_Token of a Live_Session that is open and within its Session_Lifetime.
7. THE Live_Receiver SHALL accept a request only when its Origin header equals the origin of this Recorder_Extension, as configured for the Live_Receiver.
8. IF a request carries a web-page origin, a missing origin or any other origin, THEN THE Live_Receiver SHALL refuse it before reading its body.
9. THE Live_Receiver SHALL NOT send cross-origin permission headers that allow any web page to call it.
10. THE Live_Receiver SHALL limit a request body to 8 kilobytes and the number of events per minute to 120 for one Live_Session, and SHALL refuse anything above those limits.
11. THE Live_Receiver SHALL accept only the event, exchange and list-update requests defined by this stage and SHALL refuse every other path and method.
12. THE Live_Receiver SHALL accept an Event_Id once per Live_Session and SHALL answer a repeated Event_Id with the earlier result without writing a second record.
13. WHEN the owner stops the Live_Session or the Session_Lifetime ends, THE Live_Receiver SHALL invalidate the Session_Token and refuse later events.
14. THE Live_Receiver SHALL refuse a request that fails any check with a fixed message that does not repeat any value from the request.
15. THE App SHALL keep the Session_Code and the Session_Token out of logs, files, error messages and the Live_Store.
16. THE Live_Receiver SHALL NOT change or delete an existing Live_Store record, and SHALL create each new record with an exclusive create.

### Requirement 9: Validation and translation into Watch_Formats

**User Story:** As an app maintainer, I want every event checked and turned into the existing watch formats, so that live records and constructed records follow the same rules.

#### Acceptance Criteria

1. THE Live_Receiver SHALL validate each Live_Event against the matching format in the Watch_Formats before it stores anything.
2. THE Live_Receiver SHALL refuse an event with an unknown field, a missing field, a malformed timestamp, a negative duration, an end before its start or a duration that disagrees with its start and end.
3. THE Live_Receiver SHALL refuse a paste event whose lengths are not whole numbers of 0 or more.
4. THE Live_Receiver SHALL derive the task reference, the evidence reference and the observation reference from the practice task identifier and Event_Id, using the Stage 6 HMAC-SHA-256 method with the salt of the App run.
5. THE Recorder_Extension SHALL NOT hold or receive the HMAC salt.
6. THE Live_Receiver SHALL read the HMAC salt only at run time, from a file outside the repository or from the environment variable `WATCH_REPORT_SALT`, and SHALL refuse to start a Live_Session when no salt of at least 32 characters is available.
7. WHEN THE Live_Receiver stores an event, THE Live_Receiver SHALL set the Task_Expectation of that event from the Task_Switches of the Practice_Task_Page, using the existing Stage 6 mapping of switches to event kinds.
8. WHEN no Task_Switches are available for the task, THE Live_Receiver SHALL set the Task_Expectation to unavailable and the Live_Session_Page SHALL show "unknown".
9. THE Live_Receiver SHALL store each accepted event as an unchanged `FocusInterval`, `ServiceMatch` or `PasteEvent` record inside a Live_Event_Envelope that adds the session reference, the provenance value of own live session and, for a service match, a completeness flag.
10. WHERE this stage needs a field that the Watch_Formats do not hold, THE design SHALL name the field, explain why it is needed, place it only in a new record such as the Live_Event_Envelope or the PracticeDemoTiming, and leave all existing Stage 6 records and formats valid and unchanged.
11. WHEN a Live_Event payload is translated into a Watch_Formats record, written as JSON and read back, THE Live_Receiver SHALL produce a record equal to the original (round-trip property).
12. THE Live_Receiver SHALL return plain validation issues that give field paths and error types and never echo a value, as Stage 6 requires.
13. THE stage SHALL test every new field, including each field of the Live_Event_Envelope and the PracticeDemoTiming, for presence, type, refusal of unknown fields and round trip.
14. IF a Live_Event payload from the Recorder_Extension contains a Task_Expectation field, THEN THE Live_Receiver SHALL refuse it as an unknown field and store nothing.

### Requirement 10: What is never stored

**User Story:** As an annotator, I want the live record to hold no content, so that the record shows timing and size changes only.

#### Acceptance Criteria

1. THE App and THE Recorder_Extension SHALL store no website name, address, page title, page content, browsing history, search query or prompt for any site, in any record, log, error message or extension storage entry, apart from the domains the owner has added to the Service_List.
2. THE App and THE Recorder_Extension SHALL store no clipboard content, no answer text and no key content in any Live_Event, log or extension storage entry.
3. THE Live_Store SHALL hold no Session_Code and no Session_Token.
4. THE Recorder_Extension SHALL store the Service_List and its settings in extension storage and SHALL NOT write them to a web page, a cookie or a web storage area of any site.
5. THE Live_Receiver SHALL delete no file and SHALL write only inside the Live_Store; the only deletion in this stage is the owner-confirmed deletion of Requirement 18.

### Requirement 11: Practice task page

**User Story:** As the project owner, I want a simple practice task, so that I can generate real events in a safe, known setting.

#### Acceptance Criteria

1. THE Practice_Task_Page SHALL show one simple annotation question in plain English, an answer box, a Submit button and the Task_Switches.
2. THE Practice_Task_Page SHALL let the owner set each Task_Switch to true, false or unknown, with unknown as the default.
3. WHEN the task page opens, THE Practice_Task_Page SHALL record its own start time in a PracticeDemoTiming record.
4. WHEN the owner selects Submit, THE Practice_Task_Page SHALL record its own submit time in the PracticeDemoTiming record.
5. THE App SHALL NOT add the start time or submit time to any `FocusInterval`, `ServiceMatch` or `PasteEvent` record or to the Live_Event_Envelope.
6. THE Practice_Task_Page SHALL state that Practice_Timing belongs to this practice task only and that the extension does not capture start or submit times on other platforms.
7. THE Practice_Task_Page SHALL show which modes are on, which signals are therefore recorded, and which are not.
8. THE Practice_Task_Page SHALL show a plain notice that the extension, when on, records only the four things listed in Requirement 1.
9. THE Practice_Task_Page SHALL send the answer text to no service and SHALL store the answer text in no Live_Session record.
10. THE Practice_Task_Page SHALL carry the CSRF token of the App on each form it submits.
11. THE Practice_Task_Page SHALL show no mascot, because it is not an empty, loading or pending state.
12. THE Practice_Task_Page SHALL carry the task id on an element that is present on its submitted view, and THE content script SHALL read the task id from that element, so that its focus messages carry the task id on the submitted view.

### Requirement 12: Live session page

**User Story:** As a QC lead, I want each real event on a timeline with what the task allows, so that a person can look at it and decide.

#### Acceptance Criteria

1. THE Live_Session_Page SHALL be reachable from the AI and Behaviour Watch section navigation.
2. THE Live_Session_Page SHALL list each Live_Event separately in time order with its kind, readable start and end times in UTC, its duration and its Task_Expectation.
3. THE Live_Session_Page SHALL label each event allowed, not allowed or unknown.
4. WHEN an event is not allowed under a known Task_Switch, THE Live_Session_Page SHALL highlight it with text and a visible marker, and not with colour alone.
5. WHEN an event is allowed or the expectation is unknown, THE Live_Session_Page SHALL show it without the highlight.
6. THE Live_Session_Page SHALL show for each event what it supports and what it cannot establish.
7. THE Live_Session_Page SHALL state that a person decides.
8. THE Live_Session_Page SHALL show each signal's status for the session: enabled and recorded, enabled with no events observed, or disabled.
9. THE Live_Session_Page SHALL NOT combine events into one alert, one score or one conclusion.
10. THE Live_Session_Page SHALL NOT create a pattern flag automatically.
11. THE Live_Session_Page SHALL NOT link its events to the existing outcome form, feedback form or rule review page.
12. THE Live_Session_Page SHALL NOT show a website name, address or application name, apart from the service identifier of a service match.
13. WHEN the Live_Session_Page opens, THE Live_Session_Page SHALL write no file, delete no file and start no process, and SHALL read only the Live_Store.
14. WHILE no Live_Session record exists, THE Live_Session_Page SHALL show a pending state with a fixed sentence and no figure.
15. IF a Live_Store record fails validation, THEN THE Live_Session_Page SHALL show a fixed error sentence naming the failed check and no event from that record.
16. THE Live_Session_Page SHALL show the Stage 6 limitation statement exactly as `LIMITATION_STATEMENT` and the approved Requirement 17 limitation text of the Stage 6 spec.
17. THE Live_Session_Page SHALL let the owner start and stop a Live_Session and SHALL show the Session_Code once, with its expiry time, when a session starts.
18. WHERE a record is an Incomplete_Interval, THE Live_Session_Page SHALL show its end as "end not known, last confirmed at" followed by the Last_Confirmed_Time in UTC, and SHALL NOT show the stored end as a confirmed end.

### Requirement 13: Wording and accessibility

**User Story:** As a QC lead at an annotation company, I want plain English everywhere, so that I can understand every screen without technical knowledge.

#### Acceptance Criteria

1. THE App SHALL take all new fixed text from its message catalogue, and THE Recorder_Extension SHALL take all its fixed text from one text file.
2. THE App and THE Recorder_Extension SHALL show no proposed wording until the owner approves it; until then the place SHALL show the pending state.
3. THE new text SHALL follow the wording of existing pages: short sentences, no machine codes, and no accusation of a person.
4. THE App SHALL NOT use the words "cheating", "suspect" or "violation" about a person or an event.
5. THE new pages SHALL meet the contrast ratio of 4.5:1 for text, SHALL be keyboard operable with a visible focus ring, and SHALL identify each state by text.
6. THE accessibility checklist SHALL be extended to the Practice_Task_Page, the Live_Session_Page, the deletion confirmation page and the extension pages.

### Requirement 14: Out of scope

**User Story:** As the project owner, I want the limits written down, so that nobody reads more into this stage than it does.

#### Acceptance Criteria

1. THE stage SHALL NOT connect live events to the existing outcome or feedback forms; that connection needs its own design.
2. THE stage SHALL NOT observe real workers, other browsers, other devices, desktop applications or video-watching.
3. THE stage SHALL NOT record typing intervals.
4. THE stage SHALL NOT publish the Recorder_Extension in the Chrome Web Store.
5. THE stage SHALL NOT call an external AI provider, SHALL add no cost and SHALL use no network service other than 127.0.0.1.
6. THE stage SHALL NOT show a combined alert or an AI-use judgement, and SHALL NOT state that a service match or a paste proves AI use.

### Requirement 15: Required tests

**User Story:** As an app maintainer, I want a defined test set on made-up data, so that the privacy and security rules are checked automatically.

#### Acceptance Criteria

1. THE tests SHALL use made-up data and a made-up salt only, and SHALL contain no real website name of a person's browsing, no real clipboard content and no real person.
2. THE tests SHALL run under pytest without a new Python dependency, with sockets blocked except the local test client, and SHALL NOT require Node for any test except the Node_Check test of criterion 23.
3. THE tests SHALL cover translation of each Live_Event kind into its Watch_Formats record inside the Live_Event_Envelope, including the round-trip property of Requirement 9.11.
4. THE tests SHALL cover exact matching against the Service_List, including a near-match (a subdomain, a different suffix and an added prefix) that must not match.
5. THE tests SHALL cover that a site not on the Service_List creates no record, no count and no log entry.
6. THE tests SHALL scan every stored record, log, error message and extension storage fixture for planted answer text, planted clipboard text, a planted website name and a planted address, and SHALL fail when any appears.
7. THE tests SHALL cover the paste length difference, including a negative difference and a zero difference.
8. THE tests SHALL cover the Session_Code (expiry, single use, unknown code), the origin check (web page, missing and wrong extension origin), payload validation (unknown field, missing field, bad timestamp, oversize body, event rate) and duplicate protection (the same Event_Id twice writes one record).
9. THE Recorder_Model tests and the Shared_Test_Vectors SHALL cover recovery logic after a Service_Worker stop: an open interval and an open service visit are read from saved state, sent once as incomplete with their end equal to the Last_Confirmed_Time, retried with the same Event_Id until confirmed, and not sent twice.
10. THE tests SHALL cover the independence of Focus_Mode and AI_Tool_Mode: each is off by default, turning on one leaves the other off, and an event of a mode that is off is refused.
11. THE tests SHALL cover the Task_Expectation of each event kind for true, false, unknown and missing Task_Switches.
12. THE tests SHALL check that the extension manifest declares no install-time host permission other than the App address, requests no all-sites permission and no clipboard, history or cookie permission, lists every other host permission as optional, and that the extension source names no clipboard-reading call.
13. THE tests SHALL check that the Live_Session_Page contains the text "answer length changed by", does not contain "pasted" as a count claim, and contains no link to the outcome or feedback forms.
14. IF extension behaviour in Requirements 3, 4, 5, 6 or 7 cannot be tested under pytest, including all Chrome interface behaviour and, when Node is absent, the real Recorder_Logic_Module, THEN THE design SHALL name each such behaviour and the manual checklist item that covers it.
15. THE tests SHALL check that a stored service match holds only the fields of the existing `ServiceMatch` format, and that a site that is denied permission creates no record and is not added to the observed list.
16. THE tests SHALL check that an Incomplete_Interval is stored with completeness false and its end equal to the Last_Confirmed_Time, that no end time is invented, and that the Live_Session_Page shows "end not known, last confirmed at".
17. THE tests SHALL check each new field of the Live_Event_Envelope and the PracticeDemoTiming for presence, type, refusal of unknown fields and round trip, and SHALL check that the existing `FocusInterval`, `ServiceMatch` and `PasteEvent` formats and their schemas are unchanged.
18. THE tests SHALL check that practice start and submit times appear only in the PracticeDemoTiming record and in no focus, service match or paste record.
19. THE tests SHALL check that switching recording off stops all new collection at once, in the extension logic that pytest can reach, and that the Live_Receiver refuses events after the session is stopped.
20. THE tests SHALL check deletion as Requirement 18 defines it, including that a planted file outside the deleted session's folder, in the Live_Store and elsewhere, remains after deletion.
21. THE stage SHALL provide one Shared_Test_Vectors JSON file holding inputs and expected outputs for paste lengths, interval cut-offs, Service_List matching, duplicate events and Session_Code expiry.
22. THE tests SHALL run the Recorder_Model on every entry of the Shared_Test_Vectors and SHALL compare the result with the expected output.
23. THE stage SHALL provide a Node_Check that runs every entry of the Shared_Test_Vectors against the real Recorder_Logic_Module, and a pytest test that runs the Node_Check and is skipped with a clear reason when Node is not installed.
24. THE design SHALL state plainly that, when Node is absent, pytest does not check the real JavaScript and the manual checklist covers it; THE stage SHALL NOT use a function-name comparison between the Recorder_Model and the Recorder_Logic_Module as a substitute for running the Shared_Test_Vectors.

### Requirement 16: Manual test checklist

**User Story:** As the project owner, I want a short checklist to test the extension in Chrome, so that behaviour that pytest cannot reach is still checked.

#### Acceptance Criteria

1. THE stage SHALL provide a manual checklist for the Recorder_Extension and the Live_Session_Page in Chrome of no more than 25 items.
2. THE checklist SHALL cover loading the unpacked extension, the first-run notice, the on/off switch and the badge.
3. THE checklist SHALL cover the permission explanation and the Chrome permission prompt when a site is added, with no request for all sites, and the result when the owner denies the permission.
4. THE checklist SHALL cover a hidden task page, a window that loses focus, a paste into the answer box, a visit to a listed site and a visit to a site that is not listed, which must create no event.
5. THE checklist SHALL cover stopping the Service_Worker from the Chrome extension page and recovering an incomplete interval, shown as "end not known, last confirmed at".
6. THE checklist SHALL cover a request from a web page console to the Live_Receiver, which must be refused.
7. THE checklist SHALL give for each item the expected result in plain words.
8. THE checklist SHALL cover switching recording off while a focus interval and a service visit are open, with the expected result that the badge disappears and no further event is recorded.
9. THE checklist SHALL cover deleting a recorded Live_Session: the confirmation step, cancelling, confirming, and the result that only that session disappears.
10. THE checklist SHALL cover the Recorder_Logic_Module behaviours of paste lengths, interval cut-offs, Service_List matching and duplicate events in Chrome, so that they are checked when Node is not installed.

### Requirement 17: Dependencies, cost and structure

**User Story:** As the project owner, I want no new dependency or cost, and structure changes approved first, so that the stage stays within the project rules.

#### Acceptance Criteria

1. THE stage SHALL add no Python dependency and SHALL cost nothing, and SHALL treat Node as an optional developer tool that is not a Python dependency and not a runtime or build requirement of the App or the Recorder_Extension.
2. THE stage SHALL produce the icon PNG files with a documented one-time step that adds no runtime dependency, and SHALL commit the PNG files.
3. THE stage SHALL NOT edit `.kiro/steering/structure.md`; THE design SHALL list the proposed structure lines as a pending item for the owner's approval.
4. THE stage SHALL leave Stage 4, Stage 5 and Stage 6 code, the dossier format and the investigation engine unchanged, and SHALL leave the `FocusInterval`, `ServiceMatch` and `PasteEvent` formats unchanged.
5. THE App SHALL import no Stage 6 detector, no model provider and no network client for this stage.

### Requirement 18: Delete a recorded live session

**User Story:** As the project owner, I want to delete a recorded live session from the Live_Session_Page after confirming, so that I can remove my own recordings without touching anything else.

#### Acceptance Criteria

1. WHERE a closed Live_Session record exists, THE Live_Session_Page SHALL show a delete control for that session.
2. WHEN the owner selects the delete control, THE App SHALL show a confirmation step that names the session reference, its start time and its number of events, states that deletion cannot be undone, and deletes nothing yet.
3. WHEN the owner cancels the confirmation step, THE App SHALL delete nothing and SHALL return to the Live_Session_Page.
4. WHEN the owner confirms with the CSRF token of the App, THE App SHALL delete only the files of that Live_Session from the Live_Store, including its events, its session record and its PracticeDemoTiming record.
5. THE App SHALL resolve each path to delete inside the folder of that Live_Session in the Live_Store and SHALL refuse any path that resolves outside it.
6. THE App SHALL delete no other file, including no file of another Live_Session, no file under `results/`, no source file and no extension file.
7. IF the Live_Session is still open, THEN THE App SHALL refuse deletion and SHALL show a fixed sentence in plain words that tells the owner to stop the session first.
8. IF deletion fails before all files of the session are removed, THEN THE App SHALL show a fixed sentence that deletion is incomplete, without repeating any path, and SHALL keep the session listed so that the owner can try again.
9. WHEN deletion completes, THE App SHALL show a fixed sentence that the session was deleted and SHALL list no event of it.
10. THE Live_Receiver SHALL NOT perform the deletion; only the confirmed owner action of this requirement SHALL delete session files.

### Requirement 19: Own-session activation

**User Story:** As the project owner, I want to supply my own-session release evidence from a file outside the repository, so that I can switch on Focus Mode and AI-Tool Mode for my own practice session without weakening the real-worker gate.

#### Acceptance Criteria

1. THE App SHALL read an Own_Session_Evidence_File from the path in the environment variable AA_LIVE_OWN_SESSION_EVIDENCE, and SHALL refuse a path that resolves inside the repository.
2. THE App SHALL treat the Own_Session_Evidence_File as valid only when it declares the own-session scope, names the practice session it covers, and carries for each mode a notice version and a release-evidence reference together with the release evidence that the `ActivationRecord` check of `watch/formats.py` needs.
3. THE App SHALL NOT accept the Own_Session_Evidence_File for the activation of a real worker or of any session that is not an Own_Session.
4. THE stage SHALL leave the Stage 6 release-evidence gate for real workers (`activation_problems`, `release_gate_problems`) unchanged.
5. WHERE the Own_Session_Evidence_File is valid, THE App SHALL allow Focus_Mode and AI_Tool_Mode each to be switched on separately, each with its own activation record and its own notice.
6. WHEN one mode is switched on, THE App SHALL leave the other mode unchanged.
7. IF the Own_Session_Evidence_File is not set, missing, unreadable or invalid, THEN THE App SHALL keep both modes off and SHALL show the existing fixed sentence for a refused mode.
8. THE App SHALL NOT store the Own_Session_Evidence_File or a copy of it in the Live_Store.
9. THE stage SHALL provide a sample file `docs/live_recorder_own_session_evidence.example.json` that is clearly marked as an example, and THE App SHALL never load it as evidence.

### Requirement 20: Operator tooling

**User Story:** As the project owner, I want a normal start command, a wording approval script and a wording review list, so that I can run and review the live recorder without editing code.

#### Acceptance Criteria

1. THE script `scripts/run_app.py` SHALL read AA_LIVE_STORE, AA_LIVE_EXTENSION_ORIGIN and AA_LIVE_OWN_SESSION_EVIDENCE and SHALL build the live configuration from them, and SHALL keep the release message catalogue, so that proposed wording stays pending.
2. THE script `scripts/approve_live_wording.py`, modelled on `scripts/approve_results_wording.py`, SHALL switch named `live.*` keys in `src/annotation_autopsy/app/messages.py` from proposed to approved, or all proposed live keys with `--all-proposed` except those named with `--except`.
3. WHERE the option for the extension text is given, THE script `scripts/approve_live_wording.py` SHALL set the named entries of `extension/live-recorder/text/strings.json` from "pending" to "approved".
4. THE script `scripts/approve_live_wording.py` SHALL print the keys it switched and SHALL change nothing else.
5. THE script `scripts/approve_live_wording.py` is for the owner only, and the agent SHALL NOT run it.
6. THE stage SHALL provide `docs/live_recorder_wording_for_review.md`, which lists all proposed live wording, app and extension, as a numbered table of key, text and where shown, and which changes no wording status.

## Pending Items

- Proposed structure lines (not applied): `extension/live-recorder/` (Recorder_Extension files, the Recorder_Logic_Module and its text file), `src/annotation_autopsy/app/live/` (Live_Receiver, session handling, view model), `tests/app/live/` and `tests/extension/` (made-up data only), `tests/support/recorder_model.py`, the Shared_Test_Vectors file and the Node_Check script (locations named in the design), `data/processed/live_sessions/` (Live_Store default, gitignored), and `.kiro/specs/live-activity-recorder/`.
- Wording approval: all new fixed text starts as proposed text.
- The own-session evidence source is no longer an open gap: Requirement 19 defines it. The owner still has to write the evidence file outside the repository.
