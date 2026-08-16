/**
 * Stage 8 gate — flag-gated orchestrator + Hermes transcript equivalence + mint parity.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { DualOrchestratorError, armTurn, desktopOrchestratorEnabled, ownerForToolLoop } from "../src/flag.js";
import { listCorpus, loadFixture, loadHermesGolden, runHermesOracle } from "../src/hermesOracle.js";
import { DesktopOrchestrator } from "../src/orchestrator.js";
import { transcriptsEquivalent } from "../src/transcript.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage8-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const report = {
  programme: "phase6-stage8",
  gate: "agent_orchestrator_hermes_transcript_parity",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  checks: [],
  metrics: { corpus: [] },
  ok: false,
};

function check(name, ok, detail = "") {
  report.checks.push({ name, ok: !!ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
  if (!ok) throw new Error(`check failed: ${name}`);
}

try {
  const corpusFiles = listCorpus();
  check("corpus_nonempty", corpusFiles.length >= 7, `n=${corpusFiles.length}`);

  // --- Flag default OFF → Hermes owner ---
  delete process.env.DESKTOP_AGENT_ORCHESTRATOR;
  check("flag_default_off", !desktopOrchestratorEnabled());
  check("tool_loop_owner_hermes_default", ownerForToolLoop() === "hermes");

  const created = createWorkspace({ name: "Stage8", product: "corporate" });
  let ws = openWorkspace(created.id);

  // Hermes oracle path works under flag OFF
  const sample = loadFixture(corpusFiles[0]);
  const hermesRun = runHermesOracle(sample, process.env);
  check("hermes_oracle_flag_off", hermesRun.arm.started() === "hermes");
  check("hermes_events_present", hermesRun.events.length >= 2);

  // Desktop refuses when flag OFF
  const orchOff = new DesktopOrchestrator({
    catalog: ws.catalog,
    wdk: ws.wdk,
    workspaceId: ws.id,
    product: "corporate",
    env: { ...process.env },
  });
  let refused = false;
  try {
    orchOff.runTurn({ message: "hi", plan: [] });
  } catch (err) {
    refused = err.code === "FLAG_OFF";
  }
  check("desktop_refuses_when_flag_off", refused);

  // Dual-start fail-closed
  const arm = armTurn("hermes");
  arm.startHermes();
  let dual = false;
  try {
    arm.startDesktop();
  } catch (err) {
    dual = err instanceof DualOrchestratorError || err.code === "desktop.dual_orchestrator";
  }
  check("dual_orchestrator_fail_closed", dual);

  // Wrong-arm fail-closed
  const arm2 = armTurn("desktop");
  let wrong = false;
  try {
    arm2.startHermes();
  } catch (err) {
    wrong = err instanceof DualOrchestratorError;
  }
  check("wrong_arm_fail_closed", wrong);

  // --- Flag ON → desktop path + transcript equivalence ---
  process.env.DESKTOP_AGENT_ORCHESTRATOR = "1";
  check("flag_on", desktopOrchestratorEnabled());
  check("tool_loop_owner_desktop", ownerForToolLoop() === "desktop");

  ws.catalog.close();
  ws = openWorkspace(created.id);

  let equivPass = 0;
  for (const file of corpusFiles) {
    const fx = loadFixture(file);
    const product = fx.product || "corporate";
    // Education wall needs education product workspace handle — recreate mint bridge via orch product
    const orch = new DesktopOrchestrator({
      catalog: ws.catalog,
      wdk: ws.wdk,
      workspaceId: ws.id,
      product,
      env: process.env,
    });
    const desktop = orch.runTurn({
      message: fx.message,
      plan: fx.plan || [],
      budget: fx.budget || {},
    });
    check(
      `desktop_status_${fx.id}`,
      desktop.status === fx.expected_status,
      `${desktop.status} vs ${fx.expected_status}`
    );

    const golden = loadHermesGolden(fx);
    const eq = transcriptsEquivalent(golden, desktop.events);
    report.metrics.corpus.push({
      id: fx.id,
      equivalent: eq.ok,
      reason: eq.reason || "",
      desktop_status: desktop.status,
    });
    check(`transcript_equiv_${fx.id}`, eq.ok, eq.reason || "match");
    equivPass += 1;

    // Mint UI surface: no token
    const drafts = desktop.events.filter((e) => e.type === "approval_draft");
    for (const d of drafts) {
      check(
        `no_token_ui_${fx.id}`,
        !Object.prototype.hasOwnProperty.call(d, "token") || d.token == null
      );
    }
  }
  check("all_corpus_equivalent", equivPass === corpusFiles.length, `${equivPass}/${corpusFiles.length}`);

  // --- Mint → approve once (Stage 7 bridge) + replay 409 ---
  const mintOrch = new DesktopOrchestrator({
    catalog: ws.catalog,
    wdk: ws.wdk,
    workspaceId: ws.id,
    product: "corporate",
    env: process.env,
  });
  const minted = mintOrch.runTurn({
    message: "send",
    plan: [
      {
        name: "shinrai_send_email",
        args: { to: "a@b.c", subject: "s", body: "b" },
      },
    ],
  });
  check("mint_awaiting", minted.status === "awaiting_approval" && !!minted.draft_id);
  let execN = 0;
  mintOrch.mintBridge.moat.approve(minted.draft_id, {
    executor: () => {
      execN += 1;
      return { ok: true };
    },
  });
  check("mint_approve_once", execN === 1);
  let replay = false;
  try {
    mintOrch.mintBridge.moat.approve(minted.draft_id, {
      executor: () => {
        execN += 1;
        return { ok: true };
      },
    });
  } catch (err) {
    replay = err.status === 409 || err.code === "NOT_PENDING";
  }
  check("mint_replay_409", replay && execN === 1);

  // --- Durability: AwaitingApproval re-present after "reopen" ---
  const cards = mintOrch.recoverApprovals();
  // approved workflow is done — mint another and recover
  const pending = mintOrch.runTurn({
    message: "cal",
    plan: [
      {
        name: "shinrai_create_event",
        args: { title: "T", start: "2026-08-03T12:00:00Z", end: "2026-08-03T12:30:00Z" },
      },
    ],
  });
  check("durability_awaiting_status", pending.status === "awaiting_approval");
  const recovered = mintOrch.recoverApprovals();
  const hit = recovered.find((r) => r.workflow_id === pending.workflowId);
  check(
    "durability_re_present_card",
    !!hit && hit.draft_id === pending.draft_id && hit.card?.re_presented === true
  );

  // Running step resume policy
  const wfId = mintOrch.workflows.create({ recipeId: "agent.tool_loop_v1" });
  mintOrch.workflows.setStatus(wfId, "running");
  mintOrch.workflows.beginStep(wfId, "tool_crash", {
    idempotencyKey: `${wfId}:tool_crash`,
    input: { name: "shinrai_brain_search" },
  });
  // leave running (simulate kill)
  const policy = mintOrch.resumeRunningStep(wfId, "tool_crash");
  check("durability_rerun_idempotent", policy.action === "rerun_idempotent");

  // Done steps trusted
  mintOrch.workflows.completeStep(wfId, "tool_crash", { ok: true });
  check("durability_trust_done", mintOrch.resumeRunningStep(wfId, "tool_crash").action === "trust_done");

  // BE strangler cutover: agent.tool_loop_v1 → sil after Phase 6 Stage 8 + exit ARB
  const stranglerPath = path.resolve(root, "../../BE/src/lib/silStrangler.ts");
  const stranglerSrc = fs.readFileSync(stranglerPath, "utf8");
  check(
    "be_matrix_tool_loop_cutover_sil",
    /"agent\.tool_loop_v1"\s*:\s*"sil"/.test(stranglerSrc),
    "P5-C7 tool-loop mint → SIL when SIL_ORCHESTRATOR=1"
  );

  ws.catalog.close();

  report.ok = report.checks.every((c) => c.ok);
  report.metrics.check_count = report.checks.length;
  report.metrics.pass_count = report.checks.filter((c) => c.ok).length;
  report.metrics.corpus_size = corpusFiles.length;

  const out = path.join(
    resultsDir,
    `stage8-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(`\nOK=${report.ok}  ${report.metrics.pass_count}/${report.metrics.check_count}  → ${out}`);
  process.exit(report.ok ? 0 : 1);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  const out = path.join(
    resultsDir,
    `stage8-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.error(err);
  process.exit(1);
}
