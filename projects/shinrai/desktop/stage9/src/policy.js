/**
 * MCP policy engine §14.3 — enabled · granted · pin · rate · egress · budget.
 */
export class PolicyDenial extends Error {
  constructor(reason, detail = {}) {
    super(reason);
    this.name = "PolicyDenial";
    this.code = "mcp.policy_denied";
    this.reason = reason;
    this.detail = detail;
  }
}

export function evaluatePolicy({
  server,
  tool,
  args,
  grants,
  pinOk,
  rateOk = true,
  egressOk = true,
  budgetLeft = true,
}) {
  if (!server || server.enabled === false) {
    throw new PolicyDenial("server_disabled", { server_id: server?.id });
  }
  if (!pinOk) {
    throw new PolicyDenial("description_pin_mismatch", { server_id: server.id });
  }
  if (!rateOk) {
    throw new PolicyDenial("rate_limited", { server_id: server.id });
  }
  if (!egressOk) {
    throw new PolicyDenial("egress_denied", { server_id: server.id });
  }
  if (!budgetLeft) {
    throw new PolicyDenial("budget_exhausted", { server_id: server.id });
  }

  const grant = grants?.[server.id];
  if (!grant || grant.enabled === false) {
    throw new PolicyDenial("not_granted", { server_id: server.id });
  }

  // Tool allowlist per server
  const allowedTools = new Set(server.tools.map((t) => t.name));
  if (!allowedTools.has(tool)) {
    throw new PolicyDenial("unknown_tool", { server_id: server.id, tool });
  }

  // Filesystem roots
  if (server.id === "filesystem") {
    const roots = grant.roots || [];
    const target = args?.path || args?.root || args?.dir;
    if (tool !== "list_dir" && !target) {
      throw new PolicyDenial("missing_path", { tool });
    }
    if (target && !isUnderRoots(target, roots)) {
      throw new PolicyDenial("ungranted_root", { path: target, roots });
    }
    if (tool === "write_file" || tool === "delete_file") {
      throw new PolicyDenial("write_not_granted", { tool });
    }
  }

  // Git read-only
  if (server.id === "git" && (tool === "commit" || tool === "push" || tool === "write")) {
    throw new PolicyDenial("git_write_forbidden", { tool });
  }

  // Calendar/email mutating tools must not execute as direct tools
  if (
    (server.id === "calendar" || server.id === "email") &&
    (tool === "create_event" || tool === "send_message" || tool === "send")
  ) {
    throw new PolicyDenial("mutates_via_moat_only", { server_id: server.id, tool });
  }

  // Remote Spark plane (GPU OS §9): payload-only — never paths / workspace handles.
  if (server.plane === "remote") {
    const blob = JSON.stringify(args || {});
    if (/[A-Za-z]:\\|\/home\/|\/Users\/|\\\\/.test(blob)) {
      throw new PolicyDenial("remote_path_forbidden", { server_id: server.id });
    }
    if (!egressOk) {
      throw new PolicyDenial("egress_denied", { server_id: server.id, plane: "remote" });
    }
  }

  return { ok: true };
}

function isUnderRoots(targetPath, roots) {
  if (!roots.length) return false;
  const norm = String(targetPath).replace(/\\/g, "/").toLowerCase();
  return roots.some((r) => {
    const root = String(r).replace(/\\/g, "/").toLowerCase().replace(/\/$/, "");
    return norm === root || norm.startsWith(root + "/");
  });
}
