/**
 * Desktop shell gate — picker · session restore · Core attach (fork) · Hermes dock.
 * Authority: desktop-runtime §24.1 Stage 3 interactive path.
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { seedWorkspaceForBroker } from "../../stage7/src/keyBroker.js";
import {
  clearSession,
  closeWorkspaceInSession,
  openWorkspaceInSession,
  openWorkspaceWithCore,
  planBoot,
  shellSnapshot,
} from "../src/mainHost.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });

const dataRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-shell-gate-"));
process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const report = {
  programme: "desktop-shell",
  gate: "picker_session_restore_core",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

/** Minimal Hermes /v1/runs stand-in for dock SSE prove. */
function startFakeHermes() {
  let runs = 0;
  const server = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/v1/runs") {
      runs += 1;
      let b = "";
      req.on("data", (c) => (b += c));
      req.on("end", () => {
        res.writeHead(202, { "content-type": "application/json" });
        res.end(JSON.stringify({ run_id: `run_dock_${runs}` }));
      });
      return;
    }
    if (req.method === "GET" && req.url?.includes("/events")) {
      res.writeHead(200, { "content-type": "text/event-stream" });
      const send = (o) => res.write(`data: ${JSON.stringify(o)}\n\n`);
      send({ event: "message.delta", delta: "Inbox " });
      send({ event: "message.delta", delta: "triaged." });
      send({
        event: "run.completed",
        output: "Inbox triaged (hermes mock).",
        usage: {},
      });
      res.end();
      return;
    }
    res.writeHead(404).end();
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      resolve({ server, port, runs: () => runs });
    });
  });
}

let fakeHermes = null;

