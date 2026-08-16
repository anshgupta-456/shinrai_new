/**
 * F9 desktop arbiter half — local resources ONLY (§17 + feasibility F9).
 *
 * Server-side GPU admission is the single final authority for Spark work.
 * This arbiter must NEVER attempt fairness with other users or admit GPU/Spark jobs.
 * Scope: CPU, disk, local network concurrency, battery/thermal/idle policy.
 */
export const PRIORITY = Object.freeze({
  P0: 0, // Interactive
  P1: 1, // Responsive
  P2: 2, // Foreground bulk
  P3: 3, // Background
  P4: 4, // Maintenance
});

const LOCAL_KINDS = new Set([
  "local_cpu",
  "local_disk",
  "local_index",
  "local_ingest",
  "local_backup",
  "local_fts",
]);

const REMOTE_KINDS = new Set(["gpu", "spark", "embed_remote", "llm", "asr_remote"]);

export class LocalArbiter {
  /**
   * @param {object} signals
   * @param {'ac'|'battery'} [signals.power]
   * @param {number} [signals.batteryPct]
   * @param {boolean} [signals.focused]
   * @param {number} [signals.idleMs]
   * @param {number} [signals.freeDiskGb]
   * @param {boolean} [signals.userActive] input within 3s
   * @param {'ok'|'elevated'|'critical'} [signals.thermal]
   */
  constructor(signals = {}) {
    this.signals = {
      power: "ac",
      batteryPct: 100,
      focused: true,
      idleMs: 0,
      freeDiskGb: 50,
      userActive: false,
      thermal: "ok",
      ...signals,
    };
    this._inflight = new Map(); // id -> class
    this._log = [];
  }

  updateSignals(partial) {
    Object.assign(this.signals, partial);
  }

  /**
   * @param {{ id: string, class: string, kind: string }} job
   * @returns {{ admitted: boolean, reason: string }}
   */
  admit(job) {
    const decision = this.#decide(job);
    this._log.push({
      at: new Date().toISOString(),
      job: { id: job.id, class: job.class, kind: job.kind },
      ...decision,
      signals: { ...this.signals },
    });
    if (decision.admitted) {
      this._inflight.set(job.id, job.class);
    }
    return decision;
  }

  complete(id) {
    this._inflight.delete(id);
  }

  decisions() {
    return this._log.slice();
  }

  #decide(job) {
    if (!job || !job.id || !job.class || !job.kind) {
      return { admitted: false, reason: "BAD_JOB" };
    }
    if (!(job.class in PRIORITY)) {
      return { admitted: false, reason: "BAD_CLASS" };
    }
    if (REMOTE_KINDS.has(job.kind)) {
      // F9 boundary — explainable denial
      return { admitted: false, reason: "REMOTE_SCHEDULER_AUTHORITY" };
    }
    if (!LOCAL_KINDS.has(job.kind)) {
      return { admitted: false, reason: "UNKNOWN_KIND" };
    }

    const s = this.signals;
    const cls = PRIORITY[job.class];

    if (s.freeDiskGb < 0.5) {
      return { admitted: false, reason: "DISK_READ_ONLY" };
    }
    if (s.freeDiskGb < 2 && (job.kind === "local_ingest" || job.kind === "local_backup")) {
      return { admitted: false, reason: "DISK_LOW_INGEST_STOP" };
    }

    // P4: AC + idle 5 min + unfocused
    if (cls === PRIORITY.P4) {
      if (s.power !== "ac") {
        return { admitted: false, reason: "P4_REQUIRES_AC" };
      }
      if (s.focused) {
        return { admitted: false, reason: "P4_REQUIRES_UNFOCUSED" };
      }
      if (s.idleMs < 5 * 60 * 1000) {
        return { admitted: false, reason: "P4_REQUIRES_IDLE" };
      }
    }

    // P3: pause below 25% battery
    if (cls === PRIORITY.P3 && s.power === "battery" && s.batteryPct < 25) {
      return { admitted: false, reason: "P3_BATTERY_FLOOR" };
    }

    // Thermal critical: pause P2 and below
    if (s.thermal === "critical" && cls >= PRIORITY.P2) {
      return { admitted: false, reason: "THERMAL_CRITICAL" };
    }

    // User activity pins P2+ to one concurrent
    if (s.userActive && cls >= PRIORITY.P2) {
      const bulk = [...this._inflight.values()].filter(
        (c) => PRIORITY[c] >= PRIORITY.P2
      ).length;
      if (bulk >= 1) {
        return { admitted: false, reason: "USER_ACTIVE_BULK_CAP" };
      }
    }

    // Preemption: P0 always admits (interactive)
    if (cls === PRIORITY.P0) {
      return { admitted: true, reason: "P0_INTERACTIVE" };
    }

    return { admitted: true, reason: "LOCAL_OK" };
  }
}
