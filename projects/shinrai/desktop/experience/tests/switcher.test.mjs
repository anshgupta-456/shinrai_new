import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { CoreClient } from "../src/core/client.js";
import { WorkspaceSwitcher } from "../src/switcher/workspaces.js";
import { MemoryStorage } from "../src/store/persistence.js";

describe("Workspace Switcher", () => {
  it("lists from Core, remembers last, favorites, and searches", async () => {
    const storage = new MemoryStorage();
    const client = new CoreClient({
      baseUrl: "http://core.test",
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        async text() {
          return JSON.stringify({
            workspaces: [
              { id: "ws-a", name: "Alpha", product: "corporate" },
              { id: "ws-b", name: "Beta", product: "corporate" },
            ],
          });
        },
      }),
    });
    const sw = new WorkspaceSwitcher({ client, storage });
    await sw.refreshCatalog();
    assert.equal(sw.catalog.length, 2);

    sw.open({ id: "ws-a", name: "Alpha", product: "corporate" });
    assert.equal(sw.state.last_workspace_id, "ws-a");
    assert.equal(sw.remembered()?.id, "ws-a");

    sw.favorite({ id: "ws-b", name: "Beta", product: "corporate" });
    const hits = sw.search("bet");
    assert.ok(hits.some((h) => h.id === "ws-b"));

    const sw2 = new WorkspaceSwitcher({ client, storage });
    assert.equal(sw2.state.last_workspace_id, "ws-a");
  });
});
