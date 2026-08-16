/**
 * Shell boot plan — §24.1 Stage 3: restore last workspace or show picker.
 * No network on the interactive path.
 */
import { loadSession, saveSession } from "./sessionState.js";
import { getWorkspace, listWorkspaces, touchWorkspaceOpened } from "./workspaceRegistry.js";

/**
 * Decide cold-start UI without opening catalogs.
 */
export function planBoot(env = process.env) {
  const session = loadSession(env);
  const workspaces = listWorkspaces(env);

  if (session.last_workspace_id) {
    const ws = getWorkspace(session.last_workspace_id, env);
    if (ws) {
      return {
        action: "restore",
        workspace: ws,
        workspaces,
        session,
        reason: "last_workspace_present",
      };
    }
  }

  return {
    action: "picker",
    workspace: null,
    workspaces,
    session,
    reason: session.last_workspace_id
      ? "last_workspace_missing"
      : workspaces.length === 0
        ? "empty_registry"
        : "no_last_workspace",
  };
}

/**
 * User (or restore) opens a workspace — update session + manifest timestamp.
 */
export function openWorkspaceInSession(workspaceId, env = process.env) {
  const ws = getWorkspace(workspaceId, env);
  if (!ws) {
    const err = new Error(`workspace not found: ${workspaceId}`);
    err.code = "WORKSPACE_MISSING";
    throw err;
  }
  touchWorkspaceOpened(workspaceId, env);
  const session = saveSession(
    {
      last_workspace_id: workspaceId,
      last_product: ws.product,
    },
    env,
  );
  return { workspace: getWorkspace(workspaceId, env), session };
}

/** Return to picker without deleting workspaces. */
export function closeWorkspaceInSession(env = process.env) {
  return saveSession(
    {
      last_workspace_id: null,
      open_chat_id: null,
    },
    env,
  );
}
