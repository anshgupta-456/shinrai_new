/**
 * Fleet telemetry §23 + Stage 12 — content-free fleet counters for IT.
 */
const FLEET_ALLOWLIST = new Set([
  "crash_rate",
  "migration_success_rate",
  "backup_success_rate",
  "verified_restore_success_rate",
  "soak_rss_delta_bytes",
  "workspace_open_p95_ms",
  "rss_total_mb",
  "rss_footprint_ok",
  "rss_hard_ok",
  "rss_pressure_level",
  "version",
  "platform",
  "cohort",
]);

export class FleetTelemetry {
  constructor({ version, platform = process.platform, cohort = "stable" } = {}) {
    this.meta = { version, platform, cohort };
    this.counters = Object.create(null);
  }

  incr(name, n = 1) {
    if (!FLEET_ALLOWLIST.has(name)) return false;
    this.counters[name] = (this.counters[name] || 0) + n;
    return true;
  }

  set(name, value) {
    if (!FLEET_ALLOWLIST.has(name)) return false;
    if (typeof value === "string" && /[\\/]|\.pdf|@/.test(value) && name !== "version" && name !== "platform" && name !== "cohort") {
      return false;
    }
    this.counters[name] = value;
    return true;
  }

  /** Payload IT would receive — no paths, titles, or queries. */
  snapshot() {
    const out = { ...this.meta };
    for (const [k, v] of Object.entries(this.counters)) {
      if (FLEET_ALLOWLIST.has(k)) out[k] = v;
    }
    // Strip any accidental content
    return JSON.parse(JSON.stringify(out));
  }
}
