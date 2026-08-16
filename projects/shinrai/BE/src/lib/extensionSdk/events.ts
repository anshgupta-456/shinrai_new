/**
 * Phase 7 — Event contract freeze (public vs internal SSE).
 */

/** Always-public chat / moat / TRUST frames (product FE). */
export const PUBLIC_SSE_EVENTS = [
    "run_started",
    "run_finished",
    "run_error",
    "text_delta",
    "message",
    "thinking_delta",
    "thinking_summary",
    "tool_call_start",
    "tool_progress",
    "tool_call_done",
    "agent_handover",
    "agent_plan",
    "agent_plan_step",
    "agent_sources",
    "citation_verification",
    "approval_draft",
    "approval_resolved",
    "memories_used",
    "model_fallback",
    "compacted",
    "budget_exceeded",
    "ui_control",
    "clarify_request",
] as const;

/**
 * Desktop Experience Wave-3 allowlist prefixes (frozen).
 * Full WR event catalogue exists; desktop consumes only these prefixes.
 */
export const DESKTOP_SSE_PREFIXES = [
    "workspace_",
    "pipeline_",
    "tool_",
    "recipe_",
    "coordinator_",
] as const;

/** WR frames — experimental public when WR flag on; not Desktop-default. */
export const WR_SSE_PREFIXES = [
    "workspace_",
    "project_",
    "artifact_",
    "relationship_",
    "agent_",
    "task_",
    "recipe_",
    "tool_invocation_",
    "pipeline_",
    "coordinator_",
    "worker_",
    "coordination_",
] as const;

/** Never on the public wire. */
export const INTERNAL_EVENT_RULES = [
    "Approval HMAC token bytes must never appear on approval_draft SSE",
    "Spark/SIL raw credentials never emit as events",
    "Embedding vectors never emit as events",
    "Service-key /internal traffic never mirrored to FE SSE",
] as const;

export function classifyEventType(type: string): "public" | "wr_experimental" | "unknown" {
    if ((PUBLIC_SSE_EVENTS as readonly string[]).includes(type)) return "public";
    if (WR_SSE_PREFIXES.some((p) => type.startsWith(p))) return "wr_experimental";
    return "unknown";
}
