"""Recorder_Model: a Python model of extension/live-recorder/logic/recorder_logic.js.

Same inputs and outputs as the Recorder_Logic_Module, no Chrome and no
JavaScript. Every operation takes one plain dict and returns one plain dict, so
the Shared_Test_Vectors (tests/support/recorder_vectors.json) compare directly.

Differences between the two languages that this model removes on purpose:

* A boolean is never a number (Python treats ``True`` as ``1``).
* A JSON number with a whole value counts as a whole number, as in JavaScript,
  where ``3.0`` and ``3`` are the same value. Whole numbers beyond the safe
  integer range of JavaScript (2**53 - 1) are refused.
* Case folding changes only A to Z (no ``lower()`` or ``casefold()``).
* A pattern match covers the whole string. Python ``$`` would also accept a
  trailing newline, so ``fullmatch`` is used.
* JavaScript sorts strings by UTF-16 code unit, Python by code point, so keys
  are sorted by their UTF-16 encoding.

Made-up data only. No network call, clock read or random source.
"""

from __future__ import annotations

import re
from typing import Any, Callable

SESSION_CODE_LIFETIME_MS = 5 * 60 * 1000
FOCUS_REASONS = ("document_hidden", "window_blur", "both")
LISTENER_KEYS = ("focus", "paste", "service_match")

_CODE_PATTERN = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")
_EVENT_ID_BYTES = 16
_MAX_SAFE_INTEGER = 2**53 - 1

Obj = dict[str, Any]


def _whole(value: Any) -> int | None:
    """Return the value as an int when JavaScript would call it an integer."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


def _count(value: Any) -> int | None:
    number = _whole(value)
    if number is None or number < 0 or number > _MAX_SAFE_INTEGER:
        return None
    return number


def _byte(value: Any) -> int | None:
    number = _whole(value)
    if number is None or number < 0 or number > 255:
        return None
    return number


def _ascii_fold(text: str) -> str:
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def _is_focus_reason(value: Any) -> bool:
    return isinstance(value, str) and value in FOCUS_REASONS


def is_valid_event_id(value: Any) -> bool:
    return isinstance(value, str) and _CODE_PATTERN.fullmatch(value) is not None


def paste_change(args: Obj) -> Obj:
    before = _count(args.get("before"))
    after = _count(args.get("after"))
    if before is None or after is None:
        return {"ok": False}
    return {"ok": True, "change": after - before}


def cut_off_interval(args: Obj) -> Obj:
    saved = args.get("saved")
    if not isinstance(saved, dict):
        return {"ok": False}
    event_id = saved.get("event_id")
    start = _count(saved.get("start_ms"))
    last = _count(saved.get("last_confirmed_ms"))
    if not is_valid_event_id(event_id) or start is None or last is None or last < start:
        return {"ok": False}
    timing = {
        "start_ms": start,
        "end_ms": last,
        "duration_ms": last - start,
        "complete": False,
        "last_confirmed_ms": last,
    }
    kind = saved.get("kind")
    if kind == "focus" and _is_focus_reason(saved.get("reason")):
        payload = {"kind": "focus_interval", "event_id": event_id, "reason": saved["reason"], **timing}
        return {"ok": True, "payload": payload}
    service_id = saved.get("service_id")
    if kind == "service" and isinstance(service_id, str) and _CODE_PATTERN.fullmatch(service_id):
        payload = {"kind": "service_match", "event_id": event_id, "service_id": service_id, **timing}
        return {"ok": True, "payload": payload}
    return {"ok": False}


def _overlaps(a: Obj, b: Obj) -> bool:
    return a["start_ms"] < b["end_ms"] and b["start_ms"] < a["end_ms"]


def merge_focus_intervals(args: Obj) -> Obj:
    items = [
        {"reason": i.get("reason"), "start_ms": i.get("start_ms"), "end_ms": i.get("end_ms")}
        for i in args["intervals"]
    ]
    items.sort(key=lambda i: (i["start_ms"], i["end_ms"]))
    out: list[Obj] = []
    for item in items:
        last = out[-1] if out else None
        if last is not None and last["reason"] != item["reason"] and _overlaps(last, item):
            last["reason"] = "both"
            last["end_ms"] = max(last["end_ms"], item["end_ms"])
        else:
            out.append(item)
    return {"intervals": out}


def match_service(args: Obj) -> Obj:
    site = args.get("site")
    if not isinstance(site, str):
        return {"matched": False, "service_id": None}
    folded = _ascii_fold(site)
    for entry in args["entries"]:
        domain = entry.get("domain")
        if isinstance(domain, str) and _ascii_fold(domain) == folded:
            return {"matched": True, "service_id": entry.get("service_id")}
    return {"matched": False, "service_id": None}


def create_event_id(args: Obj) -> Obj:
    data = args.get("bytes")
    if not isinstance(data, list) or len(data) != _EVENT_ID_BYTES:
        return {"ok": False}
    values = [_byte(b) for b in data]
    if any(v is None for v in values):
        return {"ok": False}
    return {"ok": True, "event_id": "".join(f"{v:02x}" for v in values)}


def dedupe_events(args: Obj) -> Obj:
    seen: set[str] = set()
    kept: list[int] = []
    duplicates: list[int] = []
    invalid: list[int] = []
    for index, event_id in enumerate(args["event_ids"]):
        if not is_valid_event_id(event_id):
            invalid.append(index)
        elif event_id in seen:
            duplicates.append(index)
        else:
            seen.add(event_id)
            kept.append(index)
    return {"kept": kept, "duplicates": duplicates, "invalid": invalid}


def check_session_code(args: Obj) -> Obj:
    if args.get("known") is not True:
        return {"valid": False, "reason": "unknown"}
    if args.get("used") is not False:
        return {"valid": False, "reason": "used"}
    created = _count(args.get("created_ms"))
    now = _count(args.get("now_ms"))
    if created is None or now is None or now < created:
        return {"valid": False, "reason": "invalid_time"}
    if now - created >= SESSION_CODE_LIFETIME_MS:
        return {"valid": False, "reason": "expired"}
    return {"valid": True, "reason": "ok"}


def recovery_decision(args: Obj) -> Obj:
    action = "remove" if args.get("confirmed") is True else "retry"
    return {"action": action, "event_id": args.get("event_id")}


def off_switch_plan(args: Obj) -> Obj:
    keys = set(LISTENER_KEYS) | set(args["listener_keys"])
    return {"stop": sorted(keys, key=lambda k: k.encode("utf-16-be", "surrogatepass"))}


def stop_all_listeners(table: dict[str, Any]) -> list[str]:
    """Call every callable in the table once, in the planned order."""
    stopped = off_switch_plan({"listener_keys": list(table)})["stop"]
    for key in stopped:
        action = table.get(key)
        if callable(action):
            action()
    return stopped


OPERATIONS: dict[str, Callable[[Obj], Obj]] = {
    "paste_change": paste_change,
    "cut_off": cut_off_interval,
    "merge_focus": merge_focus_intervals,
    "match_service": match_service,
    "create_event_id": create_event_id,
    "dedupe_events": dedupe_events,
    "check_session_code": check_session_code,
    "recovery_decision": recovery_decision,
    "off_switch_plan": off_switch_plan,
}


def run_vector(vector: Obj) -> Obj:
    """Run one vector's operation on its input and return the output."""
    return OPERATIONS[vector["op"]](vector["input"])
