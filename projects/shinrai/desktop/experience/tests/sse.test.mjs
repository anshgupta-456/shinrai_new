import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  createSseIngest,
  EventBatcher,
  parseSseData,
  eventTypeOf,
} from "../src/core/sse.js";
import { isAllowedWorkspaceEvent } from "../src/architecture.js";
import { ActivityPanel } from "../src/activity/panel.js";
import { CoreClient } from "../src/core/client.js";

describe("SSE integration", () => {
  it("parses frames and filters allowlist", () => {
    const frame = parseSseData('{"type":"pipeline_progress","seq":3,"payload":{}}');
    assert.equal(eventTypeOf(frame), "pipeline_progress");
    assert.equal(isAllowedWorkspaceEvent("pipeline_progress"), true);
    assert.equal(isAllowedWorkspaceEvent("task_started"), false);
    assert.equal(isAllowedWorkspaceEvent("agent_started"), false);
  });

  it("batches events and updates activity without polling", async () => {
    const flushed = [];
    const batch = new EventBatcher({
      windowMs: 5,
      onFlush: (frames) => flushed.push(...frames),
      schedule: (fn) => {
        fn();
        return 1;
      },
      clearSchedule: () => {},
    });
    const activity = new ActivityPanel({
      client: new CoreClient({ baseUrl: "http://x", fetchImpl: async () => ({ ok: true, status: 200, async text() { return "{}"; } }) }),
    });
    const ingest = createSseIngest({
      batch,
      onEvent: () => {},
    });
    assert.equal(ingest.push({ type: "pipeline_started", payload: { pipeline_id: "p1" } }), true);
    assert.equal(ingest.push({ type: "task_started", payload: {} }), false);
    assert.equal(ingest.push({ type: "tool_invocation_started", payload: { invocation_id: "t1", tool_ref: "dev.build" } }), true);
    batch.flush();
    for (const f of flushed) activity.applyEvent(f);
    assert.ok(activity.runningPipelines().length >= 1 || activity.items.some((i) => i.kind === "pipeline"));
    assert.ok(activity.items.some((i) => i.kind === "tool"));
  });
});
