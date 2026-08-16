/**
 * Update manager §22 — staged, schema-gated, never mid-session, auto-rollback.
 */
export class UpdateManager {
  constructor({
    currentVersion,
    schemaVersion,
    cohort = 100,
    channel = "stable",
  }) {
    this.currentVersion = currentVersion;
    this.schemaVersion = schemaVersion;
    this.cohort = cohort; // 0-100 percentile
    this.channel = channel;
    this.staged = null;
    this.sessionOpen = true;
    this.healthyLaunches = 0;
    this.committed = null;
    this.rolledBack = false;
  }

  inCohort(rolloutPercent) {
    return this.cohort < rolloutPercent;
  }

  /**
   * Check + stage. Does NOT replace the running binary.
   */
  offerUpdate({
    version,
    signatureOk,
    minSchemaReadable,
    rolloutPercent = 1,
  }) {
    if (!this.inCohort(rolloutPercent)) {
      return { action: "wait", reason: "not_in_cohort" };
    }
    if (!signatureOk) {
      return { action: "reject", reason: "bad_signature" };
    }
    if (minSchemaReadable > this.schemaVersion) {
      // New binary cannot open existing workspaces — hold
      return { action: "hold", reason: "forward_incompatible_schema" };
    }
    this.staged = {
      version,
      staged_at: new Date().toISOString(),
      applied: false,
    };
    return { action: "staged", version };
  }

  /** Never apply mid-session. */
  apply({ userRequested = false, quitting = false } = {}) {
    if (!this.staged) return { ok: false, reason: "nothing_staged" };
    if (this.sessionOpen && !quitting && !userRequested) {
      return { ok: false, reason: "never_mid_session" };
    }
    this.staged.applied = true;
    this.sessionOpen = false;
    return { ok: true, version: this.staged.version };
  }

  recordLaunch({ crashed = false } = {}) {
    if (crashed) {
      this.rolledBack = true;
      this.staged = null;
      return { action: "rollback", to: this.currentVersion };
    }
    this.healthyLaunches += 1;
    if (this.healthyLaunches >= 3 && this.staged?.applied) {
      this.committed = this.staged.version;
      return { action: "commit", version: this.committed };
    }
    return { action: "observe", launches: this.healthyLaunches };
  }

  /** Protocol skew with server §22.2 */
  negotiateProtocol(desktopProto, serverMin, serverMax) {
    if (desktopProto >= serverMin && desktopProto <= serverMax) {
      return { ok: true, mode: "compatible" };
    }
    if (desktopProto < serverMin) {
      return {
        ok: false,
        mode: "update_required",
        message: "update required",
      };
    }
    return { ok: false, mode: "server_too_old", message: "server update required" };
  }
}
