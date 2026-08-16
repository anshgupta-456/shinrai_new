/**
 * Wire DT-2 CompactScheduler through Stage 3 LocalArbiter (F9).
 *
 * Compaction is P4 local_index maintenance: arbiter enforces AC + unfocused + idle;
 * CompactScheduler enforces AC + ≥20% tombstones and always uses CoW publish.
 */
import { LocalArbiter, PRIORITY } from "../../stage3/src/arbiter.js";
import { CompactScheduler } from "./compactScheduler.js";

export { LocalArbiter, PRIORITY };

/**
 * @param {object} opts
 * @param {import('./dense.js').DenseIndex} opts.index
 * @param {LocalArbiter} [opts.arbiter]
 * @param {CompactScheduler} [opts.scheduler]
 * @param {string} [opts.jobClass] default P4
 */
export class IndexCompactJob {
  constructor({
    index,
    arbiter = null,
    scheduler = null,
    jobClass = "P4",
    jobKind = "local_index",
  } = {}) {
    if (!index) throw new Error("IndexCompactJob requires DenseIndex");
    this.index = index;
    this.arbiter = arbiter || new LocalArbiter({ power: "ac" });
    this.scheduler = scheduler || new CompactScheduler({ index, gcPrior: false });
    this.jobClass = jobClass;
    this.jobKind = jobKind;
  }

  /**
   * Admit via arbiter, then tick CompactScheduler with arbiter power signal.
   * @param {{ id?: string }} [opts]
   */
  run({ id = `compact-${Date.now()}` } = {}) {
    const decision = this.arbiter.admit({
      id,
      class: this.jobClass,
      kind: this.jobKind,
    });
    if (!decision.admitted) {
      return {
        skipped: true,
        layer: "arbiter",
        reason: decision.reason,
        admitted: false,
      };
    }
    try {
      const power = this.arbiter.signals.power || "ac";
      const tick = this.scheduler.tick({ power });
      return {
        admitted: true,
        layer: tick.skipped ? "scheduler" : "compact",
        ...tick,
      };
    } finally {
      this.arbiter.complete(id);
    }
  }
}
