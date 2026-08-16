/**
 * Fleet RSS governor — desktop-runtime §1.5 footprint + §25 process budgets.
 *
 * Stage 12 soak asserts Core-plane RSS return-to-baseline. This module is the
 * Electron-shell residual (DT-1 follow-on): classify Main/Renderer/Utility
 * metrics, enforce graduated pressure, and emit content-free fleet signals.
 *
 * §1.5 idle ≤260 MB is the **product plane** (main · renderer · shinrai-core),
 * not Chromium Network/GPU/Storage helpers. Those stay in total_rss / hard ceiling.
 *
 * Hermetic path: callers pass role samples. Electron path: fromAppMetrics().
 */
import {
  HARD_CEILING_BYTES,
  PROCESS_BUDGETS,
  pressureAction,
} from "./pressure.js";

const MB = 1024 * 1024;

/** §1.5 product footprint targets (RSS; mapped vectors counted separately). */
export const FOOTPRINT_STATES = Object.freeze({
  idle_no_workspace: {
    total_rss: 260 * MB,
    roles: { main: 70 * MB, renderer: 130 * MB, core: 60 * MB },
  },
  one_workspace_idle: {
    total_rss: 420 * MB,
    roles: {
      main: 70 * MB,
      renderer: 130 * MB,
      core: 80 * MB,
      index_worker: 90 * MB,
      mapped: 20 * MB,
    },
  },
  active_chat: {
    total_rss: 700 * MB,
    roles: {
      main: 70 * MB,
      renderer: 200 * MB,
      core: 120 * MB,
      index_worker: 120 * MB,
    },
  },
});

/** Roles that count toward §1.5 footprint_ok (not Chromium system utilities). */
export const PRODUCT_FOOTPRINT_ROLES = Object.freeze([
  "main",
  "renderer",
  "core",
  "index_worker",
  "ingest_worker",
  "plugin_host",
]);

export { HARD_CEILING_BYTES, PROCESS_BUDGETS };

const ROLE_ALIASES = Object.freeze({
  browser: "main",
  main: "main",
  tab: "renderer",
  renderer: "renderer",
  // Chromium Utility processes are NOT product Core — name-gate below.
  core: "core",
  index: "index_worker",
  index_worker: "index_worker",
  ingest: "ingest_worker",
  ingest_worker: "ingest_worker",
  plugin: "plugin_host",
  plugin_host: "plugin_host",
  gpu: "gpu",
  utility: "utility",
});

/**
 * Map Electron app.getAppMetrics() row → role.
 * Electron memory.workingSetSize is KiB.
 */
export function classifyAppMetric(row) {
  const type = String(row?.type || "").toLowerCase();
  const name = String(row?.name || row?.serviceName || "").toLowerCase();
  let role = ROLE_ALIASES[type] || (type === "utility" ? "utility" : "other");
  if (/index|dense|vector|sudachi|retrieval/.test(name)) role = "index_worker";
  else if (/ingest|blob|watcher/.test(name)) role = "ingest_worker";
  else if (/plugin|mcp/.test(name)) role = "plugin_host";
  else if (/shinrai-core|catalog/.test(name)) role = "core";

  const wsKb = Number(row?.memory?.workingSetSize ?? row?.memory?.workingSetSizeKB ?? 0);
  const rss =
    Number.isFinite(Number(row?.rss)) && Number(row.rss) > 0
      ? Number(row.rss)
      : Number.isFinite(wsKb) && wsKb > 0
        ? wsKb * 1024
        : 0;

  return {
    role,
    pid: row?.pid ?? null,
    type: row?.type || null,
    name: row?.name || row?.serviceName || null,
    rss,
  };
}

export function fromAppMetrics(metrics) {
  return (metrics || [])
    .map(classifyAppMetric)
    .filter((s) => s.rss > 0 || (s.role !== "other" && s.role !== "utility"));
}

/**
 * Evaluate fleet RSS against footprint state + per-process heap budgets.
 * `mappedBytes` are page-cache backed and excluded from the 1.6 GB hard ceiling.
 * footprint_ok uses product-plane RSS only (§1.5 breakdown).
 */
