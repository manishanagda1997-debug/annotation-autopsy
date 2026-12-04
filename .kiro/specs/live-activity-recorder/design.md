
# Design Document: live-activity-recorder

## Overview

Stage 13 adds a small Manifest V3 Chrome extension (the Recorder_Extension) and a local receiver inside the existing Flask app (the Live_Receiver) so the project owner can see the AI and Behaviour Watch work on real events from the owner's own browser. The owner starts a Live_Session from the App, exchanges a one-time Session_Code for a Session_Token in the Recorder_Extension, works through a Practice_Task_Page, and watches the events arrive on a Live_Session_Page timeline. Every Live_Event becomes an unchanged `FocusInterval`, `ServiceMatch` or `PasteEvent` record from `watch/formats.py`, wrapped in a new Live_Event_Envelope that carries the session reference, the provenance value and the completeness flag the existing formats do not hold. Validation reuses the same strict rules a constructed observation already passes.

The owner has confirmed four numeric limits that this design treats as fixed, not as open choices: a Session_Code is valid for 5 minutes and one exchange; a Live_Session's Session_Lifetime is 2 hours; a request body is at most 8 kilobytes; a Live_Session accepts at most 120 events per minute; the Recorder_Extension saves its timing state at least every 30 seconds.

The owner has also decided, and this design follows, that: the Live_Receiver, never the Recorder_Extension, sets the `task_expectation` of every stored event, the extension never sends it, and a payload that contains it is refused as an unknown field (Requirements 5.10, 6.3, 9.7, 9.14); the Live_Event_Envelope is approved as designed (Requirement 9.9, 9.10); the Recorder_Extension declares exactly one install-time host permission, for the App address on 127.0.0.1 (Requirement 3.2); Node.js is an optional developer tool, not a Python dependency and not a runtime or build requirement (Requirement 17.1); and a Live_Session that is still open cannot be deleted (Requirement 18.7).

This design covers all 202 numbered criteria of the revised requirements document.

The stage keeps four boundaries fixed throughout the design:

- **Own-session only.** The Live_Receiver accepts events only inside a Live_Session the owner declared as an Own_Session (Requirement 1). Real-worker use of Focus_Mode and AI_Tool_Mode stays blocked by the unchanged Stage 6 release-evidence gate (`watch/formats.py::activation_problems`, `release_gate_problems`).
- **No content, ever.** The Recorder_Extension and the Live_Receiver never see or store a website name, address, page content, clipboard content, answer text or key content (Requirement 10). The strict `extra="forbid"` models in `watch/formats.py` are the enforcement point: a field that is not in the format cannot be stored, by construction.
- **Watch_Formats stay unchanged.** `FocusInterval`, `ServiceMatch` and `PasteEvent` are reused exactly as they exist today (Requirement 17.4). Every field this stage needs that those formats do not hold is named, explained and placed only in a new record: the Live_Event_Envelope or PracticeDemoTiming (Requirement 9.10).
- **No new judgement.** The Live_Session_Page lists events; it builds no alert, no score and no link to the outcome or feedback forms (Requirement 12, Requirement 14). This mirrors the existing `/watch/timeline` separation already built for constructed observations in the app-results design (section 9a).

## Research and Conventions Carried Over

- **Record formats and validation discipline** (`src/annotation_autopsy/watch/formats.py`): strict Pydantic v2 models, `extra="forbid"`, whole-second UTC timestamps with trailing `Z`, 64-hex references, a `plain_issues`/`FormatError` convention that never echoes a value. This design adds no field to `FocusInterval`, `ServiceMatch` or `PasteEvent` and no new `Observation` member; it adds two new top-level formats (`LiveEventEnvelope`, `PracticeDemoTiming`) registered in `FORMATS` alongside the existing seventeen.
- **Reference derivation** (`src/annotation_autopsy/watch/identity.py`): `References.ref(domain, identifier)` is an HMAC-SHA-256 of a domain-tagged, salt-versioned, trimmed identifier; the salt is held in memory only (`Salt.__repr__` never reveals it) and is supplied at run time from a file outside the repository or `WATCH_REPORT_SALT` (Requirement 9.6, matching the existing `scripts/watch_report.py` convention).
- **Observation construction** (`src/annotation_autopsy/watch/observations.py`): `ProjectModes` keeps Focus_Mode and AI_Tool_Mode independent and off by default; `_expectation()` maps `TaskSwitches` to `TaskExpectation` per event kind; `ServiceList`/`service_list_sha256`/`check_service_list` are the existing exact-domain list and fingerprint. The Live_Receiver calls these same functions; it does not reimplement list matching, task-expectation mapping or modes.
- **App conventions** (`src/annotation_autopsy/app/web/`): `AppConfig` is extended the same way `ResultsConfig` was added for Stage 11 (`config.py`), a per-process form token (`forms.py::install_token`) guards every POST, routes are thin and import only view-model/service code, Jinja autoescaping stays on, and a `Catalogue`/`Entry` (`app/messages.py`) with a `pending` status renders proposed text as the Pending_State until the owner approves it (the same mechanism used by `PENDING_SOURCE` entries). The Protected_Store pattern in `app/results/store.py` (`store_problems`, `create_exclusive`, exclusive-create locks, atomic stale-lock takeover) is the template for the Live_Store.
- **Mascot and theme**: the ghost SVG (`app/web/static/ghost.svg`) is reused as the extension icon per Requirement 3.15; it is shown only in empty/loading/pending states (app-results design section 9), so the Practice_Task_Page, which is a normal working state, shows no mascot (Requirement 11.11).
- **Chrome extension permissions**: Manifest V3 extensions can declare `optional_host_permissions` not granted at install, and request one concrete origin at runtime with `chrome.permissions.request({origins: [...]})`; a granted optional host permission can later be revoked with `chrome.permissions.remove()`. This is the mechanism behind Optional_Host_Permission (Requirement 3.2 to 3.6, Requirement 5.3 to 5.5): the manifest declares the broad pattern Chrome requires for "a site to be added later", but Chrome grants nothing until the owner's own action on the settings page triggers one runtime request for one domain, after the Recorder_Extension has explained in plain words which site it will ask for and why. [Chrome for Developers: Permissions API, declare and request optional permissions](https://developer.chrome.com/docs/extensions/reference/api/permissions) (content rephrased for compliance with licensing restrictions).
- **chrome.storage, not memory, for recovery state**: `chrome.storage.local` persists across Service_Worker restarts, unlike a plain JavaScript variable, which Chrome's Manifest V3 service workers can discard at any time between events. [Chrome for Developers: chrome.storage](https://developer.chrome.com/docs/extensions/reference/api/storage) (content rephrased for compliance with licensing restrictions). This is the mechanism behind Requirement 7.1/7.3: every open interval or visit, its Event_Id and its Last_Confirmed_Time are written to `chrome.storage.local` before any further work, and read back from `chrome.storage.local` — never from an in-memory variable — on every Service_Worker start.
- **Test boundary convention**: this codebase blocks network in tests by monkey-patching `socket.socket.connect`/`create_connection` inside autouse fixtures (`tests/app/conftest.py`), not a pytest-socket plugin, and treats the Flask test client as exempt because it never opens a socket. The Live_Receiver tests follow the same pattern: the receiver is reached only through the Flask test client, and a test asserting "no network call" patches `socket` the same way `tests/app/test_journey.py` does.

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        CS[Content script<br/>Practice_Task_Page only]
        SW[Service_Worker<br/>reads/writes chrome.storage.local]
        POP[Popup: on/off switch, badge]
        SET[Settings page: Service_List, Optional_Host_Permission]
    end
    subgraph App[Flask App, 127.0.0.1]
        LR[Live_Receiver<br/>exchange / event / list-update]
        LSP[Live_Session_Page<br/>+ delete confirmation]
        PTP[Practice_Task_Page route]
        STORE[(Live_Store)]
    end
    CS -- focus / paste DOM events --> SW
    SW -- tab / window focus, active-tab site --> SW
    POP -- on/off --> SW
    SET -- Service_List change, permission request --> SW
    SW -- HTTPS/HTTP to 127.0.0.1, Origin header --> LR
    LR -- Live_Event_Envelope around an unchanged Watch_Formats record --> STORE
    LSP -- read only --> STORE
    PTP -- Task_Switches, PracticeDemoTiming --> LR
