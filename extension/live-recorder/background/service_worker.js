// Service_Worker of the Live Activity Recorder (Manifest V3, ES module).
//
// Every pure decision comes from ../logic/recorder_logic.js. This file holds the Chrome calls and the one
// network client, which talks only to the App on 127.0.0.1.
//
// Rules this file keeps:
// - Nothing is read from memory alone. Recording state, open intervals and visits, held focus intervals and
//   unconfirmed records are read from chrome.storage.local at the start of every operation and on every worker
//   start (Requirement 7.3).
// - An interval or visit is saved to storage before any further work (Requirement 7.1).
// - The Last_Confirmed_Time of open items is saved every TICK_MS (Requirement 7.4). The timer calls a Chrome
//   storage API each time, which also keeps the worker alive while an item is open (Chrome 110 and later).
// - A saved open item found at worker start is sent once with complete false and its end set to the saved
//   Last_Confirmed_Time. It is never resumed and never treated as a return to the task (Requirements 7.5, 7.10).
// - A record leaves storage only after the receiver answers confirmed: true. Until then it is sent again with the
//   same Event_Id (Requirements 7.7, 7.8).
// - No clipboard read. No site, address or title is stored: the active tab's address is compared with the
//   Service_List in memory and dropped at once (Requirement 5.12). No task_expectation is ever sent, and no HMAC
//   salt exists in the extension.

import {
  cutOffInterval,
  createEventId,
  matchService,
  mergeFocusIntervals,
  pasteChange,
  recoveryDecision,
  stopAllListeners,
} from "../logic/recorder_logic.js";

const APP_BASE = "http://127.0.0.1:5000";
const PATH_EXCHANGE = "/live/exchange";
const PATH_EVENT = "/live/event";
const PATH_LIST_UPDATE = "/live/list-update";
const TICK_MS = 20 * 1000; // below the 30-second limit of Requirement 7.4
const REQUEST_TIMEOUT_MS = 5000;
const BADGE_TEXT = "REC"; // fixed marker; the wording is pending approval (see popup.badge_on in text/strings.json)
const BADGE_COLOUR = "#b00020";

const DEFAULT_MODES = { focus_mode: false, ai_tool_mode: false };
const MODE_ACK_KEYS = { focus_mode: "focus_mode_notice_ack_at", ai_tool_mode: "ai_tool_mode_notice_ack_at" };
const NOTICE_PAGE = "notice/notice.html";
const FOCUS_PREFIX = "focus:";
const SERVICE_KEY = "service";

// Fast gates for the three collectors. They are a cache of the stored state, set at start from storage and
// switched off synchronously by the off switch. Storage stays the source of truth.
const gate = { focus: false, paste: false, service_match: false };

// ---------------------------------------------------------------- serial queue for state changes
let chain = Promise.resolve();
function enqueue(task) {
  const run = chain.then(task);
  chain = run.catch(() => {});
  return run;
}

// ---------------------------------------------------------------- storage helpers
async function loadState() {
  return chrome.storage.local.get({
    recording: false,
    modes: DEFAULT_MODES,
    open_items: {},
    held_focus: [],
    pending: [],
    service_list: null,
    notice_ack_at: null,
    focus_mode_notice_ack_at: null,
    ai_tool_mode_notice_ack_at: null,
  });
}

async function saveState(patch) {
  await chrome.storage.local.set(patch);
}

async function loadSession() {
  const { session } = await chrome.storage.session.get({ session: null });
  return session;
}

function computeGates(state) {
  const on = state.recording === true;
  const modes = { ...DEFAULT_MODES, ...(state.modes || {}) };
  gate.focus = on && modes.focus_mode === true;
  gate.paste = on && modes.focus_mode === true;
  gate.service_match = on && modes.ai_tool_mode === true;
}

async function setBadge(on) {
  await chrome.action.setBadgeText({ text: on ? BADGE_TEXT : "" });
  if (on) {
    await chrome.action.setBadgeBackgroundColor({ color: BADGE_COLOUR });
  }
}

