/**
 * Typed, versioned IPC contract (§2.4).
 * Three classes: req (idempotent), event (fire-and-forget), cancel.
 */
export const IPC_VERSION = 1;

export const METHODS = Object.freeze({
  ping: { params: [], result: ["pong", "ts"] },
  bootstrap: { params: [], result: ["device_id", "ready_ms"] },
  openWorkspace: { params: ["workspaceId"], result: ["workspaceId", "state", "recovered", "open_ms"] },
  createWorkspace: { params: ["name", "product"], result: ["workspaceId", "state", "open_ms"] },
  closeWorkspace: { params: ["workspaceId"], result: ["ok"] },
  listWorkspaces: { params: [], result: ["workspaces"] },
  shutdown: { params: [], result: ["ok"] },
  arbiterAdmit: {
    params: ["class", "kind", "id"],
    result: ["admitted", "reason"],
  },
});

export function makeReq(method, params = {}, { id, deadline_ms = 5000 } = {}) {
  if (!METHODS[method]) {
    const err = new Error(`unknown method: ${method}`);
    err.code = "IPC_UNKNOWN_METHOD";
    throw err;
  }
  return {
    kind: "req",
    v: IPC_VERSION,
    id: id || cryptoRandomId(),
    method,
    params,
    deadline_ms,
  };
}

export function makeRes(id, result) {
  return { kind: "res", v: IPC_VERSION, id, ok: true, result };
}

export function makeErr(id, code, message) {
  return { kind: "res", v: IPC_VERSION, id, ok: false, error: { code, message } };
}

export function makeEvent(type, payload = {}) {
  return { kind: "event", v: IPC_VERSION, type, payload };
}

export function makeCancel(id, reason = "user") {
  return { kind: "cancel", v: IPC_VERSION, id, reason };
}

export function validateInbound(msg) {
  if (!msg || typeof msg !== "object") {
    return { ok: false, code: "IPC_BAD_SHAPE", message: "not an object" };
  }
  if (msg.v !== IPC_VERSION) {
    return { ok: false, code: "IPC_VERSION", message: `expected v=${IPC_VERSION}` };
  }
  if (!["req", "res", "event", "cancel"].includes(msg.kind)) {
    return { ok: false, code: "IPC_BAD_KIND", message: String(msg.kind) };
  }
  if (msg.kind === "req") {
    if (!METHODS[msg.method]) {
      return { ok: false, code: "IPC_UNKNOWN_METHOD", message: String(msg.method) };
    }
    if (typeof msg.id !== "string" || !msg.id) {
      return { ok: false, code: "IPC_BAD_ID", message: "missing id" };
    }
  }
  return { ok: true };
}

function cryptoRandomId() {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