```

## Components and Interfaces

### Recorder_Extension (new, `extension/live-recorder/`)

- `manifest.json`: Manifest V3, no `content_security_policy` allowing remote code, no inline script, no bundled third-party library, no build step, no Node requirement to load or run it (Requirement 3.1). Host permissions: exactly one install-time host permission, the App address on 127.0.0.1 (approved by the owner); every other host pattern declared only under `optional_host_permissions`, granted at runtime one domain at a time (Requirement 3.2).
- `logic/recorder_logic.js` (the Recorder_Logic_Module, Requirement 3.17): one small plain ES module holding only pure logic, with no `chrome.*` call, no DOM access and no network call. It holds: paste length handling (accepting a before/after pair, refusing non-whole or negative values before sending), interval cut-off handling (turning a saved open interval or visit and its Last_Confirmed_Time into an Incomplete_Interval payload, and the merge of overlapping `document_hidden`/`window_blur` into `both`), exact Service_List matching, Event_Id handling (creation format and duplicate recognition for retries) and Session_Code expiry checks (5 minutes from creation). All Chrome calls (`chrome.storage`, `chrome.permissions`, `chrome.tabs`, `chrome.action`, `fetch`) stay in `background/service_worker.js`, `popup/`, `options/` and `content/`, which call the module and pass it plain values. No `<all_urls>` or broad wildcard permission is requested at runtime; the manifest's optional-permissions list is a declaration of what may later be requested, not a grant (Requirement 3.3).
- `background/service_worker.js`: owns Focus_Mode/AI_Tool_Mode state, the HTTP client to the Live_Receiver, and merge-on-send logic for `document_hidden`/`window_blur`. On every start, it reads recording state and any open interval/visit from `chrome.storage.local` (Requirement 7.3) — it never assumes a plain in-memory variable has survived a restart, because Chrome can discard the Service_Worker and its memory at any time.
- `content/practice_page.js`: injected only for the Practice_Task_Page origin (`matches` restricted to `http://127.0.0.1:<port>/*` practice path); reports `document_hidden` via the Page Visibility API, paste length-before/length-after via a `paste` listener on the answer `<textarea>` that reads `event.target.value.length` before and after the paste completes (never the clipboard, satisfying Requirement 6.1).
- `popup/popup.html` + `.js`: on/off switch, badge state display, link to the settings page and the first-run notice. Switching off calls one function that stops every active listener (focus, paste, service-match polling) in the same tick, before the popup closes (Requirement 3.13).
- `options/settings.html` + `.js`: Service_List editor (add/remove domain, shows List_Version and List_Fingerprint); before each add, a plain-word panel names the one domain about to be requested and why (Requirement 3.4), then calls `chrome.permissions.request` for that domain only (Requirement 3.5); a denial or non-grant leaves the domain out of the observed list and shows a fixed "this site is not observed" sentence (Requirement 5.4); removing a domain calls `chrome.permissions.remove` for it (Requirement 3.6).
- `notice/notice.html`: first-run notice, shown before any event is recorded (Requirement 3.11, 3.12).
- `text/strings.json`: the one text file holding all Recorder_Extension fixed text (Requirement 13.1), with a `status` per entry (`approved`/`pending`) mirroring `app/messages.py::Entry`; a `pending` entry renders as the Pending_State placeholder in the popup/options/notice pages until the owner approves it.
- `icons/icon-{16,32,48,128}.png`: generated once from `ghost.svg` (section 7 below).

No build step, no bundler, no third-party library: the Service_Worker and content script are plain ES modules loaded directly by the manifest, matching Requirement 3.1.

### Test-side files for the extension logic (new)

| File | Role |
|---|---|
| `tests/support/recorder_model.py` | The Recorder_Model: a Python model of the Recorder_Logic_Module, same inputs and outputs, no Chrome and no JavaScript. |
| `tests/support/recorder_vectors.json` | The Shared_Test_Vectors: one JSON file of inputs and expected outputs, in groups for paste lengths, interval cut-offs, Service_List matching, duplicate events and Session_Code expiry (Requirement 15.21). Made-up data only. |
| `tests/extension/test_recorder_model.py` | Runs the Recorder_Model on every vector and compares with the expected output (Requirement 15.22). |
| `extension/live-recorder/tools/node_check.mjs` | The Node_Check: a small Node script that imports the real `logic/recorder_logic.js`, runs every vector and exits non-zero on the first difference, printing the vector group and index only (Requirement 15.23). |
| `tests/extension/test_node_check.py` | Runs the Node_Check through `subprocess` (`node` found with `shutil.which`). If Node is not installed, the test is skipped with the reason "Node is not installed; the real Recorder_Logic_Module was not run; only the Python model was checked" (Requirement 15.23). |

Node is an optional developer tool. It is not a Python dependency, is not listed in `requirements.txt`, and is not needed to load or run the extension, run the App or run any test other than the Node_Check test. There is no function-name comparison between the model and the module: the only link between them is that both must produce the expected output of the same vectors (Requirement 15.24).

**Plain statement of the gap.** When Node is not installed, pytest does not check the real JavaScript. It checks only the Recorder_Model. The manual checklist (section 9, item 25 and the items it names) covers that gap by running the same behaviours in Chrome (Requirement 15.14, 16.10).

### App additions (`src/annotation_autopsy/app/live/`, new)

