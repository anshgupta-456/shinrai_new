/**
 * MCP registry + grants + approved description pins (§14.1 / §14.4).
 */
import { SERVER_IDS } from "./servers.js";
import { REMOTE_SERVER_IDS } from "./remoteServers.js";
import { hashToolCatalog } from "./pin.js";

export function ensureMcpSchema(catalog) {
  catalog.exec(`
    CREATE TABLE IF NOT EXISTS mcp_grants (
      server_id TEXT PRIMARY KEY,
      enabled INTEGER NOT NULL,
      roots_json TEXT,
      repos_json TEXT,
      approved_hash TEXT,
      approved_tools_json TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS mcp_audit (
      audit_id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL,
      workflow_id TEXT,
      server_id TEXT NOT NULL,
      tool TEXT NOT NULL,
      decision TEXT NOT NULL,
      reason TEXT,
      bytes INTEGER,
      created_at TEXT NOT NULL
    );
  `);
}

export class McpRegistry {
  constructor({ catalog, servers, workspaceId }) {
    this.catalog = catalog;
    this.servers = servers;
    this.workspaceId = workspaceId;
    ensureMcpSchema(catalog);
  }

  listServerIds() {
    return [...SERVER_IDS, ...REMOTE_SERVER_IDS.filter((id) => !!this.servers[id])];
  }

  getServer(id) {
    return this.servers[id] || null;
  }

  /** Approve current tool descriptions (pin). */
  approve(serverId, { roots = [], repos = [], enabled = true } = {}) {
    const server = this.getServer(serverId);
    if (!server) throw new Error(`unknown server ${serverId}`);
    const tools = server.toolCatalog();
    const hash = hashToolCatalog(tools);
    const now = new Date().toISOString();
    this.catalog
      .prepare(
        `INSERT INTO mcp_grants(server_id, enabled, roots_json, repos_json, approved_hash,
          approved_tools_json, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT(server_id) DO UPDATE SET
           enabled=excluded.enabled,
           roots_json=excluded.roots_json,
           repos_json=excluded.repos_json,
           approved_hash=excluded.approved_hash,
           approved_tools_json=excluded.approved_tools_json,
           updated_at=excluded.updated_at`
      )
      .run(
        serverId,
        enabled ? 1 : 0,
        JSON.stringify(roots),
        JSON.stringify(repos),
        hash,
        JSON.stringify(tools),
        now,
        now
      );
    return { server_id: serverId, approved_hash: hash, tools };
  }

  getGrant(serverId) {
    const row = this.catalog.prepare(`SELECT * FROM mcp_grants WHERE server_id = ?`).get(serverId);
    if (!row) return null;
    return {
      enabled: !!row.enabled,
      roots: JSON.parse(row.roots_json || "[]"),
      repos: JSON.parse(row.repos_json || "[]"),
      approved_hash: row.approved_hash,
      approved_tools: JSON.parse(row.approved_tools_json || "[]"),
    };
  }

  revoke(serverId) {
    this.catalog.prepare(`DELETE FROM mcp_grants WHERE server_id = ?`).run(serverId);
  }

  disable(serverId) {
    this.catalog
      .prepare(`UPDATE mcp_grants SET enabled = 0, updated_at = ? WHERE server_id = ?`)
      .run(new Date().toISOString(), serverId);
  }

  grantsMap() {
    const out = {};
    for (const id of this.listServerIds()) {
      const g = this.getGrant(id);
      if (g) out[id] = g;
    }
    // Also include any approved remote/local ids present in this.servers
    for (const id of Object.keys(this.servers || {})) {
      if (out[id]) continue;
      const g = this.getGrant(id);
      if (g) out[id] = g;
    }
    return out;
  }
}
