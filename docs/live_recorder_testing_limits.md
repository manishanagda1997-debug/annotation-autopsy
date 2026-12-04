# Live recorder testing limits

Node is not installed, the real Recorder_Logic_Module was not run, and only the Python model was checked.

This page states what the tests of the live activity recorder check and what they leave unchecked.

## What pytest checks

- pytest checks the Python model (`tests/support/recorder_model.py`) on every entry of the shared test vectors (`tests/support/recorder_vectors.json`).
- The vectors cover paste lengths, interval cut-offs, Service_List matching, duplicate events and Session_Code expiry.

## What the Node script checks

- The Node script (`extension/live-recorder/tools/node_check.mjs`) runs the same vectors against the real JavaScript logic module (`logic/recorder_logic.js`).
- It runs only when Node is installed. The pytest test that calls it is skipped otherwise, with a reason that says so.
- No test compares function names between the model and the module. The only link between them is that both must give the expected output of the same vectors.

## When Node is not installed

- pytest does not check the real JavaScript. It checks only the Python model.
- A difference between the model and the module goes unseen by pytest.
- Item 25 of the manual checklist covers this gap by running the same behaviours in Chrome.

## What only the manual checklist covers

The Chrome-facing code is never run by pytest or by the Node script. This code is the service worker, the content script, the popup and the settings page. It needs the manual checklist whether or not Node is installed.

## Node is optional

- Node is an optional developer tool.
- Node is not a Python dependency. It is not listed in `requirements.txt`.
- Node is not needed to load the extension, run the app or run any test except the Node test.
