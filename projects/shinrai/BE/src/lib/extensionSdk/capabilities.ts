/**
 * Phase 7 — Extension Capability Model (definitions ONLY).
 * No filesystem/git/terminal/brain implementation lives here.
 * Plugin Runtime MUST NOT exist in this package.
 */

export type CapabilityId =
    | "filesystem.read"
    | "filesystem.write"
    | "git.read"
    | "git.write"
    | "terminal.read"
    | "terminal.exec"
    | "brain.search"
    | "brain.memory.read"
    | "meeting.read"
    | "meeting.search"
    | "factory.read"
    | "factory.search"
    | "developer.resolve"
    | "workspace.read"
    | "workspace.pipeline"
    | "platform.search"
    | "approvals.read"
    | "chat.stream";

export type CapabilityDef = {
    capability_id: CapabilityId;
    version: "1";
    risk: "low" | "medium" | "high" | "critical";
    description: string;
    /** Maps to existing frozen surface — never invents new execution. */
    binds_to: string;
    /** Forbidden until Plugin Runtime (Founder-gated). */
    executable_by_extension: false;
};

export const CAPABILITIES: readonly CapabilityDef[] = [
    {
        capability_id: "filesystem.read",
        version: "1",
        risk: "medium",
        description: "Read files via Developer Runtime sandbox tools",
        binds_to: "dev.fs_read / code.fs_read_v1",
        executable_by_extension: false,
    },
    {
        capability_id: "filesystem.write",
        version: "1",
        risk: "high",
        description: "Write/patch via Developer Runtime (sandbox)",
        binds_to: "code.patch_preview_v1 · patch_apply_v1 · patch_rollback_v1",
        executable_by_extension: false,
    },
    {
        capability_id: "git.read",
        version: "1",
        risk: "medium",
        description: "Read-only git status/log/branch",
        binds_to: "code.git_status_v1 · git_log_v1 · git_branch_v1",
        executable_by_extension: false,
    },
    {
        capability_id: "git.write",
        version: "1",
        risk: "critical",
        description: "Mutating git (checkout/stage/commit/revert)",
        binds_to: "code.git_* write recipes",
        executable_by_extension: false,
    },
    {
        capability_id: "terminal.read",
        version: "1",
        risk: "medium",
        description: "Read-only terminal",
        binds_to: "code.terminal_readonly_v1",
        executable_by_extension: false,
    },
    {
        capability_id: "terminal.exec",
        version: "1",
        risk: "critical",
        description: "Terminal exec in Developer sandbox",
        binds_to: "code.terminal_exec_v1",
        executable_by_extension: false,
    },
    {
        capability_id: "brain.search",
        version: "1",
        risk: "low",
        description: "Knowledge search / citations (GBrain via Core)",
        binds_to: "POST /agent/brain/search · /agent/brain-intel/*",
        executable_by_extension: false,
    },
    {
        capability_id: "brain.memory.read",
        version: "1",
        risk: "medium",
        description: "Read semantic memory facts",
        binds_to: "GET /agent/brain/memory",
        executable_by_extension: false,
    },
    {
        capability_id: "meeting.read",
        version: "1",
        risk: "medium",
        description: "Meeting transcript / timeline / actions read",
        binds_to: "/agent/meeting-intel/* · Meetings Runtime",
        executable_by_extension: false,
    },
    {
        capability_id: "meeting.search",
        version: "1",
        risk: "low",
        description: "Meeting lexical search",
        binds_to: "GET /agent/meeting-intel/search",
        executable_by_extension: false,
    },
    {
        capability_id: "factory.read",
        version: "1",
        risk: "medium",
        description: "Factory case/job/drawing/QA read",
        binds_to: "/agent/factory-intel/* · /agent/factory/*",
        executable_by_extension: false,
    },
    {
        capability_id: "factory.search",
        version: "1",
        risk: "low",
        description: "Factory search",
        binds_to: "GET /agent/factory-intel/search",
        executable_by_extension: false,
    },
    {
        capability_id: "developer.resolve",
        version: "1",
        risk: "low",
        description: "Deterministic intent → recipe metadata (never executes)",
        binds_to: "POST /agent/dev/resolve",
        executable_by_extension: false,
    },
    {
        capability_id: "workspace.read",
        version: "1",
        risk: "medium",
        description: "Workspace Runtime read APIs",
        binds_to: "/agent/workspace/* (flag-gated)",
        executable_by_extension: false,
    },
    {
        capability_id: "workspace.pipeline",
        version: "1",
        risk: "high",
        description: "Preferred WR execution path POST .../pipeline",
        binds_to: "POST /agent/task/:id/pipeline",
        executable_by_extension: false,
    },
    {
        capability_id: "platform.search",
        version: "1",
        risk: "low",
        description: "Unified / omnisearch",
        binds_to: "GET /agent/search · /agent/platform/search",
        executable_by_extension: false,
    },
    {
        capability_id: "approvals.read",
        version: "1",
        risk: "medium",
        description: "List pending approvals (tokens never exposed)",
        binds_to: "GET /agent/approvals",
        executable_by_extension: false,
    },
    {
        capability_id: "chat.stream",
        version: "1",
        risk: "medium",
        description: "Chat run SSE stream",
        binds_to: "GET /agent/chats/:id/runs/:run_id/events",
        executable_by_extension: false,
    },
] as const;

export function listCapabilities(): CapabilityDef[] {
    return [...CAPABILITIES];
}

export function resolveCapability(id: string): CapabilityDef | null {
    return CAPABILITIES.find((c) => c.capability_id === id) || null;
}
