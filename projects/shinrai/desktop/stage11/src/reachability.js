/**
 * Reachability §18 rule 1 — probe Spark health, not Wi-Fi connectivity.
 */
export class Reachability {
  constructor({
    probe = defaultProbe,
    timeoutMs = 2000,
    backoffMs = [1000, 2000, 5000, 15000],
  } = {}) {
    this.probe = probe;
    this.timeoutMs = timeoutMs;
    this.backoffMs = backoffMs;
    this.state = {
      online: false,
      reason: "unchecked",
      checked_at: null,
      failures: 0,
    };
  }

  async check() {
    const started = Date.now();
    try {
      const ok = await Promise.race([
        this.probe(),
        sleep(this.timeoutMs).then(() => {
          throw Object.assign(new Error("probe_timeout"), { code: "probe_timeout" });
        }),
      ]);
      this.state = {
        online: !!ok,
        reason: ok ? "spark_healthy" : "spark_unhealthy",
        checked_at: new Date().toISOString(),
        failures: ok ? 0 : this.state.failures + 1,
        latency_ms: Date.now() - started,
      };
    } catch (err) {
      this.state = {
        online: false,
        reason: err.code || "spark_unreachable",
        checked_at: new Date().toISOString(),
        failures: this.state.failures + 1,
        latency_ms: Date.now() - started,
      };
    }
    return this.state;
  }

  nextBackoffMs() {
    const i = Math.min(this.state.failures, this.backoffMs.length - 1);
    return this.backoffMs[Math.max(0, i)];
  }

  /** Wi-Fi connected alone never implies online. */
  fromOsConnectivity(wifiConnected) {
    if (!wifiConnected) {
      this.state = {
        online: false,
        reason: "no_link",
        checked_at: new Date().toISOString(),
        failures: this.state.failures,
      };
      return this.state;
    }
    // Still must probe — link ≠ Spark
    return this.check();
  }
}

async function defaultProbe() {
  return false; // offline by default in tests unless injected
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}