| Module | Role |
|---|---|
| `live/config.py` | `LiveConfig` (extension origin, Live_Store path, HMAC salt source, numeric limits from the owner-confirmed values above); added as `AppConfig.live: LiveConfig | None` the same way `AppConfig.results` was added. |
| `live/session.py` | Session_Code issuance and one-time exchange for a Session_Token; Session_Lifetime enforcement; Own_Session declaration; mode-on tracking per Live_Session (wraps `watch.observations.ProjectModes`). |
| `live/translate.py` | Turns one raw Live_Event payload into an unchanged `FocusInterval`/`ServiceMatch`/`PasteEvent` record wrapped in a `LiveEventEnvelope`: field-shape checks (Requirement 9.2, 9.3), reference derivation through `watch.identity.References`, Task_Expectation through the existing Stage 6 switch-to-expectation mapping, and the focus-merge logic of Requirement 4.3 applied to one notification pair at a time. |
| `live/receiver.py` | The three request handlers (exchange, event, list-update): Origin check, body-size and rate limits, Session_Token check, Event_Id idempotence, calls `translate.py`, writes through `live/store.py`. Framework-free (plain functions taking parsed JSON and returning a result or a refusal reason), so it is unit-testable without Flask. |
| `live/store.py` | The Live_Store: thin wrapper around `app/results/store.py`'s `store_problems`/`create_exclusive` pattern, with its own fixed subfolder layout (section 5), plus the bounded, path-checked deletion of Requirement 18 (section 6). |
| `live/practice.py` | Practice_Task_Page state: the fixed question, `Task_Switches` defaults, PracticeDemoTiming capture. |
| `app/web/routes_live.py` | Thin Flask routes: `POST /live/session/start`, `POST /live/exchange`, `POST /live/event`, `POST /live/list-update`, `GET /live/practice`, `POST /live/practice/submit`, `GET /watch/live/<session_ref>` (the Live_Session_Page), `POST /live/session/stop`, `GET /watch/live/<session_ref>/delete` (confirmation step), `POST /watch/live/<session_ref>/delete` (confirmed deletion). |
| `app/web/templates/live_practice.html`, `live_session.html`, `live_delete_confirm.html` | New templates, following the existing `results_timeline.html`/`results_watch.html` macro conventions (`results_macros.html`). |

Import boundary (static scan, matching the existing `tests/watch/test_boundaries.py` style): `app/live` imports `watch.formats`, `watch.identity`, `watch.observations` and `app.results.store` helpers only; it imports no `engine`, `pattern_analysis`, `model_answers` or network-provider module, and the Recorder_Extension source imports nothing — it is plain browser-API JavaScript.

## Data Models

### Watch_Formats are reused exactly as they are today

**Who sets `task_expectation`.** The existing three formats require a `task_expectation` field. The Recorder_Extension never sets or sends it. The raw payload models in `live/translate.py` (one per event kind) have `extra="forbid"` and no `task_expectation` field, so a payload that contains it is refused as an unknown field and nothing is stored (Requirement 9.14). The Live_Receiver sets it when it builds the stored record, from the Task_Switches of the Practice_Task_Page, through the existing Stage 6 `_expectation()` mapping per event kind (Requirement 5.10, 9.7); with no Task_Switches it sets `unavailable`, which the page shows as "unknown" (Requirement 9.8).

`FocusInterval`, `ServiceMatch` and `PasteEvent` in `watch/formats.py` gain no field, no default and no new `Literal` value in this stage (Requirement 17.4, Requirement 9.10). A live `FocusInterval` or `PasteEvent` is built with exactly the fields those classes already require, including `task_expectation`, and a live `ServiceMatch` is built with exactly `task_ref` (null when unavailable), `service_id`, `observed_at`, `duration_ms`, `list_version`, `list_sha256` and `task_expectation` — the fields the format already has (Requirement 5.9). No `ended_at` field and no `provenance` field are added to these three classes: an end time is represented the same way the format already represents a measured instant and a measured duration (`observed_at` plus `duration_ms`), and provenance is carried one level up, on the envelope, not on the observation itself.

### Two new formats: Live_Event_Envelope and PracticeDemoTiming

#### LiveEventEnvelope (new, approved by the owner, format id `annotation-autopsy-watch-live-event-envelope`)

Requirement 1.2 and 9.9 need every stored event marked as coming from the owner's own live session, and Requirement 7.5/7.9 need a completeness flag for an interval or visit that ended without a reliable end event. Neither field belongs on `FocusInterval`/`ServiceMatch`/`PasteEvent` themselves, because `ConstructedObservations` and its `Observation` union are a fixed, already-used contract this stage must leave valid and unchanged (Requirement 9.10, 17.4).

```python
class LiveEventEnvelope(_Record):
    format_id: Literal["annotation-autopsy-watch-live-event-envelope"]
    format_version: Version
    envelope_ref: Ref
    session_ref: Ref
    provenance: Literal["own_live_session"]
    event_id: Code
    complete: bool
    last_confirmed_at: Timestamp | None
    observation: Observation
```

Field-by-field justification (Requirement 9.10, 9.13):

- `envelope_ref`: the stored record's own reference, derived the same HMAC way as every other `*_ref` (Requirement 9.4), so one envelope file has one identity independent of its contained observation's references.
- `session_ref`: which Live_Session this event belongs to (Requirement 1.2); never present on a constructed observation, which has no session.
- `provenance`: fixed to `"own_live_session"` — the only value this stage ever writes — so a Live_Event can never be confused with a constructed example or a simulated Stage 5 record (Requirement 1.1, 1.5). Unlike the earlier draft of this design, this field is not added to `FocusInterval`/`ServiceMatch`/`PasteEvent`; it is carried once, on the envelope, which is the only place a live event's provenance needs to be read.
- `event_id`: the Recorder_Extension's own identifier for this event (Requirement 8.12), used for idempotence; stored so a repeated delivery can be recognised without re-deriving it from the observation.
- `complete`: `true` for an interval or visit that ended with a reliable end event; `false` for an Incomplete_Interval (Requirement 4.8, 7.5, 7.9) or an incomplete service visit. For a `PasteEvent`, which is a single instant with no open/close pair, `complete` is always `true`.
- `last_confirmed_at`: present only when `complete` is `false`; the Last_Confirmed_Time taken from the Recorder_Extension's saved `chrome.storage.local` state (Requirement 7.5). `None` whenever `complete` is `true`. This is the field the Live_Session_Page reads to render "end not known, last confirmed at" (Requirement 12.18) — it is kept off the observation itself because `FocusInterval.end` and `ServiceMatch`'s start/duration pair already have a fixed, format-defined meaning (a confirmed end), and reusing that field for an unconfirmed value would make every reader of `FocusInterval.end` across the codebase re-check completeness before trusting it. A `model_validator` requires `last_confirmed_at is None if complete else last_confirmed_at is not None`, and when `complete` is `false`, the contained observation's own end-like field (`FocusInterval.end`, or `ServiceMatch.observed_at` plus `duration_ms`) is required to equal `last_confirmed_at` exactly — the envelope's flag and the observation's stored "end" never disagree.
- `observation`: the unchanged `Observation` union (`FocusInterval | ServiceMatch | PasteEvent`), built and validated exactly as `watch/observations.py` already builds one.

#### PracticeDemoTiming (new, format id `annotation-autopsy-watch-practice-demo-timing`)

Requirement 11.3/11.4 need the Practice_Task_Page's own start and submit time recorded, scoped to that page only (Requirement 11.6: "the extension does not capture start or submit times on other platforms"), and Requirement 11.5 forbids adding this timing to any `FocusInterval`, `ServiceMatch`, `PasteEvent` or `LiveEventEnvelope`.

```python
class PracticeDemoTiming(_Record):
    format_id: Literal["annotation-autopsy-watch-practice-demo-timing"]
    format_version: Version
    timing_ref: Ref
    task_ref: Ref
    started_at: Timestamp
    submitted_at: Timestamp | None
```

