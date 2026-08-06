/**
 * local-first-chats.smoke.mjs — hermetic B1 local chat/turn store under catalog.db.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Proves: SHINRAI_LOCAL_FIRST=1 → chats/turns only under DATA_ROOT/catalog.db,
 * Edu⟂Corp workspace wall, delete cascades, misconfig fail-closed.
 * Does not touch moat or Hermes SessionDB.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
    assertLocalFirstReady,
    isLocalFirst,
    LocalFirstConfigError,
    openLocalChatStore,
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

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-chats-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
};

console.log("local-first-chats.smoke");

await check("flag off → not local-first", () => {
    delete process.env.SHINRAI_LOCAL_FIRST;
    delete process.env.SHINRAI_DATA_ROOT;
    assert.equal(isLocalFirst(), false);
});

await check("flag on without DATA_ROOT → fail closed", () => {
    process.env.SHINRAI_LOCAL_FIRST = "1";
    delete process.env.SHINRAI_DATA_ROOT;
    assert.throws(() => assertLocalFirstReady(), (e) => e instanceof LocalFirstConfigError);
});

process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;

await check("corp upsert + turns land only in corp catalog.db", () => {
    const corp = openLocalChatStore("tenant-corp", "corporate");
    corp.upsertChat({ chat_id: "c1", title: "Payment terms" });
    corp.appendTurn("c1", { role: "user", content: "deadline is the 25th" });
    corp.appendTurn("c1", { role: "assistant", content: "Understood — 25th.", thinking: "plan…" });
    const turns = corp.listTurns("c1");
    assert.equal(turns.length, 2);
    assert.equal(turns[0].seq, 1);
    assert.equal(turns[1].seq, 2);
    assert.equal(turns[1].thinking, "plan…");
    assert.equal(turns[0].tenant_id, "tenant-corp");
    assert.equal(turns[0].product, "corporate");
    const chats = corp.listChats();
    assert.equal(chats.length, 1);
    assert.match(chats[0].last_turn_preview, /Understood|25th/);
    corp.close();

    const wsId = workspaceIdFor("tenant-corp", "corporate");
    const catalog = path.join(tmpRoot, "workspaces", wsId, "catalog.db");
    assert.ok(fs.existsSync(catalog), "catalog.db missing");
    // No Core shinrai.db under data root
    assert.equal(fs.existsSync(path.join(tmpRoot, "shinrai.db")), false);
});

await check("edu workspace cannot read corp chats", () => {
    const edu = openLocalChatStore("tenant-edu", "education");
    assert.equal(edu.listChats().length, 0);
    assert.equal(edu.getChat("c1"), null);
    assert.equal(edu.listTurns("c1").length, 0);
    edu.upsertChat({ chat_id: "c1", title: "Exam prep" }); // same chat_id, different workspace
    edu.appendTurn("c1", { role: "user", content: "grade rubric" });
    assert.equal(edu.listTurns("c1").length, 1);
    edu.close();

    const corp = openLocalChatStore("tenant-corp", "corporate");
    assert.equal(corp.getChat("c1")?.title, "Payment terms");
    assert.equal(corp.listTurns("c1").length, 2);
    corp.close();
});

await check("deleteChat removes turns + summaries", () => {
    const corp = openLocalChatStore("tenant-corp", "corporate");
    corp.upsertChatSummary("c1", {
        summary: "Discussed payment deadline",
        key_facts: ["25th"],
        last_summarized_seq: 2,
    });
    assert.ok(corp.getChatSummary("c1"));
    assert.equal(corp.deleteChat("c1"), 1);
    assert.equal(corp.getChat("c1"), null);
    assert.equal(corp.listTurns("c1").length, 0);
    assert.equal(corp.getChatSummary("c1"), null);
    corp.close();
});

await check("searchChats finds title and content", () => {
    const corp = openLocalChatStore("tenant-corp", "corporate");
    corp.upsertChat({ chat_id: "s1", title: "Wire transfer notes" });
    corp.appendTurn("s1", { role: "user", content: "use bank XYZ only" });
    const hits = corp.searchChats("XYZ", 5);
    assert.ok(hits.some((h) => h.chat_id === "s1"));
    corp.close();
});

await check("renameChat updates title", () => {
    const corp = openLocalChatStore("tenant-corp", "corporate");
    const row = corp.renameChat("s1", "Banking");
    assert.equal(row?.title, "Banking");
    corp.close();
});

// restore env
if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;

try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* win locks */
}

if (failures) {
    console.error(`local-first-chats.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("local-first-chats.smoke: ALL GREEN");
