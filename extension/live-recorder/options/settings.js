// Settings page: the Service_List editor.
//
// Adding a site: the page names the one domain and explains why, then a second click calls
// chrome.permissions.request for exactly https://<domain>/*. The domain joins the list only after Chrome grants it.
// Removing a site: the list changes first, then chrome.permissions.remove withdraws the access.
// Every change gives a new list_version and list_sha256. The list holds only granted domains.

import { applyText, isoNow, loadText } from "../ui/page_support.js";
import { buildList, checkDomain, makeEntry, originPattern } from "./service_list.js";

const byId = (id) => document.getElementById(id);
let text = null;
let pendingDomain = null;
let busy = false;

function say(key) {
  byId("message").textContent = key === null ? "" : text(key);
}

async function readList() {
  const stored = await chrome.storage.local.get({ service_list: null });
  const list = stored.service_list;
  return list && Array.isArray(list.entries) ? list : { list_version: null, list_sha256: null, entries: [] };
}

function setBusy(on) {
  busy = on;
  for (const id of ["add-button", "continue-button", "cancel-button"]) {
    byId(id).disabled = on;
  }
  for (const button of document.querySelectorAll("#sites button")) {
    button.disabled = on;
  }
}

function hidePanel() {
  pendingDomain = null;
  byId("explain-panel").hidden = true;
}

async function render() {
  const list = await readList();
  const sites = byId("sites");
  sites.replaceChildren();
  for (const entry of list.entries) {
    const item = document.createElement("li");
    const name = document.createElement("span");
    name.className = "domain";
    name.textContent = entry.domain;
    const when = document.createElement("span");
    when.textContent = `${text("settings.disclosed_at")}: ${entry.disclosed_at}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
    remove.textContent = text("settings.remove_button");
    remove.setAttribute("aria-label", `${text("settings.remove_button")} ${entry.domain}`);
    remove.addEventListener("click", () => void onRemove(entry.domain));
    item.append(name, when, remove);
    sites.append(item);
  }
  byId("empty").hidden = list.entries.length > 0;
  byId("list-version").textContent = list.list_version ?? text("settings.list_none");
  byId("list-fingerprint").textContent = list.list_sha256 ?? text("settings.list_none");
}

// Step 1: validate, then explain. No permission is requested here.
async function onAddSubmit(event) {
  event.preventDefault();
  if (busy) {
    return;
  }
  say(null);
  const checked = checkDomain(byId("domain").value);
  if (!checked.ok) {
    hidePanel();
    say("settings.invalid_domain");
    return;
  }
  const list = await readList();
  if (list.entries.some((entry) => entry.domain === checked.domain)) {
    hidePanel();
    say("settings.already_listed");
    return;
  }
  pendingDomain = checked.domain;
  byId("explain-domain").textContent = checked.domain;
  byId("explain-text").textContent = text("settings.explain", { domain: checked.domain });
  byId("explain-panel").hidden = false;
  byId("continue-button").focus();
}

// Step 2: the click below is the user gesture that Chrome needs. The request is the first call in the handler.
function onContinue() {
  const domain = pendingDomain;
  if (domain === null || busy) {
    return;
  }
  let request;
  try {
    request = chrome.permissions.request({ origins: [originPattern(domain)] });
  } catch {
    request = Promise.resolve(false);
  }
  setBusy(true);
  void finishAdd(domain, request);
}

async function finishAdd(domain, request) {
  let granted = false;
  try {
    granted = (await request) === true;
  } catch {
    granted = false;
  }
  try {
    if (!granted) {
      say("settings.not_granted"); // the domain is not added and the site is not observed
      return;
    }
    try {
      const list = await readList();
      const entries = [...list.entries, makeEntry(domain, isoNow())];
      await chrome.storage.local.set({ service_list: await buildList(entries, list.list_version) });
    } catch {
      await chrome.permissions.remove({ origins: [originPattern(domain)] }).catch(() => false);
      say("settings.save_failed");
      return;
    }
    byId("domain").value = "";
    say("settings.added");
  } finally {
    hidePanel();
    setBusy(false);
    await render();
  }
}

async function onRemove(domain) {
  if (busy) {
    return;
  }
  setBusy(true);
  try {
    const list = await readList();
    const entries = list.entries.filter((entry) => entry.domain !== domain);
    await chrome.storage.local.set({ service_list: await buildList(entries, list.list_version) });
    let withdrawn = false;
    try {
      withdrawn = (await chrome.permissions.remove({ origins: [originPattern(domain)] })) === true;
    } catch {
      withdrawn = false;
    }
    say(withdrawn ? "settings.removed" : "settings.remove_failed");
  } finally {
    setBusy(false);
    await render();
  }
}

async function start() {
  text = await loadText();
  document.title = text("settings.title");
  applyText(document, text);
  byId("add-form").addEventListener("submit", (event) => void onAddSubmit(event));
  byId("continue-button").addEventListener("click", onContinue);
  byId("cancel-button").addEventListener("click", () => {
    hidePanel();
    byId("domain").focus();
  });
  await render();
}

start().catch(() => {});
