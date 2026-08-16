import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { EditorSessionStore } from "../src/session/tabs.js";
import { MemoryStorage } from "../src/store/persistence.js";

describe("Editor Session tabs", () => {
  it("opens, pins, dirties, splits, and restores", () => {
    const storage = new MemoryStorage();
    const s = new EditorSessionStore({ storage });
    s.openTab({ path: "src/a.ts", title: "a.ts", workspaceId: "ws1" });
    s.openTab({ path: "src/b.ts", title: "b.ts" });
    assert.equal(s.state.open.length, 2);
    const id = s.state.open[0].id;
    s.pinTab(id);
    s.setDirty(id, true);
    s.setSplit({ orientation: "vertical", primaryId: id, secondaryId: s.state.open[1].id });
    assert.equal(s.state.open[0].pinned, true);
    assert.equal(s.state.open[0].dirty, true);
    assert.equal(s.state.split.orientation, "vertical");
    assert.ok(s.state.recent.length >= 1);

    const s2 = new EditorSessionStore({ storage });
    assert.equal(s2.state.open.length, 2);
    assert.equal(s2.state.workspace_id, "ws1");
    s2.closeTab(s2.state.open[0].id);
    assert.equal(s2.state.open.length, 1);
  });
});
