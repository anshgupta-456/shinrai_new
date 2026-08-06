/**
 * Shell main host — boot plan + optional Core spawn (Stage-7 launcher).
 */
import { planBoot, openWorkspaceInSession, closeWorkspaceInSession } from "./shellBoot.js";
import { listWorkspaces } from "./workspaceRegistry.js";
import { loadSession } from "./sessionState.js";

export { planBoot, openWorkspaceInSession, closeWorkspaceInSession };
export { listWorkspaces, getWorkspace } from "./workspaceRegistry.js";
export { loadSession, saveSession, clearSession } from "./sessionState.js";

/**
 * Open workspace in session and spawn Core with brokered env.
 * @param {{ workspaceId: string, env?: NodeJS.ProcessEnv, mode?: 'fork'|'electron', electronApi?: object, spawnCore?: Function }} opts
 */
export async function openWorkspaceWithCore(opts) {
  const env = opts.env || process.env;
  const opened = openWorkspaceInSession(opts.workspaceId, env);
  const spawn =
    opts.spawnCore ||
    (await import("../../stage7/src/coreLauncher.js")).spawnCoreWithBrokeredEnv;
  const core = await spawn({
    workspaceId: opts.workspaceId,
    env,
    mode: opts.mode || "fork",
    electronApi: opts.electronApi,
  });
  return { ...opened, core };
}

/** Snapshot for renderer / gate (no secrets). */
export function shellSnapshot(env = process.env) {
  const plan = planBoot(env);
  return {
    action: plan.action,
    reason: plan.reason,
    workspace_id: plan.workspace?.id || null,
    workspace_name: plan.workspace?.name || null,
    product: plan.workspace?.product || plan.session.last_product,
    workspace_count: plan.workspaces.length,
    workspaces: plan.workspaces.map((w) => ({
      id: w.id,
      name: w.name,
      product: w.product,
    })),
    session: loadSession(env),
  };
}
