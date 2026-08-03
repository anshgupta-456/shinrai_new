/**
 * WorkspaceManager — sole owner of open/close (§4.2).
 * At most 3 open, one active. No ambient "current workspace" for APIs.
 */
import fs from "node:fs";
import {
  createWorkspace as stage1Create,
  ensureDevice,
  openWorkspace as stage1Open,
} from "../../stage1/src/workspace.js";
import { openPlain } from "../../stage1/src/stores.js";
import { createHandle, isWorkspaceHandle, peekInternal } from "./handle.js";
import { IndexWorker } from "./indexWorker.js";

const MAX_OPEN = 3;

export class WorkspaceManager {
  constructor(env = process.env) {
    this.env = env;
    this._open = new Map(); // id -> { handle, worker, state }
    this._activeId = null;
  }

  list() {
    const { paths } = ensureDevice(this.env);
    const app = openPlain(paths.appDb, { precious: true });
    const rows = app
      .prepare(
        `SELECT workspace_id AS id, name, product, created_at, last_opened_at FROM workspaces ORDER BY last_opened_at DESC`
      )
      .all();
    app.close();
    return rows.map((r) => ({
      ...r,
      open: this._open.has(r.id),
      active: this._activeId === r.id,
      runtimeState: this._open.get(r.id)?.state || "Registered",
    }));
  }

  async create(spec) {
    const created = stage1Create({
      name: spec.name,
      product: spec.product || "corporate",
      env: this.env,
    });
    return this.open(created.id, { focus: true });
  }

  async open(id, opts = {}) {
    if (this._open.has(id)) {
      const entry = this._open.get(id);
      if (opts.focus !== false) this.focus(id);
      return entry.handle;
    }

    // Evict LRU if at capacity
    while (this._open.size >= MAX_OPEN) {
      this.#evictLru();
    }

    let opened;
    try {
      opened = stage1Open(id, this.env);
    } catch (err) {
      err.code = err.code || "OPEN_FAILED";
      throw err;
    }

    const handle = createHandle({
      id: opened.id,
      product: opened.manifest.product,
      paths: opened.paths,
      wdk: opened.wdk,
      passphrase: opened.passphrase,
      catalog: opened.catalog,
      state: "Ready",
    });

    const worker = new IndexWorker(handle.indexCapability());
    this._open.set(id, {
      handle,
      worker,
      state: "Ready",
      openedAt: Date.now(),
    });

    if (opts.focus !== false) this.focus(id);
    return handle;
  }

  focus(id) {
    if (!this._open.has(id)) {
      throw Object.assign(new Error("workspace not open"), { code: "NOT_OPEN" });
    }
    for (const [wid, entry] of this._open) {
      const inn = peekInternal(entry.handle);
      if (wid === id) {
        entry.state = "Active";
        inn.state = "Active";
        inn.lastActiveAt = Date.now();
        this._activeId = id;
      } else if (entry.state === "Active") {
        entry.state = "Ready";
        inn.state = "Ready";
      }
    }
  }

  activeHandle() {
    // Deliberately NOT exported to catalog APIs — tests assert APIs refuse ambient use.
    if (!this._activeId) return null;
    return this._open.get(this._activeId)?.handle || null;
  }

  async close(id, reason = "close") {
    const entry = this._open.get(id);
    if (!entry) return;
    entry.worker.shutdown();
    entry.handle.close(reason);
    this._open.delete(id);
    if (this._activeId === id) this._activeId = null;
  }

  async delete(id, mode = "trash") {
    await this.close(id, "delete");
    const { root, paths } = ensureDevice(this.env);
    const { workspacePaths } = await import("../../stage1/src/paths.js");
    const wp = workspacePaths(root, id);
    if (mode === "trash") {
      const trash = wp.dir + ".trash";
      if (fs.existsSync(wp.dir)) fs.renameSync(wp.dir, trash);
    } else {
      if (fs.existsSync(wp.dir)) fs.rmSync(wp.dir, { recursive: true, force: true });
    }
    const app = openPlain(paths.appDb, { precious: true });
    app.prepare(`DELETE FROM workspaces WHERE workspace_id = ?`).run(id);
    app.close();
  }

  openCount() {
    return this._open.size;
  }

  #evictLru() {
    let victim = null;
    let oldest = Infinity;
    for (const [id, entry] of this._open) {
      if (id === this._activeId) continue;
      const t = peekInternal(entry.handle).lastActiveAt;
      if (t < oldest) {
        oldest = t;
        victim = id;
      }
    }
    if (!victim) {
      // All are active somehow — evict any non-focus
      victim = [...this._open.keys()].find((id) => id !== this._activeId);
    }
    if (victim) {
      // sync close for eviction
      const entry = this._open.get(victim);
      entry.worker.shutdown();
      entry.handle.close("evict_lru");
      this._open.delete(victim);
    }
  }
}

/**
 * Core catalog API — handle-only. String workspace ids are refused (§4.4 layer 4).
 */
export const CatalogApi = {
  listDocuments(handle) {
    if (!isWorkspaceHandle(handle)) {
      const err = new Error("CatalogApi.listDocuments requires WorkspaceHandle");
      err.code = "NO_HANDLE";
      throw err;
    }
    return handle.listDocuments();
  },
  addDocument(handle, spec) {
    if (!isWorkspaceHandle(handle)) {
      const err = new Error("CatalogApi.addDocument requires WorkspaceHandle");
      err.code = "NO_HANDLE";
      throw err;
    }
    return handle.addDocument(spec);
  },
  /** Forbidden ambient pattern — always throws. */
  listDocumentsForActiveWorkspace(_manager) {
    const err = new Error("ambient current-workspace API is forbidden");
    err.code = "AMBIENT_FORBIDDEN";
    throw err;
  },
};
