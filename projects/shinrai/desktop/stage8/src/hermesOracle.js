/**
 * Hermes oracle — fixed golden transcripts for Stage 8 equivalence.
 * Live Hermes is not required on the laptop gate.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { armTurn, ownerForToolLoop } from "./flag.js";

const here = path.dirname(fileURLToPath(import.meta.url));
export const CORPUS_DIR = path.resolve(here, "../fixtures/transcript-corpus");

export function listCorpus() {
  return fs
    .readdirSync(CORPUS_DIR)
    .filter((f) => f.endsWith(".json"))
    .map((f) => path.join(CORPUS_DIR, f))
    .sort();
}

export function loadFixture(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

export function loadHermesGolden(fixture) {
  const events = fixture.hermes_events;
  if (!Array.isArray(events)) throw new Error(`fixture ${fixture.id}: missing hermes_events`);
  for (const ev of events) {
    if (ev.type === "approval_draft" && Object.prototype.hasOwnProperty.call(ev, "token")) {
      throw new Error(`Hermes oracle fixture ${fixture.id} leaks token on approval_draft`);
    }
  }
  return events;
}

/** Hermes path when flag OFF — arms hermes and returns golden events. */
export function runHermesOracle(fixture, env = process.env) {
  const owner = ownerForToolLoop(env);
  const arm = armTurn(owner);
  arm.startHermes();
  return { events: loadHermesGolden(fixture), arm, status: fixture.expected_status || "ok" };
}
