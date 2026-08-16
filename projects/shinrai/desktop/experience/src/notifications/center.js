/**
 * Notification Center — desktop-owned only.
 * Future-ready kinds for meetings / factory (no Wave 4/5 implementation).
 */

import { loadJson, saveJson, MemoryStorage } from "../store/persistence.js";
import { eventTypeOf } from "../core/sse.js";
import { sliceWindow } from "../perf/virtualList.js";

const KEY = "shinrai.desktop.experience.notifications.v1";

/**
 * @typedef {'workspace' | 'pipeline_complete' | 'pipeline_failed' | 'build_complete' | 'tests_complete' | 'meeting' | 'factory' | 'generic'} NotificationKind
 */

/**
 * @typedef {{
 *   id: string,
 *   kind: NotificationKind,
 *   title: string,
 *   body?: string,
 *   group?: string,
 *   unread: boolean,
 *   archived: boolean,
 *   created_at: string,
 *   meta?: Record<string, unknown>,
 * }} DesktopNotification
 */

/**
 * @typedef {{ version: 1, items: DesktopNotification[] }} NotificationState
 */

/** @returns {NotificationState} */
export function defaultNotificationState() {
  return { version: 1, items: [] };
}

export class NotificationCenter {
  /**
   * @param {{ storage?: MemoryStorage | Storage, max?: number }} [opts]
   */
  constructor(opts = {}) {
    this.storage = opts.storage || new MemoryStorage();
    this.max = opts.max ?? 200;
    /** @type {NotificationState} */
    this.state = /** @type {NotificationState} */ (
      loadJson(this.storage, KEY, defaultNotificationState())
    );
  }

  persist() {
    this.state.items = this.state.items.slice(0, this.max);
    this.state = /** @type {NotificationState} */ (saveJson(this.storage, KEY, this.state));
    return this.state;
  }

  unreadCount() {
    return this.state.items.filter((n) => n.unread && !n.archived).length;
  }

  /**
   * @param {Omit<DesktopNotification, 'id' | 'unread' | 'archived' | 'created_at'> & { id?: string }} n
   */
  push(n) {
    const item = {
      id: n.id || `n_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      kind: n.kind,
      title: n.title,
      body: n.body,
      group: n.group || n.kind,
      unread: true,
      archived: false,
      created_at: new Date().toISOString(),
      meta: n.meta,
    };
    this.state.items = [item, ...this.state.items];
    this.persist();
    return item;
  }

  /** @param {string} id */
  dismiss(id) {
    this.state.items = this.state.items.filter((n) => n.id !== id);
    return this.persist();
  }

  /** @param {string} id */
  archive(id) {
    const n = this.state.items.find((x) => x.id === id);
    if (n) {
      n.archived = true;
      n.unread = false;
    }
    return this.persist();
  }

  /** @param {string} id */
  markRead(id) {
    const n = this.state.items.find((x) => x.id === id);
    if (n) n.unread = false;
    return this.persist();
  }

  markAllRead() {
    for (const n of this.state.items) n.unread = false;
    return this.persist();
  }

  /** @returns {Record<string, DesktopNotification[]>} */
  grouped() {
    /** @type {Record<string, DesktopNotification[]>} */
    const g = {};
    for (const n of this.state.items.filter((x) => !x.archived)) {
      const key = n.group || n.kind;
      (g[key] ||= []).push(n);
    }
    return g;
  }

  /** @param {{ start?: number, count?: number, includeArchived?: boolean }} [opts] */
  list(opts = {}) {
    const items = this.state.items.filter((n) => opts.includeArchived || !n.archived);
    return sliceWindow(items, { start: opts.start ?? 0, count: opts.count ?? 50 });
  }

  /**
   * Map allowlisted WR SSE → desktop notifications (no new bus).
   * @param {import('../core/sse.js').SseFrame} frame
   */
  fromWorkspaceEvent(frame) {
    const type = eventTypeOf(frame);
    if (type === "pipeline_completed") {
      return this.push({
        kind: "pipeline_complete",
        title: "Pipeline complete",
        body: type,
        group: "pipeline",
        meta: { type, payload: frame.payload },
      });
    }
    if (type === "pipeline_failed") {
      return this.push({
        kind: "pipeline_failed",
        title: "Pipeline failed",
        body: type,
        group: "pipeline",
        meta: { type, payload: frame.payload },
      });
    }
    if (type === "tool_invocation_completed") {
      const ref = /** @type {any} */ (frame.payload || {}).tool_ref || "";
      if (String(ref).includes("build") || String(ref) === "dev.build") {
        return this.push({
          kind: "build_complete",
          title: "Build complete",
          group: "build",
          meta: { type, payload: frame.payload },
        });
      }
      if (String(ref).includes("test") || String(ref) === "dev.test") {
        return this.push({
          kind: "tests_complete",
          title: "Tests complete",
          group: "tests",
          meta: { type, payload: frame.payload },
        });
      }
    }
    if (type.startsWith("workspace_")) {
      return this.push({
        kind: "workspace",
        title: type.replace(/^workspace_/, "Workspace "),
        group: "workspace",
        meta: { type, payload: frame.payload },
      });
    }
    return null;
  }

  /** Future-ready stubs — Wave 4/5 must not be implemented here. */
  reserveMeetingSlot() {
    return { kind: "meeting", ready: false, wave: 4 };
  }
  reserveFactorySlot() {
    return { kind: "factory", ready: false, wave: 5 };
  }
}