- `timing_ref`: the record's own HMAC-derived reference.
- `task_ref`: which practice task attempt this timing belongs to; matches the `task_ref` an associated `FocusInterval`/`ServiceMatch`/`PasteEvent` may carry, but the two are never the same record and a `PracticeDemoTiming` is never embedded in or merged with an envelope (Requirement 11.5, 18.18 cross-check).
- `started_at`: set when the Practice_Task_Page opens (Requirement 11.3).
- `submitted_at`: `None` until Submit is selected, then set once (Requirement 11.4); never rewritten after that.

It is not added as fields on `TaskSwitches` because `TaskSwitches` is keyed and reused per task configuration, while timing is a one-shot event per attempt; folding timing into `TaskSwitches` would make a configuration record mutate every time the owner submits, breaking the "keyed by task_ref" settings contract. `PracticeDemoTiming` is registered in `FORMATS` and stored in the Live_Store (never in `results/watch_report/`, consistent with Requirement 1.4).

#### Updated registry

```
FORMATS["annotation-autopsy-watch-live-event-envelope"] = LiveEventEnvelope
FORMATS["annotation-autopsy-watch-practice-demo-timing"] = PracticeDemoTiming
```

No entry already in `FORMATS` is removed, and no existing `format_id`, field or default changes meaning; `json_schemas()` grows by exactly two entries (Requirement 15.17).

### Session and transport models (new, live-only, not in `watch/formats.py`)

These carry no observation content and are not Stage 6/Watch_Formats; they live in `app/live/session.py` as plain dataclasses, validated by hand (they are infrastructure, not research data):

- `SessionCode`: `code: str` (>=8 chars, >=40 bits entropy via `secrets.token_urlsafe`), `created_at`, `expires_at` (created + 5 minutes), `used: bool`.
- `SessionToken`: `token: str` (`secrets.token_urlsafe(32)`), `session_ref`, `issued_at`, `lifetime_ends_at` (issued + 2 hours), `valid: bool`.
- `RegisteredServiceList`: `list_version`, `list_sha256`, received per Requirement 5.13, kept in memory for the Live_Session only (never written to the Live_Store — the list itself is already committed data; only its version/fingerprint pairing with a session is transient).

### Live_Store layout

Following `app/results/store.py`'s checks (`store_problems`) and exclusive-create pattern:

```
<Live_Store>/
├── sessions/<session_ref>.json             # LiveSessionIndex: session metadata, open/closed, mode state; rewritten only by read-modify-atomic-rename
├── events/<session_ref>/<envelope_ref>.json    # one LiveEventEnvelope per file, exclusive create, never rewritten
├── practice_timing/<task_ref>.json         # PracticeDemoTiming, exclusive create per attempt (new file per submit)
└── locks/<session_ref>.lock                 # one lock per open session, same shape as app/results/store.py locks
```

A `LiveSessionIndex` record (metadata only: `session_ref`, `started_at`, `stopped_at: Timestamp | None`, `own_session: Literal[True]`, which modes were on, and an event count) is the only record in this stage that is updated after creation (incrementing the event count or setting `stopped_at`); it is written with the same read-modify-atomic-rename discipline already used for manifest-style files, protected by the per-session lock. A per-event `LiveEventEnvelope` file under `events/` is created once with an exclusive create and never rewritten, so Requirement 8.16 ("the Live_Receiver SHALL NOT change or delete an existing Live_Store record, and SHALL create each new record with an exclusive create") holds for every event record; the `LiveSessionIndex` is explicitly the one aggregate index, not an event record, and its own update path only ever increments a count or sets `stopped_at` once from `None`.

The Live_Store path, salt source and extension origin are read the same way `results_config_from_env` reads `ResultsConfig`: from environment variables (`AA_LIVE_STORE`, `WATCH_REPORT_SALT`, `AA_LIVE_EXTENSION_ORIGIN`), never from a committed file, and `demo_config()` leaves `AppConfig.live` as `None` so the demonstration set-up shows the Live_Session_Page's pending state and the Practice_Task_Page continues to pass its journey tests untouched.

## Own-Session Evidence File, Operator Scripts, Review Export and Task Id (Requirements 19, 20, 11.12)

**Evidence file** (`app/live/evidence.py`, new). A JSON object with `scope` (only `own_session`), `session_label` (names the practice session it covers), and `modes`, an object with keys `focus_mode` and `ai_tool_mode`. Each mode entry holds an `activation` (an `ActivationRecord`) and a `release_evidence` (a `ReleaseEvidence`), both parsed with the unchanged Watch_Formats models, so `notice_version` and `release_evidence_ref` are the ones the activation needs. Unknown fields are refused.

**Validation.** The reader takes the path from `AA_LIVE_OWN_SESSION_EVIDENCE`, resolves it, and refuses a path inside the repository, a missing or unreadable file, bad JSON, a wrong scope, a parse failure and a mode entry whose mode does not match its key. It returns, per mode, the pair `(ActivationRecord, ReleaseEvidence)` or nothing. It never raises into the page and never echoes file content. The result is held in memory only and written nowhere, least of all the Live_Store.

**Plug-in point.** `build_activation_source(path)` returns a callable of the `ActivationSource` type in `routes_live.py`, and `scripts/run_app.py` sets it as `LiveRuntime.activation_source`. `_enable_modes` is unchanged: it still calls `SessionManager.enable_mode` per mode, which runs the unchanged Stage 6 `activation_problems` check. A mode with no valid entry yields `None`, so the existing `live.session.mode_refused` sentence shows. Each mode is looked up and enabled alone, so one mode never switches on the other.

**Why it cannot serve real workers.** `SessionManager.start` accepts only an Own_Session, the file's scope can only be `own_session`, and the source is consulted only for sessions the app opened as own sessions. No real-worker activation path exists in this stage, and `watch/formats.py` gate functions are not edited. The example file `docs/live_recorder_own_session_evidence.example.json` carries a top-level `example_only: true` marker that the strict model refuses, so loading it as evidence fails.

**Scripts.** `scripts/run_app.py` reads `AA_LIVE_STORE`, `AA_LIVE_EXTENSION_ORIGIN` and `AA_LIVE_OWN_SESSION_EVIDENCE`, builds the live config and keeps the release catalogue, so proposed wording stays pending. `scripts/approve_live_wording.py` is owner-only and modelled on `scripts/approve_results_wording.py`. It takes named `live.*` keys, or `--all-proposed` with `--except`, switches them from proposed to approved in `app/messages.py`, with an option to set named entries of `extension/live-recorder/text/strings.json` from "pending" to "approved". It prints the keys switched and changes nothing else. The agent never runs it.

**Review export.** `docs/live_recorder_wording_for_review.md` is a numbered table of key, text and where shown, built from `LIVE_ENTRIES` and `strings.json`. It changes no status.

**Task id placement.** The submitted view of the practice page carries the task id in a `data-task-id` attribute on an element that is present on that view. The content script reads the id from that element, so its focus messages carry the task id there too.

## Deletion of a recorded Live_Session (Requirement 18)

`live/store.py` adds one bounded deletion function, used only by the confirmed-deletion route:

