/**
 * Memory pressure §25 — graduated response at 70 / 85 / 95 % of budget.
 */
export const PROCESS_BUDGETS = Object.freeze({
  main: 128 * 1024 * 1024,
  renderer: 512 * 1024 * 1024,
  core: 384 * 1024 * 1024,
  index_worker: 256 * 1024 * 1024,
  ingest_worker: 192 * 1024 * 1024,
  plugin_host: 64 * 1024 * 1024,
});

export const HARD_CEILING_BYTES = 1.6 * 1024 * 1024 * 1024;

export function pressureAction(usedBytes, budgetBytes) {
  const ratio = usedBytes / budgetBytes;
  if (ratio >= 0.95) {
    return { level: "critical", action: "pause_non_interactive_and_warn", ratio };
  }
  if (ratio >= 0.85) {
    return { level: "high", action: "suspend_lru_workspace", ratio };
  }
  if (ratio >= 0.7) {
    return { level: "elevated", action: "drop_caches", ratio };
  }
  return { level: "normal", action: "none", ratio };
}

export class MemoryManager {
  constructor({ processName = "core", budget = PROCESS_BUDGETS.core } = {}) {
    this.processName = processName;
    this.budget = budget;
    this.cachesDropped = 0;
    this.workspacesSuspended = 0;
    this.nonInteractivePaused = false;
  }

  observe(usedBytes) {
    const p = pressureAction(usedBytes, this.budget);
    if (p.action === "drop_caches") this.cachesDropped += 1;
    if (p.action === "suspend_lru_workspace") this.workspacesSuspended += 1;
    if (p.action === "pause_non_interactive_and_warn") this.nonInteractivePaused = true;
    return p;
  }
}
