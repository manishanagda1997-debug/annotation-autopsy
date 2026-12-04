// Node_Check: runs every Shared_Test_Vector against the real Recorder_Logic_Module.
//
// Dependency-free. Reads tests/support/recorder_vectors.json, calls the real
// logic/recorder_logic.js for each vector and compares the result with the
// expected output by deep equality (object key order is not significant, list
// order is). A difference prints the group name and zero-based index only.
// Exit code 0: no difference. Exit code 1: at least one difference or an
// unreadable input. Node is an optional developer tool and is not needed to
// load or run the extension.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const vectorsPath = resolve(here, "..", "..", "..", "tests", "support", "recorder_vectors.json");
const modulePath = resolve(here, "..", "logic", "recorder_logic.js");

function deepEqual(a, b) {
  if (a === b) {
    return true;
  }
  if (typeof a !== typeof b || a === null || b === null || typeof a !== "object") {
    return false;
  }
  if (Array.isArray(a) !== Array.isArray(b)) {
    return false;
  }
  if (Array.isArray(a)) {
    return a.length === b.length && a.every((item, i) => deepEqual(item, b[i]));
  }
  const keysA = Object.keys(a).sort();
  const keysB = Object.keys(b).sort();
  return (
    keysA.length === keysB.length &&
    keysA.every((key, i) => key === keysB[i] && deepEqual(a[key], b[key]))
  );
}

async function main() {
  const logic = await import(pathToFileURL(modulePath).href);
  const vectors = JSON.parse(readFileSync(vectorsPath, "utf8"));
  const operations = {
    paste_change: logic.pasteChange,
    cut_off: logic.cutOffInterval,
    merge_focus: logic.mergeFocusIntervals,
    match_service: logic.matchService,
    create_event_id: logic.createEventId,
    dedupe_events: logic.dedupeEvents,
    check_session_code: logic.checkSessionCode,
    recovery_decision: logic.recoveryDecision,
    off_switch_plan: logic.offSwitchPlan,
  };

  const declared = Object.keys(vectors.schema.operations);
  const missing = declared.filter((op) => typeof operations[op] !== "function");
  if (missing.length > 0) {
    console.log(`Node_Check: no implementation mapped for operation(s): ${missing.join(", ")}`);
    return 1;
  }

  let total = 0;
  let differences = 0;
  for (const [group, list] of Object.entries(vectors.groups)) {
    let groupDifferences = 0;
    list.forEach((vector, index) => {
      total += 1;
      const run = operations[vector.op];
      let actual;
      try {
        actual = typeof run === "function" ? run(vector.input) : undefined;
      } catch {
        actual = undefined;
      }
      if (!deepEqual(actual, vector.expected)) {
        groupDifferences += 1;
        console.log(`DIFFERENCE group=${group} index=${index}`);
      }
    });
    differences += groupDifferences;
    console.log(`${group}: ${list.length} vectors, ${groupDifferences} differences`);
  }
  console.log(`Node_Check: ${total} vectors, ${differences} differences`);
  return differences === 0 ? 0 : 1;
}

main().then(
  (code) => {
    process.exitCode = code;
  },
  (error) => {
    console.log(`Node_Check could not run: ${error.code ?? error.name}`);
    process.exitCode = 1;
  },
);
