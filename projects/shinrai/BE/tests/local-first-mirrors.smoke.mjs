/**
 * local-first-mirrors.smoke.mjs — inbox/calendar mirrors on catalog.db.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import Database from "better-sqlite3";

import {
    openMirrorStore,
    openLocalChatStore,
    resetLocalChatStoreCacheForTests,
    workspaceIdFor,
} from "../src/lib/localFirst/index.ts";
import { ensureWorkspace } from "../src/lib/localFirst/workspace.ts";

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "shinrai-lf-mirrors-"));
const prev = {
    LOCAL: process.env.SHINRAI_LOCAL_FIRST,
    ROOT: process.env.SHINRAI_DATA_ROOT,
};
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_DATA_ROOT = tmpRoot;
resetLocalChatStoreCacheForTests();

let failures = 0;
function check(name, fn) {
    try {
        fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures++;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("local-first-mirrors.smoke");

check("inbox thread + message on catalog", () => {
    const h = openMirrorStore("tenant-a", "corporate");
    h.upsertEmailAccount({
        account_id: "google-primary",
        address: "a@corp.example",
        provider: "google",
        sync_state: JSON.stringify({ history_id: "1" }),
    });
    h.upsertInboxThread({
        thread_id: "t1",
        account_id: "google-primary",
        subject: "Lease renewal",
        snippet: "Please sign",
        last_message_at: "2026-08-01T10:00:00.000Z",
        unread: 1,
        message_count: 1,
    });
    h.upsertInboxMessage({
        message_id: "m1",
        thread_id: "t1",
        from_addr: "landlord@example.com",
        sent_at: "2026-08-01T10:00:00.000Z",
        snippet: "Please sign",
        body_text: "Rent due on the 25th.",
    });
    assert.equal(h.listInboxThreads(10).length, 1);
    assert.equal(h.listThreadMessages("t1").length, 1);
    assert.equal(h.searchInboxMessages("Rent").length, 1);
    assert.equal(h.getEmailAccount("google-primary")?.address, "a@corp.example");

    const ws = ensureWorkspace("tenant-a", "corporate");
    const cat = new Database(ws.catalog, { readonly: true });
    assert.ok(
        Number(cat.prepare(`SELECT value FROM schema_meta WHERE key='catalog_version'`).get().value) >= 6,
    );
    assert.equal(cat.prepare(`SELECT COUNT(*) AS n FROM inbox_threads`).get().n, 1);
    cat.close();
});

check("calendar events + title search", () => {
    resetLocalChatStoreCacheForTests();
    const h = openMirrorStore("tenant-a", "corporate");
    h.upsertCalendarCal({ cal_id: "google-primary", title: "Google primary", source: "google" });
    h.upsertCalendarEvent({
        event_id: "e1",
        cal_id: "google-primary",
        title: "Design review",
        starts_at: "2026-08-10T01:00:00.000Z",
        ends_at: "2026-08-10T02:00:00.000Z",
        origin: "google",
    });
    const listed = h.listCalendarEvents("2026-08-09T00:00:00.000Z", "2026-08-11T00:00:00.000Z");
    assert.equal(listed.length, 1);
    assert.equal(h.searchCalendarEventsByTitle("Design").length, 1);
});

check("email_ai_cache + latest-message map", () => {
    resetLocalChatStoreCacheForTests();
    const h = openLocalChatStore("tenant-a", "corporate");
    h.upsertEmailAiCache({
        message_id: "m1",
        summary: "Sign lease",
        urgency: "normal",
        is_spam: 0,
    });
    assert.equal(h.getEmailAiCache("m1")?.summary, "Sign lease");
    const map = h.mapLatestMessageIdsForThreads(["t1"]);
    assert.equal(map.get("t1"), "m1");
});

check("edu wall — no corp inbox leak", () => {
    resetLocalChatStoreCacheForTests();
    const edu = openMirrorStore("tenant-a", "education");
    assert.equal(edu.getInboxThread("t1"), null);
    assert.equal(edu.listInboxThreads().length, 0);
    assert.notEqual(
        workspaceIdFor("tenant-a", "corporate"),
        workspaceIdFor("tenant-a", "education"),
    );
});

check("delete thread cascades messages", () => {
    resetLocalChatStoreCacheForTests();
    const h = openMirrorStore("tenant-a", "corporate");
    h.deleteInboxThread("t1");
    assert.equal(h.getInboxThread("t1"), null);
    assert.equal(h.listThreadMessages("t1").length, 0);
});

if (prev.LOCAL === undefined) delete process.env.SHINRAI_LOCAL_FIRST;
else process.env.SHINRAI_LOCAL_FIRST = prev.LOCAL;
if (prev.ROOT === undefined) delete process.env.SHINRAI_DATA_ROOT;
else process.env.SHINRAI_DATA_ROOT = prev.ROOT;
resetLocalChatStoreCacheForTests();
try {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
    /* ignore */
}

if (failures) {
    console.error(`FAIL ${failures}`);
    process.exit(1);
}
console.log("ALL GREEN");
