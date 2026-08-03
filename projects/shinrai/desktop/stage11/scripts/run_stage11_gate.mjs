/**
 * Stage 11 gate — offline capability table as CI scenario + sync/update/telemetry.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { OfflineMode } from "../src/mode.js";
import { OFFLINE_CAPABILITY_TABLE } from "../src/offline.js";
import { SyncManager } from "../src/sync.js";
import { Telemetry } from "../src/telemetry.js";
import { UpdateManager } from "../src/update.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage11-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const report = {
  programme: "phase6-stage11",
  gate: "offline_capability_table_ci",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  metrics: {},
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

try {
  let sparkUp = false;
  const created = createWorkspace({ name: "Stage11 Offline", product: "corporate" });
  const ws = openWorkspace(created.id);
  const mode = new OfflineMode({
    catalog: ws.catalog,
    probe: async () => sparkUp,
  });

  // --- Offline capability table shape (§18) ---
  const table = mode.capabilityTable();
  check("table_row_count_11", table.length === 11, `n=${table.length}`);
  const expected = Object.fromEntries(OFFLINE_CAPABILITY_TABLE.map((c) => [c.id, c.offline]));
  for (const row of table) {
    check(`table_${row.id}`, expected[row.id] === row.offline, row.offline);
  }

  // Start offline
  await mode.refresh();
  check("reachability_offline", mode.online === false && mode.statusReason !== "spark_healthy");

  // Wi-Fi alone ≠ online
  sparkUp = false;
  const link = await mode.reachability.fromOsConnectivity(true);
  check("wifi_not_sufficient", link.online === false);

  // Full capabilities while offline
  for (const id of [
    "open_workspaces_read_docs",
    "chat_history_search",
    "bm25_retrieval",
    "citations_highlights",
    "edit_notes_organize",
    "approve_reject_pending",
  ]) {
    const a = mode.act(id);
    check(`offline_full_${id}`, a.allowed && a.mode === "full" && a.app_usable);
  }

  // Dense: cached only
  const denseMiss = mode.act("dense_retrieval", { queryHash: "q1" });
  check("dense_miss_blocked", !denseMiss.allowed && denseMiss.mode === "cached_queries_only");
  mode.denseCache.add("q1");
  const denseHit = mode.act("dense_retrieval", { queryHash: "q1" });
  check("dense_cache_hit_allowed", denseHit.allowed && denseHit.mode === "cached");

  // Execute approved: local yes, email no
  const localExec = mode.act("execute_approved_action", { actionKind: "local_file_write" });
  const emailExec = mode.act("execute_approved_action", { actionKind: "email_send" });
  check("execute_local_ok", localExec.allowed);
  check("execute_email_blocked", !emailExec.allowed && emailExec.reason === "requires_network_executor");

  // Ingest queued
  const hash = crypto.createHash("sha256").update("doc-bytes").digest("hex");
  const ing = mode.enqueueIngest({ contentHash: hash, path: "flight.pdf", bytes: 12 });
  check("ingest_queued", ing.status === "queued" && ing.extraction === "deferred" && ing.stored);

  // Chat disabled at feature, app still usable
  const chat = mode.act("chat_with_model");
  check("chat_disabled_offline", !chat.allowed && chat.ui === "disable_composer" && chat.app_usable);

  // Workflows paused
  const wf = mode.act("agent_workflows");
  check("workflows_paused", !wf.allowed && wf.resume_on_reconnect === true);
  mode.pauseWorkflow({ workflowId: "wf1", stepKey: "generate", cursor: 2 });
  check("queue_has_pending", mode.queue.pending().length >= 2);

  // Never full-app error
  check("degrade_feature_not_app", chat.app_usable === true && localExec.app_usable !== false);

  // Reconnect resumes queue
  sparkUp = true;
  const resumed = await mode.onReconnect();
  check("reconnect_online", mode.online === true);
  check("queue_resumed", resumed.resumed >= 2, `n=${resumed.resumed}`);

  // --- Sync manager ---
  let polls = 0;
  const sync = new SyncManager({
    intervalMs: 180_000,
    jitterMs: 0,
    onPoll: async () => {
      polls += 1;
      if (polls === 1) return { authError: true };
      return { ok: true };
    },
  });
  check("no_device_to_device_v1", sync.deviceToDeviceEnabled === false);
  const authFail = await sync.tick();
  check("sync_auth_reconnect_affordance", authFail.reconnect && authFail.affordance === "reconnect_connector");
  check("sync_hard_backoff", authFail.backoff_ms >= 60_000);
  const skipped = await sync.tick();
  check("sync_skips_until_reconnect", skipped.skipped === true);
  sync.clearReconnect();
  const okPoll = await sync.tick({ onBattery: true, metered: true });
  check("sync_battery_metered_slows", okPoll.ok && okPoll.next_ms >= 180_000 * 2);

  // --- Update manager ---
  const upd = new UpdateManager({
    currentVersion: "0.1.0",
    schemaVersion: 3,
    cohort: 0,
  });
  check(
    "update_hold_incompatible_schema",
    upd.offerUpdate({ version: "0.2.0", signatureOk: true, minSchemaReadable: 99, rolloutPercent: 100 })
      .action === "hold"
  );
  const staged = upd.offerUpdate({
    version: "0.2.0",
    signatureOk: true,
    minSchemaReadable: 3,
    rolloutPercent: 100,
  });
  check("update_staged_not_replaced", staged.action === "staged");
  check(
    "update_never_mid_session",
    upd.apply({ userRequested: false, quitting: false }).reason === "never_mid_session"
  );
  check("update_apply_on_quit", upd.apply({ quitting: true }).ok === true);
  check("update_rollback_on_crash", upd.recordLaunch({ crashed: true }).action === "rollback");

  const proto = upd.negotiateProtocol(1, 2, 3);
  check("protocol_update_required", proto.mode === "update_required");

  // --- Telemetry ---
  const tel = new Telemetry({ level: "aggregate" });
  check("telemetry_drops_unknown", tel.record("document_title", 1).reason === "unknown_key_dropped");
  check("telemetry_drops_pathlike", tel.record("C:/Users/secret.pdf", 1).recorded === false);
  tel.record("workspace_open_p95_ms", 120);
  tel.record("offline_session_count", 1);
  tel.record("verified_restore_success_rate", 1);
  const inspect = tel.inspectPayload();
  check("telemetry_inspectable", !!inspect.metrics.workspace_open_p95_ms);
  const outbound = tel.outbound();
  check(
    "telemetry_content_free_outbound",
    outbound &&
      !JSON.stringify(outbound).includes("secret") &&
      !JSON.stringify(outbound).includes(".pdf")
  );
  const ent = new Telemetry({ level: "aggregate", enterprise: true });
  check("telemetry_enterprise_default_off", ent.level === "off");

  ws.catalog.close();

  report.metrics.capability_table = table;
  report.ok = report.checks.every((c) => c.ok);
  report.metrics.check_count = report.checks.length;
  report.metrics.pass_count = report.checks.filter((c) => c.ok).length;

  const out = path.join(
    resultsDir,
    `stage11-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(`\nOK=${report.ok}  ${report.metrics.pass_count}/${report.metrics.check_count}  → ${out}`);
  process.exit(report.ok ? 0 : 1);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  const out = path.join(
    resultsDir,
    `stage11-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.error(err);
  process.exit(1);
}
