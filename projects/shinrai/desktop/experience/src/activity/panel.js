/**
 * Developer Activity Panel — pipelines / tools / recipes / tasks via Core REST + WR SSE.
 */

import { sliceWindow } from "../perf/virtualList.js";
import { eventTypeOf } from "../core/sse.js";

/**
 * @typedef {{
 *   id: string,
 *   kind: 'pipeline' | 'task' | 'tool' | 'recipe',
 *   state: string,
 *   title: string,
 *   updated_at: string,
 *   progress?: number | null,
 *   raw?: Record<string, unknown>,
 * }} ActivityItem
 */

export class ActivityPanel {
  /**
   * @param {{ client: import('../core/client.js').CoreClient }} opts
   */
  constructor(opts) {
    this.client = opts.client;
    /** @type {ActivityItem[]} */
    this.items = [];
    /** @type {ActivityItem[]} */
    this.timeline = [];
  }

  /**
   * Snapshot from Core REST (no polling after SSE attaches).
   * @param {{ projectId: string }} p
   */
  async refresh(p) {
    const [pipelinesRes, tasksRes, recipesRes] = await Promise.all([
      this.client.listPipelines(p.projectId),
      this.client.listTasks(p.projectId),
      this.client.listRecipeRuns(p.projectId),
    ]);
    const pipelines = Array.isArray(pipelinesRes?.pipelines) ? pipelinesRes.pipelines : [];
    const tasks = Array.isArray(tasksRes?.tasks) ? tasksRes.tasks : [];
    const runs = Array.isArray(recipesRes?.runs) ? recipesRes.runs : [];

    /** @type {ActivityItem[]} */
    const items = [];
    for (const pl of pipelines) {
      items.push({
        id: `pipeline:${pl.id || pl.pipeline_id}`,
        kind: "pipeline",
        state: String(pl.state || "unknown"),
        title: pl.message || pl.recipe_ref || pl.id || "pipeline",
        updated_at: pl.updated_at || pl.created_at || new Date().toISOString(),
        progress: typeof pl.progress === "number" ? pl.progress : null,
        raw: pl,
      });
    }
    for (const t of tasks) {
      items.push({
        id: `task:${t.id || t.task_id}`,
        kind: "task",
        state: String(t.state || "unknown"),
        title: t.message || t.title || t.id || "task",
        updated_at: t.updated_at || t.created_at || new Date().toISOString(),
        raw: t,
      });
    }
    for (const r of runs) {
      items.push({
        id: `recipe:${r.run_id || r.id}`,
        kind: "recipe",
        state: String(r.state || "unknown"),
        title: r.recipe_ref || r.run_id || "recipe",
        updated_at: r.updated_at || r.created_at || new Date().toISOString(),
        raw: r,
      });
    }
    this.items = items.sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)));
    return this.items;
  }

  runningPipelines() {
    return this.items.filter((i) => i.kind === "pipeline" && isActive(i.state));
  }
  completedPipelines() {
    return this.items.filter((i) => i.kind === "pipeline" && i.state === "completed");
  }
  failedPipelines() {
    return this.items.filter(
      (i) => i.kind === "pipeline" && (i.state === "failed" || i.state === "cancelled"),
    );
  }
  queuedTasks() {
    return this.items.filter(
      (i) => i.kind === "task" && (i.state === "queued" || i.state === "pending"),
    );
  }
  runningTools() {
    return this.items.filter((i) => i.kind === "tool" && isActive(i.state));
  }
  recentRecipes() {
    return this.items.filter((i) => i.kind === "recipe").slice(0, 20);
  }

  /**
   * Apply filtered WR SSE frames (pipeline_/tool_/recipe_ only reach here when allowlisted).
   * @param {import('../core/sse.js').SseFrame} frame
   */
  applyEvent(frame) {
    const type = eventTypeOf(frame);
    const payload = (frame.payload && typeof frame.payload === "object"
      ? frame.payload
      : frame) ;
    const now = new Date().toISOString();
    /** @type {ActivityItem | null} */
    let item = null;
    if (type.startsWith("pipeline_")) {
      const id = String(
        /** @type {any} */ (payload).pipeline_id ||
          /** @type {any} */ (payload).id ||
          `pipe_${type}`,
      );
      item = {
        id: `pipeline:${id}`,
        kind: "pipeline",
        state: stateFromEvent(type, "pipeline"),
        title: String(/** @type {any} */ (payload).message || id),
        updated_at: now,
        progress:
          typeof /** @type {any} */ (payload).progress === "number"
            ? /** @type {any} */ (payload).progress
            : null,
        raw: /** @type {Record<string, unknown>} */ (payload),
      };
    } else if (type.startsWith("tool_")) {
      const id = String(
        /** @type {any} */ (payload).invocation_id ||
          /** @type {any} */ (payload).id ||
          `tool_${type}`,
      );
      item = {
        id: `tool:${id}`,
        kind: "tool",
        state: stateFromEvent(type, "tool"),
        title: String(/** @type {any} */ (payload).tool_ref || id),
        updated_at: now,
        raw: /** @type {Record<string, unknown>} */ (payload),
      };
    } else if (type.startsWith("recipe_")) {
      const id = String(
        /** @type {any} */ (payload).run_id ||
          /** @type {any} */ (payload).id ||
          `recipe_${type}`,
      );
      item = {
        id: `recipe:${id}`,
        kind: "recipe",
        state: stateFromEvent(type, "recipe"),
        title: String(/** @type {any} */ (payload).recipe_ref || id),
        updated_at: now,
        raw: /** @type {Record<string, unknown>} */ (payload),
      };
    }
    if (!item) return null;
    this.items = [item, ...this.items.filter((x) => x.id !== item.id)];
    this.timeline = [item, ...this.timeline].slice(0, 200);
    return item;
  }

  /** @param {{ start?: number, count?: number }} [window] */
  timelineWindow(window = { start: 0, count: 50 }) {
    return sliceWindow(this.timeline, {
      start: window.start ?? 0,
      count: window.count ?? 50,
    });
  }
}

/** @param {string} state */
function isActive(state) {
  return ["running", "started", "in_progress", "progress", "authorizing"].includes(state);
}

/** @param {string} type @param {string} kind */
function stateFromEvent(type, kind) {
  if (type.endsWith("_completed")) return "completed";
  if (type.endsWith("_failed")) return "failed";
  if (type.endsWith("_cancelled")) return "cancelled";
  if (type.endsWith("_started") || type.endsWith("_progress") || type.endsWith("_stage")) {
    return "running";
  }
  if (type.endsWith("_authorized") || type.endsWith("_validated")) return "pending";
  return kind;
}
