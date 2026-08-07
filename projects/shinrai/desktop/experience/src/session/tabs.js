/**
 * Editor session — tabs metadata only (no editor engine).
 */

import { loadJson, saveJson, MemoryStorage } from "../store/persistence.js";

const KEY = "shinrai.desktop.experience.tabs.v1";

/**
 * @typedef {{
 *   id: string,
 *   path: string,
 *   title: string,
 *   pinned: boolean,
 *   dirty: boolean,
 *   group?: string | null,
 *   split?: 'left' | 'right' | 'top' | 'bottom' | null,
 *   opened_at: string,
 * }} EditorTab
 */

/**
 * @typedef {{
 *   version: 1,
 *   workspace_id: string | null,
 *   open: EditorTab[],
 *   recent: EditorTab[],
 *   active_id: string | null,
 *   split: { orientation: 'horizontal' | 'vertical' | null, primary_id: string | null, secondary_id: string | null },
 * }} TabSession
 */

/** @returns {TabSession} */
export function defaultTabSession() {
  return {
    version: 1,
    workspace_id: null,
    open: [],
    recent: [],
    active_id: null,
    split: { orientation: null, primary_id: null, secondary_id: null },
  };
}

export class EditorSessionStore {
  /**
   * @param {{ storage?: MemoryStorage | Storage, maxRecent?: number }} [opts]
   */
  constructor(opts = {}) {
    this.storage = opts.storage || new MemoryStorage();
    this.maxRecent = opts.maxRecent ?? 40;
    /** @type {TabSession} */
    this.state = /** @type {TabSession} */ (loadJson(this.storage, KEY, defaultTabSession()));
  }

  persist() {
    this.state = /** @type {TabSession} */ (saveJson(this.storage, KEY, this.state));
    return this.state;
  }

  /** Restore from chrome storage (desktop-owned). */
  restore() {
    this.state = /** @type {TabSession} */ (loadJson(this.storage, KEY, defaultTabSession()));
    return this.state;
  }

  /**
   * @param {{ path: string, title?: string, workspaceId?: string | null }} p
   */
  openTab(p) {
    const path = String(p.path);
    let tab = this.state.open.find((t) => t.path === path);
    if (!tab) {
      tab = {
        id: `tab_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
        path,
        title: p.title || path.split(/[/\\]/).pop() || path,
        pinned: false,
        dirty: false,
        group: null,
        split: null,
        opened_at: new Date().toISOString(),
      };
      this.state.open.push(tab);
    }
    if (p.workspaceId) this.state.workspace_id = p.workspaceId;
    this.state.active_id = tab.id;
    this._touchRecent(tab);
    return this.persist();
  }

  /** @param {string} tabId */
  closeTab(tabId) {
    const tab = this.state.open.find((t) => t.id === tabId);
    this.state.open = this.state.open.filter((t) => t.id !== tabId);
    if (this.state.active_id === tabId) {
      this.state.active_id = this.state.open[this.state.open.length - 1]?.id || null;
    }
    if (tab) this._touchRecent(tab);
    if (this.state.split.primary_id === tabId) this.state.split.primary_id = null;
    if (this.state.split.secondary_id === tabId) this.state.split.secondary_id = null;
    return this.persist();
  }

  /** @param {string} tabId */
  pinTab(tabId) {
    const tab = this.state.open.find((t) => t.id === tabId);
    if (tab) tab.pinned = true;
    return this.persist();
  }

  /** @param {string} tabId */
  unpinTab(tabId) {
    const tab = this.state.open.find((t) => t.id === tabId);
    if (tab) tab.pinned = false;
    return this.persist();
  }

  /** @param {string} tabId @param {boolean} dirty */
  setDirty(tabId, dirty) {
    const tab = this.state.open.find((t) => t.id === tabId);
    if (tab) tab.dirty = !!dirty;
    return this.persist();
  }

  /**
   * Split view metadata only (no editor engine).
   * @param {{ orientation: 'horizontal' | 'vertical' | null, primaryId?: string | null, secondaryId?: string | null }} s
   */
  setSplit(s) {
    this.state.split = {
      orientation: s.orientation,
      primary_id: s.primaryId ?? this.state.split.primary_id,
      secondary_id: s.secondaryId ?? this.state.split.secondary_id,
    };
    return this.persist();
  }

  /** @param {EditorTab} tab */
  _touchRecent(tab) {
    const copy = { ...tab, dirty: false };
    this.state.recent = [copy, ...this.state.recent.filter((t) => t.path !== tab.path)].slice(
      0,
      this.maxRecent,
    );
  }
}
