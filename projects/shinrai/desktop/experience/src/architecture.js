/**
 * Architectural law — Desktop Experience is PRESENTATION ONLY.
 *
 * Desktop → Core REST/SSE → WR → Pipeline → Recipe → Tool → ToolPort → SIL → Spark
 *
 * Forbidden in this package (enforced by architectureFence.test.mjs):
 * - inference, Git, filesystem workspace ops, process spawn
 * - Spark / SIL clients
 * - Workspace Runtime / Developer Runtime internals
 * - custom scheduler / execution engine / event bus
 */

export const DESKTOP_LAW = Object.freeze({
  role: "presentation",
  path: "Desktop → Core REST/SSE → Workspace Runtime → Execution Pipeline → Recipe Runtime → Tool Runtime → ToolPort → SIL → Spark",
  owns: Object.freeze([
    "window_layout",
    "tabs",
    "recent_ui_state",
    "notifications",
    "history",
    "preferences",
    "workspace_switcher",
  ]),
  never: Object.freeze([
    "inference",
    "git",
    "filesystem_ops",
    "spawn",
    "spark",
    "sil",
    "workspace_runtime_mutation",
    "scheduler",
    "execution_engine",
    "api_keys",
    "tokens_in_store",
  ]),
  consumeEvents: Object.freeze([
    "workspace_*",
    "pipeline_*",
    "tool_*",
    "recipe_*",
    "coordinator_*",
  ]),
});

/** @param {string} type */
export function isAllowedWorkspaceEvent(type) {
  if (typeof type !== "string") return false;
  return (
    type.startsWith("workspace_") ||
    type.startsWith("pipeline_") ||
    type.startsWith("tool_") ||
    type.startsWith("recipe_") ||
    type.startsWith("coordinator_")
  );
}
