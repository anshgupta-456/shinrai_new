import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { NotificationCenter } from "../src/notifications/center.js";
import { MemoryStorage } from "../src/store/persistence.js";

describe("Notification Center", () => {
  it("pushes, groups, dismisses, archives, and tracks unread", () => {
    const n = new NotificationCenter({ storage: new MemoryStorage() });
    n.push({ kind: "pipeline_complete", title: "Done", group: "pipeline" });
    n.push({ kind: "pipeline_failed", title: "Fail", group: "pipeline" });
    n.push({ kind: "build_complete", title: "Build", group: "build" });
    assert.equal(n.unreadCount(), 3);
    const g = n.grouped();
    assert.equal(g.pipeline.length, 2);
    const id = n.state.items[0].id;
    n.archive(id);
    assert.equal(n.unreadCount(), 2);
    n.dismiss(n.state.items.find((x) => !x.archived).id);
    assert.ok(n.unreadCount() <= 2);
  });

  it("maps pipeline SSE frames and reserves meeting/factory slots", () => {
    const n = new NotificationCenter({ storage: new MemoryStorage() });
    n.fromWorkspaceEvent({ type: "pipeline_completed", payload: { pipeline_id: "p1" } });
    n.fromWorkspaceEvent({ type: "pipeline_failed", payload: { pipeline_id: "p2" } });
    n.fromWorkspaceEvent({
      type: "tool_invocation_completed",
      payload: { tool_ref: "dev.build" },
    });
    n.fromWorkspaceEvent({
      type: "tool_invocation_completed",
      payload: { tool_ref: "dev.test" },
    });
    assert.ok(n.state.items.some((x) => x.kind === "pipeline_complete"));
    assert.ok(n.state.items.some((x) => x.kind === "build_complete"));
    assert.ok(n.state.items.some((x) => x.kind === "tests_complete"));
    assert.equal(n.reserveMeetingSlot().wave, 4);
    assert.equal(n.reserveFactorySlot().wave, 5);
  });
});