try {
  fakeHermes = await startFakeHermes();
  process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeHermes.port}`;
  process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = "r".repeat(40);

  clearSession();
  let plan = planBoot();
  check("empty_boot_is_picker", plan.action === "picker" && plan.reason === "empty_registry");

  const corp = seedWorkspaceForBroker({
    name: "Corp Desk",
    product: "corporate",
    env: process.env,
  });
  const edu = seedWorkspaceForBroker({
    name: "Edu Desk",
    product: "education",
    env: process.env,
  });

  plan = planBoot();
  check("two_workspaces_still_picker", plan.action === "picker" && plan.workspaces.length === 2);
  check(
    "picker_lists_both_products",
    plan.workspaces.some((w) => w.product === "corporate") &&
      plan.workspaces.some((w) => w.product === "education")
  );

  const opened = openWorkspaceInSession(corp.id);
  check("open_sets_session", opened.session.last_workspace_id === corp.id);
  check("open_product_corporate", opened.session.last_product === "corporate");

  plan = planBoot();
  check(
    "cold_boot_restores_last",
    plan.action === "restore" && plan.workspace?.id === corp.id,
    plan.reason
  );

  closeWorkspaceInSession();
  plan = planBoot();
  check("close_returns_picker", plan.action === "picker" && plan.workspaces.length === 2);

  openWorkspaceInSession(edu.id);
  plan = planBoot();
  check("restore_switches_to_edu", plan.action === "restore" && plan.workspace?.id === edu.id);

  const { saveSession } = await import("../src/sessionState.js");
  saveSession({ last_workspace_id: "01MISSINGWORKSPACEID0000000", last_product: "corporate" });
  plan = planBoot();
  check("missing_last_falls_to_picker", plan.action === "picker" && plan.reason === "last_workspace_missing");

  openWorkspaceInSession(corp.id);
  const snap = shellSnapshot();
  check("snapshot_no_secrets", !JSON.stringify(snap).includes("MOAT") && snap.action === "restore");

  const withCore = await openWorkspaceWithCore({
    workspaceId: corp.id,
    env: process.env,
    mode: "fork",
  });
  check("core_attach_mode_fork", withCore.core.mode === "fork");
  check(
    "core_attach_ready",
    withCore.core.ready?.external === true && withCore.core.ready?.hasHandler === true
  );
  const mint = await withCore.core.mint({ tenant: corp.id, product: "corporate" });
  check(
    "core_attach_mint",
    mint.core_sign_refused === true && mint.minted === true && mint.verify_ok === true
  );
  let listenedDeltas = 0;
  const offDelta = withCore.core.onDockDelta(() => {
    listenedDeltas += 1;
  });
  const dock = await withCore.core.dockTurn({
    tenant: corp.id,
    product: "corporate",
    page: "email",
    prompt: "Triage unread",
    chat_id: "dock-email",
  });
  if (typeof offDelta === "function") offDelta();
  check(
    "core_dock_turn_hermes",
    dock.ok === true &&
      dock.hermes === true &&
      dock.persisted === true &&
      /hermes mock/i.test(dock.reply || ""),
    JSON.stringify(dock)
  );
  check(
    "core_dock_turn_persisted",
    dock.ok === true && dock.core === true && dock.persisted === true,
    `seq=${dock.assistant_seq}`
  );
  check(
    "core_dock_turn_streamed",
    dock.streamed === true &&
      dock.delta_count >= 2 &&
      listenedDeltas >= 2,
    JSON.stringify({ delta_count: dock.delta_count, listenedDeltas, streamed: dock.streamed })
  );

  // Seed local-first mirrors → page_list (email + calendar)
  process.env.SHINRAI_LOCAL_FIRST = "1";
  const { openLocalChatStore } = await import(
    "../../../BE/src/lib/localFirst/chats.ts"
  );
  const store = openLocalChatStore(corp.id, "corporate", process.env);
  store.upsertInboxThread({
    thread_id: "th_gate_1",
    account_id: "acct_gate",
    subject: "Q3 vendor quote",
    snippet: "Please review the attached quote.",
    unread: 1,
    message_count: 1,
    last_message_at: new Date().toISOString(),
  });
  store.upsertCalendarCal({
    cal_id: "cal_gate",
    title: "Work",
    source: "local",
  });
  const starts = new Date(Date.now() + 3600_000).toISOString();
  const ends = new Date(Date.now() + 7200_000).toISOString();
  store.upsertCalendarEvent({
    event_id: "ev_gate_1",
    cal_id: "cal_gate",
    title: "Design review",
    starts_at: starts,
    ends_at: ends,
    location: "Room A",
  });
  store.upsertMeeting({
    meeting_id: "mtg_gate_1",
    title: "Weekly standup",
    starts_at: starts,
    status: "transcribed",
    has_transcript: 1,
    has_minutes: 0,
  });

  const emailList = await withCore.core.pageList({
    tenant: corp.id,
    product: "corporate",
    page: "email",
  });
  check(
    "page_list_email_mirror",
    emailList.ok === true &&
      emailList.source === "mirror" &&
      emailList.items?.some((it) => /Q3 vendor quote/i.test(it.title)),
    JSON.stringify(emailList)
  );
  const calList = await withCore.core.pageList({
    tenant: corp.id,
    product: "corporate",
    page: "calendar",
  });
  check(
    "page_list_calendar_mirror",
    calList.ok === true &&
      calList.source === "mirror" &&
      calList.items?.some((it) => /Design review/i.test(it.title)),
    JSON.stringify(calList)
  );
  const mtgList = await withCore.core.pageList({
    tenant: corp.id,
    product: "corporate",
    page: "meetings",
  });
  check(
    "page_list_meetings_mirror",
    mtgList.ok === true &&
      mtgList.source === "mirror" &&
      mtgList.items?.some((it) => /Weekly standup/i.test(it.title)),
    JSON.stringify(mtgList)
  );

  const synced = await withCore.core.pageSync({
    tenant: corp.id,
    product: "corporate",
    page: "email",
    mode: "fixture",
    fixture: {
      email: [
        {
          thread_id: "th_sync_1",
          subject: "Synced from fixture",
          snippet: "Mirror sync path",
          unread: 1,
          last_message_at: new Date().toISOString(),
        },
      ],
    },
  });
  check(
    "page_sync_fixture_email",
    synced.ok === true &&
      synced.mode === "fixture" &&
      synced.synced === true &&
      synced.applied?.email >= 1,
    JSON.stringify(synced)
  );
  const afterSync = await withCore.core.pageList({
    tenant: corp.id,
    product: "corporate",
    page: "email",
  });
  check(
    "page_sync_lists_new_thread",
    afterSync.items?.some((it) => /Synced from fixture/i.test(it.title)),
    JSON.stringify(afterSync)
  );

  const liveNoAccount = await withCore.core.pageSync({
    tenant: corp.id,
    product: "corporate",
    page: "email",
    mode: "live",
  });
  check(
    "page_sync_live_no_account_failsoft",
    liveNoAccount.ok === true &&
      liveNoAccount.synced === false &&
      liveNoAccount.reason === "no_account",
    JSON.stringify(liveNoAccount)
  );

  await withCore.core.shutdown();

  report.ok = report.checks.every((c) => c.ok);
  report.metrics = {
    check_count: report.checks.length,
    pass_count: report.checks.filter((c) => c.ok).length,
    hermes_runs: fakeHermes.runs(),
  };
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  console.error(err);
} finally {
  const out = path.join(
    resultsDir,
    `shell-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(
    `\nOK=${report.ok}  ${report.metrics?.pass_count || 0}/${report.checks.length}  → ${out}`
  );
  try {
    if (fakeHermes?.server) fakeHermes.server.close();
  } catch {
    /* ignore */
  }
  try {
    fs.rmSync(dataRoot, { recursive: true, force: true });
  } catch {
    /* ignore */
  }
  process.exit(report.ok ? 0 : 1);
}
