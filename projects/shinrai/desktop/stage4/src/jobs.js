/**
 * Durable job store with F5 fencing tokens.
 * Monotonic `fence` increments on every lease grant; writes carry fence and are rejected if stale.
 */
import { ulid } from "../../stage1/src/ulid.js";

export function ensureJobsSchema(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS jobs (
      job_id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      payload TEXT NOT NULL,
      state TEXT NOT NULL,
      priority INTEGER NOT NULL DEFAULT 5,
      attempts INTEGER NOT NULL DEFAULT 0,
      max_attempts INTEGER NOT NULL DEFAULT 5,
      lease_owner TEXT,
      lease_until TEXT,
      fence INTEGER NOT NULL DEFAULT 0,
      checkpoint TEXT,
      idem_key TEXT UNIQUE,
      error TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
  `);
  // Stage 1 may have a thinner jobs table — add missing columns.
  const cols = catalog.prepare(`PRAGMA table_info(jobs)`).all().map((c) => c.name);
  const add = (name, ddl) => {
    if (!cols.includes(name)) catalog.exec(`ALTER TABLE jobs ADD COLUMN ${ddl}`);
  };
  add("payload", "payload TEXT");
  add("priority", "priority INTEGER NOT NULL DEFAULT 5");
  add("attempts", "attempts INTEGER NOT NULL DEFAULT 0");
  add("max_attempts", "max_attempts INTEGER NOT NULL DEFAULT 5");
  add("lease_owner", "lease_owner TEXT");
  add("lease_until", "lease_until TEXT");
  add("fence", "fence INTEGER NOT NULL DEFAULT 0");
  add("checkpoint", "checkpoint TEXT");
  add("idem_key", "idem_key TEXT");
  add("error", "error TEXT");
  catalog.exec(
    `CREATE INDEX IF NOT EXISTS jobs_runnable ON jobs (state, priority DESC, created_at)
     WHERE state IN ('queued','leased')`
  );
}

export class JobStore {
  constructor(catalog) {
    this.db = catalog;
    ensureJobsSchema(catalog);
  }

  enqueue({ kind, payload, priority = 5, idemKey = null, maxAttempts = 5 }) {
    const now = new Date().toISOString();
    if (idemKey) {
      const existing = this.db
        .prepare(`SELECT job_id, state FROM jobs WHERE idem_key = ?`)
        .get(idemKey);
      if (existing) return { jobId: existing.job_id, deduped: true, state: existing.state };
    }
    const jobId = ulid();
    this.db
      .prepare(
        `INSERT INTO jobs(job_id, kind, payload, state, priority, attempts, max_attempts,
          fence, idem_key, created_at, updated_at)
         VALUES (?, ?, ?, 'queued', ?, 0, ?, 0, ?, ?, ?)`
      )
      .run(
        jobId,
        kind,
        JSON.stringify(payload),
        priority,
        maxAttempts,
        idemKey,
        now,
        now
      );
    return { jobId, deduped: false, state: "queued" };
  }

  /**
   * Claim next runnable job. Increments fence (F5).
   * Also requeues expired leases.
   */
  claim(ownerId, { leaseMs = 30_000, kinds = null } = {}) {
    const now = Date.now();
    const nowIso = new Date(now).toISOString();
    // Requeue expired
    this.db
      .prepare(
        `UPDATE jobs SET state = 'queued', lease_owner = NULL, lease_until = NULL, updated_at = ?
         WHERE state IN ('leased','running') AND lease_until IS NOT NULL AND lease_until < ?`
      )
      .run(nowIso, nowIso);

    const kindFilter = kinds && kinds.length
      ? `AND kind IN (${kinds.map(() => "?").join(",")})`
      : "";
    const params = kinds && kinds.length ? [...kinds] : [];
    const row = this.db
      .prepare(
        `SELECT * FROM jobs WHERE state = 'queued' ${kindFilter}
         ORDER BY priority DESC, created_at ASC LIMIT 1`
      )
      .get(...params);
    if (!row) return null;

    const until = new Date(now + leaseMs).toISOString();
    const nextFence = (row.fence || 0) + 1;
    const r = this.db
      .prepare(
        `UPDATE jobs SET state = 'leased', lease_owner = ?, lease_until = ?, fence = ?,
          attempts = attempts + 1, updated_at = ?
         WHERE job_id = ? AND state = 'queued' AND fence = ?`
      )
      .run(ownerId, until, nextFence, nowIso, row.job_id, row.fence || 0);
    if (r.changes !== 1) return this.claim(ownerId, { leaseMs, kinds }); // race, retry

    return {
      jobId: row.job_id,
      kind: row.kind,
      payload: JSON.parse(row.payload || "{}"),
      fence: nextFence,
      checkpoint: row.checkpoint ? JSON.parse(row.checkpoint) : null,
      attempts: row.attempts + 1,
    };
  }

  /** Heartbeat — only if fence matches. */
  heartbeat(jobId, fence, ownerId, { leaseMs = 30_000 } = {}) {
    const until = new Date(Date.now() + leaseMs).toISOString();
    const r = this.db
      .prepare(
        `UPDATE jobs SET lease_until = ?, updated_at = ?
         WHERE job_id = ? AND fence = ? AND lease_owner = ? AND state IN ('leased','running')`
      )
      .run(until, new Date().toISOString(), jobId, fence, ownerId);
    if (r.changes !== 1) {
      const err = new Error("stale fence or not owner");
      err.code = "STALE_FENCE";
      throw err;
    }
  }

  /**
   * Checkpoint write — rejected if fence stale (F5).
   */
  checkpoint(jobId, fence, checkpointObj) {
    const r = this.db
      .prepare(
        `UPDATE jobs SET checkpoint = ?, state = 'running', updated_at = ?
         WHERE job_id = ? AND fence = ? AND state IN ('leased','running')`
      )
      .run(JSON.stringify(checkpointObj), new Date().toISOString(), jobId, fence);
    if (r.changes !== 1) {
      const err = new Error("checkpoint rejected: stale fence");
      err.code = "STALE_FENCE";
      throw err;
    }
  }

  complete(jobId, fence) {
    const r = this.db
      .prepare(
        `UPDATE jobs SET state = 'done', lease_owner = NULL, lease_until = NULL, updated_at = ?
         WHERE job_id = ? AND fence = ?`
      )
      .run(new Date().toISOString(), jobId, fence);
    if (r.changes !== 1) {
      const err = new Error("complete rejected: stale fence");
      err.code = "STALE_FENCE";
      throw err;
    }
  }

  fail(jobId, fence, error) {
    const r = this.db
      .prepare(
        `UPDATE jobs SET state = 'failed', error = ?, lease_owner = NULL, lease_until = NULL, updated_at = ?
         WHERE job_id = ? AND fence = ?`
      )
      .run(String(error), new Date().toISOString(), jobId, fence);
    if (r.changes !== 1) {
      const err = new Error("fail rejected: stale fence");
      err.code = "STALE_FENCE";
      throw err;
    }
  }

  /** Force-expire a lease (gate: simulate kill without clean release). */
  expireLease(jobId) {
    this.db
      .prepare(
        `UPDATE jobs SET lease_until = ?, updated_at = ?
         WHERE job_id = ? AND state IN ('leased','running')`
      )
      .run(new Date(Date.now() - 1000).toISOString(), new Date().toISOString(), jobId);
  }

  get(jobId) {
    const row = this.db.prepare(`SELECT * FROM jobs WHERE job_id = ?`).get(jobId);
    if (!row) return null;
    return {
      ...row,
      payload: row.payload ? JSON.parse(row.payload) : {},
      checkpoint: row.checkpoint ? JSON.parse(row.checkpoint) : null,
    };
  }
}
