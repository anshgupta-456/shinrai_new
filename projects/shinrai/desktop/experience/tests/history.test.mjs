import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { WorkspaceHistory } from "../src/history/store.js";
import { MemoryStorage } from "../src/store/persistence.js";

describe("Workspace History", () => {
  it("records categories, timeline, bookmarks, favorites", () => {
    const h = new WorkspaceHistory({ storage: new MemoryStorage() });
    h.record({ category: "file", label: "a.ts", value: "src/a.ts" });
    h.record({ category: "search", label: "TODO" });
    h.record({ category: "recipe", label: "code.build_v1" });
    h.record({ category: "tool", label: "dev.git_status" });
    h.record({ category: "build", label: "npm run build" });
    h.record({ category: "test", label: "npm test" });
    assert.equal(h.recentFiles().length, 1);
    assert.equal(h.recentSearches().length, 1);
    assert.equal(h.timeline({ count: 10 }).total, 6);
    h.bookmark({ id: "1", category: "file", label: "a.ts", at: new Date().toISOString() });
    h.favorite({ id: "2", category: "file", label: "a.ts", at: new Date().toISOString() });
    assert.equal(h.state.bookmarks.length, 1);
    assert.equal(h.state.favorites.length, 1);
  });
});
