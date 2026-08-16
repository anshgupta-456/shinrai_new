/**
 * Desktop approval runtime (§15) — mint with shipped moat, store byte-intact,
 * CAS approve, VERIFY never re-sign, one-shot execute.
 */
import { ulid } from "../../stage1/src/ulid.js";
import { moatSigningSecret } from "./keys.js";
import { loadShippedMoat } from "./loadMoat.js";

export function ensureApprovalsSchema(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS approvals (
      draft_id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL,
      product TEXT NOT NULL,
      action_kind TEXT NOT NULL,
      status TEXT NOT NULL,
      token TEXT NOT NULL,
      payload_json TEXT NOT NULL,
      result_json TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
  `);
}

export class MoatRuntime {
  constructor({ catalog, wdk, workspaceId, product }) {
    this.catalog = catalog;
    this.wdk = wdk;
    this.workspaceId = workspaceId;
    this.product = product;
    this.secret = moatSigningSecret(wdk);
    this._executed = [];
    ensureApprovalsSchema(catalog);
    this.moat = loadShippedMoat();
  }

  mint({ action_kind, payload, expiresInMs = 3600_000 }) {
    if (!this.moat.APPROVAL_ACTION_KINDS.includes(action_kind)) {
      const err = new Error(`action_kind not in frozen union: ${action_kind}`);
      err.code = "BAD_ACTION_KIND";
      throw err;
    }
    const draftId = ulid();
    const nonce = ulid();
    const expires_at = new Date(Date.now() + expiresInMs).toISOString();
    // All leaves strings (sacred string-scalar guard) except admitted booleans
    const envelope = {
      action_kind,
      tenant_id: this.workspaceId,
      product: this.product,
      nonce,
      expires_at,
      draft_id: draftId,
      ...payload,
    };
    const token = this.moat.signApprovalToken(envelope, this.secret);
    const self = this.moat.verifyApprovalToken(token, this.secret);
    if (!self.ok) {
      const err = new Error("moat self-verify failed after mint");
      err.code = "SELF_VERIFY_FAILED";
      throw err;
    }
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `INSERT INTO approvals(draft_id, workspace_id, product, action_kind, status, token,
          payload_json, created_at, updated_at)
         VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)`
      )
      .run(
        draftId,
        this.workspaceId,
        this.product,
        action_kind,
        token,
        JSON.stringify(envelope),
        now,
        now
      );
    // Token NOT returned to UI — approve by draft_id only
    return { draft_id: draftId, action_kind, status: "pending" };
  }

  claim(draftId) {
    const now = new Date().toISOString();
    const r = this.catalog
      .prepare(
        `UPDATE approvals SET status = 'approving', updated_at = ?
         WHERE draft_id = ? AND status = 'pending'`
      )
      .run(now, draftId);
    return r.changes === 1;
  }

  approve(draftId, { executor } = {}) {
    if (!this.claim(draftId)) {
      const err = new Error("not_pending");
      err.code = "NOT_PENDING";
      err.status = 409;
      throw err;
    }
    const row = this.catalog
      .prepare(`SELECT * FROM approvals WHERE draft_id = ?`)
      .get(draftId);
    const verified = this.moat.verifyApprovalToken(row.token, this.secret);
    if (!verified.ok) {
      this.#release(draftId);
      const err = new Error("token_verify_failed");
      err.code = "VERIFY_FAILED";
      throw err;
    }
    const p = verified.payload;
    if (p.tenant_id !== this.workspaceId || p.product !== this.product) {
      this.#release(draftId);
      const err = new Error("workspace_product_mismatch");
      err.code = "CROSS_CHECK";
      throw err;
    }
    if (p.action_kind !== row.action_kind) {
      this.#release(draftId);
      const err = new Error("action_kind_mismatch");
      err.code = "CROSS_CHECK";
      throw err;
    }

    const exec = executor || defaultExecutor;
    let result;
    try {
      result = exec({
        action_kind: row.action_kind,
        payload: p,
        draft_id: draftId,
      });
    } catch (err) {
      this.#release(draftId);
      throw err;
    }

    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `UPDATE approvals SET status = 'approved', result_json = ?, updated_at = ?
         WHERE draft_id = ? AND status = 'approving'`
      )
      .run(JSON.stringify(result || {}), now, draftId);
    this._executed.push({ draft_id: draftId, result });
    return { draft_id: draftId, status: "approved", result };
  }

  reject(draftId) {
    if (!this.claim(draftId)) {
      const err = new Error("not_pending");
      err.code = "NOT_PENDING";
      err.status = 409;
      throw err;
    }
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `UPDATE approvals SET status = 'rejected', updated_at = ?
         WHERE draft_id = ? AND status = 'approving'`
      )
      .run(now, draftId);
    return { draft_id: draftId, status: "rejected" };
  }

  #release(draftId) {
    this.catalog
      .prepare(
        `UPDATE approvals SET status = 'pending', updated_at = ?
         WHERE draft_id = ? AND status = 'approving'`
      )
      .run(new Date().toISOString(), draftId);
  }

  get(draftId) {
    return this.catalog.prepare(`SELECT * FROM approvals WHERE draft_id = ?`).get(draftId);
  }
}

function defaultExecutor({ action_kind, payload, draft_id }) {
  return {
    ok: true,
    action_kind,
    draft_id,
    executed_at: new Date().toISOString(),
    side_effect: `local:${action_kind}:${payload.to || payload.title || "ok"}`,
  };
}
