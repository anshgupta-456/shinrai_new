/**
 * Workflow persistence in catalog.db (§16.3) — store leads reality.
 */
import { ulid } from "../../stage1/src/ulid.js";

export function ensureWorkflowSchema(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS workflows (
      workflow_id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL,
      chat_id TEXT,
      recipe_id TEXT NOT NULL,
      status TEXT NOT NULL,
      budget_json TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS workflow_steps (
      step_id TEXT PRIMARY KEY,
      workflow_id TEXT NOT NULL,
      step_key TEXT NOT NULL,
      status TEXT NOT NULL,
      idempotency_key TEXT NOT NULL,
      input_json TEXT,
      output_json TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(workflow_id, step_key)
    );
    CREATE INDEX IF NOT EXISTS idx_workflows_status ON workflows(status);
  `);
}

export class WorkflowStore {
  constructor(catalog, workspaceId) {
    this.catalog = catalog;
    this.workspaceId = workspaceId;
    ensureWorkflowSchema(catalog);
  }

  create({ recipeId = "agent.tool_loop_v1", chatId = null, budget = {} } = {}) {
    const id = ulid();
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `INSERT INTO workflows(workflow_id, workspace_id, chat_id, recipe_id, status,
          budget_json, created_at, updated_at) VALUES (?, ?, ?, ?, 'planning', ?, ?, ?)`
      )
      .run(id, this.workspaceId, chatId, recipeId, JSON.stringify(budget), now, now);
    return id;
  }

  setStatus(workflowId, status) {
    this.catalog
      .prepare(`UPDATE workflows SET status = ?, updated_at = ? WHERE workflow_id = ?`)
      .run(status, new Date().toISOString(), workflowId);
  }

  get(workflowId) {
    return this.catalog.prepare(`SELECT * FROM workflows WHERE workflow_id = ?`).get(workflowId);
  }

  listRecoverable() {
    return this.catalog
      .prepare(
        `SELECT * FROM workflows WHERE status IN ('planning','running','awaiting_approval','paused')`
      )
      .all();
  }

  /** Persist step transition BEFORE effect (§16.2 store-leads-reality). */
  beginStep(workflowId, stepKey, { idempotencyKey, input } = {}) {
    const now = new Date().toISOString();
    const stepId = ulid();
    const existing = this.catalog
      .prepare(`SELECT * FROM workflow_steps WHERE workflow_id = ? AND step_key = ?`)
      .get(workflowId, stepKey);
    if (existing?.status === "done") return { ...existing, skipped: true };
    if (existing?.status === "running") {
      return { ...existing, resume: true };
    }
    this.catalog
      .prepare(
        `INSERT INTO workflow_steps(step_id, workflow_id, step_key, status, idempotency_key,
          input_json, created_at, updated_at)
         VALUES (?, ?, ?, 'running', ?, ?, ?, ?)
         ON CONFLICT(workflow_id, step_key) DO UPDATE SET
           status='running', updated_at=excluded.updated_at,
           input_json=excluded.input_json`
      )
      .run(
        stepId,
        workflowId,
        stepKey,
        idempotencyKey || `${workflowId}:${stepKey}`,
        JSON.stringify(input || {}),
        now,
        now
      );
    return this.catalog
      .prepare(`SELECT * FROM workflow_steps WHERE workflow_id = ? AND step_key = ?`)
      .get(workflowId, stepKey);
  }

  completeStep(workflowId, stepKey, output) {
    this.catalog
      .prepare(
        `UPDATE workflow_steps SET status = 'done', output_json = ?, updated_at = ?
         WHERE workflow_id = ? AND step_key = ?`
      )
      .run(JSON.stringify(output || {}), new Date().toISOString(), workflowId, stepKey);
  }

  getStep(workflowId, stepKey) {
    return this.catalog
      .prepare(`SELECT * FROM workflow_steps WHERE workflow_id = ? AND step_key = ?`)
      .get(workflowId, stepKey);
  }

  steps(workflowId) {
    return this.catalog
      .prepare(`SELECT * FROM workflow_steps WHERE workflow_id = ? ORDER BY created_at`)
      .all(workflowId);
  }
}
