/**
 * MCP Broker §14 — sole speaker to local servers.
 * Policy → invoke → size cap → UNTRUSTED fence → audit.
 */
import crypto from "node:crypto";
import { ulid } from "../../stage1/src/ulid.js";
import { evaluatePolicy, PolicyDenial } from "./policy.js";
import { pinMatches } from "./pin.js";
import { applySizeCap, fenceUntrusted } from "./sizeCap.js";

function canonicalArgs(args) {
  return JSON.stringify(args || {}, Object.keys(args || {}).sort());
}

export function makeIdemKey({ workflowId, stepId, tool, args }) {
  const material = `${workflowId || ""}|${stepId || ""}|${tool}|${canonicalArgs(args)}`;
  return crypto.createHash("sha256").update(material, "utf8").digest("hex");
}

export class McpBroker {
  constructor({ registry, session, workspaceId }) {
    this.registry = registry;
    this.session = session;
    this.workspaceId = workspaceId;
    this._dedup = new Map(); // idem_key → result
    this._directBlocked = true; // gate: servers not exported for direct agent use
  }

  /** Public API — the only allowed entry for tool calls. */
  dispatch({
    serverId,
    tool,
    args = {},
    workflowId = null,
    stepId = null,
    rateOk = true,
    egressOk = true,
    budgetLeft = true,
  }) {
    if (!this.session.alive) {
      return this.#deny(serverId, tool, "session_dead", workflowId);
    }
    if (this.session.workspaceId !== this.workspaceId) {
      return this.#deny(serverId, tool, "cross_workspace", workflowId);
    }

    const server = this.registry.getServer(serverId);
    const grants = this.registry.grantsMap();
    const grant = grants[serverId];
    const pinOk = grant
      ? pinMatches(grant.approved_hash, server?.toolCatalog?.() || [])
      : false;

    try {
      evaluatePolicy({
        server,
        tool,
        args,
        grants,
        pinOk,
        rateOk,
        egressOk,
        budgetLeft,
      });
    } catch (err) {
      if (err instanceof PolicyDenial) {
        return this.#deny(serverId, tool, err.reason, workflowId, err.detail);
      }
      throw err;
    }

    const idem = makeIdemKey({ workflowId, stepId, tool, args });
    if (this._dedup.has(idem)) {
      const cached = this._dedup.get(idem);
      this.#audit(serverId, tool, "dedup_hit", null, cached.bytes, workflowId);
      return { ...cached, dedup: true };
    }

    // Execute via server.invoke only through broker
    const raw = server.invoke(tool, args);
    const capped = applySizeCap(raw);
    const fenced = fenceUntrusted(capped.content);
    const result = {
      ok: true,
      server_id: serverId,
      tool,
      truncated: capped.truncated,
      bytes: capped.bytes,
      trust: fenced.trust,
      content: fenced.content,
      fence: fenced.fence,
      dedup: false,
    };
    this._dedup.set(idem, result);
    this.#audit(serverId, tool, "allow", null, capped.bytes, workflowId);
    return result;
  }

  #deny(serverId, tool, reason, workflowId, detail = {}) {
    this.#audit(serverId, tool, "deny", reason, 0, workflowId);
    return {
      ok: false,
      error: true,
      reason,
      detail,
      server_id: serverId,
      tool,
    };
  }

  #audit(serverId, tool, decision, reason, bytes, workflowId) {
    const id = ulid();
    this.registry.catalog
      .prepare(
        `INSERT INTO mcp_audit(audit_id, workspace_id, workflow_id, server_id, tool, decision,
          reason, bytes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(
        id,
        this.workspaceId,
        workflowId,
        serverId || "",
        tool || "",
        decision,
        reason,
        bytes || 0,
        new Date().toISOString()
      );
  }
}
