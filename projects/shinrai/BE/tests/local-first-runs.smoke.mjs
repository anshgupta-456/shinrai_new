/**
 * local-first-runs.smoke.mjs — hermetic durable runs journal on catalog.db.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves: insertRun / appendRunEvent / getRunEventsSince / terminal / active-run
 * age bound / chat delete cascade / Edu⟂Corp wall. Does not touch moat or Hermes.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-runs-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
};

process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
resetLocalChatStoreCacheForTests();

console.log("local-first-runs.smoke");

await check("insert + journal + replay cursor", () => {
    const store = openLocalChatStore("tenant-a", "corporate");
    store.upsertChat({ chat_id: "c1", title: "run chat" });
    store.insertRun({ run_id: "r1", chat_id: "c1", persona: "orchestrator", hermes_run_id: "r1" });
    const s1 = store.appendRunEvent("r1", "run_started", JSON.stringify({ type: "run_started" }));
    const s2 = store.appendRunEvent("r1", "text_delta", JSON.stringify({ type: "text_delta", delta: "hi" }));
    assert.equal(s1, 1);
    assert.equal(s2, 2);
    assert.equal(store.countRunEvents("r1"), 2);
    const since0 = store.getRunEventsSince("r1", 0);
    assert.equal(since0.length, 2);
    assert.equal(since0[0].tenant_id, "tenant-a");
    assert.equal(since0[0].product, "corporate");
    const since1 = store.getRunEventsSince("r1", 1);
    assert.equal(since1.length, 1);
    assert.equal(since1[0].seq, 2);
    const run = store.getRun("r1");
    assert.equal(run?.status, "active");
    assert.equal(run?.chat_id, "c1");
    store.close();
});

await check("terminal flips status; active-run clears", () => {
    resetLocalChatStoreCacheForTests();
    const store = openLocalChatStore("tenant-a", "corporate");
    assert.ok(store.getActiveRunForChat("c1"));
    store.updateRunTerminal("r1", "finished");
    assert.equal(store.getRun("r1")?.status, "finished");
    assert.equal(store.getActiveRunForChat("c1"), null);
    store.close();
});

await check("edu workspace cannot see corp run", () => {
    resetLocalChatStoreCacheForTests();
    const edu = openLocalChatStore("tenant-a", "education");
    assert.equal(edu.getRun("r1"), null);
    assert.equal(edu.getRunEventsSince("r1", 0).length, 0);
    edu.close();
});

await check("deleteChat cascades runs + events", () => {
    resetLocalChatStoreCacheForTests();
    const store = openLocalChatStore("tenant-a", "corporate");
    store.insertRun({ run_id: "r2", chat_id: "c1", persona: "orchestrator" });
    store.appendRunEvent("r2", "run_started", "{}");
    assert.equal(store.deleteChat("c1"), 1);
    assert.equal(store.getRun("r1"), null);
    assert.equal(store.getRun("r2"), null);
    assert.equal(store.countRunEvents("r2"), 0);
    store.close();

    const catalog = path.join(
        tmpRoot,
        "workspaces",
        workspaceIdFor("tenant-a", "corporate"),
        "catalog.db",
    );
    assert.ok(fs.existsSync(catalog));
});

await check("fresh workspace can journal a run", () => {
    resetLocalChatStoreCacheForTests();
    const again = openLocalChatStore("tenant-b", "corporate");
    again.upsertChat({ chat_id: "x", title: "x" });
    again.insertRun({ run_id: "rb", chat_id: "x" });
    assert.equal(again.getRun("rb")?.run_id, "rb");
    again.close();
});

// restore env
resetLocalChatStoreCacheForTests();
if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;

try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failures > 0) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
