/**
 * Workspace SSE consumer — Core GET /agent/workspace/:id/events?after_seq=
 * No new event bus. Filters to Wave 3 allowlist prefixes.
 */

import { isAllowedWorkspaceEvent } from "../architecture.js";

/**
 * @typedef {{
 *   type?: string,
 *   event?: string,
 *   seq?: number,
 *   payload?: Record<string, unknown>,
 *   [k: string]: unknown,
 * }} SseFrame
 */

/**
 * Parse one SSE `data:` JSON line payload into a frame.
 * @param {string} data
 * @returns {SseFrame | null}
 */
export function parseSseData(data) {
  const t = String(data || "").trim();
  if (!t || t === "[DONE]") return null;
  try {
    return JSON.parse(t);
  } catch {
    return null;
  }
}

/** @param {SseFrame} frame */
export function eventTypeOf(frame) {
  if (!frame || typeof frame !== "object") return "";
  if (typeof frame.type === "string") return frame.type;
  if (typeof frame.event === "string") return frame.event;
  return "";
}

/**
 * Batch frames for incremental UI updates (no polling).
 */
export class EventBatcher {
  /**
   * @param {{
   *   onFlush: (frames: SseFrame[]) => void,
   *   windowMs?: number,
   *   maxBatch?: number,
   *   now?: () => number,
   *   schedule?: (fn: () => void, ms: number) => ReturnType<typeof setTimeout>,
   *   clearSchedule?: (id: ReturnType<typeof setTimeout>) => void,
   * }} opts
   */
  constructor(opts) {
    this.onFlush = opts.onFlush;
    this.windowMs = opts.windowMs ?? 32;
    this.maxBatch = opts.maxBatch ?? 64;
    this.now = opts.now || (() => Date.now());
    this.schedule = opts.schedule || ((fn, ms) => setTimeout(fn, ms));
    this.clearSchedule = opts.clearSchedule || ((id) => clearTimeout(id));
    /** @type {SseFrame[]} */
    this._buf = [];
    /** @type {ReturnType<typeof setTimeout> | null} */
    this._timer = null;
  }

  /** @param {SseFrame} frame */
  push(frame) {
    this._buf.push(frame);
    if (this._buf.length >= this.maxBatch) {
      this.flush();
      return;
    }
    if (this._timer == null) {
      this._timer = this.schedule(() => this.flush(), this.windowMs);
    }
  }

  flush() {
    if (this._timer != null) {
      this.clearSchedule(this._timer);
      this._timer = null;
    }
    if (!this._buf.length) return;
    const frames = this._buf;
    this._buf = [];
    this.onFlush(frames);
  }

  dispose() {
    this.flush();
  }
}

/**
 * Subscribe to workspace SSE. Host may pass a MessagePort-backed fetch; tests pass mock.
 *
 * @param {{
 *   baseUrl: string,
 *   workspaceId: string,
 *   afterSeq?: number,
 *   getHeaders?: () => Record<string, string> | Promise<Record<string, string>>,
 *   fetchImpl?: typeof fetch,
 *   onEvent: (frame: SseFrame) => void,
 *   onError?: (err: Error) => void,
 *   signal?: AbortSignal,
 *   filter?: (type: string) => boolean,
 * }} opts
 * @returns {{ close: () => void, getLastSeq: () => number }}
 */
export function subscribeWorkspaceEvents(opts) {
  const filter = opts.filter || isAllowedWorkspaceEvent;
  let lastSeq = typeof opts.afterSeq === "number" ? opts.afterSeq : -1;
  let closed = false;
  const ac = new AbortController();
  if (opts.signal) {
    if (opts.signal.aborted) ac.abort();
    else opts.signal.addEventListener("abort", () => ac.abort(), { once: true });
  }

  const run = async () => {
    const base = String(opts.baseUrl).replace(/\/$/, "");
    const url = new URL(
      `${base}/agent/workspace/${encodeURIComponent(opts.workspaceId)}/events`,
    );
    if (lastSeq >= 0) url.searchParams.set("after_seq", String(lastSeq));
    const headers = {
      Accept: "text/event-stream",
      ...(opts.getHeaders ? await opts.getHeaders() : {}),
    };
    const fetchImpl = opts.fetchImpl || globalThis.fetch.bind(globalThis);
    let res;
    try {
      res = await fetchImpl(url.toString(), { headers, signal: ac.signal });
    } catch (err) {
      if (!closed && opts.onError) opts.onError(/** @type {Error} */ (err));
      return;
    }
    if (!res.ok || !res.body) {
      if (!closed && opts.onError) {
        opts.onError(new Error(`sse_http_${res.status}`));
      }
      return;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    try {
      while (!closed) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const parts = buf.split("\n");
        buf = parts.pop() || "";
        for (const line of parts) {
          if (!line.startsWith("data:")) continue;
          const frame = parseSseData(line.slice(5));
          if (!frame) continue;
          const type = eventTypeOf(frame);
          if (typeof frame.seq === "number") lastSeq = frame.seq;
          if (!filter(type)) continue;
          opts.onEvent(frame);
        }
      }
    } catch (err) {
      if (!closed && opts.onError) opts.onError(/** @type {Error} */ (err));
    }
  };

  void run();

  return {
    close() {
      closed = true;
      ac.abort();
    },
    getLastSeq() {
      return lastSeq;
    },
  };
}

/**
 * Incremental SSE feeder for tests / MessagePort adapters (no network).
 * @param {{
 *   onEvent: (frame: SseFrame) => void,
 *   filter?: (type: string) => boolean,
 *   batch?: EventBatcher,
 * }} opts
 */
export function createSseIngest(opts) {
  const filter = opts.filter || isAllowedWorkspaceEvent;
  return {
    /** @param {SseFrame | string} raw */
    push(raw) {
      const frame = typeof raw === "string" ? parseSseData(raw) : raw;
      if (!frame) return false;
      const type = eventTypeOf(frame);
      if (!filter(type)) return false;
      if (opts.batch) opts.batch.push(frame);
      else opts.onEvent(frame);
      return true;
    },
  };
}
