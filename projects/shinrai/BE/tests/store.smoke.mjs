/**
 * store.smoke.mjs — round-trip the ns-gated store within ONE namespace.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Asserts upsert/list/get/rename/delete for chats and insert/list/get/delete for
 * files behave correctly inside a single (tenant, product). Hermetic: a temp
 * SHINRAI_DB_PATH, cleaned up at the end.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { openDbAt } from "../src/db/shinraiDb.ts";

const dir = mkdtempSync(join(tmpdir(), "shinrai-store-"));
const dbPath = join(dir, "store.db");
let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.message ?? err}`);
    }
}

const db = openDbAt(dbPath);
const h = db.open("tenant-x", "corporate");

console.log("store.smoke — single-ns round-trip");

check("chats: empty at start", () => {
    assert.equal(h.listChats().length, 0);
});

check("chats: upsert inserts + returns the row (ns stamped)", () => {
    const row = h.upsertChat({ chat_id: "c1", title: "First", last_turn_preview: "hi" });
    assert.equal(row.chat_id, "c1");
    assert.equal(row.title, "First");
    assert.equal(row.tenant_id, "tenant-x");
    assert.equal(row.product, "corporate");
    assert.equal(row.last_turn_preview, "hi");
});

check("chats: upsert updates in place (no duplicate row)", () => {
    h.upsertChat({ chat_id: "c1", title: "First (edited)" });
    const list = h.listChats();
    assert.equal(list.length, 1);
    assert.equal(list[0].title, "First (edited)");
});

check("chats: getChat returns the row", () => {
    const row = h.getChat("c1");
    assert.ok(row);
    assert.equal(row.title, "First (edited)");
});

check("chats: getChat for a missing id returns null", () => {
    assert.equal(h.getChat("nope"), null);
});

check("chats: renameChat updates title + returns row", () => {
    const row = h.renameChat("c1", "Renamed");
    assert.ok(row);
    assert.equal(row.title, "Renamed");
    assert.equal(h.getChat("c1").title, "Renamed");
});

check("chats: renameChat on a missing id returns null", () => {
    assert.equal(h.renameChat("nope", "x"), null);
});

check("chats: list orders newest-updated first", () => {
    h.upsertChat({ chat_id: "c2", title: "Second", updated_at: "2030-01-01T00:00:00.000Z" });
    const list = h.listChats();
    assert.equal(list[0].chat_id, "c2"); // future timestamp sorts first
});

check("chats: deleteChat removes exactly 1 row", () => {
    assert.equal(h.deleteChat("c2"), 1);
    assert.equal(h.getChat("c2"), null);
    assert.equal(h.listChats().length, 1);
});

check("chats: deleteChat on a missing id removes 0 rows", () => {
    assert.equal(h.deleteChat("nope"), 0);
});

check("files: insert + list + get + delete round-trip", () => {
    const row = h.insertFile({ file_id: "f1", name: "report.pdf", kind: "pdf", size_bytes: 1234 });
    assert.equal(row.file_id, "f1");
    assert.equal(row.name, "report.pdf");
    assert.equal(row.kind, "pdf");
    assert.equal(row.size_bytes, 1234);
    assert.equal(row.folder, "/"); // default
    assert.equal(row.tenant_id, "tenant-x");
    assert.equal(row.product, "corporate");

    assert.equal(h.listFiles().length, 1);
    assert.equal(h.getFile("f1").name, "report.pdf");
    assert.equal(h.getFile("nope"), null);

    assert.equal(h.deleteFile("f1"), 1);
    assert.equal(h.getFile("f1"), null);
    assert.equal(h.deleteFile("nope"), 0);
});

check("chat_turns: append/list ns-gated transcript; delete cascades", () => {
    const h2 = db.open("tenant-x", "corporate");
    h2.upsertChat({ chat_id: "ct1", title: "t" });
    const t1 = h2.appendTurn("ct1", { role: "user", content: "hello" });
    const t2 = h2.appendTurn("ct1", { role: "assistant", content: "world", persona: "assistant" });
    assert.equal(t1.seq, 1);
    assert.equal(t2.seq, 2);
    const turns = h2.listTurns("ct1");
    assert.equal(turns.length, 2);
    assert.equal(turns[0].role, "user");
    assert.equal(turns[1].content, "world");
    assert.equal(turns[1].persona, "assistant");

    // separation: another ns sees an empty transcript for the same id
    const foreign = db.open("tenant-x", "education");
    assert.equal(foreign.listTurns("ct1").length, 0);
    const other = db.open("tenant-y", "corporate");
    assert.equal(other.listTurns("ct1").length, 0);

    // delete cascades the transcript
    assert.equal(h2.deleteChat("ct1"), 1);
    assert.equal(h2.listTurns("ct1").length, 0);
});

check("durable-run: runs/events round-trip + deleteChat cascades them (no orphan growth)", () => {
    const h3 = db.open("tenant-x", "corporate");
    h3.upsertChat({ chat_id: "rc1", title: "run chat" });
    h3.insertRun({ run_id: "run-A", chat_id: "rc1", persona: "assistant" });
    const s1 = h3.appendRunEvent("run-A", "run_started", JSON.stringify({ type: "run_started" }));
    const s2 = h3.appendRunEvent("run-A", "text_delta", JSON.stringify({ type: "text_delta", delta: "hi" }));
    assert.equal(s1, 1);
    assert.equal(s2, 2); // run-level seq monotonic
    assert.equal(h3.getActiveRunForChat("rc1")?.run_id, "run-A");
    assert.equal(h3.getRunEventsSince("run-A", 0).length, 2);
    assert.equal(h3.getRunEventsSince("run-A", 1).length, 1); // after_seq cursor
    // separation: foreign ns sees nothing
    assert.equal(db.open("tenant-x", "education").getRun("run-A"), null);
    assert.equal(db.open("tenant-y", "corporate").getRunEventsSince("run-A", 0).length, 0);
    // terminal flip + active-run no longer returns it
    h3.updateRunTerminal("run-A", "finished");
    assert.equal(h3.getRun("run-A")?.status, "finished");
    assert.equal(h3.getActiveRunForChat("rc1"), null);
    // deleteChat CASCADES runs + run_events (the unbounded-growth must-fix)
    assert.equal(h3.deleteChat("rc1"), 1);
    assert.equal(h3.getRun("run-A"), null);
    assert.equal(h3.getRunEventsSince("run-A", 0).length, 0);
});

db.close();
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`\nstore.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nstore.smoke: ALL PASS");
