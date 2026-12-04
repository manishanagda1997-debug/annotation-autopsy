// Recorder_Logic_Module: the pure logic of the Live Activity Recorder extension.
//
// Plain ES module. No chrome.* call, no DOM access, no network call, no clock
// read and no random source: callers pass every time and every random byte in.
// Every operation takes one plain object and returns one plain object, so the
// Shared_Test_Vectors (tests/support/recorder_vectors.json) can compare the
// result with the expected output directly.
//
// This module never sets, reads or sends a task_expectation. The Live_Receiver
// sets it.

export const SESSION_CODE_LIFETIME_MS = 5 * 60 * 1000;
export const FOCUS_REASONS = ["document_hidden", "window_blur", "both"];
export const LISTENER_KEYS = ["focus", "paste", "service_match"];

// Same shape as the Code type of watch/formats.py.
const CODE_PATTERN = /^[a-z0-9][a-z0-9_.-]{0,63}$/;
const EVENT_ID_BYTES = 16;

function isCount(value) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isByte(value) {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= 255;
}

// ASCII-only case folding, so no Unicode lower-casing rule can make a
// look-alike character match.
function asciiFold(text) {
  return text.replace(/[A-Z]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 32));
}

function isFocusReason(value) {
  return typeof value === "string" && FOCUS_REASONS.includes(value);
}

// Paste length handling. Accepts a before and after pair of whole numbers of
// 0 or more and returns the signed difference (after minus before).
export function pasteChange({ before, after }) {
  if (!isCount(before) || !isCount(after)) {
    return { ok: false };
  }
  return { ok: true, change: after - before };
}

// Interval cut-off handling. Turns a saved open interval or visit and its
// Last_Confirmed_Time into an incomplete payload. The end is the
// Last_Confirmed_Time. No end time is ever invented, so a record without a
// usable Last_Confirmed_Time is refused. Fields outside the saved timing
// state (for example a title or an address) are never copied.
export function cutOffInterval({ saved }) {
  if (saved === null || typeof saved !== "object") {
    return { ok: false };
  }
  const { kind, event_id: eventId, start_ms: start, last_confirmed_ms: last } = saved;
  if (!isValidEventId(eventId) || !isCount(start) || !isCount(last) || last < start) {
    return { ok: false };
  }
  const timing = { start_ms: start, end_ms: last, duration_ms: last - start, complete: false, last_confirmed_ms: last };
  if (kind === "focus" && isFocusReason(saved.reason)) {
    return { ok: true, payload: { kind: "focus_interval", event_id: eventId, reason: saved.reason, ...timing } };
  }
  if (kind === "service" && typeof saved.service_id === "string" && CODE_PATTERN.test(saved.service_id)) {
    return { ok: true, payload: { kind: "service_match", event_id: eventId, service_id: saved.service_id, ...timing } };
  }
  return { ok: false };
}

function overlaps(a, b) {
  return a.start_ms < b.end_ms && b.start_ms < a.end_ms;
}

// Merges overlapping document_hidden and window_blur intervals into one
// interval with reason both. Intervals with the same reason are never merged.
// The result is ordered by start, then end.
export function mergeFocusIntervals({ intervals }) {
  const sorted = intervals
    .map((i) => ({ reason: i.reason, start_ms: i.start_ms, end_ms: i.end_ms }))
    .sort((a, b) => a.start_ms - b.start_ms || a.end_ms - b.end_ms);
  const out = [];
  for (const item of sorted) {
    const last = out[out.length - 1];
    if (last !== undefined && last.reason !== item.reason && overlaps(last, item)) {
      last.reason = "both";
      last.end_ms = Math.max(last.end_ms, item.end_ms);
    } else {
      out.push(item);
    }
  }
  return { intervals: out };
}

// Exact, case-folded Service_List matching. The site must equal a list domain
// as a whole: no subdomain, no different suffix, no added prefix, no
// surrounding space or trailing dot.
export function matchService({ site, entries }) {
  if (typeof site !== "string") {
    return { matched: false, service_id: null };
  }
  const folded = asciiFold(site);
  for (const entry of entries) {
    if (typeof entry.domain === "string" && asciiFold(entry.domain) === folded) {
      return { matched: true, service_id: entry.service_id };
    }
  }
  return { matched: false, service_id: null };
}

export function isValidEventId(value) {
  return typeof value === "string" && CODE_PATTERN.test(value);
}

// Event_Id creation: 16 random bytes (supplied by the caller, for example from
// crypto.getRandomValues) become 32 lower-case hexadecimal characters.
export function createEventId({ bytes }) {
  if (!Array.isArray(bytes) || bytes.length !== EVENT_ID_BYTES || !bytes.every(isByte)) {
    return { ok: false };
  }
  const id = bytes.map((b) => b.toString(16).padStart(2, "0")).join("");
  return { ok: true, event_id: id };
}

// Duplicate recognition for retries: the first use of an Event_Id is kept,
// every later use is a duplicate, and a malformed Event_Id is invalid.
// Results are zero-based positions in the input list.
export function dedupeEvents({ event_ids: eventIds }) {
  const seen = new Set();
  const kept = [];
  const duplicates = [];
  const invalid = [];
  eventIds.forEach((id, index) => {
    if (!isValidEventId(id)) {
      invalid.push(index);
    } else if (seen.has(id)) {
      duplicates.push(index);
    } else {
      seen.add(id);
      kept.push(index);
    }
  });
  return { kept, duplicates, invalid };
}

// Session_Code expiry check. The code is valid for 5 minutes from creation
// and for one exchange. Precedence of the reason: unknown, used, expired.
// The reason is for the extension and tests; the Live_Receiver refuses with a
// fixed message and no detail.
export function checkSessionCode({ known, used, created_ms: created, now_ms: now }) {
  if (known !== true) {
    return { valid: false, reason: "unknown" };
  }
  if (used !== false) {
    return { valid: false, reason: "used" };
  }
  if (!isCount(created) || !isCount(now) || now < created) {
    return { valid: false, reason: "invalid_time" };
  }
  if (now - created >= SESSION_CODE_LIFETIME_MS) {
    return { valid: false, reason: "expired" };
  }
  return { valid: true, reason: "ok" };
}

// Recovery decision for a saved record that was sent: remove it only after the
// Live_Receiver has confirmed receipt (exactly true). Any other outcome keeps
// the record and retries with the same Event_Id.
export function recoveryDecision({ event_id: eventId, confirmed }) {
  return { action: confirmed === true ? "remove" : "retry", event_id: eventId };
}

// Off-switch plan: every listener key is stopped, in a fixed order, whether
// or not it was active.
export function offSwitchPlan({ listener_keys: keys }) {
  const all = new Set([...LISTENER_KEYS, ...keys]);
  return { stop: [...all].sort() };
}

// Off-switch dispatch: one call stops every listener in the table. The caller
// supplies the stop functions (for example removing a Chrome listener).
export function stopAllListeners(table) {
  const stopped = offSwitchPlan({ listener_keys: Object.keys(table) }).stop;
  for (const key of stopped) {
    if (typeof table[key] === "function") {
      table[key]();
    }
  }
  return stopped;
}
