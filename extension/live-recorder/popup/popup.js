// Popup of the Live Activity Recorder: recording switch, the two mode switches, session code entry.
//
// The popup only sends messages to the service worker and reads storage. It records nothing itself.
// Each mode has its own notice and its own acknowledgement time. The acknowledgement is evidence that the notice
// was received, not consent. Turning one mode on never sends a value for the other mode.

import { applyText, isoNow, loadText } from "../ui/page_support.js";

const MODES = {
  focus_mode: {
    checkbox: "mode-focus",
    state: "mode-focus-state",
    ackKey: "focus_mode_notice_ack_at",
    label: "popup.mode_focus_label",
    notice: "notice.mode_focus_text",
  },
  ai_tool_mode: {
    checkbox: "mode-ai-tool",
    state: "mode-ai-tool-state",
    ackKey: "ai_tool_mode_notice_ack_at",
    label: "popup.mode_ai_tool_label",
    notice: "notice.mode_ai_tool_text",
  },
};

const byId = (id) => document.getElementById(id);
let text = null;
let panelMode = null;

function send(message) {
  return chrome.runtime.sendMessage(message);
}

function say(key) {
  byId("message").textContent = key === null ? "" : text(key);
}

async function refresh() {
  const status = await send({ type: "get_status" });
  if (!status || status.ok !== true) {
    say("popup.status_failed");
    return;
  }
  const stored = await chrome.storage.local.get({ notice_ack_at: null });
  const acknowledged = Boolean(stored.notice_ack_at);

  const recording = byId("recording");
  recording.checked = status.recording === true;
  recording.disabled = !acknowledged && !recording.checked;
  byId("recording-state").textContent = text(recording.checked ? "popup.state_on" : "popup.state_off");
  byId("notice-needed").hidden = acknowledged;

  for (const [name, mode] of Object.entries(MODES)) {
    const on = status.modes && status.modes[name] === true;
    byId(mode.checkbox).checked = on;
    byId(mode.state).textContent = text(on ? "popup.mode_state_on" : "popup.mode_state_off");
  }

  byId("connection").textContent = text(status.connected ? "popup.connected" : "popup.not_connected");
  byId("unconfirmed").textContent = `${text("popup.unconfirmed")}: ${status.unconfirmed}`;
}

async function onRecordingChange() {
  const on = byId("recording").checked;
  const result = await send({ type: "set_recording", on });
  if (!result || result.ok !== true) {
    say(result && result.reason === "needs_notice" ? "popup.needs_notice" : "popup.recording_failed");
  } else {
    say(null);
  }
  await refresh();
}

function showPanel(name) {
  const mode = MODES[name];
  panelMode = name;
  byId("mode-panel-title").textContent = text(mode.label);
  byId("mode-panel-text").textContent = text(mode.notice);
  byId("mode-panel").hidden = false;
  byId("mode-ack").focus();
}

function hidePanel() {
  panelMode = null;
  byId("mode-panel").hidden = true;
}

async function onModeChange(name) {
  const mode = MODES[name];
  const on = byId(mode.checkbox).checked;
  say(null);
  if (!on) {
    hidePanel();
    await send({ type: "set_modes", [name]: false });
    await refresh();
    return;
  }
  const stored = await chrome.storage.local.get({ [mode.ackKey]: null });
  if (!stored[mode.ackKey]) {
    byId(mode.checkbox).checked = false; // stays off until the notice is acknowledged
    showPanel(name);
    return;
  }
  await send({ type: "set_modes", [name]: true });
  await refresh();
}

async function onAcknowledge() {
  const name = panelMode;
  if (name === null) {
    return;
  }
  await chrome.storage.local.set({ [MODES[name].ackKey]: isoNow() });
  hidePanel();
  await send({ type: "set_modes", [name]: true });
  await refresh();
  byId(MODES[name].checkbox).focus();
}

async function onCodeSubmit(event) {
  event.preventDefault();
  const field = byId("code");
  const code = field.value.trim();
  field.value = "";
  if (code === "") {
    return;
  }
  const result = await send({ type: "exchange", code });
  say(result && result.ok === true ? "popup.code_accepted" : "popup.code_failed");
  await refresh();
}

async function start() {
  text = await loadText();
  document.title = text("popup.title");
  applyText(document, text);
  byId("recording").addEventListener("change", () => void onRecordingChange());
  for (const name of Object.keys(MODES)) {
    byId(MODES[name].checkbox).addEventListener("change", () => void onModeChange(name));
  }
  byId("mode-ack").addEventListener("click", () => void onAcknowledge());
  byId("mode-cancel").addEventListener("click", () => {
    const name = panelMode;
    hidePanel();
    if (name !== null) {
      byId(MODES[name].checkbox).focus();
    }
  });
  byId("code-form").addEventListener("submit", (event) => void onCodeSubmit(event));
  byId("open-settings").addEventListener("click", (event) => {
    event.preventDefault();
    void chrome.runtime.openOptionsPage();
  });
  await refresh();
}

start().catch(() => {
  document.getElementById("message").textContent = "";
});