// ---------------------------------------------------------------- wire payloads
function isoSeconds(ms) {
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

function newEventId() {
  const bytes = Array.from(crypto.getRandomValues(new Uint8Array(16)));
  const made = createEventId({ bytes });
  return made.ok ? made.event_id : null;
}

function focusWire({ event_id: eventId, reason, start_ms: start, end_ms: end, task_id: taskId, complete }) {
  return {
    kind: "focus_interval",
    event_id: eventId,
    task_id: taskId ?? null,
    start: isoSeconds(start),
    end: isoSeconds(end),
    monotonic_duration_ms: end - start,
    reason,
    complete,
  };
}

function serviceWire({ event_id: eventId, service_id: serviceId, start_ms: start, end_ms: end, list_version: version, list_sha256: sha, complete }) {
  return {
    kind: "service_match",
    event_id: eventId,
    task_id: null,
    service_id: serviceId,
    observed_at: isoSeconds(start),
    duration_ms: end - start,
    list_version: version,
    list_sha256: sha,
    complete,
  };
}

// Builds the wire payload of an open item that was cut off, using the logic module for the decision.
function recoveredWire(saved) {
  const cut = cutOffInterval({ saved });
  if (!cut.ok) {
    return null;
  }
  const p = cut.payload;
  if (p.kind === "focus_interval") {
    return focusWire({ event_id: p.event_id, reason: p.reason, start_ms: p.start_ms, end_ms: p.end_ms, task_id: saved.task_id, complete: false });
  }
  return serviceWire({
    event_id: p.event_id,
    service_id: p.service_id,
    start_ms: p.start_ms,
    end_ms: p.end_ms,
    list_version: saved.list_version,
    list_sha256: saved.list_sha256,
    complete: false,
  });
}

function addPending(state, wire) {
  if (wire !== null && !state.pending.some((p) => p.event_id === wire.event_id)) {
    state.pending.push(wire);
  }
}

// ---------------------------------------------------------------- network (127.0.0.1 only)
async function postJson(path, body, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch(`${APP_BASE}${path}`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      credentials: "omit",
      signal: controller.signal,
    });
    let json = null;
    try {
      json = await response.json();
    } catch {
      json = null;
    }
    return { status: response.status, json };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

let registeredKey = null; // which token and list the receiver was told about; a cache, re-sent when lost

async function ensureListRegistered(state, session) {
  const list = state.service_list;
  if (!session || !list || typeof list.list_version !== "string" || typeof list.list_sha256 !== "string") {
    return;
  }
  const key = `${session.token}|${list.list_version}|${list.list_sha256}`;
  if (registeredKey === key) {
    return;
  }
  const result = await postJson(PATH_LIST_UPDATE, { list_version: list.list_version, list_sha256: list.list_sha256 }, session.token);
  if (result && result.status === 200) {
    registeredKey = key;
  } else if (result && result.status === 401) {
    await chrome.storage.session.remove("session");
  }
}

let flushing = false;

// Sends every unconfirmed record. A record is removed only when the receiver answers confirmed: true.
async function flushPending() {
  if (flushing) {
    return;
  }
  flushing = true;
  try {
    const state = await loadState();
    const session = await loadSession();
    if (!session) {
      return;
    }
    await ensureListRegistered(state, session); // also sends a changed list when nothing is waiting
    for (const wire of state.pending) {
      const result = await postJson(PATH_EVENT, wire, session.token);
      if (result && result.status === 401) {
        await chrome.storage.session.remove("session");
        return;
      }
      const decision = recoveryDecision({ event_id: wire.event_id, confirmed: result && result.json ? result.json.confirmed : undefined });
      if (decision.action === "remove") {
        await enqueue(async () => {
          const fresh = await loadState();
          await saveState({ pending: fresh.pending.filter((p) => p.event_id !== decision.event_id) });
        });
      }
    }
  } finally {
    flushing = false;
    await ensureTimer();
  }
}

// ---------------------------------------------------------------- timer for Last_Confirmed_Time and retries
let timer = null;

async function ensureTimer() {
  const state = await loadState();
  const needed = Object.keys(state.open_items).length > 0 || state.pending.length > 0;
  if (needed && timer === null) {
    timer = setInterval(() => {
      tick().catch(() => {});
    }, TICK_MS);
  } else if (!needed && timer !== null) {
    clearInterval(timer);
    timer = null;
  }
}

async function tick() {
  const at = Date.now();
  await enqueue(async () => {
    const state = await loadState();
    const keys = Object.keys(state.open_items);
    if (keys.length > 0) {
      for (const key of keys) {
        state.open_items[key].last_confirmed_ms = Math.max(at, state.open_items[key].start_ms);
      }
      await saveState({ open_items: state.open_items });
    }
  });
  await flushPending();
}

// ---------------------------------------------------------------- closing items (inside the queue)
// Closes the listed focus keys as complete intervals ending at `at`, merging overlapping reasons.
function closeFocusKeys(state, keys, at) {
  const closed = [];
  let taskId = null;
  for (const key of keys) {
    const item = state.open_items[key];
    if (!item) {
      continue;
    }
    delete state.open_items[key];
    taskId = taskId ?? item.task_id ?? null;
    closed.push({ reason: item.reason, start_ms: item.start_ms, end_ms: Math.max(at, item.start_ms), task_id: item.task_id ?? null });
  }
  if (closed.length === 0) {
    return;
  }
  const stillOpen = Object.keys(state.open_items).some((k) => k.startsWith(FOCUS_PREFIX));
  if (stillOpen) {
    state.held_focus.push(...closed);
    return;
  }
  const all = [...state.held_focus, ...closed];
  taskId = taskId ?? all.find((i) => i.task_id)?.task_id ?? null;
  state.held_focus = [];
  for (const merged of mergeFocusIntervals({ intervals: all }).intervals) {
    const eventId = newEventId();
    if (eventId !== null) {
      addPending(state, focusWire({ ...merged, event_id: eventId, task_id: taskId, complete: true }));
    }
  }
}

function closeServiceVisit(state, at) {
  const item = state.open_items[SERVICE_KEY];
  if (!item) {
    return;
  }
  delete state.open_items[SERVICE_KEY];
  addPending(state, serviceWire({ ...item, end_ms: Math.max(at, item.start_ms), complete: true }));
}

function focusKeys(state) {
  return Object.keys(state.open_items).filter((k) => k.startsWith(FOCUS_PREFIX));
}

// ---------------------------------------------------------------- focus collection
function startFocus(reason, taskId, at) {
  if (!gate.focus) {
    return Promise.resolve();
  }
  return enqueue(async () => {
    if (!gate.focus) {
      return;
    }
    const state = await loadState();
    const key = `${FOCUS_PREFIX}${reason}`;
    const eventId = newEventId();
    if (state.open_items[key] || eventId === null) {
      return;
    }
    state.open_items[key] = {
      kind: "focus",
      event_id: eventId,
      reason,
      task_id: typeof taskId === "string" ? taskId : null,
      start_ms: at,
      last_confirmed_ms: at,
    };
    await saveState({ open_items: state.open_items });
    await ensureTimer();
  });
}

function endFocus(reason, at) {
  return enqueue(async () => {
    const state = await loadState();
    if (!state.open_items[`${FOCUS_PREFIX}${reason}`]) {
      return;
    }
    closeFocusKeys(state, [`${FOCUS_PREFIX}${reason}`], at);
    await saveState({ open_items: state.open_items, held_focus: state.held_focus, pending: state.pending });
  }).then(flushPending);
}

// ---------------------------------------------------------------- paste collection
function recordPaste(message, at) {
  if (!gate.paste) {
    return Promise.resolve({ ok: false });
  }
  const change = pasteChange({ before: message.before, after: message.after });
  if (!change.ok || typeof message.task_id !== "string") {
    return Promise.resolve({ ok: false });
  }
  return enqueue(async () => {
    if (!gate.paste) {
      return { ok: false };
    }
    const state = await loadState();
    const eventId = newEventId();
    if (eventId === null) {
      return { ok: false };
    }
    addPending(state, {
      kind: "paste_event",
      event_id: eventId,
      task_id: message.task_id,
      observed_at: isoSeconds(at),
      character_count_before: message.before,
      character_count_after: message.after,
    });
    await saveState({ pending: state.pending });
    return { ok: true };
  }).then(async (result) => {
    await flushPending();
    return result;
  });
}

// ---------------------------------------------------------------- service collection
// The active tab's address is read into a local variable, compared with the list and dropped.
async function currentMatch(list) {
  if (!list || !Array.isArray(list.entries)) {
    return { matched: false, service_id: null };
  }
  try {
    const win = await chrome.windows.getLastFocused();
    if (!win || win.focused !== true) {
      return { matched: false, service_id: null };
    }
    const [tab] = await chrome.tabs.query({ active: true, windowId: win.id });
    let site = null;
    if (tab && typeof tab.url === "string") {
      const parsed = new URL(tab.url);
      site = parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.hostname : null;
    }
    const result = site === null ? { matched: false, service_id: null } : matchService({ site, entries: list.entries });
    site = null;
    return result;
  } catch {
    return { matched: false, service_id: null };
  }
}

function reevaluateService(at) {
  if (!gate.service_match) {
    return Promise.resolve();
  }
  return enqueue(async () => {
    if (!gate.service_match) {
      return;
    }
    const state = await loadState();
    const list = state.service_list;
    const match = await currentMatch(list);
    const open = state.open_items[SERVICE_KEY];
    const sameVisit = open && match.matched && open.service_id === match.service_id && open.list_version === list.list_version;
    if (open && !sameVisit) {
      closeServiceVisit(state, at);
    }
    if (match.matched && !state.open_items[SERVICE_KEY] && typeof list.list_version === "string" && typeof list.list_sha256 === "string") {
      const eventId = newEventId();
      if (eventId !== null) {
        state.open_items[SERVICE_KEY] = {
          kind: "service",
          event_id: eventId,
          service_id: match.service_id,
          list_version: list.list_version,
          list_sha256: list.list_sha256,
          start_ms: at,
          last_confirmed_ms: at,
        };
      }
    }
    await saveState({ open_items: state.open_items, pending: state.pending });
    await ensureTimer();
  }).then(flushPending);
}

// ---------------------------------------------------------------- recording switch and modes
// The stop functions that the off switch calls through the logic module's dispatch table.
const stopTable = {
  focus: () => {
    gate.focus = false;
  },
  paste: () => {
    gate.paste = false;
  },
  service_match: () => {
    gate.service_match = false;
  },
};

async function setRecording(on, at) {
  if (!on) {
    stopAllListeners(stopTable); // all new collection stops at once
    await setBadge(false);
    await enqueue(async () => {
      const state = await loadState();
      closeFocusKeys(state, focusKeys(state), at);
      closeServiceVisit(state, at);
      // Open items are closed as complete with the switch-off time; saved timing state is cleared.
      await saveState({ recording: false, open_items: {}, held_focus: [], pending: state.pending });
    });
    await flushPending();
    return { ok: true };
  }
  const result = await enqueue(async () => {
    const state = await loadState();
    if (!state.notice_ack_at) {
      return { ok: false, reason: "needs_notice" };
    }
    state.recording = true;
    await saveState({ recording: true });
    computeGates(state);
    return { ok: true };
  });
  if (result.ok) {
    await setBadge(true);
    await reevaluateService(at);
  }
  return result;
}

async function setModes(change, at) {
  const result = await enqueue(async () => {
    const state = await loadState();
    const modes = { ...DEFAULT_MODES, ...(state.modes || {}) };
    // A mode is switched on only after its own notice is acknowledged. Switching off is always allowed.
    for (const name of ["focus_mode", "ai_tool_mode"]) {
      if (change[name] === true && !state[MODE_ACK_KEYS[name]]) {
        return { ok: false, reason: "needs_mode_notice" };
      }
    }
    for (const name of ["focus_mode", "ai_tool_mode"]) {
      if (typeof change[name] === "boolean") {
        modes[name] = change[name];
      }
    }
    if (!modes.focus_mode) {
      gate.focus = false;
      gate.paste = false;
      closeFocusKeys(state, focusKeys(state), at);
      state.held_focus = [];
    }
    if (!modes.ai_tool_mode) {
      gate.service_match = false;
      closeServiceVisit(state, at);
    }
    state.modes = modes;
    await saveState({ modes, open_items: state.open_items, held_focus: state.held_focus, pending: state.pending });
    computeGates(state);
    return { ok: true, modes };
  });
  await reevaluateService(at);
  await flushPending();
  return result;
}

// ---------------------------------------------------------------- session exchange
async function exchange(code) {
  if (typeof code !== "string") {
    return { ok: false };
  }
  const result = await postJson(PATH_EXCHANGE, { code });
  if (!result || result.status !== 200 || !result.json || typeof result.json.session_token !== "string") {
    return { ok: false };
  }
  await chrome.storage.session.set({ session: { token: result.json.session_token, session_ref: result.json.session_ref ?? null } });
  registeredKey = null;
  await flushPending();
  const state = await loadState();
  await ensureListRegistered(state, await loadSession());
  return { ok: true };
}

// ---------------------------------------------------------------- recovery on every worker start
async function recover() {
  await enqueue(async () => {
    const state = await loadState();
    // Open items found now were cut off by a stop of the worker. They are sent as incomplete, never resumed.
    for (const item of Object.values(state.open_items)) {
      addPending(state, recoveredWire(item));
    }
    for (const held of state.held_focus) {
      const eventId = newEventId();
      if (eventId !== null) {
        addPending(state, focusWire({ ...held, event_id: eventId, complete: true }));
      }
    }
    await saveState({ open_items: {}, held_focus: [], pending: state.pending });
    computeGates(state);
    await setBadge(state.recording === true);
  });
  await flushPending();
  await ensureTimer();
}

const ready = recover().catch(() => {});

// ---------------------------------------------------------------- listeners (registered synchronously)
function fromPracticePage(sender) {
  return Boolean(sender && sender.tab && typeof sender.url === "string" && sender.url.startsWith(`${APP_BASE}/live/practice`));
}

function fromOwnExtension(sender) {
  return Boolean(sender && sender.id === chrome.runtime.id && !sender.tab);
}

async function handleMessage(message, sender) {
  await ready;
  const at = Date.now();
  if (message === null || typeof message !== "object") {
    return { ok: false };
  }
  if (fromPracticePage(sender)) {
    switch (message.type) {
      case "page_hidden":
        await startFocus("document_hidden", message.task_id, at);
        return { ok: true };
      case "page_visible":
        await endFocus("document_hidden", at);
        return { ok: true };
      case "window_blur":
        await startFocus("window_blur", message.task_id, at);
        return { ok: true };
      case "window_focus":
        await endFocus("window_blur", at);
        return { ok: true };
      case "paste":
        return recordPaste(message, at);
      default:
        return { ok: false };
    }
  }
  if (fromOwnExtension(sender)) {
    switch (message.type) {
      case "set_recording":
        return setRecording(message.on === true, at);
      case "set_modes":
        return setModes(message, at);
      case "exchange":
        return exchange(message.code);
      case "get_status": {
        const state = await loadState();
        const session = await loadSession();
        return { ok: true, recording: state.recording === true, modes: { ...DEFAULT_MODES, ...state.modes }, connected: session !== null, unconfirmed: state.pending.length };
      }
      default:
        return { ok: false };
    }
  }
  return { ok: false };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  handleMessage(message, sender).then(sendResponse, () => sendResponse({ ok: false }));
  return true; // the response is sent asynchronously
});

// First run: the notice page opens in a tab (Requirement 3.9). Opening the extension's own page needs no
// permission. Recording stays blocked until notice_ack_at is set.
chrome.runtime.onInstalled.addListener((details) => {
  if (details && details.reason === "install") {
    chrome.tabs.create({ url: chrome.runtime.getURL(NOTICE_PAGE) }).catch(() => {});
  }
});

function onTabChange() {
  const at = Date.now();
  ready.then(() => reevaluateService(at)).catch(() => {});
}

chrome.tabs.onActivated.addListener(onTabChange);
chrome.tabs.onRemoved.addListener(onTabChange);
chrome.tabs.onUpdated.addListener((_tabId, changeInfo) => {
  if (changeInfo.url !== undefined || changeInfo.status === "complete") {
    onTabChange();
  }
});
chrome.windows.onFocusChanged.addListener(onTabChange);

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.service_list) {
    const at = Date.now();
    ready
      .then(() => reevaluateService(at))
      .then(flushPending)
      .catch(() => {});
  }
});