1. The Live_Session_Page shows a delete control only for a session whose `LiveSessionIndex.stopped_at` is not `None` (Requirement 18.1). A request to delete an open session, including a direct request to the delete URL, is refused by the route and by `store.delete_session` itself, nothing is deleted, and the page shows a fixed sentence in plain words that tells the person to stop the session first (Requirement 18.7).
2. `GET /watch/live/<session_ref>/delete` shows the confirmation step: the session reference, its start time and its event count read from `LiveSessionIndex`, a fixed "this cannot be undone" sentence, and deletes nothing (Requirement 18.2). Cancelling returns to the Live_Session_Page with nothing deleted (Requirement 18.3).
3. `POST /watch/live/<session_ref>/delete`, guarded by the App's CSRF token (Requirement 18.4), calls `store.delete_session(session_ref)`, which:
   - resolves `events/<session_ref>/`, `sessions/<session_ref>.json`, `practice_timing/` entries whose `task_ref` belongs to this session, and `locks/<session_ref>.lock` to real filesystem paths under the Live_Store root, and refuses (raising, caught by the route) any resolved path that is not inside the Live_Store root or not inside this session's own subtree (Requirement 18.5) — the same resolve-then-contain check used nowhere else in this codebase at this granularity is added here specifically because deletion is the one operation in this stage that removes a file;
   - deletes only those paths; it opens, reads or writes no file under `results/`, no source file, no extension file and no other session's folder (Requirement 18.6);
   - if an error occurs after some files are removed but before all are, stops, leaves the session listed, and the route shows a fixed "deletion is incomplete" sentence that names no path, so the owner can retry (Requirement 18.8);
   - on full success, the `LiveSessionIndex` file itself is removed last (after its events and timing records), and the route shows a fixed "session was deleted" sentence listing no event (Requirement 18.9).
4. The Live_Receiver itself never deletes a file; only this confirmed, human-triggered route calls `delete_session` (Requirement 18.10, 10.5).

## Protocol and Security Boundary (Requirement 8)

1. **Start.** Owner clicks "start" on the App; `live/session.py` creates a `SessionCode`, shows it once with its expiry (Requirement 12.17), and records the modes that are on (Requirement 2.4).
2. **Exchange.** The owner enters the code in the popup. `POST /live/exchange {code}` with `Origin: <extension origin>`. On a valid, unused, unexpired code: issue a `SessionToken`, mark the code used, return the token and the current `Service_List` (Requirement 5.13). Otherwise: fixed refusal message, no detail (Requirement 8.5).
3. **List update.** `POST /live/list-update {list_version, list_sha256, entries_digest}` whenever the owner changes the list; the receiver records the `(list_version, list_sha256)` pair as registered for this session (Requirement 5.13/5.14). The full list content is not re-sent as event payload fields later — only its version and fingerprint are referenced per event, so a service match never carries a domain.
4. **Event.** `POST /live/event {event_id, kind, ...fields}` with the `Session_Token`, checked in this fixed order, each failure stopping before the next check and before the body is used for anything else:
   - path/method known (else 404) →
   - Origin header exactly equals the configured extension origin (else refuse, body not parsed further) →
   - body size <= 8192 bytes (else refuse) →
   - event rate for this session <= 120/minute, sliding window (else refuse) →
   - `Session_Token` valid, session open, within Session_Lifetime (else refuse) →
   - mode for this event kind is on for this session (else refuse, Requirement 2.7) →
   - `Event_Id` not yet seen this session → if seen, return the stored result unchanged, write nothing (Requirement 8.12) →
   - `live/translate.py` validates the payload (a payload containing `task_expectation` or any other unknown field is refused, Requirement 9.14), sets `task_expectation` itself from the Task_Switches, and builds the `LiveEventEnvelope` around the Watch_Formats record (Requirement 9.1-9.3, 9.7) →
   - for a `ServiceMatch`, `(list_version, list_sha256)` must be registered (Requirement 5.14) →
   - create the per-event envelope file and increment the `LiveSessionIndex` event count, both under the session lock.
5. **Stop.** Owner stops the session, or the Session_Lifetime elapses: `Session_Token` invalidated, open intervals/visits closed as incomplete server-side if the extension's own close-on-stop send (Requirement 7.11) did not already arrive, `stopped_at` set once.

The Live_Receiver sets no `Access-Control-Allow-Origin` header (Requirement 8.9); it is reachable only from the extension's own fetch call, which carries its own `Origin` header that the receiver checks, not from a web page (whose `fetch` to `127.0.0.1` would carry the page's origin and be refused). The Flask route layer binds only to `127.0.0.1` through the existing `run_app.py` host configuration (new `--live` flag analogous to the existing demo flags), never `0.0.0.0`.

## Icon PNG Generation (Requirement 3.15, 17.2)

A one-time, documented step, run manually by the owner, not part of the app or its runtime dependencies:

```
# docs/live_recorder_icons.md documents this exact command
python -c "import cairosvg; [cairosvg.svg2png(url='src/annotation_autopsy/app/web/static/ghost.svg', write_to=f'extension/live-recorder/icons/icon-{s}.png', output_width=s, output_height=s) for s in (16,32,48,128)]"
```

`cairosvg` is a one-time local tool, not added to `requirements.txt` (it never runs as part of the app, a script invoked by the app, or a test); the committed artifacts are the four PNG files, not the generator. `docs/live_recorder_icons.md` records the exact command and the source commit of `ghost.svg` used, so the step is reproducible without re-adding a dependency. If the owner prefers not to install `cairosvg`, the same doc names an equivalent one-time browser-based alternative (open the SVG, use a canvas-export tool) with the same four output sizes; either path produces the same four files, and a test (`tests/extension/test_icons.py`) only checks that the four files exist, are valid PNG, and are square at the required sizes — it does not re-derive them from the SVG.

## Extension-Side Behaviours Pytest Cannot Reach (Requirement 15.14) and Their Checklist Items

pytest exercises `live/translate.py`, `live/receiver.py`, `live/session.py` and `live/store.py` directly (plain Python, Flask test client, no browser). It exercises the extension's pure logic only through the Recorder_Model, and, when Node is installed, through the Node_Check, which runs the real `logic/recorder_logic.js` on the same Shared_Test_Vectors. pytest cannot run the Chrome-facing `.js` files (Service_Worker, popup, options, content script) in a real Chrome runtime. When Node is not installed, pytest does not check the real JavaScript module at all, only the Python model; checklist item 25 covers that gap. The behaviours below need a human running Chrome, each tied to an item of the Requirement 16 manual checklist (section 9):

