/**
 * Offline mode controller — binds reachability + capability table + queues.
 */
import { featureDegrade, OFFLINE_CAPABILITY_TABLE, resolveOfflineAction } from "./offline.js";
import { OfflineQueue } from "./queue.js";
import { Reachability } from "./reachability.js";

export class OfflineMode {
  constructor({ catalog, probe } = {}) {
    this.reachability = new Reachability({ probe });
    this.queue = catalog ? new OfflineQueue(catalog) : null;
    this.denseCache = new Set(); // query hashes that have local embeddings
  }

  async refresh() {
    return this.reachability.check();
  }

  get online() {
    return this.reachability.state.online;
  }

  get statusReason() {
    return this.reachability.state.reason;
  }

  /** Assert the §18 table shape for CI. */
  capabilityTable() {
    return OFFLINE_CAPABILITY_TABLE.map((c) => ({ ...c }));
  }

  act(capabilityId, ctx = {}) {
    if (this.online) {
      return { allowed: true, mode: "online", reason: null, app_usable: true, feature: capabilityId };
    }
    if (capabilityId === "dense_retrieval" && ctx.queryHash && this.denseCache.has(ctx.queryHash)) {
      return featureDegrade(capabilityId, { ...ctx, denseCacheHit: true });
    }
    return featureDegrade(capabilityId, ctx);
  }

  enqueueIngest(doc) {
    if (this.online) return { status: "immediate" };
    if (!this.queue) throw new Error("no queue");
    return this.queue.enqueueIngest(doc);
  }

  pauseWorkflow(step) {
    if (this.online) return { status: "running" };
    if (!this.queue) throw new Error("no queue");
    return this.queue.enqueueWorkflowStep(step);
  }

  async onReconnect() {
    await this.refresh();
    if (!this.online) return { resumed: 0 };
    const n = this.queue ? this.queue.resumeAll() : 0;
    return { resumed: n };
  }
}

export { resolveOfflineAction, OFFLINE_CAPABILITY_TABLE };
