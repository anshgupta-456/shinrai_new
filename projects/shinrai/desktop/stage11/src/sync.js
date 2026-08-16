/**
 * Connector sync manager §21.3 — email/calendar polling.
 * P3: battery + metered aware; hard backoff on auth failure; reconnect affordance.
 * Device-to-device sync is NOT in v1.
 */
export class SyncManager {
  constructor({
    intervalMs = 180_000,
    jitterMs = 30_000,
    onPoll = async () => ({ ok: true }),
  } = {}) {
    this.intervalMs = intervalMs;
    this.jitterMs = jitterMs;
    this.onPoll = onPoll;
    this.authFailures = 0;
    this.lastError = null;
    this.reconnectNeeded = false;
    this.deviceToDeviceEnabled = false; // v1: false by design
  }

  nextDelayMs({ onBattery = false, metered = false } = {}) {
    if (this.authFailures > 0) {
      // Hard backoff on auth — do not hammer
      return Math.min(3_600_000, 60_000 * 2 ** Math.min(this.authFailures, 6));
    }
    let base = this.intervalMs;
    if (onBattery) base *= 2;
    if (metered) base *= 3;
    const jitter = Math.floor(Math.random() * this.jitterMs);
    return base + jitter;
  }

  async tick({ onBattery = false, metered = false } = {}) {
    if (this.reconnectNeeded) {
      return { skipped: true, reason: "reconnect_required" };
    }
    try {
      const result = await this.onPoll();
      if (result?.authError) {
        this.authFailures += 1;
        this.reconnectNeeded = true;
        this.lastError = "auth_failure";
        return {
          ok: false,
          reconnect: true,
          affordance: "reconnect_connector",
          backoff_ms: this.nextDelayMs({ onBattery, metered }),
        };
      }
      this.authFailures = 0;
      this.lastError = null;
      return { ok: true, next_ms: this.nextDelayMs({ onBattery, metered }) };
    } catch (err) {
      this.lastError = String(err.message || err);
      return { ok: false, error: this.lastError };
    }
  }

  clearReconnect() {
    this.reconnectNeeded = false;
    this.authFailures = 0;
  }
}
