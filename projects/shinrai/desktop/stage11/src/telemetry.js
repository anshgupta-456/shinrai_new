/**
 * Telemetry §23 — content-free by construction; aggregate locally; opt-in levels.
 */
const ALLOWLIST = new Set([
  "workspace_open_p50_ms",
  "workspace_open_p95_ms",
  "retrieval_local_p95_ms",
  "ingest_throughput",
  "ingest_fail_rate",
  "rss_p95_mb",
  "crash_rate",
  "migration_success_rate",
  "offline_session_count",
  "offline_session_duration_s",
  "backup_success_rate",
  "verified_restore_success_rate",
]);

export const TELEMETRY_LEVELS = Object.freeze(["off", "aggregate", "diagnostic"]);

export class Telemetry {
  constructor({ level = "aggregate", enterprise = false } = {}) {
    // Enterprise defaults off unless IT enables
    this.level = enterprise && level === "aggregate" ? "off" : level;
    if (!TELEMETRY_LEVELS.includes(this.level)) this.level = "off";
    this._day = Object.create(null); // name → { sum, count, max }
    this.droppedUnknown = 0;
  }

  setLevel(level) {
    if (!TELEMETRY_LEVELS.includes(level)) throw new Error("bad telemetry level");
    this.level = level;
  }

  /** Record a numeric sample. Unknown keys are dropped (never sent). */
  record(name, value) {
    if (this.level === "off") return { recorded: false, reason: "off" };
    if (!ALLOWLIST.has(name)) {
      this.droppedUnknown += 1;
      return { recorded: false, reason: "unknown_key_dropped" };
    }
    if (typeof value !== "number" || !Number.isFinite(value)) {
      return { recorded: false, reason: "non_numeric" };
    }
    // Reject content-shaped strings if somehow passed as name
    if (/[\\/]|\.pdf|\.docx|@|支払|email/i.test(name)) {
      this.droppedUnknown += 1;
      return { recorded: false, reason: "contentful_key_rejected" };
    }
    if (!this._day[name]) this._day[name] = { sum: 0, count: 0, max: value };
    const b = this._day[name];
    b.sum += value;
    b.count += 1;
    b.max = Math.max(b.max, value);
    return { recorded: true };
  }

  /** Daily rollup payload — inspectable, content-free. */
  inspectPayload() {
    if (this.level === "off") return { level: "off", metrics: {} };
    const metrics = {};
    for (const [name, b] of Object.entries(this._day)) {
      metrics[name] = {
        count: b.count,
        avg: b.count ? b.sum / b.count : 0,
        max: b.max,
      };
    }
    return {
      level: this.level,
      metrics,
      schema: [...ALLOWLIST].sort(),
      dropped_unknown: this.droppedUnknown,
    };
  }

  /** Transport would send only allowlisted keys. */
  outbound() {
    const payload = this.inspectPayload();
    if (payload.level === "off") return null;
    const clean = {};
    for (const [k, v] of Object.entries(payload.metrics)) {
      if (ALLOWLIST.has(k)) clean[k] = v;
    }
    return { level: payload.level, metrics: clean };
  }
}