export function evaluateFleet(samples, {
  state = "idle_no_workspace",
  mappedBytes = 0,
} = {}) {
  const footprint = FOOTPRINT_STATES[state] || FOOTPRINT_STATES.idle_no_workspace;
  const byRole = Object.create(null);
  let totalRss = 0;
  let productRss = 0;
  const productRoleSet = new Set(PRODUCT_FOOTPRINT_ROLES);

  for (const s of samples || []) {
    const raw = String(s.role || "").toLowerCase();
    const role = ROLE_ALIASES[raw] || raw || "other";
    const rss = Math.max(0, Number(s.rss) || 0);
    totalRss += rss;
    if (productRoleSet.has(role)) productRss += rss;
    if (!byRole[role]) byRole[role] = { role, rss: 0, pids: [] };
    byRole[role].rss += rss;
    if (s.pid != null) byRole[role].pids.push(s.pid);
  }

  const roles = [];
  let worst = { level: "normal", action: "none", ratio: 0, role: null };
  const levelRank = { normal: 0, elevated: 1, high: 2, critical: 3 };

  for (const [role, agg] of Object.entries(byRole)) {
    if (role === "gpu" || role === "other" || role === "mapped" || role === "utility") continue;
    const budget = PROCESS_BUDGETS[role];
    if (!budget) {
      roles.push({ ...agg, budget: null, pressure: null });
      continue;
    }
    const pressure = pressureAction(agg.rss, budget);
    roles.push({ ...agg, budget, pressure });
    if (levelRank[pressure.level] > levelRank[worst.level]) {
      worst = { ...pressure, role };
    }
  }

  const footprintOk = productRss <= footprint.total_rss;
  const residentExcludingMaps = Math.max(0, totalRss - Math.max(0, mappedBytes));
  const hardOk = residentExcludingMaps <= HARD_CEILING_BYTES;

  let fleetAction = worst.action;
  let fleetLevel = worst.level;
  if (!hardOk) {
    fleetLevel = "critical";
    fleetAction = "forced_workspace_unload";
  } else if (!footprintOk && levelRank[fleetLevel] < levelRank.elevated) {
    fleetLevel = "elevated";
    fleetAction = fleetAction === "none" ? "drop_caches" : fleetAction;
  }

  return {
    state,
    total_rss: totalRss,
    product_rss: productRss,
    footprint_budget: footprint.total_rss,
    footprint_ok: footprintOk,
    mapped_bytes: mappedBytes,
    resident_excluding_maps: residentExcludingMaps,
    hard_ceiling: HARD_CEILING_BYTES,
    hard_ok: hardOk,
    ok: footprintOk && hardOk && fleetLevel === "normal",
    level: fleetLevel,
    action: fleetAction,
    worst_role: worst.role,
    roles,
    /** Content-free counters for FleetTelemetry. */
    fleet_signals: {
      rss_total_mb: Math.round(totalRss / MB),
      rss_product_mb: Math.round(productRss / MB),
      rss_footprint_ok: footprintOk ? 1 : 0,
      rss_hard_ok: hardOk ? 1 : 0,
      rss_pressure_level: fleetLevel,
    },
  };
}

export class FleetRssGovernor {
  constructor({ state = "idle_no_workspace" } = {}) {
    this.state = state;
    this.last = null;
  }

  setState(state) {
    if (!FOOTPRINT_STATES[state]) {
      throw new Error(`unknown footprint state: ${state}`);
    }
    this.state = state;
  }

  /** Hermetic / injected samples: [{ role, rss, pid? }] */
  observe(samples, { mappedBytes = 0 } = {}) {
    this.last = evaluateFleet(samples, { state: this.state, mappedBytes });
    return this.last;
  }

  /** Electron Main: pass app.getAppMetrics() */
  observeAppMetrics(metrics, opts) {
    return this.observe(fromAppMetrics(metrics), opts);
  }
}
