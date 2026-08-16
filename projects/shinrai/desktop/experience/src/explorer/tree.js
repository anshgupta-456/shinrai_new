/**
 * Workspace Explorer — projects / folders / files via Core only.
 * Lazy tree expansion; never touches local FS or Git.
 */

import { sliceWindow } from "../perf/virtualList.js";

/**
 * @typedef {{
 *   id: string,
 *   kind: 'workspace' | 'project' | 'folder' | 'file',
 *   name: string,
 *   path?: string,
 *   childrenLoaded?: boolean,
 *   expanded?: boolean,
 *   children?: ExplorerNode[],
 *   meta?: Record<string, unknown>,
 * }} ExplorerNode
 */

export class WorkspaceExplorer {
  /**
   * @param {{
   *   client: import('../core/client.js').CoreClient,
   *   workspaceId: string,
   *   projectId?: string | null,
   *   workspaceRoot?: string | null,
   * }} opts
   */
  constructor(opts) {
    this.client = opts.client;
    this.workspaceId = opts.workspaceId;
    this.projectId = opts.projectId || null;
    this.workspaceRoot = opts.workspaceRoot || null;
    /** @type {ExplorerNode[]} */
    this.roots = [];
    /** @type {string} */
    this.query = "";
    /** @type {Map<string, ExplorerNode>} */
    this._byId = new Map();
  }

  /**
   * Load projects under workspace (Core GET).
   */
  async loadProjects() {
    const res = await this.client.listProjects(this.workspaceId);
    const projects = Array.isArray(res?.projects) ? res.projects : [];
    this.roots = projects.map((p) => {
      const id = `project:${p.id || p.project_id}`;
      /** @type {ExplorerNode} */
      const node = {
        id,
        kind: "project",
        name: p.name || id,
        childrenLoaded: false,
        expanded: false,
        children: [],
        meta: { project_id: p.id || p.project_id, ...p },
      };
      this._byId.set(id, node);
      return node;
    });
    return this.roots;
  }

  /**
   * Expand a node — projects load folder roots via dev.explore / dev.fs_list through Core.
   * @param {string} nodeId
   */
  async expand(nodeId) {
    const node = this._byId.get(nodeId);
    if (!node) throw new Error("node_not_found");
    node.expanded = true;
    if (node.childrenLoaded) return node;
    if (node.kind === "project") {
      const projectId = /** @type {string} */ (node.meta?.project_id || this.projectId);
      if (!projectId || !this.workspaceRoot) {
        node.childrenLoaded = true;
        node.children = [];
        return node;
      }
      this.projectId = projectId;
      const listing = await this._listPath(".");
      node.children = listing.map((e) => this._childNode(node, e));
      node.childrenLoaded = true;
      return node;
    }
    if (node.kind === "folder") {
      const listing = await this._listPath(node.path || ".");
      node.children = listing.map((e) => this._childNode(node, e));
      node.childrenLoaded = true;
      return node;
    }
    node.childrenLoaded = true;
    return node;
  }

  /** @param {string} nodeId */
  collapse(nodeId) {
    const node = this._byId.get(nodeId);
    if (node) node.expanded = false;
    return node;
  }

  /**
   * Quick search — Core `dev.search` (sandbox on Core).
   * @param {string} query
   */
  async search(query) {
    this.query = String(query || "").trim();
    if (!this.query || !this.projectId || !this.workspaceRoot) return [];
    const res = await this.client.invokeDev({
      projectId: this.projectId,
      toolRef: "dev.search",
      workspaceRoot: this.workspaceRoot,
      args: { query: this.query },
    });
    const result = res?.result;
    const hits = Array.isArray(result?.hits)
      ? result.hits
      : Array.isArray(result?.matches)
        ? result.matches
        : Array.isArray(result)
          ? result
          : [];
    return hits;
  }

  /**
   * Flat visible rows for virtualized tree UI.
   * @param {{ start?: number, count?: number }} [window]
   */
  visibleRows(window = { start: 0, count: 200 }) {
    /** @type {Array<{ node: ExplorerNode, depth: number }>} */
    const rows = [];
    const walk = (nodes, depth) => {
      for (const n of nodes) {
        rows.push({ node: n, depth });
        if (n.expanded && n.children?.length) walk(n.children, depth + 1);
      }
    };
    walk(this.roots, 0);
    return sliceWindow(rows, {
      start: window.start ?? 0,
      count: window.count ?? 200,
    });
  }

  /**
   * @param {string} relPath
   * @returns {Promise<Array<{ name: string, path: string, kind: 'folder' | 'file' }>>}
   */
  async _listPath(relPath) {
    if (!this.projectId || !this.workspaceRoot) return [];
    const res = await this.client.invokeDev({
      projectId: this.projectId,
      toolRef: "dev.fs_list",
      workspaceRoot: this.workspaceRoot,
      args: { path: relPath },
    });
    const result = res?.result;
    const entries = Array.isArray(result?.entries)
      ? result.entries
      : Array.isArray(result?.files)
        ? result.files
        : Array.isArray(result)
          ? result
          : [];
    return entries.map((e) => {
      if (typeof e === "string") {
        return { name: e, path: joinRel(relPath, e), kind: /** @type {'file'} */ ("file") };
      }
      const name = e.name || e.path || "unknown";
      const kind =
        e.kind === "folder" || e.type === "dir" || e.is_dir || e.directory
          ? "folder"
          : "file";
      const path = e.path || joinRel(relPath, name);
      return { name, path, kind };
    });
  }

  /**
   * @param {ExplorerNode} parent
   * @param {{ name: string, path: string, kind: 'folder' | 'file' }} e
   */
  _childNode(parent, e) {
    const id = `${e.kind}:${e.path}`;
    /** @type {ExplorerNode} */
    const node = {
      id,
      kind: e.kind,
      name: e.name,
      path: e.path,
      childrenLoaded: e.kind === "file",
      expanded: false,
      children: e.kind === "folder" ? [] : undefined,
      meta: { parent_id: parent.id },
    };
    this._byId.set(id, node);
    return node;
  }
}

/** @param {string} base @param {string} name */
function joinRel(base, name) {
  if (!base || base === "." || base === "./") return name;
  return `${base.replace(/\/$/, "")}/${name}`;
}
