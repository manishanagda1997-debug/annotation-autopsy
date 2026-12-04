# Live recorder: manual Chrome checklist

This checklist covers what pytest cannot reach: the real extension running in Chrome and the live pages of the app. It has 25 items. Each item gives the steps, the expected result in plain words, and the behaviour of the design table ("Extension-Side Behaviours Pytest Cannot Reach") that it covers.

Only the owner's own browser session is tested. No other person is observed.

## Setup (not one of the 25 items)

### What is needed

- Chrome 110 or later.
- The project virtual environment (`.venv`) with the app's requirements installed.
- A private folder for the live store, outside the project folder. The app refuses a folder inside the repository. Create the folder before starting the app.

### Load the extension first

The app needs the extension id, so load the extension before starting the app. Item 1 describes the loading. The id (32 letters, a to p) appears on the extension card at `chrome://extensions`. The origin is `chrome-extension://` followed by that id.

### Environment variables

Set these in the terminal that starts the app. Do not put them in a file inside the project.

| Variable | Meaning |
|---|---|
| `WATCH_REPORT_SALT` | A salt of at least 32 characters. Without it the live pages show that recording cannot start. |
| `AA_LIVE_STORE` | The private folder for recorded sessions. |
| `AA_LIVE_EXTENSION_ORIGIN` | The extension origin, for example `chrome-extension://abcdefghijklmnopabcdefghijklmnop`. The app accepts events only from this origin. |

PowerShell example:

```
$env:WATCH_REPORT_SALT = "<at least 32 random characters>"
$env:AA_LIVE_STORE = "C:\Users\<name>\aa-live-store"
$env:AA_LIVE_EXTENSION_ORIGIN = "chrome-extension://<extension id>"
```

### Start the app

The extension talks only to `http://127.0.0.1:5000`, so the app must run on the default port 5000.

`python scripts/run_app.py` starts the app on port 5000. In the present code, that script does not read `AA_LIVE_STORE` or `AA_LIVE_EXTENSION_ORIGIN`. The app then shows the pending sentence "live recording is not set up on this computer yet" on the live pages. Two further facts apply:

- All live wording is proposed and not yet approved. The normal app catalogue refuses to show it and shows the pending state instead.
- To see the proposed wording during this test, start the app with this one-line command from the project folder. It uses the development wording catalogue and reads the three variables:

```
python -c "import sys; sys.path[:0]=['scripts','src']; import dataclasses, run_app; from annotation_autopsy.app.live.config import live_config_from_env; from annotation_autopsy.app.messages import DEV_LIVE_CATALOGUE; from annotation_autopsy.app.web import create_app; c = dataclasses.replace(run_app.build_config(False), live=live_config_from_env(run_app.REPO_ROOT), live_catalogue=DEV_LIVE_CATALOGUE); create_app(c).run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)"
```

The live pages are then at:

- Practice task: `http://127.0.0.1:5000/live/practice`
- Recording session page: `http://127.0.0.1:5000/watch/live`

### Wording in the extension

Every text in the extension is proposed wording and not yet approved. The popup, settings and notice pages show "This wording is not yet available." in place of each text. The controls are found by position. In the popup, from the top, they are: the recording switch, the Focus mode switch, the AI-tool mode switch, the session code box with its button, the notice link and the settings link. In this checklist, a control is named by its proposed wording in quotation marks, for example "Recording". Once the owner approves the wording, the real text appears.

### Known limit: modes cannot be switched on in the app yet

The app switches a mode on for a session only when it receives release evidence for that mode from an own-session evidence source. In the code, `LiveRuntime.activation_source` is `None`, and nothing in the project sets it. This is still true. The effect is:

- On the recording session page, the person can tick "Focus mode" and "AI tool mode" when starting a session. The app then shows the sentence "{mode} stays off: the release check for this mode is not met." for each ticked mode.
- Every signal on the session page shows "Disabled: this signal was not recorded."
- The app refuses every event that the extension sends, because no mode is on. The extension keeps the record and retries it, so the popup count "Records waiting to be sent" rises and does not fall back to 0. No event row appears on the session page.

Starting and stopping a session, the session code exchange, the practice task, the timing record and deletion all work without a source.

Items that expect an event row on the session page therefore give two results. "With an evidence source" is the full result. "Without an evidence source" is what the person sees today. Judge the extension side by the popup count, which rises by one for each recorded event.

### Before item 22

Create two sessions and stop both, so that deletion has one session to remove and one to keep. Start a session on the recording session page, tick the box that confirms it is the person's own session, press the start button, then press the stop button. Repeat once.

## The 25 items

### Item 1: Load the unpacked extension

