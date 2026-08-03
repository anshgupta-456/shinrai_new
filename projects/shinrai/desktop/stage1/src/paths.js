import os from "node:os";
import path from "node:path";

/**
 * Platform data root per desktop-runtime §3.2.
 * Override with SHINRAI_DATA_ROOT for tests/gates (never touch real user data).
 */
export function dataRoot(env = process.env) {
  if (env.SHINRAI_DATA_ROOT) {
    return path.resolve(env.SHINRAI_DATA_ROOT);
  }
  if (process.platform === "win32") {
    const base = env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local");
    return path.join(base, "SHINRAI");
  }
  if (process.platform === "darwin") {
    return path.join(os.homedir(), "Library", "Application Support", "SHINRAI");
  }
  const xdg = env.XDG_DATA_HOME || path.join(os.homedir(), ".local", "share");
  return path.join(xdg, "shinrai");
}

export function devicePaths(root) {
  return {
    root,
    appDb: path.join(root, "app.db"),
    deviceJson: path.join(root, "device.json"),
    keysDir: path.join(root, "keys"),
    deviceWrapped: path.join(root, "keys", "device.wrapped"),
    recoveryHint: path.join(root, "keys", "recovery.hint"),
    logsDir: path.join(root, "logs"),
    crashDir: path.join(root, "crash"),
    tmpDir: path.join(root, "tmp"),
    workspacesDir: path.join(root, "workspaces"),
    backupsDir: path.join(root, "backups"),
  };
}

export function workspacePaths(root, workspaceId) {
  const dir = path.join(root, "workspaces", workspaceId);
  return {
    dir,
    manifest: path.join(dir, "workspace.json"),
    catalog: path.join(dir, "catalog.db"),
    index: path.join(dir, "index.db"),
    cache: path.join(dir, "cache.db"),
    blobs: path.join(dir, "blobs"),
    vectors: path.join(dir, "vectors"),
    journal: path.join(dir, "journal"),
    exports: path.join(dir, "exports"),
    trash: path.join(dir, "trash"),
    wdkWrapped: path.join(dir, "wdk.wrapped"),
  };
}
