/**
 * Unclean-shutdown recovery (§20.2) — Stage 3 slice.
 * Budget: under 800 ms for a small workspace (gate measures).
 */
import fs from "node:fs";
import path from "node:path";
import {
  clearJournalIntents,
  listJournalIntents,
  readMarker,
  writeCleanShutdown,
} from "./markers.js";
import { openWorkspace as stage1Open } from "../../stage1/src/workspace.js";
import { quickCheckOk } from "../../stage1/src/stores.js";

/**
 * Open a workspace with recovery if the clean marker is missing.
 * @returns {{ workspace, recovered: boolean, recovery_ms: number, intents_replayed: number }}
 */
export function openWithRecovery(workspaceId, env = process.env) {
  const t0 = performance.now();
  const opened = stage1Open(workspaceId, env);
  const wp = opened.paths;
  const marker = readMarker(wp.dir);
  let recovered = false;
  let intentsReplayed = 0;

  if (!marker.clean) {
    recovered = true;
    // 1) WAL replay is automatic on open (SQLite)
    // 2) quick_check catalog
    if (!quickCheckOk(opened.catalog)) {
      const err = new Error("catalog quick_check failed — restore backup into NEW id");
      err.code = "CATALOG_CORRUPT";
      opened.catalog.close();
      throw err;
    }
    // 3) Replay journal intents (idempotent) — Stage 3 records replay; Stage 4 applies mutations
    const intents = listJournalIntents(wp.dir);
    const replayLog = [];
    for (const intent of intents) {
      replayLog.push({ id: intent.id, op: intent.op, status: "applied_noop" });
      intentsReplayed += 1;
    }
    fs.mkdirSync(path.join(wp.dir, "journal"), { recursive: true, mode: 0o700 });
    fs.writeFileSync(
      path.join(wp.dir, "journal", "last-replay.json"),
      JSON.stringify({ at: new Date().toISOString(), intents: replayLog }, null, 2) + "\n"
    );
    clearJournalIntents(wp.dir);
    // 4) Light reconcile: derived index stays; precious catalog leads
    // Mark ready — clean marker set when caller closes cleanly
    fs.writeFileSync(
      path.join(wp.dir, "recovery.json"),
      JSON.stringify(
        {
          recovered_at: new Date().toISOString(),
          intents_replayed: intentsReplayed,
          prior_marker: marker,
        },
        null,
        2
      ) + "\n"
    );
  }

  const recovery_ms = performance.now() - t0;
  return {
    workspace: opened,
    recovered,
    recovery_ms,
    intents_replayed: intentsReplayed,
  };
}

export function closeClean(openedWorkspace) {
  const { catalog, paths, wdk } = openedWorkspace;
  try {
    catalog.pragma("wal_checkpoint(TRUNCATE)");
  } catch {
    /* ignore */
  }
  catalog.close();
  if (wdk && Buffer.isBuffer(wdk)) {
    wdk.fill(0);
  }
  writeCleanShutdown(paths.dir);
}
