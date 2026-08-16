import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { DesktopExperience, MemoryStorage } from "../src/index.js";
import { CoreClient } from "../src/core/client.js";

function okJson(body) {
  return async () => ({
    ok: true,
    status: 200,
    async text() {
      return JSON.stringify(body);
    },
  });
}

describe("Desktop/Core integration", () => {
  it("attaches workspace via Core list + activity refresh", async () => {
    const storage = new MemoryStorage();
    /** @type {string[]} */
    const paths = [];
    const fetchImpl = async (url, init) => {
      const u = String(url);
      paths.push(`${(init?.method || "GET").toUpperCase()} ${u}`);
      if (u.includes("/project/") && u.endsWith("/pipelines")) {
        return okJson({
          pipelines: [{ id: "pl1", state: "running", message: "build" }],
        })();
      }
      if (u.includes("/project/") && u.endsWith("/tasks")) {
        return okJson({ tasks: [{ id: "t1", state: "queued", message: "wait" }] })();
      }
      if (u.includes("/recipe-runs")) {
        return okJson({ runs: [{ run_id: "r1", state: "completed", recipe_ref: "code.build_v1" }] })();
      }
      if (u.includes("/project") && !u.includes("/pipelines")) {
        return okJson({ projects: [{ id: "p1", name: "App" }] })();
      }
      return okJson({})();
    };

    const exp = new DesktopExperience({
      baseUrl: "http://core.test",
      fetchImpl,
      storage,
      workspaceRoot: "/repo",
    });
    await exp.attachWorkspace({
      workspaceId: "ws1",
      projectId: "p1",
      workspaceRoot: "/repo",
      name: "App WS",
      product: "corporate",
    });
    assert.equal(exp.explorer.roots.length, 1);
    assert.equal(exp.activity.runningPipelines().length, 1);
    assert.equal(exp.activity.queuedTasks().length, 1);
    assert.equal(exp.switcher.state.last_workspace_id, "ws1");

    const ingest = exp.createIngest();
    ingest.push({ type: "pipeline_failed", payload: { pipeline_id: "pl1" } });
    exp._batcher.flush();
    assert.ok(exp.notifications.unreadCount() >= 1);

    const snap = exp.snapshot();
    assert.equal(snap.law, "presentation");
    assert.ok(paths.some((p) => p.includes("/agent/workspace/ws1/project")));
  });

  it("CoreClient never embeds tokens in constructed URLs", () => {
    const c = new CoreClient({
      baseUrl: "http://core.test",
      getHeaders: () => ({ Authorization: "Bearer secret-token" }),
      fetchImpl: async (url) => {
        assert.equal(String(url).includes("secret-token"), false);
        return { ok: true, status: 200, async text() { return "{}"; } };
      },
    });
    return c.listWorkspaces();
  });
});