| Requirement | Behaviour pytest cannot reach | Checklist item |
|---|---|---|
| 3.8, 3.9, 3.10 | Popup on/off switch and toolbar badge actually change in Chrome's UI | 3 |
| 3.11, 3.12 | First-run notice appears before any event, in a real Chrome install | 2 |
| 3.4, 3.5, 5.3, 5.4, 5.5 | The real Chrome permission prompt appears, names only the one requested domain, and a denial leaves the domain unobserved | 4, 5 |
| 3.6 | Removing a domain removes its granted permission in Chrome | 6 |
| 4.1, 4.2 | Real `document.visibilityState` and `window blur` events from Chrome's own window manager produce the expected signal | 8, 9 |
| 6.2 | A real OS-level paste into the answer box triggers the `paste` event and the measured lengths match, without the extension reading the clipboard | 10 |
| 5.7, 5.11 | Visiting a real listed or unlisted site in an actual tab produces or does not produce a service visit | 11, 12 |
| 7.3, 7.5, 7.8 | Stopping the Service_Worker from `chrome://extensions`, state surviving in `chrome.storage.local`, and recovery shown as "end not known, last confirmed at" | 13 |
| 8.7, 8.8 | A request from a real web page console (a real cross-origin fetch, not the test client) is refused | 14 |
| 3.13 | Switching recording off in the real popup stops every listener at once | 15 |
| 2.8 | A mode that is off shows its signal as disabled on the page | 16 |
| 8.13 | Stopping the session from the App invalidates the token in the real extension | 17 |
| 5.2 | Reloading the extension keeps the List_Version and List_Fingerprint | 18 |
| 3.2, 3.3 | The extension's permission list in Chrome shows one install-time host permission and no history, clipboard or cookie permission | 19 |
| 13.2 | No proposed wording appears in the extension pages | 20 |
| 11.3, 11.4, 11.6 | Practice start and submit times recorded for the practice task only | 21 |
| 18.2, 18.3 | Delete confirmation and cancel in the real page | 22 |
| 18.4, 18.9 | Confirmed deletion removes only that session | 23 |
| 18.7 | Deletion of an open session is refused with the fixed stop-first sentence | 24 |
| 16.10, 15.14 | The real Recorder_Logic_Module behaviours (paste lengths, interval cut-offs, exact matching, duplicate events, code expiry) in Chrome, needed when Node is absent | 25 |

## Manual Test Checklist (Requirement 16, 25 items)

Stored as `docs/live_recorder_manual_checklist.md`. Each row: item, steps, expected result in plain words. The list has exactly 25 items, the maximum.

1. Load the unpacked extension from `chrome://extensions` (Developer mode on). Expected: the extension appears with the ghost icon and no error banner.
2. Open the extension for the first time. Expected: the first-run notice lists each signal, what is stored and what is never stored; no event is recorded yet.
3. Toggle the popup on/off switch on and off. Expected: a badge with text and colour appears when on and disappears when off; no badge shows before the switch is used.
4. In settings, add a domain to the Service_List. Expected: a plain-word panel names that one domain before Chrome's own prompt appears, and the prompt names only that site, never all websites.
5. Deny that permission prompt. Expected: the domain is not added to the observed list and a fixed sentence says the site is not observed.
6. Remove a previously added domain. Expected: `chrome://extensions` "Site access" no longer lists that site.
7. Start a Live_Session in the App and enter the Session_Code in the popup within 5 minutes. Expected: the popup shows "connected"; entering the same code a second time is refused.
8. On the Practice_Task_Page, switch to another browser window so that the page stays visible, then switch back. Expected: a focus interval with reason `window_blur` appears, with no destination named.
9. On the Practice_Task_Page, switch to another tab, then switch back. Expected: a focus interval with reason `document_hidden` appears; no tab title, address or application name is shown.
10. Paste a short text into the practice answer box. Expected: the page shows "answer length changed by N characters" with the correct N; the pasted text never appears anywhere in the App.
11. With AI_Tool_Mode on, visit a site on the Service_List in a new tab, then return. Expected: one service visit appears, naming the service identifier only, not the address.
12. Visit a similar-looking site that is not an exact list match (a subdomain, a different suffix, an added prefix). Expected: no event, no count, nothing on the page.
13. From `chrome://extensions`, stop the service worker while an interval is open, then return to the practice tab. Expected: the interval appears as "end not known, last confirmed at <time>"; it is not dropped and no end time is invented.
14. From the console of an unrelated web page, attempt `fetch('http://127.0.0.1:<port>/live/event', ...)`. Expected: the request is refused and nothing appears on the page.
15. Switch recording off from the popup while a focus interval and a service visit are open. Expected: the badge disappears at once, no further event is recorded, and the open items close with the switch-off time as their end.
16. With one mode off at a time (Focus_Mode off, then AI_Tool_Mode off), repeat the matching action of item 8 or 11. Expected: nothing is recorded for the off mode, and the page shows that signal as disabled, not as "no events".
17. Stop the Live_Session from the App. Expected: any open interval closes and the extension's events are refused afterwards.
18. Edit the Service_List several times, then reload the extension. Expected: settings still show the current List_Version and List_Fingerprint.
19. Open the extension details in `chrome://extensions`. Expected: only the App address is granted at install; no history, clipboard or cookie permission and no all-sites access is listed.
20. Open the popup, settings and notice pages. Expected: no proposed (pending) wording appears; only approved text or the pending placeholder.
21. Submit the Practice_Task_Page form. Expected: practice start and submit times are recorded for that task only, and the page states that the extension does not capture them on other platforms.
22. On the Live_Session_Page, choose delete for a stopped session, then cancel. Expected: the confirmation names the session, start time and event count; cancelling deletes nothing.
23. Choose delete again and confirm. Expected: a fixed "session was deleted" sentence appears, that session lists no event, and an unrelated session still has its events.
24. Try to delete a session that is still open (directly through the delete URL). Expected: deletion is refused with the fixed sentence telling the person to stop the session first, and nothing is deleted.
25. Check the real Recorder_Logic_Module behaviours in Chrome, needed because pytest does not check the real JavaScript when Node is absent: (a) paste into the answer box with a longer, an equal and a shorter result, expecting changes that are positive, zero and negative; (b) stop the service worker with an open interval and expect the end to equal the last confirmed time; (c) a listed site, a subdomain and a different suffix, expecting a match only for the exact domain; (d) cause a retry after a refused confirmation, expecting one stored record; (e) enter a Session_Code after 5 minutes, expecting refusal.
## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Watch_Formats round trip inside the envelope

For any Live_Event payload that `live/translate.py` accepts, translating it into a `LiveEventEnvelope` wrapping a `FocusInterval`, `ServiceMatch` or `PasteEvent` record, serializing that envelope to JSON and parsing the JSON back through `watch.formats.validate_record` SHALL produce an envelope equal to the original, with its contained observation byte-for-byte equal to what an unmodified `FocusInterval`/`ServiceMatch`/`PasteEvent` validator would accept on its own.

**Validates: Requirements 9.11, 15.3, 15.17**

### Property 2: Reference derivation is deterministic and payload-sensitive

For any two Live_Event payloads translated with the same salt, the same event kind producing identical task/evidence/observation identifiers SHALL yield identical references, and changing the Event_Id SHALL yield a different observation reference, a different evidence reference and a different envelope reference.

**Validates: Requirements 9.4, 9.9**

### Property 3: Malformed payloads are always refused and never stored

For any otherwise-valid Live_Event payload of any kind, introducing exactly one of: an unknown field, a missing required field, a malformed timestamp, a negative duration, an end before its start, or a duration disagreeing with its start and end, SHALL cause `live/translate.py` to refuse the payload and SHALL leave the Live_Store unchanged.

**Validates: Requirements 9.2**

### Property 4: Paste lengths must be whole numbers of zero or more

For any paste payload whose `character_count_before` or `character_count_after` is negative, non-integral or non-numeric, the Live_Receiver SHALL refuse the event.

**Validates: Requirements 9.3**

### Property 5: Paste length change is exact and sign-preserving

