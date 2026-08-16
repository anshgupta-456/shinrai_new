/**
 * Desktop helper — call Core Developer Intelligence (Wave 4).
 * Presentation only: resolve → then host may call runDev with execution fields.
 */

/**
 * @param {import('./client.js').CoreClient} client
 * @param {{
 *   utterance: string,
 *   projectId?: string,
 *   workspaceId?: string,
 *   workspaceRoot?: string,
 *   recent?: unknown[],
 * }} p
 */
export async function resolveThenPrepareRun(client, p) {
  const resolved = await client.resolveIntent({
    utterance: p.utterance,
    projectId: p.projectId,
    workspaceId: p.workspaceId,
    workspaceRoot: p.workspaceRoot,
    recent: p.recent,
  });
  if (!resolved?.ok || !resolved.execution) {
    return { resolved, runBody: null };
  }
  const ex = resolved.execution;
  return {
    resolved,
    runBody: {
      project_id: ex.project_id || p.projectId,
      tool_ref: ex.tool_ref,
      recipe_ref: ex.recipe_ref,
      workspace_root: ex.workspace_root || p.workspaceRoot,
      args: ex.args || {},
      message: ex.message || p.utterance,
    },
  };
}
