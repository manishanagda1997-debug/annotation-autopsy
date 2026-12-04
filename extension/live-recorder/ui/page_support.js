// Shared helpers of the extension pages (popup, settings, notice).
//
// All fixed text comes from text/strings.json. A pending entry, or a missing one, shows the pending marker instead
// of wording. Text is always set with textContent, never as markup.

const STRINGS_PATH = "text/strings.json";

export async function loadText() {
  const response = await fetch(chrome.runtime.getURL(STRINGS_PATH)); // a file inside the extension, not the network
  const file = await response.json();
  const marker = typeof file.pending_marker === "string" ? file.pending_marker : "[pending wording]";
  return function text(key, values = {}) {
    const entry = file.entries ? file.entries[key] : undefined;
    if (!entry || entry.status !== "approved" || typeof entry.text !== "string") {
      return marker;
    }
    return entry.text.replace(/\{(\w+)\}/g, (whole, name) => (name in values ? String(values[name]) : whole));
  };
}

// Fills every element that names a text key with data-text (its text) or data-text-label (its accessible name).
export function applyText(root, text) {
  for (const node of root.querySelectorAll("[data-text]")) {
    node.textContent = text(node.dataset.text);
  }
  for (const node of root.querySelectorAll("[data-text-label]")) {
    node.setAttribute("aria-label", text(node.dataset.textLabel));
  }
}

// Whole-second UTC time with a trailing Z, the same shape as the Timestamp type of the watch formats.
export function isoNow() {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}
