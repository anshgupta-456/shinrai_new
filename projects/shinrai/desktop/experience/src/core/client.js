/**
 * Core REST client — Desktop → Core only.
 * Auth headers are supplied by the host (never stored in Experience prefs).
 */

/**
 * @typedef {{
 *   baseUrl: string,
 *   getHeaders?: () => Record<string, string> | Promise<Record<string, string>>,
 *   fetchImpl?: typeof fetch,
 * }} CoreClientOptions
 */

export class CoreClient {
  /** @param {CoreClientOptions} opts */
  constructor(opts) {
    if (!opts?.baseUrl) throw new Error("baseUrl required");
    this.baseUrl = String(opts.baseUrl).replace(/\/$/, "");
    this.getHeaders = opts.getHeaders || (() => ({}));
    this.fetchImpl = opts.fetchImpl || globalThis.fetch.bind(globalThis);
  }

  /**
   * @param {string} method
   * @param {string} path
   * @param {{ body?: unknown, query?: Record<string, string | number | undefined> }} [opts]
   */
  async request(method, path, opts = {}) {
    const url = new URL(this.baseUrl + (path.startsWith("/") ? path : `/${path}`));
    if (opts.query) {
      for (const [k, v] of Object.entries(opts.query)) {
        if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
      }
    }
    const headers = {
      Accept: "application/json",
      ...(await this.getHeaders()),
    };
    /** @type {RequestInit} */
    const init = { method, headers };
    if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    const res = await this.fetchImpl(url.toString(), init);
    const text = await res.text();
    let json = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch {
      json = { raw: text };
    }
    if (!res.ok) {
      const err = new Error(
        (json && (json.message || json.error)) || `core_http_${res.status}`,
      );
      /** @type {any} */ (err).status = res.status;
      /** @type {any} */ (err).body = json;
      throw err;
    }
    return json;
  }

  listWorkspaces() {
    return this.request("GET", "/agent/workspace");
  }

  getWorkspace(id) {
    return this.request("GET", `/agent/workspace/${encodeURIComponent(id)}`);
  }

  listProjects(workspaceId) {
    return this.request("GET", `/agent/workspace/${encodeURIComponent(workspaceId)}/project`);
  }

  getProject(projectId) {
    return this.request("GET", `/agent/project/${encodeURIComponent(projectId)}`);
  }

  listTasks(projectId) {
    return this.request("GET", `/agent/project/${encodeURIComponent(projectId)}/tasks`);
  }

  listPipelines(projectId) {
    return this.request("GET", `/agent/project/${encodeURIComponent(projectId)}/pipelines`);
  }

  getPipeline(pipelineId) {
    return this.request("GET", `/agent/pipeline/${encodeURIComponent(pipelineId)}`);
  }

  listRecipeRuns(projectId) {
    return this.request("GET", `/agent/project/${encodeURIComponent(projectId)}/recipe-runs`);
  }

  listTools() {
    return this.request("GET", "/agent/tool");
  }

  listRecipes() {
    return this.request("GET", "/agent/recipe");
  }

  listDevTools() {
    return this.request("GET", "/agent/dev/tools");
  }

  listIntents() {
    return this.request("GET", "/agent/dev/intents");
  }

  listDevCapabilities() {
    return this.request("GET", "/agent/dev/capabilities");
  }

  /**
   * Developer Intelligence resolve — metadata only (never executes).
   * @param {{
   *   utterance: string,
   *   intent_id?: string,
   *   projectId?: string,
   *   workspaceId?: string,
   *   workspaceRoot?: string,
   *   recent?: unknown[],
   *   accept_low_confidence?: boolean,
   * }} p
   */
  resolveIntent(p) {
    return this.request("POST", "/agent/dev/resolve", {
      body: {
        utterance: p.utterance,
        intent_id: p.intent_id,
        project_id: p.projectId,
        workspace_id: p.workspaceId,
        workspace_root: p.workspaceRoot,
        recent: p.recent,
        accept_low_confidence: p.accept_low_confidence,
      },
    });
  }

  /**
   * @param {{ recent?: unknown[], limit?: number }} [p]
   */
  suggestIntents(p = {}) {
    return this.request("POST", "/agent/dev/suggest", {
      body: { recent: p.recent, limit: p.limit },
    });
  }

  /**
   * Explorer / search / fs via Developer Runtime façade (Core owns sandbox).
   * @param {{
   *   projectId: string,
   *   toolRef: string,
   *   workspaceRoot: string,
   *   args?: Record<string, unknown>,
   * }} p
   */
  invokeDev(p) {
    return this.request("POST", "/agent/dev/invoke", {
      body: {
        project_id: p.projectId,
        tool_ref: p.toolRef,
        workspace_root: p.workspaceRoot,
        args: p.args || {},
      },
    });
  }

  /**
   * Preferred pipeline path for developer tools.
   * @param {{
   *   projectId: string,
   *   toolRef: string,
   *   workspaceRoot: string,
   *   args?: Record<string, unknown>,
   * }} p
   */
  runDev(p) {
    return this.request("POST", "/agent/dev/run", {
      body: {
        project_id: p.projectId,
        tool_ref: p.toolRef,
        workspace_root: p.workspaceRoot,
        args: p.args || {},
      },
    });
  }
}
