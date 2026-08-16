/**
 * Attach Stage-12 FleetRssGovernor to product shell Main.
 * Content-free samples only — no workspace/tenant payloads in signals.
 */
import { FleetRssGovernor } from "../../stage12/src/rssGovernor.js";

/**
 * @param {{ getAppMetrics: () => object[], intervalMs?: number }} opts
 */
export function createShellRssAttach(opts) {
  const getAppMetrics = opts.getAppMetrics;
  if (typeof getAppMetrics !== "function") {
    throw new Error("getAppMetrics required");
  }
  const intervalMs = Math.max(250, Number(opts.intervalMs) || 2000);
  const gov = new FleetRssGovernor({ state: "idle_no_workspace" });
  let timer = null;
  let last = null;
  let observations = 0;

  function resolveState({ hasWorkspace = false } = {}) {
    return hasWorkspace ? "one_workspace_idle" : "idle_no_workspace";
  }

  function tick(ctx = {}) {
    const state = resolveState(ctx);
    if (gov.state !== state) gov.setState(state);
    last = gov.observeAppMetrics(getAppMetrics());
    observations += 1;
    return last;
  }

  function start(getContext) {
    stop();
    const sample = () => {
      try {
        tick(typeof getContext === "function" ? getContext() : getContext || {});
      } catch {
        /* fail-soft: RSS must never take down Main */
      }
    };
    sample();
    timer = setInterval(sample, intervalMs);
    if (typeof timer.unref === "function") timer.unref();
  }

  function stop() {
    if (timer) clearInterval(timer);
    timer = null;
  }

  /** Content-free snapshot for IPC / gates. */
  function snapshot() {
    if (!last) return null;
    return {
      state: last.state,
      total_rss: last.total_rss,
      product_rss: last.product_rss,
      footprint_budget: last.footprint_budget,
      footprint_ok: last.footprint_ok,
      hard_ok: last.hard_ok,
      level: last.level,
      action: last.action,
      worst_role: last.worst_role,
      roles: (last.roles || []).map((r) => ({
        role: r.role,
        rss: r.rss,
        level: r.pressure?.level || null,
      })),
      fleet_signals: last.fleet_signals,
      observations,
    };
  }

  return {
    gov,
    tick,
    start,
    stop,
    snapshot,
    getLast: () => last,
    getObservations: () => observations,
  };
}