Steps: Open `chrome://extensions`. Switch on Developer mode. Choose Load unpacked and select the folder `extension/live-recorder`.

Expected: The extension "Live Activity Recorder" appears with the ghost icon and no error banner. The card shows an id of 32 letters.

Covers: loading the unpacked extension (Requirement 16.2).

### Item 2: First-run notice

Steps: Right after loading, look for the new tab that the extension opens. Read the page. Then open the popup from the toolbar and look at the recording switch.

Expected: The notice page lists what is recorded (hidden page or lost focus, change in answer length, a listed site open in the active tab), what is never stored (clipboard contents, typed text, keys, page contents, screenshots, web addresses, page titles, browsing history) and when recording starts and stops. It states that acknowledging is not consent. The recording switch in the popup is greyed out and the popup says that the notice must be acknowledged first. No event is recorded. Press the acknowledge button. The page shows "Acknowledged at" with a time, and the popup recording switch can now be used. The notice can be opened again from the popup link.

Covers: first-run notice before any event (table: 3.11, 3.12).

### Item 3: Recording switch and badge

Steps: Open the popup. Check the toolbar icon before touching anything. Turn the Recording switch on, then off, then on again.

Expected: Before the first use, the icon shows no badge. With the switch on, a red badge with the letters "REC" shows on the icon. With the switch off, the badge disappears. The popup shows whether recording is on or off. Both modes ("Focus mode" and "AI-tool mode") are off until switched on. Turning a mode on for the first time opens a short panel with that mode's notice; the mode turns on only after the "I have read this mode notice" button is pressed, and the other mode does not change.

Covers: popup switch and toolbar badge (table: 3.8, 3.9, 3.10).

### Item 4: Add a site and Chrome's permission prompt

Steps: In the popup, open Settings. Type the domain `example.org` in the box "Site to add (domain only)" and press "Add site".

Expected: A panel names `example.org` and explains that the extension asks Chrome for access to that one site only, and never for all websites. No Chrome prompt has appeared yet. Press the button to ask Chrome for access. Chrome's own prompt names only `example.org`. It never asks for all sites. Allow it. The site appears under the listed sites with a "Disclosure recorded at" time, and the page says that the site was added.

Covers: permission explanation and Chrome prompt for one site (table: 3.4, 3.5, 5.3, 5.4, 5.5).

### Item 5: Deny the permission

Steps: In settings, add `example.com`. When Chrome asks, choose Block (do not allow).

Expected: The domain is not added to the listed sites. The page says that access was not granted, so the site is not observed. A visit to `example.com` creates no event.

Covers: result of a denied permission (table: 3.4, 3.5, 5.3, 5.4, 5.5).

### Item 6: Remove a site

Steps: Add `example.net` and allow it. Then press "Remove" next to `example.net`. Open the extension details at `chrome://extensions` and look at Site access.

Expected: The site leaves the list and the page says that its access was withdrawn. Chrome's Site access for the extension no longer lists `example.net`.

Covers: removing a domain removes its permission (table: 3.6).

### Item 7: Session code exchange

Steps: Open `http://127.0.0.1:5000/watch/live`. Tick the box that confirms an own session. Press the start button. A session code appears once, with its expiry time. Within 5 minutes, type the code in the popup box "Session code" and press its button. Then type the same code a second time.

Expected: The popup says the code was accepted and that it is connected to the app. The second use of the same code is refused with a sentence that the app did not accept the code. The session page says that a session is open.

Covers: session code exchange; the table has no separate row, and item 25(e) repeats the expiry check.

### Item 8: Lost window focus

Steps: Open the practice page at `http://127.0.0.1:5000/live/practice`. In the popup, turn Recording on and turn "Focus mode" on (acknowledge its notice if asked). Place another application window beside the Chrome window, not over it, so that the practice page stays visible. Click into the other window for a few seconds, then click back on the practice page.

Expected, with an evidence source: The session page shows one event, "The window lost focus while the task page remained visible.", with a start and an end time. No destination, title or application name is shown.

Expected, without an evidence source: The popup count "Records waiting to be sent" rises by one. The session page shows no event row.

Covers: real window focus events (table: 4.1, 4.2).

### Item 9: Hidden task page

Steps: With the setup of item 8, switch to another Chrome tab for a few seconds, then switch back to the practice tab.

Expected, with an evidence source: The session page shows an event "The task page was hidden." with start and end times. If the window also lost focus at the same time, the page shows the single sentence "The task page was hidden and the window lost focus." No tab title, address or application name is shown.

Expected, without an evidence source: The popup count rises by one. The session page shows no event row.

Covers: real page visibility events (table: 4.1, 4.2).

