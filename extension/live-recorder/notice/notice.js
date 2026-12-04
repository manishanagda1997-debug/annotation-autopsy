// First-run notice page. The acknowledgement time is saved as notice_ack_at: evidence that the notice was
// received, not consent. The first acknowledgement time is kept.

import { applyText, isoNow, loadText } from "../ui/page_support.js";

const byId = (id) => document.getElementById(id);
let text = null;

async function show() {
  const stored = await chrome.storage.local.get({ notice_ack_at: null });
  const at = stored.notice_ack_at;
  byId("ack-state").textContent = at ? `${text("notice.acknowledged_at")}: ${at}` : text("notice.not_acknowledged");
  byId("acknowledge").disabled = Boolean(at);
}

async function onAcknowledge() {
  try {
    const stored = await chrome.storage.local.get({ notice_ack_at: null });
    if (!stored.notice_ack_at) {
      await chrome.storage.local.set({ notice_ack_at: isoNow() });
    }
    byId("message").textContent = "";
  } catch {
    byId("message").textContent = text("notice.save_failed");
  }
  await show();
}

async function start() {
  text = await loadText();
  document.title = text("notice.title");
  applyText(document, text);
  byId("acknowledge").addEventListener("click", () => void onAcknowledge());
  await show();
}

start().catch(() => {});
