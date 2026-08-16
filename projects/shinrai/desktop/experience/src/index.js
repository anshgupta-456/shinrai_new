/**
 * Desktop Experience façade — wires presentation stores + Core client + SSE.
 */

import { isDesktopExperienceEnabled } from "./featureFlag.js";
import { DESKTOP_LAW, isAllowedWorkspaceEvent } from "./architecture.js";
import { CoreClient } from "./core/client.js";
import { EventBatcher, subscribeWorkspaceEvents, createSseIngest } from "./core/sse.js";
import { MemoryStorage } from "./store/persistence.js";
import { WorkspaceExplorer } from "./explorer/tree.js";
import { EditorSessionStore } from "./session/tabs.js";
import { ActivityPanel } from "./activity/panel.js";
import { NotificationCenter } from "./notifications/center.js";
import { WorkspaceHistory } from "./history/store.js";
import { SettingsStore } from "./settings/prefs.js";
import { WorkspaceSwitcher } from "./switcher/workspaces.js";

/**
 * @typedef {{
 *   baseUrl: string,
 *   getHeaders?: () => Record<string, string> | Promise<Record<string, string>>,
 *   fetchImpl?: typeof fetch,
 *   storage?: MemoryStorage | Storage,
 *   workspaceId?: string | null,
 *   projectId?: string | null,
 *   workspaceRoot?: string | null,
 * }} ExperienceOptions
 */

export class DesktopExperience {
  /** @param {ExperienceOptions} opts */
  constructor(opts) {
    this.enabled = isDesktopExperienceEnabled();
    this.storage = opts.storage || new MemoryStorage();
    this.client = new CoreClient({
      baseUrl: opts.baseUrl,
      getHeaders: opts.getHeaders,
      fetchImpl: opts.fetchImpl,
    });
    this.settings = new SettingsStore({ storage: this.storage });
    this.tabs = new EditorSessionStore({ storage: this.storage });
    this.notifications = new NotificationCenter({ storage: this.storage });
    this.history = new WorkspaceHistory({ storage: this.storage });
    this.switcher = new WorkspaceSwitcher({ client: this.client, storage: this.storage });
    this.activity = new ActivityPanel({ client: this.client });
    this.workspaceId = opts.workspaceId || null;
    this.projectId = opts.projectId || null;
    this.workspaceRoot = opts.workspaceRoot || null;
    this.explorer =
      this.workspaceId != null
        ? new WorkspaceExplorer({
            client: this.client,
            workspaceId: this.workspaceId,
            projectId: this.projectId,
            workspaceRoot: this.workspaceRoot,
          })
        : null;
    /** @type {ReturnType<typeof subscribeWorkspaceEvents> | null} */
    this._sse = null;
    this._batcher = new EventBatcher({
      onFlush: (frames) => {
        for (const f of frames) this._onFrame(f);
      },
    });
  }

  law() {
    return DESKTOP_LAW;
  }

  /**
   * @param {{
   *   workspaceId: string,
   *   projectId?: string | null,
   *   workspaceRoot?: string | null,
   *   name?: string,
   *   product?: string | null,
   * }} p
   */
  async attachWorkspace(p) {
    this.workspaceId = p.workspaceId;
    this.projectId = p.projectId || null;
    this.workspaceRoot = p.workspaceRoot || null;
    this.explorer = new WorkspaceExplorer({
      client: this.client,
      workspaceId: p.workspaceId,
      projectId: this.projectId,
      workspaceRoot: this.workspaceRoot,
    });
    this.switcher.open(
      {
        id: p.workspaceId,
        name: p.name || p.workspaceId,
        product: p.product || null,
      },
      { remember: this.settings.state.workspace.remember_last },
    );
    await this.explorer.loadProjects();
    if (this.projectId) await this.activity.refresh({ projectId: this.projectId });
    return this.snapshot();
  }

  /**
   * Start WR SSE (Core). Host may instead feed createSseIngest for MessagePort.
   * @param {{ afterSeq?: number, signal?: AbortSignal }} [opts]
   */
  startSse(opts = {}) {
    this.stopSse();
    if (!this.workspaceId) throw new Error("workspace_required");
    this._sse = subscribeWorkspaceEvents({
      baseUrl: this.client.baseUrl,
      workspaceId: this.workspaceId,
      afterSeq: opts.afterSeq,
      getHeaders: this.client.getHeaders,
      fetchImpl: this.client.fetchImpl,
      signal: opts.signal,
      filter: isAllowedWorkspaceEvent,
      onEvent: (frame) => this._batcher.push(frame),
    });
    return this._sse;
  }

  /** Offline / MessagePort ingest path. */
  createIngest() {
    return createSseIngest({
      filter: isAllowedWorkspaceEvent,
      batch: this._batcher,
      onEvent: (f) => this._onFrame(f),
    });
  }

  stopSse() {
    if (this._sse) {
      this._sse.close();
      this._sse = null;
    }
    this._batcher.flush();
  }

  /** @param {import('./core/sse.js').SseFrame} frame */
  _onFrame(frame) {
    this.activity.applyEvent(frame);
    this.notifications.fromWorkspaceEvent(frame);
  }

  snapshot() {
    return {
      enabled: this.enabled || this.settings.isFeatureEnabled("desktop_experience"),
      workspace_id: this.workspaceId,
      project_id: this.projectId,
      tabs: this.tabs.state,
      notifications: {
        unread: this.notifications.unreadCount(),
        items: this.notifications.list({ count: 20 }).items,
      },
      activity: {
        running_pipelines: this.activity.runningPipelines().length,
        failed_pipelines: this.activity.failedPipelines().length,
        queued_tasks: this.activity.queuedTasks().length,
      },
      settings: this.settings.state,
      switcher: {
        last: this.switcher.state.last_workspace_id,
        recent: this.switcher.state.recent.slice(0, 5),
      },
      law: DESKTOP_LAW.role,
    };
  }
}

export {
  isDesktopExperienceEnabled,
  DESKTOP_LAW,
  isAllowedWorkspaceEvent,
  CoreClient,
  EventBatcher,
  subscribeWorkspaceEvents,
  createSseIngest,
  MemoryStorage,
  WorkspaceExplorer,
  EditorSessionStore,
  ActivityPanel,
  NotificationCenter,
  WorkspaceHistory,
  SettingsStore,
  WorkspaceSwitcher,
};

export default DesktopExperience;