### Item 10: Paste into the answer box

Steps: On the practice page, type "abc" into the box "Your answer". Copy a longer text of about 30 characters from another place and paste it at the end of the box.

Expected, with an evidence source: The session page shows "The answer length changed by N characters (from 3 to 3+N)", where N is the length of the pasted text. The pasted text itself does not appear anywhere in the app. The page makes no claim about a "pasted" count.

Expected, without an evidence source: The popup count rises by one. The session page shows no event row. The pasted text appears nowhere.

Covers: real paste event and measured lengths, with no clipboard read (table: 6.2).

### Item 11: Visit a listed site

Steps: With `example.org` in the list (item 4), turn Recording on and "AI-tool mode" on. Keep the practice tab open. Open `https://example.org` in a new tab and keep it in front for a few seconds. Then return to the practice tab.

Expected, with an evidence source: The session page shows one event, "The active tab matched the listed AI service" with the service name of the list entry. It shows no web address and no page title.

Expected, without an evidence source: The popup count rises by one (two if "Focus mode" is on, because the practice tab was hidden). The session page shows no event row.

Covers: a visit to a real listed site (table: 5.7, 5.11).

### Item 12: Site that is not an exact match

Steps: With only `example.org` listed, open `https://www.example.org` (a subdomain), `https://example.com` (a different suffix) and `https://notexample.org` (an added prefix). Keep each in front for a few seconds, then return to the practice tab. Note the popup count before and after.

Expected: No service event is created for any of the three sites. The popup count does not rise because of them. Nothing appears on the session page for them. Only the exact domain `example.org` matches.

Covers: a site that is not listed creates no event (table: 5.7, 5.11).

### Item 13: Stop the service worker and recover

Steps: Open the practice page with Recording and "Focus mode" on. Switch to another tab so that a hidden-page interval is open. Wait at least 30 seconds. Go to `chrome://extensions`, press the "service worker" link on the extension card, and in the developer tools that open, go to Application, then Service workers, and press Stop. Return to the practice tab.

Expected, with an evidence source: The session page shows the interval with the end text "end not known, last confirmed at" and a time. That time is at or before the moment the worker was stopped. The interval is not dropped and no end time is invented. Recording is still on and the badge is still shown.

Expected, without an evidence source: The popup count rises, because the cut-off interval is kept and sent again. The session page shows no event row.

Covers: stopping the service worker, state kept in `chrome.storage.local`, and recovery (table: 7.3, 7.5, 7.8).

### Item 14: Request from a web page console

Steps: Open `https://example.org` in a tab. Open its console (F12, Console). Run: `fetch('http://127.0.0.1:5000/live/event', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'})`. Then look at the session page.

Expected: The request is refused. The console shows a cross-origin error or a refused answer, and the app answers no event. Nothing is stored and nothing new appears on the session page.

Covers: a real cross-origin request is refused (table: 8.7, 8.8).

### Item 15: Switch recording off while items are open

Steps: Turn Recording and both modes on. Keep the practice tab open and the listed site `example.org` in front, so that a hidden-page interval and a service visit are both open. Wait at least 30 seconds. Open the popup and turn Recording off. Then switch between tabs and windows for a short time.

Expected: The badge disappears at once. No further event is recorded: the popup count does not rise after the switch-off. The two open items close at the switch-off time.

Expected, with an evidence source: The session page shows the two items, each ending at the switch-off time.

Covers: one switch stops every listener (table: 3.13).

### Item 16: One mode off at a time

Steps: Turn Recording on. Turn "Focus mode" off and "AI-tool mode" on. Repeat the action of item 8 (lose window focus). Then turn "Focus mode" on and "AI-tool mode" off and repeat the action of item 11 (visit the listed site).

Expected: Nothing is recorded for the mode that is off: the popup count does not rise for that action. On the session page, a signal whose mode was not on for the session shows "Disabled: this signal was not recorded." It does not show "Enabled: no events were observed."

Without an evidence source, every signal shows as disabled, because no mode can be switched on in the app.

Covers: a mode that is off shows its signal as disabled (table: 2.8).

### Item 17: Stop the session in the app

Steps: With a session open and connected, open `http://127.0.0.1:5000/watch/live` and press the stop button. Then lose window focus on the practice page for a few seconds.

Expected: The app says that the session was stopped and that its token no longer works. Any interval still open is closed. The app refuses later events from the extension. The popup, when opened again, says that it is not connected and asks for a session code.

Covers: stopping the session invalidates the token (table: 8.13).

### Item 18: List version and fingerprint survive a reload

