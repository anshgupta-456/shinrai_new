/**
 * UI session state — last workspace + chrome (desktop-runtime §24).
 * Plain JSON under data root; never opens catalog/SQLCipher (Electron ABI-safe).
 */
import fs from "node:fs";
import path from "node:path";
import { dataRoot } from "../../stage1/src/paths.js";

export const SESSION_FILE = "ui-session.json";
export const SESSION_VERSION = 1;

export function sessionPath(env = process.env) {
  return path.join(dataRoot(env), SESSION_FILE);
}

/**
 * @typedef {{
 *   version: number,
 *   last_workspace_id: string | null,
 *   last_product: string | null,
 *   open_chat_id: string | null,
 *   updated_at: string,
 * }} UiSession
 */

/** @returns {UiSession} */
export function defaultSession() {
  return {
    version: SESSION_VERSION,
    last_workspace_id: null,
    last_product: null,
    open_chat_id: null,
    updated_at: new Date().toISOString(),
  };
}

/** @returns {UiSession} */
export function loadSession(env = process.env) {
  const file = sessionPath(env);
  if (!fs.existsSync(file)) return defaultSession();
  try {
    const raw = JSON.parse(fs.readFileSync(file, "utf8"));
    if (!raw || typeof raw !== "object") return defaultSession();
    return {
      ...defaultSession(),
      version: Number(raw.version) || SESSION_VERSION,
      last_workspace_id:
        typeof raw.last_workspace_id === "string" ? raw.last_workspace_id : null,
      last_product: typeof raw.last_product === "string" ? raw.last_product : null,
      open_chat_id: typeof raw.open_chat_id === "string" ? raw.open_chat_id : null,
      updated_at: typeof raw.updated_at === "string" ? raw.updated_at : defaultSession().updated_at,
    };
  } catch {
    return defaultSession();
  }
}

/** @param {Partial<UiSession>} patch */
export function saveSession(patch, env = process.env) {
  const root = dataRoot(env);
  fs.mkdirSync(root, { recursive: true, mode: 0o700 });
  const next = {
    ...loadSession(env),
    ...patch,
    version: SESSION_VERSION,
    updated_at: new Date().toISOString(),
  };
  fs.writeFileSync(sessionPath(env), JSON.stringify(next, null, 2) + "\n", {
    mode: 0o600,
  });
  return next;
}

export function clearSession(env = process.env) {
  const file = sessionPath(env);
  if (fs.existsSync(file)) fs.unlinkSync(file);
  return defaultSession();
}
