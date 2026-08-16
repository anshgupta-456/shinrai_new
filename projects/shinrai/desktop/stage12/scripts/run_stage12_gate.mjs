/**
 * Stage 12 gate — 200 open/close → baseline RSS; chaos; fleet telemetry; minimum spec.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createWorkspace, openWorkspace } from "../../stage1/src/workspace.js";
import { chaosDeleteDerivedIndex, chaosDirtyClose, chaosThrowMidOpen } from "../src/chaos.js";
import { FleetTelemetry } from "../src/fleetTelemetry.js";
import { assertMinimumSpecPublished, MINIMUM_SPEC } from "../src/minimumSpec.js";
import { MemoryManager, PROCESS_BUDGETS, pressureAction } from "../src/pressure.js";
import { forceGc, returnedToBaseline, sampleMemory } from "../src/rss.js";
import { runOpenCloseSoak } from "../src/soak.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const dataRoot = path.join(root, ".tmp", `stage12-gate-${Date.now()}`);
const resultsDir = path.join(root, "results");
fs.mkdirSync(resultsDir, { recursive: true });
fs.mkdirSync(dataRoot, { recursive: true });

process.env.SHINRAI_DATA_ROOT = dataRoot;
process.env.SHINRAI_DEVICE_KEY_PLAIN = "1";

const CYCLES = Number(process.env.SHINRAI_STAGE12_CYCLES || 200);

const report = {
  programme: "phase6-stage12",
  gate: "soak_200_open_close_baseline_rss",
  os: process.platform,
  generated_at: new Date().toISOString(),
  data_root: dataRoot,
  cycles: CYCLES,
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
  // Warmup: one create/open/close so native modules settle
  const warm = createWorkspace({ name: "Warm", product: "corporate" });
  const wws = openWorkspace(warm.id);
  wws.catalog.close();
  forceGc();
  await new Promise((r) => setTimeout(r, 100));

  const baseline = sampleMemory();
  report.metrics.baseline = baseline;
  check("baseline_sampled", baseline.rss > 0, `rss=${baseline.rss}`);

  // --- 200 open/close soak ---
  console.log(`\n… soak ${CYCLES} open/close cycles …`);
  const soak = await runOpenCloseSoak({ cycles: CYCLES, poolSize: 5 });
  check("soak_cycles_complete", soak.stats.cycles === CYCLES, JSON.stringify(soak.stats));
  check("soak_zero_errors", soak.stats.errors === 0);

  forceGc();
  await new Promise((r) => setTimeout(r, 200));
  const after = sampleMemory();
  report.metrics.after_soak = after;
  const ret = returnedToBaseline(baseline, after);
  report.metrics.baseline_return = ret;
  check(
    "rss_returned_to_baseline",
    ret.ok,
    `delta=${ret.delta} base=${ret.baseline_rss} after=${ret.after_rss}`
  );

  // --- Memory pressure ladder ---
  const budget = PROCESS_BUDGETS.core;
  check("pressure_70_drop_caches", pressureAction(budget * 0.71, budget).action === "drop_caches");
  check("pressure_85_suspend_lru", pressureAction(budget * 0.86, budget).action === "suspend_lru_workspace");
  check(
    "pressure_95_pause",
    pressureAction(budget * 0.96, budget).action === "pause_non_interactive_and_warn"
  );
  const mm = new MemoryManager({ processName: "core" });
  mm.observe(budget * 0.72);
  mm.observe(budget * 0.9);
  mm.observe(budget * 0.97);
  check("pressure_manager_tracks", mm.cachesDropped >= 1 && mm.workspacesSuspended >= 1 && mm.nonInteractivePaused);

  // --- Chaos ---
  const dirty = chaosDirtyClose();
  check("chaos_dirty_close_recovers", dirty.ok);

  const derived = chaosDeleteDerivedIndex();
  check("chaos_derived_index_rebuildable", derived.ok && derived.rebuildable);

  const mid = chaosThrowMidOpen(() => openWorkspace(warm.id));
  check("chaos_mid_open_closes_handle", mid.ok && mid.closed);

  // --- Fleet RSS governor (DT-1 Electron-shell residual; hermetic) ---
  const { FleetRssGovernor, FOOTPRINT_STATES, fromAppMetrics, HARD_CEILING_BYTES } =
    await import("../src/rssGovernor.js");
  check("footprint_idle_budget", FOOTPRINT_STATES.idle_no_workspace.total_rss === 260 * 1024 * 1024);
  check("hard_ceiling_1_6gb", HARD_CEILING_BYTES === 1.6 * 1024 * 1024 * 1024);

  const gov = new FleetRssGovernor({ state: "idle_no_workspace" });
  const idleOk = gov.observe([
    { role: "main", rss: 50 * 1024 * 1024, pid: 1 },
    { role: "renderer", rss: 100 * 1024 * 1024, pid: 2 },
    { role: "core", rss: 55 * 1024 * 1024, pid: 3 },
  ]);
  check(
    "fleet_rss_idle_ok",
    idleOk.ok && idleOk.level === "normal" && idleOk.footprint_ok,
    `total=${idleOk.total_rss} level=${idleOk.level}`
  );

  const elevated = gov.observe([
    { role: "main", rss: 100 * 1024 * 1024 },
    { role: "renderer", rss: 200 * 1024 * 1024 },
    { role: "core", rss: 80 * 1024 * 1024 },
  ]);
  check(
    "fleet_rss_idle_over_footprint",
    elevated.footprint_ok === false && elevated.action === "drop_caches",
    `total=${elevated.total_rss} action=${elevated.action}`
  );

  gov.setState("one_workspace_idle");
  const rolePressure = gov.observe([
    { role: "core", rss: PROCESS_BUDGETS.core * 0.86 },
    { role: "main", rss: 40 * 1024 * 1024 },
    { role: "renderer", rss: 80 * 1024 * 1024 },
    { role: "index_worker", rss: 50 * 1024 * 1024 },
  ]);
  check(
    "fleet_rss_role_suspend",
    rolePressure.level === "high" &&
      rolePressure.action === "suspend_lru_workspace" &&
      rolePressure.worst_role === "core",
    `level=${rolePressure.level} role=${rolePressure.worst_role}`
  );

  const hard = gov.observe(
    [{ role: "core", rss: 1.7 * 1024 * 1024 * 1024 }],
    { mappedBytes: 0 }
  );
  check(
    "fleet_rss_hard_unload",
    hard.hard_ok === false && hard.action === "forced_workspace_unload",
    `resident=${hard.resident_excluding_maps}`
  );
  const hardMapsOk = gov.observe(
    [{ role: "core", rss: 1.7 * 1024 * 1024 * 1024 }],
    { mappedBytes: 600 * 1024 * 1024 }
  );
  check(
    "fleet_rss_maps_excluded_from_ceiling",
    hardMapsOk.hard_ok === true,
    `resident=${hardMapsOk.resident_excluding_maps}`
  );

  const classified = fromAppMetrics([
    { type: "Browser", pid: 10, memory: { workingSetSize: 50 * 1024 } },
    { type: "Tab", pid: 11, memory: { workingSetSize: 120 * 1024 } },
    {
      type: "Utility",
      name: "shinrai-core",
      pid: 12,
      memory: { workingSetSize: 60 * 1024 },
    },
    {
      type: "Utility",
      serviceName: "shinrai-index-worker",
      pid: 13,
      memory: { workingSetSize: 40 * 1024 },
    },
    {
      type: "Utility",
      name: "Network Service",
      pid: 14,
      memory: { workingSetSize: 30 * 1024 },
    },
  ]);
  check(
    "app_metrics_role_map",
    classified.map((c) => c.role).join(",") ===
      "main,renderer,core,index_worker,utility",
    classified.map((c) => `${c.role}:${c.rss}`).join("|")
  );

  gov.setState("idle_no_workspace");
  const withHelpers = gov.observe([
    { role: "main", rss: 50 * 1024 * 1024 },
    { role: "renderer", rss: 100 * 1024 * 1024 },
    { role: "utility", rss: 80 * 1024 * 1024 },
  ]);
  check(
    "footprint_excludes_chromium_utility",
    withHelpers.footprint_ok === true &&
      withHelpers.product_rss === 150 * 1024 * 1024 &&
      withHelpers.total_rss === 230 * 1024 * 1024,
    `product=${withHelpers.product_rss} total=${withHelpers.total_rss}`
  );

  // --- Fleet telemetry ---
  const fleet = new FleetTelemetry({ version: "0.1.0-stage12", cohort: "1pct" });
  fleet.set("soak_rss_delta_bytes", ret.delta);
  fleet.incr("migration_success_rate", 1);
  fleet.set("platform", process.platform);
  check("fleet_rejects_path", fleet.set("C:/Users/secret/doc.pdf", 1) === false);
  const snap = fleet.snapshot();
  check(
    "fleet_payload_content_free",
    !JSON.stringify(snap).includes("secret") && snap.version === "0.1.0-stage12"
  );
  for (const [k, v] of Object.entries(idleOk.fleet_signals)) {
    fleet.set(k, v);
  }
  const fleetSnap2 = fleet.snapshot();
  check(
    "fleet_rss_signals_allowlisted",
    fleetSnap2.rss_footprint_ok === 1 && typeof fleetSnap2.rss_total_mb === "number"
  );

  // --- Minimum spec published ---
  check("minimum_spec_published", assertMinimumSpecPublished(MINIMUM_SPEC));
  check("minimum_spec_4c_8gb_10gb", MINIMUM_SPEC.minimum.cores === 4 && MINIMUM_SPEC.minimum.ram_gb === 8);
  const specOut = path.join(resultsDir, "minimum-spec.json");
  fs.writeFileSync(specOut, JSON.stringify(MINIMUM_SPEC, null, 2) + "\n");
  check("minimum_spec_artifact", fs.existsSync(specOut));

  report.ok = report.checks.every((c) => c.ok);
  report.metrics.check_count = report.checks.length;
  report.metrics.pass_count = report.checks.filter((c) => c.ok).length;
  report.metrics.soak_stats = soak.stats;

  const out = path.join(
    resultsDir,
    `stage12-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.log(`\nOK=${report.ok}  ${report.metrics.pass_count}/${report.metrics.check_count}  → ${out}`);
  process.exit(report.ok ? 0 : 1);
} catch (err) {
  report.ok = false;
  report.error = String(err?.stack || err);
  const out = path.join(
    resultsDir,
    `stage12-gate-${process.platform}-${new Date().toISOString().slice(0, 10)}.json`
  );
  fs.writeFileSync(out, JSON.stringify(report, null, 2) + "\n");
  console.error(err);
  process.exit(1);
}