Steps: In settings, add a site and remove it, so that the list changes several times. Note the "List version" and "List fingerprint". Go to `chrome://extensions` and press the reload icon on the extension card. Open settings again.

Expected: The page shows the same list version and fingerprint as before the reload. Each change to the list gave a new version.

Covers: list version and fingerprint kept across a reload (table: 5.2).

### Item 19: Permission list in Chrome

Steps: Open the extension details at `chrome://extensions`. Read the permissions and the Site access section. Remove any listed site first (item 6), so that only install-time access remains.

Expected: Only the app address `http://127.0.0.1:5000` is granted at install. The extension holds no permission for history, clipboard or cookies. No "on all sites" access is listed.

Covers: one install-time host permission and no history, clipboard or cookie permission (table: 3.2, 3.3).

### Item 20: No proposed wording on the extension pages

Steps: Open the popup, the settings page and the notice page.

Expected: Each text shows only approved wording or the placeholder "This wording is not yet available.". No proposed sentence appears. Until the owner approves the wording, every text shows the placeholder. The app pages show the same rule: with the normal app catalogue they show the pending state, never the proposed text.

Covers: no proposed wording appears (table: 13.2).

### Item 21: Practice timing

Steps: Open a new practice attempt at `http://127.0.0.1:5000/live/practice`. Type an answer and press "Submit". Then open another website and look for any timing record.

Expected: The page says that the submit time of this practice task was recorded and that no answer text was stored. It states that practice timing belongs to this practice task only and that the extension does not capture start or submit times on other platforms. The extension records no start or submit time on any other website.

Covers: practice start and submit times for the practice task only (table: 11.3, 11.4, 11.6).

### Item 22: Delete a stopped session, then cancel

Steps: Open `http://127.0.0.1:5000/watch/live`. Open one of the two stopped sessions. Press "Delete this session". On the confirmation page, read it, then press "Cancel and keep the session".

Expected: The session page shows no delete control for a session that is still open, and shows it for a stopped session. The confirmation names the session reference, the start time and the event count, and states that deletion cannot be undone. Cancelling deletes nothing. The session is still listed with the same event count.

Covers: delete confirmation and cancel (table: 18.2, 18.3).

### Item 23: Delete a stopped session, then confirm

Steps: Open the same stopped session, press "Delete this session" and then "Delete this session now".

Expected: The page says "The session was deleted." The deleted session is no longer in the list and its events cannot be opened. The other stopped session is still listed and still shows its events.

Covers: confirmed deletion removes only that session (table: 18.4, 18.9).

### Item 24: Delete an open session

Steps: Start a new session and leave it open. On the session list, find the open session and copy the address of its link. The address ends with a 64-character reference. Build the delete address `http://127.0.0.1:5000/watch/live/<reference>/delete` and open it directly in the browser.

Expected: The page shows the fixed sentence "This session is still open. Stop the session first, then delete it." Nothing is deleted: the session is still open and listed with its events. The session's own page offers no delete control while the session is open.

Covers: deletion of an open session is refused, including a direct request to the delete address (table: 18.7).

### Item 25: Recorder_Logic_Module behaviours in Chrome

This item is needed when Node is not installed, because pytest then checks only the Python model and not the real JavaScript. See `docs/live_recorder_testing_limits.md` for the plain statement of that limit. Run each part with Recording and the needed mode on.

- (a) Paste lengths. In the practice answer box, paste a text that makes the answer longer, then select a few characters and paste a text of the same length, then select more characters and paste a shorter text. Expected: the three changes are positive, zero and negative. With an evidence source, the session page shows "changed by" with a positive number, 0 and a negative number. Without one, the popup count rises by three.
- (b) Interval cut-off. Open a hidden-page interval, wait at least 30 seconds, then stop the service worker as in item 13. Expected: the end of the interval equals the last confirmed time shown as "end not known, last confirmed at". It is never later than the moment of the stop.
- (c) Exact site matching. Visit `https://example.org` (listed), `https://www.example.org` (subdomain) and `https://example.com` (different suffix). Expected: only the exact domain `example.org` creates a service event.
- (d) Retry after a refused confirmation. In the service worker's developer tools (item 13), open the Network tab and tick Offline. Paste into the answer box once. Untick Offline and wait about 20 seconds. Expected: the extension sends the same record again. With an evidence source, the session page shows one stored record for that paste, not two. Without one, the popup count shows 1 and stays at 1.
- (e) Session code after 5 minutes. Start a session, wait more than 5 minutes, then enter the code in the popup. Expected: the code is refused with the sentence that the app did not accept it.

Covers: the real paste length, interval cut-off, exact matching, duplicate event and code expiry behaviours (table: 16.10, 15.14).
