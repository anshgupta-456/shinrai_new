/**
 * Workspace History — desktop chrome state only (not WR truth).
 */

import { loadJson, saveJson, MemoryStorage } from "../store/persistence.js";
import { sliceWindow } from "../perf/virtualList.js";

const KEY = "shinrai.desktop.experience.history.v1";

/**
 * @typedef {{
 *   id: string,
 *   category: 'file' | 'search' | 'recipe' | 'tool' | 'build' | 'test' | 'bookmark' | 'favorite',
 *   label: string,
 *   value?: string,
 *   at: string,
 *   meta?: Record<string, unknown>,
 * }} HistoryEntry
 */

/**
 * @typedef {{
 *   version: 1,
 *   entries: HistoryEntry[],
 *   bookmarks: HistoryEntry[],
 *   favorites: HistoryEntry[],
 * }} HistoryState
 */

/** @returns {HistoryState} */
export function defaultHistoryState() {
  return { version: 1, entries: [], bookmarks: [], favorites: [] };
}

export class WorkspaceHistory {
  /**
   * @param {{ storage?: MemoryStorage | Storage, max?: number }} [opts]
   */
  constructor(opts = {}) {
    this.storage = opts.storage || new MemoryStorage();
    this.max = opts.max ?? 300;
    /** @type {HistoryState} */
    this.state = /** @type {HistoryState} */ (loadJson(this.storage, KEY, defaultHistoryState()));
  }

  persist() {
    this.state.entries = this.state.entries.slice(0, this.max);
    this.state = /** @type {HistoryState} */ (saveJson(this.storage, KEY, this.state));
    return this.state;
  }

  /**
   * @param {Omit<HistoryEntry, 'id' | 'at'> & { id?: string }} e
   */
  record(e) {
    const entry = {
      id: e.id || `h_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      category: e.category,
      label: e.label,
      value: e.value,
      at: new Date().toISOString(),
      meta: e.meta,
    };
    this.state.entries = [
      entry,
      ...this.state.entries.filter(
        (x) => !(x.category === entry.category && x.label === entry.label && x.value === entry.value),
      ),
    ];
    return this.persist();
  }

  recentFiles() {
    return this.state.entries.filter((e) => e.category === "file").slice(0, 30);
  }
  recentSearches() {
    return this.state.entries.filter((e) => e.category === "search").slice(0, 30);
  }
  recentRecipes() {
    return this.state.entries.filter((e) => e.category === "recipe").slice(0, 30);
  }
  recentTools() {
    return this.state.entries.filter((e) => e.category === "tool").slice(0, 30);
  }
  recentBuilds() {
    return this.state.entries.filter((e) => e.category === "build").slice(0, 30);
  }
  recentTests() {
    return this.state.entries.filter((e) => e.category === "test").slice(0, 30);
  }

  /** @param {{ start?: number, count?: number }} [window] */
  timeline(window = { start: 0, count: 50 }) {
    return sliceWindow(this.state.entries, {
      start: window.start ?? 0,
      count: window.count ?? 50,
    });
  }

  /** @param {HistoryEntry} e */
  bookmark(e) {
    const copy = { ...e, category: /** @type {'bookmark'} */ ("bookmark"), id: e.id || `bm_${Date.now()}` };
    this.state.bookmarks = [copy, ...this.state.bookmarks.filter((x) => x.label !== copy.label)].slice(
      0,
      100,
    );
    return this.persist();
  }

  /** @param {HistoryEntry} e */
  favorite(e) {
    const copy = { ...e, category: /** @type {'favorite'} */ ("favorite"), id: e.id || `fav_${Date.now()}` };
    this.state.favorites = [copy, ...this.state.favorites.filter((x) => x.label !== copy.label)].slice(
      0,
      100,
    );
    return this.persist();
  }
}
