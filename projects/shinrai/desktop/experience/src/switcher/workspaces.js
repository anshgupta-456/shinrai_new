/**
 * Workspace Switcher — recent / favorites / quick open / remember last.
 * Workspace truth still lives in Core; this is chrome only.
 */

import { loadJson, saveJson, MemoryStorage } from "../store/persistence.js";

const KEY = "shinrai.desktop.experience.switcher.v1";

/**
 * @typedef {{
 *   id: string,
 *   name: string,
 *   product?: string | null,
 *   last_opened_at?: string,
 * }} SwitcherWorkspace
 */

/**
 * @typedef {{
 *   version: 1,
 *   recent: SwitcherWorkspace[],
 *   favorites: SwitcherWorkspace[],
 *   last_workspace_id: string | null,
 *   last_product: string | null,
 * }} SwitcherState
 */

/** @returns {SwitcherState} */
export function defaultSwitcherState() {
  return {
    version: 1,
    recent: [],
    favorites: [],
    last_workspace_id: null,
    last_product: null,
  };
}

export class WorkspaceSwitcher {
  /**
   * @param {{
   *   client: import('../core/client.js').CoreClient,
   *   storage?: MemoryStorage | Storage,
   *   maxRecent?: number,
   * }} opts
   */
  constructor(opts) {
    this.client = opts.client;
    this.storage = opts.storage || new MemoryStorage();
    this.maxRecent = opts.maxRecent ?? 20;
    /** @type {SwitcherState} */
    this.state = /** @type {SwitcherState} */ (loadJson(this.storage, KEY, defaultSwitcherState()));
    /** @type {SwitcherWorkspace[]} */
    this.catalog = [];
  }

  persist() {
    this.state = /** @type {SwitcherState} */ (saveJson(this.storage, KEY, this.state));
    return this.state;
  }

  /** Load workspace list from Core. */
  async refreshCatalog() {
    const res = await this.client.listWorkspaces();
    const list = Array.isArray(res?.workspaces) ? res.workspaces : Array.isArray(res) ? res : [];
    this.catalog = list.map((w) => ({
      id: String(w.id || w.workspace_id),
      name: String(w.name || w.id || "workspace"),
      product: w.product || null,
      last_opened_at: w.updated_at || w.opened_at || undefined,
    }));
    return this.catalog;
  }

  /**
   * @param {SwitcherWorkspace} ws
   * @param {{ remember?: boolean }} [opts]
   */
  open(ws, opts = {}) {
    const remember = opts.remember !== false;
    const entry = {
      id: ws.id,
      name: ws.name,
      product: ws.product || null,
      last_opened_at: new Date().toISOString(),
    };
    this.state.recent = [entry, ...this.state.recent.filter((x) => x.id !== ws.id)].slice(
      0,
      this.maxRecent,
    );
    if (remember) {
      this.state.last_workspace_id = ws.id;
      this.state.last_product = ws.product || this.state.last_product;
    }
    return this.persist();
  }

  /** @param {SwitcherWorkspace} ws */
  favorite(ws) {
    const entry = { id: ws.id, name: ws.name, product: ws.product || null };
    this.state.favorites = [entry, ...this.state.favorites.filter((x) => x.id !== ws.id)].slice(0, 50);
    return this.persist();
  }

  /** @param {string} id */
  unfavorite(id) {
    this.state.favorites = this.state.favorites.filter((x) => x.id !== id);
    return this.persist();
  }

  /**
   * Quick open / search across Core catalog + recent + favorites.
   * @param {string} query
   */
  search(query) {
    const q = String(query || "").trim().toLowerCase();
    const pool = [
      ...this.state.favorites,
      ...this.state.recent,
      ...this.catalog,
    ];
    const seen = new Set();
    /** @type {SwitcherWorkspace[]} */
    const out = [];
    for (const w of pool) {
      if (seen.has(w.id)) continue;
      seen.add(w.id);
      if (!q || w.name.toLowerCase().includes(q) || w.id.toLowerCase().includes(q)) {
        out.push(w);
      }
    }
    return out;
  }

  remembered() {
    if (!this.state.last_workspace_id) return null;
    return (
      this.catalog.find((w) => w.id === this.state.last_workspace_id) ||
      this.state.recent.find((w) => w.id === this.state.last_workspace_id) || {
        id: this.state.last_workspace_id,
        name: this.state.last_workspace_id,
        product: this.state.last_product,
      }
    );
  }
}
