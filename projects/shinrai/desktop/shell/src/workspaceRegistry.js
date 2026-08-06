/**
 * Workspace registry for the picker.
 * Scans workspaces under data root via workspace.json manifests.
 * No app.db / better-sqlite3 (safe in Electron main).
 */
import fs from "node:fs";
import { dataRoot, devicePaths, workspacePaths } from "../../stage1/src/paths.js";

/**
 * @typedef {{
 *   id: string,
 *   name: string,
 *   product: string,
 *   path: string,
 *   created_at: string | null,
 *   last_opened_at: string | null,
 *   broker_seed?: boolean,
 * }} WorkspaceSummary
 */

/**
 * @param {NodeJS.ProcessEnv} [env]
 * @returns {WorkspaceSummary[]}
 */
export function listWorkspaces(env = process.env) {
  const root = dataRoot(env);
  const { workspacesDir } = devicePaths(root);
  if (!fs.existsSync(workspacesDir)) return [];

  const out = [];
  for (const ent of fs.readdirSync(workspacesDir, { withFileTypes: true })) {
    if (!ent.isDirectory()) continue;
    const id = ent.name;
    const wp = workspacePaths(root, id);
    if (!fs.existsSync(wp.manifest)) continue;
    let manifest;
    try {
      manifest = JSON.parse(fs.readFileSync(wp.manifest, "utf8"));
    } catch {
      continue;
    }
    out.push({
      id: String(manifest.id || id),
      name: String(manifest.name || id),
      product: String(manifest.product || "corporate"),
      path: wp.dir,
      created_at: typeof manifest.created_at === "string" ? manifest.created_at : null,
      last_opened_at:
        typeof manifest.last_opened_at === "string" ? manifest.last_opened_at : null,
      broker_seed: manifest.broker_seed === true,
    });
  }

  out.sort((a, b) => {
    const ta = a.last_opened_at || a.created_at || "";
    const tb = b.last_opened_at || b.created_at || "";
    return tb.localeCompare(ta);
  });
  return out;
}

export function getWorkspace(workspaceId, env = process.env) {
  return listWorkspaces(env).find((w) => w.id === workspaceId) || null;
}

/** Touch last_opened_at on manifest (picker cache). */
export function touchWorkspaceOpened(workspaceId, env = process.env) {
  const root = dataRoot(env);
  const wp = workspacePaths(root, workspaceId);
  if (!fs.existsSync(wp.manifest)) {
    const err = new Error(`workspace not found: ${workspaceId}`);
    err.code = "WORKSPACE_MISSING";
    throw err;
  }
  const manifest = JSON.parse(fs.readFileSync(wp.manifest, "utf8"));
  manifest.last_opened_at = new Date().toISOString();
  fs.writeFileSync(wp.manifest, JSON.stringify(manifest, null, 2) + "\n", {
    mode: 0o600,
  });
  return manifest;
}
