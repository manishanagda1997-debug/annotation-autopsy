// Content script for the practice page only (manifest matches
// http://127.0.0.1:5000/live/practice and its submitted view
// http://127.0.0.1:5000/live/practice/submit).
//
// It reports browser events to the service worker by message and holds no
// timing state, no storage and no network call. The message shapes are those
// accepted by background/service_worker.js:
//   {type: "page_hidden" | "page_visible" | "window_blur" | "window_focus", task_id}
//   {type: "paste", task_id, before, after}
//
// task_id is read from the data-live-task-id attribute on the element with id
// "live-practice", which live_practice.html renders on both the open and the
// submitted view. When that element is missing, task_id is omitted from the
// visibility and focus messages and no paste message is sent.
//
// It never reads the clipboard, never reads pasted text, never stores or
// sends answer text (value.length only), never reads key content and never
// reads page text. It has no key listener. Self-contained: a classic content
// script cannot import the ES module logic/recorder_logic.js without a build
// step, so the one whole-number check it needs is repeated here.
(function () {
  "use strict";

  const ANSWER_ID = "answer";
  const HOLDER_ID = "live-practice";
  const TASK_ATTRIBUTE = "data-live-task-id";

  function isCount(value) {
    return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
  }

  function taskId() {
    const holder = document.getElementById(HOLDER_ID);
    const value = holder === null ? null : holder.getAttribute(TASK_ATTRIBUTE);
    return typeof value === "string" && value !== "" ? value : null;
  }

  function send(message) {
    try {
      const pending = chrome.runtime.sendMessage(message);
      if (pending && typeof pending.catch === "function") {
        pending.catch(function () {});
      }
    } catch (error) {
      // The extension was reloaded or the worker is unavailable. Nothing is kept.
    }
  }

  function sendState(type) {
    const id = taskId();
    send(id === null ? { type: type } : { type: type, task_id: id });
  }

  function onVisibility() {
    sendState(document.visibilityState === "hidden" ? "page_hidden" : "page_visible");
  }

  function onBlur() {
    sendState("window_blur");
  }

  function onFocus() {
    sendState("window_focus");
  }

  function onPaste(event) {
    const box = event.currentTarget;
    const before = box.value.length;
    const id = taskId();
    if (id === null) {
      return;
    }
    // The paste has been applied to the box by the next task.
    setTimeout(function () {
      const after = box.value.length;
      if (isCount(before) && isCount(after)) {
        send({ type: "paste", task_id: id, before: before, after: after });
      }
    }, 0);
  }

  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("blur", onBlur);
  window.addEventListener("focus", onFocus);

  const answer = document.getElementById(ANSWER_ID);
  if (answer !== null) {
    answer.addEventListener("paste", onPaste);
  }
})();
