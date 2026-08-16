/**
 * DT-2 background compact scheduler (desktop-runtime §8.3).
 *
 * Rules:
 * - Compact only when tombstone ratio ≥ DenseIndex threshold (default 20%).
 * - Compact only on AC power (never on battery).
 * - Always uses CoW `DenseIndex.compact()` — never mutates a mapped generation.
 * - Does not GC prior generations by default (reader epochs own that).
 *
 * Stage 3 LocalArbiter treats this as P4 local_index maintenance when wired via
 * {@link IndexCompactJob}; this module stays hermetic (injectable power signal).
 */
export class CompactScheduler {
  /**
   * @param {object} opts
   * @param {import('./dense.js').DenseIndex} opts.index
   * @param {number} [opts.intervalMs] background poll interval when start() is used
   * @param {boolean} [opts.gcPrior] if true, compact() may GC older gens (tests / idle only)
   * @param {(result: object) => void} [opts.onResult]
   */
  constructor({ index, intervalMs = 60_000, gcPrior = false, onResult = null } = {}) {
    if (!index || typeof index.compact !== "function") {
      throw new Error("CompactScheduler requires a DenseIndex with compact()");
    }
    this.index = index;
    this.intervalMs = intervalMs;
    this.gcPrior = gcPrior;
    this.onResult = onResult;
    this._timer = null;
    this.lastResult = null;
    this.runs = 0;
  }

  /**
   * One maintenance tick.
   * @param {{ power?: 'ac'|'battery' }} [signals]
   */
  tick({ power = "ac" } = {}) {
    if (power !== "ac") {
      this.lastResult = { skipped: true, reason: "battery", power };
      this.onResult?.(this.lastResult);
      return this.lastResult;
    }
    if (!this.index.shouldCompact()) {
      this.lastResult = {
        skipped: true,
        reason: "below_threshold",
        ratio: this.index.tombstoneRatio(),
        power,
      };
      this.onResult?.(this.lastResult);
      return this.lastResult;
    }

    const compactResult = this.index.compact({ force: false, gcPrior: this.gcPrior });
    this.runs += 1;
    this.lastResult = {
      skipped: false,
      power,
      ...compactResult,
    };
    this.onResult?.(this.lastResult);
    return this.lastResult;
  }

  /** Start periodic ticks (Node timer). Inject power via setPower between ticks. */
  start({ power = "ac" } = {}) {
    this._power = power;
    if (this._timer) return;
    this._timer = setInterval(() => {
      this.tick({ power: this._power });
    }, this.intervalMs);
    if (typeof this._timer.unref === "function") this._timer.unref();
  }

  setPower(power) {
    this._power = power;
  }

  stop() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  }
}
