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

// deleteFile CASCADES meeting_shared_files. A relationship row pointing at a
// deleted file is a dangling pointer: routes/meetings.ts falls back to the raw
// file_id when getFile returns null, so it surfaced in the meeting overview as
// an id string, and meetingContext fed it into indexed notes text.
check("files: deleteFile cascades meeting_shared_files (the dangling-link fix)", () => {
    h.insertFile({ file_id: "f-share", name: "architecture.pdf", kind: "pdf", size_bytes: 10 });
    h.linkMeetingFile({ meeting_id: "m1", file_id: "f-share", participant_id: null, at_time: 12 });

    assert.equal(h.listMeetingSharedFiles("m1").length, 1);
    assert.equal(h.listMeetingsForFile("f-share").length, 1);

    assert.equal(h.deleteFile("f-share"), 1);
    assert.equal(h.getFile("f-share"), null);
    assert.equal(h.listMeetingSharedFiles("m1").length, 0, "overview must not show a dangling row");
    assert.equal(h.listMeetingsForFile("f-share").length, 0, "backlink must not survive the file");
});

// The relationship goes; the OBSERVATION stays. meeting_events is the
// append-only record of what happened, and its payload captured the name, so
// the audit trail does not depend on the file still existing.
check("files: deleteFile keeps the meeting_events history", () => {
    h.insertFile({ file_id: "f-hist", name: "minutes.docx", kind: "doc", size_bytes: 20 });
    h.linkMeetingFile({ meeting_id: "m2", file_id: "f-hist", participant_id: null, at_time: 5 });
    h.recordMeetingEvent({
        meeting_id: "m2",
        event_id: "file_f-hist",
        kind: "file_shared",
        participant_id: null,
        payload: JSON.stringify({ file_id: "f-hist", name: "minutes.docx" }),
    });

    assert.equal(h.deleteFile("f-hist"), 1);
    assert.equal(h.listMeetingSharedFiles("m2").length, 0);

    const events = h.listMeetingEvents("m2");
    assert.equal(events.length, 1, "the file_shared observation must survive");
    assert.equal(JSON.parse(events[0].payload).name, "minutes.docx");
});

// The cascade carries the ns predicate. Same file_id in two namespaces: deleting
// one must not reach the other's relationship row.
check("files: deleteFile cascade is ns-gated (both directions)", () => {
    const corp = db.open("tenant-x", "corporate");
    const edu = db.open("tenant-x", "education");
    for (const ns of [corp, edu]) {
        ns.insertFile({ file_id: "f-same", name: "shared-name.pdf", kind: "pdf", size_bytes: 30 });
        ns.linkMeetingFile({ meeting_id: "m3", file_id: "f-same", participant_id: null, at_time: 0 });
    }
    assert.equal(corp.listMeetingsForFile("f-same").length, 1);
    assert.equal(edu.listMeetingsForFile("f-same").length, 1);

    assert.equal(corp.deleteFile("f-same"), 1);
    assert.equal(corp.listMeetingsForFile("f-same").length, 0);
    assert.equal(edu.listMeetingsForFile("f-same").length, 1, "education link must survive");
    assert.equal(edu.getFile("f-same")?.name, "shared-name.pdf");

    // and the mirror direction
    assert.equal(edu.deleteFile("f-same"), 1);
    assert.equal(edu.listMeetingsForFile("f-same").length, 0);
});

// updateFile replaced six `deleteFile + insertFile` call sites that only wanted
// to change a column. It must NOT cascade — a metadata write is not a delete.
check("files: updateFile changes columns and KEEPS the meeting link", () => {
    h.insertFile({ file_id: "f-upd", name: "draft.pdf", kind: "pdf", size_bytes: 1 });
    h.linkMeetingFile({ meeting_id: "m5", file_id: "f-upd", participant_id: null, at_time: 0 });
    const created = h.getFile("f-upd").created_at;

    const updated = h.updateFile("f-upd", {
        name: "final.pdf",
        kind: "doc",
        folder: "/reports",
        size_bytes: 99,
        meta: JSON.stringify({ stage: "indexed" }),
    });
    assert.equal(updated.name, "final.pdf");
    assert.equal(updated.kind, "doc");
    assert.equal(updated.folder, "/reports");
    assert.equal(updated.size_bytes, 99);
    assert.equal(JSON.parse(updated.meta).stage, "indexed");
    assert.equal(updated.created_at, created, "created_at is identity, never rewritten");
    assert.equal(
        h.listMeetingsForFile("f-upd").length,
        1,
        "a metadata write must not drop the meeting link",
    );

    // partial update touches only what it names
    h.updateFile("f-upd", { meta: JSON.stringify({ stage: "done" }) });
    assert.equal(h.getFile("f-upd").name, "final.pdf");
    assert.equal(JSON.parse(h.getFile("f-upd").meta).stage, "done");

    // empty patch is a no-op that still reports presence; missing id is null
    assert.equal(h.updateFile("f-upd", {}).name, "final.pdf");
    assert.equal(h.updateFile("nope", { meta: "{}" }), null);
});

check("files: updateFile is ns-gated", () => {
    const corp = db.open("tenant-x", "corporate");
    const edu = db.open("tenant-x", "education");
    corp.insertFile({ file_id: "f-ns", name: "corp.pdf", kind: "pdf", size_bytes: 1 });
    edu.insertFile({ file_id: "f-ns", name: "edu.pdf", kind: "pdf", size_bytes: 1 });

    corp.updateFile("f-ns", { name: "corp-renamed.pdf" });
    assert.equal(corp.getFile("f-ns").name, "corp-renamed.pdf");
    assert.equal(edu.getFile("f-ns").name, "edu.pdf", "education row untouched");
});

// A file that does not exist still clears rows that point at it — dangling rows
// written before this fix are repaired by the next delete, not preserved.
check("files: deleteFile repairs pre-existing dangling rows", () => {
    h.linkMeetingFile({ meeting_id: "m4", file_id: "f-orphan", participant_id: null, at_time: 0 });
    assert.equal(h.listMeetingsForFile("f-orphan").length, 1);

    assert.equal(h.deleteFile("f-orphan"), 0, "no file row → still reports 0 (the 404 path)");
    assert.equal(h.listMeetingsForFile("f-orphan").length, 0);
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
