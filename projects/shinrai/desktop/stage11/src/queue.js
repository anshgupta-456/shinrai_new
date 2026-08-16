/**
 * Offline queues §18 rule 3 — ingest / summarization / workflow steps queue and resume.
 */
import { ulid } from "../../stage1/src/ulid.js";

export function ensureQueueSchema(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS offline_queue (
      job_id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      status TEXT NOT NULL,
      content_hash TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
  `);
}

export class OfflineQueue {
  constructor(catalog) {
    this.catalog = catalog;
    ensureQueueSchema(catalog);
  }

  /** Ingest offline: hash + store immediately, extraction deferred. */
  enqueueIngest({ contentHash, path, bytes }) {
    const id = ulid();
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `INSERT INTO offline_queue(job_id, kind, payload_json, status, content_hash, created_at, updated_at)
         VALUES (?, 'ingest', ?, 'queued', ?, ?, ?)`
      )
      .run(id, JSON.stringify({ path, bytes, content_hash: contentHash }), contentHash, now, now);
    return { job_id: id, status: "queued", stored: true, extraction: "deferred" };
  }

  enqueueWorkflowStep({ workflowId, stepKey, cursor }) {
    const id = ulid();
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `INSERT INTO offline_queue(job_id, kind, payload_json, status, created_at, updated_at)
         VALUES (?, 'workflow_step', ?, 'paused', ?, ?)`
      )
      .run(id, JSON.stringify({ workflow_id: workflowId, step_key: stepKey, cursor }), now, now);
    return { job_id: id, status: "paused" };
  }

  pending() {
    return this.catalog
      .prepare(`SELECT * FROM offline_queue WHERE status IN ('queued','paused') ORDER BY created_at`)
      .all();
  }

  /** On reconnect — mark queued jobs ready to process (do not drop). */
  resumeAll() {
    const now = new Date().toISOString();
    const r = this.catalog
      .prepare(
        `UPDATE offline_queue SET status = 'ready', updated_at = ?
         WHERE status IN ('queued','paused')`
      )
      .run(now);
    return r.changes;
  }
}