For any two non-negative integer character counts before and after a paste, the `PasteEvent.computed_change` that the Live_Receiver stores SHALL equal `after - before` exactly, including when the change is negative or zero.

**Validates: Requirements 6.4, 6.6**

### Property 6: Service matching is exact-domain only

For any Service_List and any active-tab site string, the Recorder_Extension's match function SHALL report a match if and only if the site string equals a Service_List domain exactly (case-folded); a subdomain, a domain with a different suffix, or a domain with an added prefix of a listed entry SHALL never match.

**Validates: Requirements 5.7, 5.11, 15.4**

### Property 7: A service match naming an unregistered list version or fingerprint is refused

For any service match whose `(list_version, list_sha256)` pair was not registered for the current Live_Session through a prior list-update, the Live_Receiver SHALL refuse the event.

**Validates: Requirements 5.14**

### Property 8: Repeated Event_Id is idempotent

For any valid Live_Event payload submitted twice with the same Event_Id in the same Live_Session, the Live_Store SHALL contain exactly one envelope record for that Event_Id, and both responses SHALL be equal.

**Validates: Requirements 8.12**

### Property 9: Only an exact Origin match is accepted

For any Origin header value that does not exactly equal the configured extension origin (including a web-page origin, an empty value, a different extension ID, or a case- or scheme-varied form of the correct origin), the Live_Receiver SHALL refuse the request before reading its body.

**Validates: Requirements 8.7, 8.8**

### Property 10: Saved-state recovery retries until confirmed, then stops

For any interval or service visit saved to the simulated `chrome.storage.local` state and any sequence of confirmation outcomes from the Live_Receiver, the Recorder_Extension's recovery logic SHALL resend the same record with the same Event_Id on every retry, and SHALL remove it from the saved state if and only if a confirmation has succeeded, never before.

**Validates: Requirements 7.3, 7.7, 7.8**

### Property 11: An incomplete interval's stored end is always its Last_Confirmed_Time, never invented

For any saved interval or visit that is recovered without a reliable end event, the resulting `LiveEventEnvelope` SHALL have `complete == False`, `last_confirmed_at` equal to the saved Last_Confirmed_Time exactly, and the contained observation's own end-like field (`FocusInterval.end`, or `ServiceMatch.observed_at` plus `duration_ms`) SHALL equal that same Last_Confirmed_Time — never a value computed, estimated or guessed beyond it.

**Validates: Requirements 4.8, 4.9, 7.5, 7.6, 9.10**

### Property 12: Overlapping focus notifications merge to "both"; non-overlapping ones do not

For any two focus notifications for the same task, if their intervals overlap and one is `document_hidden` and the other is `window_blur`, the merged interval SHALL have reason `both` with start equal to the earlier start and end equal to the later end; if their intervals do not overlap, they SHALL remain two separate intervals.

**Validates: Requirements 4.3, 4.4**

### Property 13: Forbidden content never reaches a stored record

For any record kind and any planted secret string (standing in for a website name, address, page content, clipboard text, answer text or key content) placed where the schema has no field for it, the Live_Receiver SHALL either refuse the payload outright or the stored record's serialized JSON SHALL NOT contain that secret string.

**Validates: Requirements 10.1, 10.2, 15.6**

### Property 14: Highlighting follows Task_Expectation only

For any event and its computed Task_Expectation, the Live_Session_Page's rendering SHALL mark the event with the not-allowed highlight if and only if the Task_Expectation is `not_expected`, and the highlight SHALL always be identified by text, never by colour alone.

**Validates: Requirements 12.3, 12.4, 12.5**

### Property 15: Deletion removes exactly one session's files and nothing else

For any Live_Store populated with two or more sessions, deleting one stopped session through the confirmed route SHALL remove every file under that session's own paths (its envelopes, its `LiveSessionIndex` file and its `PracticeDemoTiming` files) and SHALL leave every file belonging to any other session, and every file outside the Live_Store, byte-for-byte unchanged; attempting to delete an open session SHALL remove nothing.

**Validates: Requirements 18.4, 18.5, 18.6, 18.7**

### Property 16: An extension-supplied Task_Expectation is always refused

For any otherwise-valid Live_Event payload of any kind, adding a `task_expectation` field with any value (valid or invalid) SHALL cause the Live_Receiver to refuse the payload and SHALL leave the Live_Store unchanged.

**Validates: Requirements 5.10, 6.3, 9.14**

### Property 17: The Live_Receiver sets Task_Expectation from the Task_Switches

For any valid Live_Event of any kind and any Task_Switches value (each switch true, false or unknown, or no Task_Switches at all), the stored record's `task_expectation` SHALL equal the Stage 6 mapping of those switches for that event kind, and SHALL be `unavailable` when no Task_Switches are available.

**Validates: Requirements 5.10, 9.7, 9.8**

### Property 18: Recorder_Model and real module agree on every shared vector

For any entry of the Shared_Test_Vectors (paste lengths, interval cut-offs, Service_List matching, duplicate events, Session_Code expiry), the Recorder_Model output SHALL equal the entry's expected output, and, when Node is installed, the real Recorder_Logic_Module output run by the Node_Check SHALL equal the same expected output. This property is checked by running every vector, not by generated inputs, and not by comparing function names.

**Validates: Requirements 3.17, 15.21, 15.22, 15.23, 15.24**

### Reflection on redundancy

The paste-change property (number 5) is a special case of the Stage 6 `PasteEvent._change` validator already proven at Stage 6; it is kept here, but narrowly, only to pin the Live_Receiver's own arithmetic from the before and after lengths the extension sends (Requirement 6.4) — it is not re-testing Stage 6's validator. Property 16 is related to Property 3 (unknown field refused) but is kept separate because it names the one field the extension must never send and the one the receiver must set; Property 17 is the positive side of the same rule. The malformed-payload property (number 3) and the paste-length-type property (number 4) could be merged (both are "malformed payload is refused"), but they are kept separate because they exercise different code paths — one is the generic field-shape gate in `live/translate.py` that applies to every kind, and the other is the paste-specific numeric-type gate — and merging them would hide which gate failed when a regression occurs. Property 11 (incomplete-interval end) and Property 10 (retry-until-confirmed) are both about recovery but target different things — one is about what value is stored, the other is about the retry/removal protocol — and are kept separate for the same reason. Property 15 (deletion scope) is new in this revision and has no overlap with any numbered property above: it is the only property that exercises filesystem-boundary containment rather than record content. No other pair of the properties above implies another: each targets a distinct function (translation, reference derivation, origin check, idempotence, recovery value, recovery protocol, matching, list-registration check, merge, rendering, deletion) with its own input space.

Additional checks for Requirements 19 and 20 (examples, not numbered properties): a valid evidence file allows each mode separately and leaves the other off; a missing, invalid, in-repository or example file refuses; the file is never accepted for real-worker activation; the approval script changes only the named keys, tested on temporary copies; every proposed key appears in the review export.

## Error Handling

