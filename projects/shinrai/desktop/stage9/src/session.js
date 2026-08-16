/**
 * Workspace-scoped MCP sessions (§14.4). Die with workspace; handshake re-verifies pins.
 */
import { ulid } from "../../stage1/src/ulid.js";
import { diffDescriptions, pinMatches } from "./pin.js";

export class McpSession {
  constructor({ workspaceId, registry, protocol = "1.0" }) {
    this.id = ulid();
    this.workspaceId = workspaceId;
    this.registry = registry;
    this.protocol = protocol;
    this.alive = true;
    this.handshakes = [];
  }

  handshake(serverId) {
    if (!this.alive) {
      const err = new Error("session_dead");
      err.code = "mcp.session_dead";
      throw err;
    }
    const server = this.registry.getServer(serverId);
    if (!server) throw new Error(`unknown server ${serverId}`);
    if (server.protocol !== this.protocol) {
      const err = new Error(`protocol incompatible: peer=${server.protocol} local=${this.protocol}`);
      err.code = "mcp.protocol_mismatch";
      throw err;
    }
    const grant = this.registry.getGrant(serverId);
    const current = server.toolCatalog();
    const pinOk = grant ? pinMatches(grant.approved_hash, current) : false;
    let diff = [];
    if (grant && !pinOk) {
      diff = diffDescriptions(grant.approved_tools, current);
    }
    const result = {
      server_id: serverId,
      session_id: this.id,
      pin_ok: pinOk,
      granted: !!grant?.enabled,
      diff,
      protocol: server.protocol,
    };
    this.handshakes.push(result);
    return result;
  }

  close() {
    this.alive = false;
  }
}
