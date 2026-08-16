/**
 * Capability handles §13.2 — issued by Core, workspace-scoped, revocable.
 * No ambient authority. Plugins never receive credentials.
 */
import { ulid } from "../../stage1/src/ulid.js";

export class CapabilityBroker {
  constructor(workspaceId) {
    this.workspaceId = workspaceId;
    this._handles = new Map(); // handleId → record
    this._byPlugin = new Map(); // pluginId → Set(handleId)
    this.closed = false;
  }

  issue(pluginId, capability, scope) {
    if (this.closed) {
      const err = new Error("workspace closed — capabilities revoked");
      err.code = "plugin.workspace_closed";
      throw err;
    }
    if (capability === "credentials" || capability === "secrets.read") {
      const err = new Error("no plugin gets credentials");
      err.code = "plugin.no_credentials";
      throw err;
    }
    const id = ulid();
    const rec = {
      id,
      pluginId,
      capability,
      scope: { ...scope, workspace_id: this.workspaceId },
      revoked: false,
    };
    this._handles.set(id, rec);
    if (!this._byPlugin.has(pluginId)) this._byPlugin.set(pluginId, new Set());
    this._byPlugin.get(pluginId).add(id);
    return { handle: id, capability, scope: rec.scope };
  }

  resolve(handleId, pluginId) {
    const rec = this._handles.get(handleId);
    if (!rec || rec.revoked) return null;
    if (rec.pluginId !== pluginId) return null;
    if (rec.scope.workspace_id !== this.workspaceId) return null;
    return rec;
  }

  revokePlugin(pluginId) {
    const set = this._byPlugin.get(pluginId) || new Set();
    for (const id of set) {
      const rec = this._handles.get(id);
      if (rec) rec.revoked = true;
    }
    this._byPlugin.delete(pluginId);
  }

  /** Workspace close — all handles die. */
  closeWorkspace() {
    this.closed = true;
    for (const rec of this._handles.values()) rec.revoked = true;
    this._byPlugin.clear();
  }
}
