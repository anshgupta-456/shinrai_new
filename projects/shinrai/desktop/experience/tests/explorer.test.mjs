import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { CoreClient } from "../src/core/client.js";
import { WorkspaceExplorer } from "../src/explorer/tree.js";
import { MemoryStorage } from "../src/store/persistence.js";

function mockFetch(routes) {
  return async (url, init) => {
    const u = String(url);
    const method = (init?.method || "GET").toUpperCase();
    for (const r of routes) {
      if (r.match(u, method, init)) {
        return {
          ok: true,
          status: 200,
          async text() {
            return JSON.stringify(r.body);
          },
        };
      }
    }
    return { ok: false, status: 404, async text() { return JSON.stringify({ error: "not_found" }); } };
  };
}

describe("Workspace Explorer", () => {
  it("loads projects from Core and expands lazily via dev.fs_list", async () => {
    const calls = [];
    const client = new CoreClient({
      baseUrl: "http://core.test",
      fetchImpl: mockFetch([
        {
          match: (u, m) => m === "GET" && u.includes("/agent/workspace/ws1/project"),
          body: { projects: [{ id: "p1", name: "Alpha" }] },
        },
        {
          match: (u, m, init) => {
            if (m !== "POST" || !u.includes("/agent/dev/invoke")) return false;
            const body = JSON.parse(init.body);
            calls.push(body);
            return body.tool_ref === "dev.fs_list";
          },
          body: {
            result: {
              entries: [
                { name: "src", path: "src", kind: "folder" },
                { name: "README.md", path: "README.md", kind: "file" },
              ],
            },
          },
        },
      ]),
    });

    const explorer = new WorkspaceExplorer({
      client,
      workspaceId: "ws1",
      projectId: "p1",
      workspaceRoot: "/work/repo",
    });
    await explorer.loadProjects();
    assert.equal(explorer.roots.length, 1);
    assert.equal(explorer.roots[0].childrenLoaded, false);

    await explorer.expand(explorer.roots[0].id);
    assert.equal(explorer.roots[0].childrenLoaded, true);
    assert.equal(explorer.roots[0].children.length, 2);
    assert.equal(calls[0].tool_ref, "dev.fs_list");
    assert.equal(calls[0].workspace_root, "/work/repo");

    const rows = explorer.visibleRows({ start: 0, count: 10 });
    assert.ok(rows.total >= 1);
  });

  it("quick search uses Core dev.search only", async () => {
    const client = new CoreClient({
      baseUrl: "http://core.test",
      fetchImpl: mockFetch([
        {
          match: (u, m, init) =>
            m === "POST" &&
            u.includes("/agent/dev/invoke") &&
            JSON.parse(init.body).tool_ref === "dev.search",
          body: { result: { hits: [{ path: "a.ts" }] } },
        },
      ]),
    });
    const explorer = new WorkspaceExplorer({
      client,
      workspaceId: "ws1",
      projectId: "p1",
      workspaceRoot: "/work",
    });
    const hits = await explorer.search("alpha");
    assert.equal(hits.length, 1);
  });
});
