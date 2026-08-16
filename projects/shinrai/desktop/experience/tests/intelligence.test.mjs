import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { CoreClient } from "../src/core/client.js";
import { resolveThenPrepareRun } from "../src/core/intelligence.js";

describe("Developer Intelligence client", () => {
  it("resolveThenPrepareRun builds /dev/run body without executing", async () => {
    const client = new CoreClient({
      baseUrl: "http://core.test",
      fetchImpl: async (url, init) => {
        assert.ok(String(url).includes("/agent/dev/resolve"));
        assert.equal((init?.method || "GET").toUpperCase(), "POST");
        return {
          ok: true,
          status: 200,
          async text() {
            return JSON.stringify({
              ok: true,
              recipe_id: "code.git_status_v1",
              execution: {
                project_id: "p1",
                recipe_ref: "code.git_status_v1",
                tool_ref: "dev.git_status",
                workspace_root: "/repo",
                args: {},
                message: "git status",
              },
            });
          },
        };
      },
    });
    const out = await resolveThenPrepareRun(client, {
      utterance: "git status",
      projectId: "p1",
      workspaceRoot: "/repo",
    });
    assert.equal(out.resolved.ok, true);
    assert.equal(out.runBody.tool_ref, "dev.git_status");
    assert.equal(out.runBody.recipe_ref, "code.git_status_v1");
  });
});