- Every refusal from `live/receiver.py` returns a fixed message that names the failed check only (e.g. "mode is off for this signal", "event rate exceeded") and never echoes a submitted value, following `watch/formats.py::plain_issues`/`FormatError` and the app-results design's "errors never echo source text" rule (section 5 there).
- A translation failure (Property 3, Property 4) raises a `TranslationError` (new, mirrors `ObservationError` in `watch/observations.py`) caught at the receiver boundary and turned into the fixed refusal response; nothing partial is written.
- A Live_Store check failure (`store_problems` analogue) makes the whole Live_Session unusable and the Live_Session_Page shows the fixed Source_Error_State sentence naming the failed check, exactly as `app/results/sources.py` does for Stage 11 pages.
- A lock that cannot be acquired within the wait window refuses the write with a fixed "try again" message; a stale lock (no live process on the same host, older than twice the hard limit) is taken over by the same atomic-rename method as `app/results/store.py`.
- If no HMAC salt of at least 32 characters is configured, the Live_Receiver refuses to start a Live_Session at all (Requirement 9.6), shown on the App as a fixed configuration-pending sentence, not a stack trace.
- A permission denial or non-grant for an added Service_List domain is not an error shown as a stack trace: the settings page shows the fixed "this site is not observed" sentence and the domain is simply left out of the observed list (Requirement 5.4).
- A deletion that fails partway stops immediately, leaves the session listed, and shows the fixed "deletion is incomplete" sentence naming no path (Requirement 18.8); a deletion path that resolves outside the Live_Store or outside the target session's own subtree is refused before anything is deleted (Requirement 18.5).

## Testing Strategy

- **Dual approach.** Unit/example tests cover the Session_Code state machine, the Origin check's fixed example set, format round-trips for the two new formats, store boundary checks, deletion boundary checks (Requirement 18), and full page journeys through the Flask test client (pending, loaded, error states, as in `tests/app/results/test_results_journeys.py`). Property tests (Hypothesis, ≥100 examples each) cover Properties 1 to 17 above (Property 18 is run as a vector test, below), each as one test tagged `Feature: live-activity-recorder, Property N: <text>`.
- **Boundary/static scans.** Import boundary scan for `app/live` (no engine/pattern/provider imports); extension manifest and source scan for forbidden permissions and clipboard calls (Requirement 15.12); a scan of every stored Live_Store fixture, log and extension-storage fixture for planted secrets (Property 13 generalised into a fixture sweep, matching Requirement 15.6).
- **Network boundary.** All Live_Receiver tests go through the Flask test client; a dedicated test patches `socket.socket.connect`/`create_connection` the way `tests/app/test_journey.py` does, to show that handling an event opens no outbound connection.
- **New-field coverage (Requirement 9.13, 15.17).** Every field of `LiveEventEnvelope` and `PracticeDemoTiming` is covered by: a presence test (missing the field is refused), a type test, an unknown-field-refusal test (`extra="forbid"` holds), and the round-trip property (Property 1). A separate test loads `watch/formats.py::json_schemas()` before and after this stage's changes and asserts the seventeen pre-existing schemas are byte-for-byte unchanged, and that only the two new schemas were added.
- **Off-switch coverage (Requirement 3.13, 15.19).** The off-switch logic lives in the Recorder_Logic_Module as a DOM-free dispatch table; a vector group and a Recorder_Model test assert that the "stop recording" action clears every registered listener key in one call, and a Flask-side test asserts the Live_Receiver refuses an event submitted after the session is stopped.
- **Deletion coverage (Requirement 18, 15.20).** A test plants files for two sessions, deletes one through `store.delete_session`, and asserts every file of the deleted session is gone, every file of the other session and every file outside the Live_Store (including a file placed just outside the session's own subtree, to catch a prefix-matching bug) is untouched, and that deleting an open session removes nothing.
- **Extension logic: Recorder_Model, Shared_Test_Vectors and Node_Check (Requirements 15.21 to 15.24).** The pure logic is one small JavaScript module (`logic/recorder_logic.js`) with all Chrome calls kept outside it. Its Python model is `tests/support/recorder_model.py`. One JSON file, `tests/support/recorder_vectors.json`, holds inputs and expected outputs in five groups: paste lengths, interval cut-offs (including recovery with end equal to the Last_Confirmed_Time), Service_List matching (including subdomain, different suffix and added prefix near-matches), duplicate events (the same Event_Id twice gives one record) and Session_Code expiry (valid, expired, used, unknown). `tests/extension/test_recorder_model.py` runs the model on every vector. `extension/live-recorder/tools/node_check.mjs` runs every vector against the real module, and `tests/extension/test_node_check.py` runs that script and is skipped, with a stated reason, when Node is not installed. No function-name comparison is used anywhere.
- **What is and is not checked without Node.** Node is an optional developer tool, not a Python dependency, and appears in no requirements file. Without Node, pytest does not check the real JavaScript; it checks only the Python model, so a difference between the model and the module goes unseen by pytest. The manual checklist, item 25, covers that gap in Chrome. With Node installed, the Node_Check covers the pure logic; the Chrome-facing files still need the manual checklist.
- **Task_Expectation tests (Requirements 15.11, 9.14).** Properties 16 and 17, plus example tests for each event kind with true, false, unknown and missing Task_Switches.
- **Manual.** The 25-item Chrome checklist (section 9) covers the behaviours pytest cannot reach (section 8), cross-referenced in the table of section 8.
- **Not property-tested, and why:** extension popup/notice/settings page rendering and the manifest/permission-prompt behaviour are either static configuration (manifest shape, checked by a static scan) or require a real browser UI (checklist items 2-6, 13, 14, 19-24) — no "for all inputs" statement applies to a one-time permission prompt, a fixed notice page or a UI confirmation dialog, so these stay as the manual checklist plus a small set of static/example assertions.

## Pending items for owner approval

- **Structure lines** (not applied to `.kiro/steering/structure.md`): `extension/live-recorder/` (Recorder_Extension source and `text/strings.json`), `src/annotation_autopsy/app/live/` (`config.py`, `session.py`, `translate.py`, `receiver.py`, `store.py`, `practice.py`), `app/web/routes_live.py`, `app/web/templates/live_practice.html`, `live_session.html` and `live_delete_confirm.html`, `tests/app/live/`, `tests/extension/` (made-up data only), `tests/support/recorder_model.py` (the Recorder_Model), `tests/support/recorder_vectors.json` (the Shared_Test_Vectors), `extension/live-recorder/logic/recorder_logic.js` (the Recorder_Logic_Module), `extension/live-recorder/tools/node_check.mjs` (the Node_Check), `data/processed/live_sessions/` (Live_Store default location, gitignored), `docs/live_recorder_icons.md`, `docs/live_recorder_manual_checklist.md`. These lines are still pending owner approval; no structure file is edited by this design.
- **Numeric limits confirmed by the owner:** Session_Code valid 5 minutes, Session_Lifetime 2 hours, request body limit 8 KB, 120 events/minute per session, 30-second minimum timing-state save interval; the stale-lock threshold (proposed 60 seconds, twice the save interval, mirroring the app-results Protected_Store convention) remains open for confirmation.
- **Wording approval:** every new fixed string in `app/messages.py`'s results catalogue addition and in the extension's `text/strings.json` starts at `status: pending` and renders as the Pending_State until the owner approves it, per Requirement 13.2.
- **Stage number:** Stage 13, after Stage 12 (Submission) in the product stage list's current numbering; the requirements leave the stage's exact position in the project-stage sequence for the owner to confirm against the steering document.
