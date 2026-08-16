/**
 * inbox-store.smoke.mjs — P9·4 task 1: the email/calendar read plane is
 * ns-gated exactly like everything else (sacred invariant #3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-inbox-"));
process.env.SHINRAI_DB_PATH = join(dir, "inbox.db");

const { getDb } = await import("../src/db/shinraiDb.ts");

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

const corp = getDb().open("tenant-inbox", "corporate");
const edu = getDb().open("tenant-inbox", "education");

check("email account upsert + sync_state update", () => {
    corp.upsertEmailAccount({ account_id: "acc-1", address: "info@example.co.jp", provider: "google" });
    const updated = corp.upsertEmailAccount({
        account_id: "acc-1",
        address: "info@example.co.jp",
        provider: "google",
        sync_state: '{"historyId":"12345"}',
    });
    assert.equal(updated.sync_state, '{"historyId":"12345"}');
    assert.equal(corp.listEmailAccounts().length, 1);
});

check("threads upsert + recency ordering + limit", () => {
    corp.upsertInboxThread({
        thread_id: "t-old",
        account_id: "acc-1",
        subject: "古い件名",
        last_message_at: "2026-06-01T00:00:00Z",
    });
    corp.upsertInboxThread({
        thread_id: "t-new",
        account_id: "acc-1",
        subject: "見積もりのご相談",
        snippet: "お世話になっております",
        unread: 1,
        message_count: 2,
        last_message_at: "2026-06-12T03:00:00Z",
    });
    const rows = corp.listInboxThreads(10);
    assert.equal(rows[0].thread_id, "t-new");
    assert.equal(rows[1].thread_id, "t-old");
    assert.equal(corp.listInboxThreads(1).length, 1);
});

check("messages: thread ordering + substring search (escaped LIKE)", () => {
    corp.upsertInboxMessage({
        message_id: "m-1",
        thread_id: "t-new",
        from_addr: "sato@kitsune.example",
        sent_at: "2026-06-12T01:00:00Z",
        body_text: "KITSUNE-7 の見積もりは 2,000,000円 です。",
    });
    corp.upsertInboxMessage({
        message_id: "m-2",
        thread_id: "t-new",
        from_addr: "tanaka@kitsune.example",
        sent_at: "2026-06-12T02:00:00Z",
        body_text: "承知しました。100%同意します。",
    });
    const msgs = corp.listThreadMessages("t-new");
    assert.deepEqual(msgs.map((m) => m.message_id), ["m-1", "m-2"]);
    assert.equal(corp.searchInboxMessages("見積もり").length, 1);
    // LIKE wildcards in the QUERY must be literal, not wildcards
    assert.equal(corp.searchInboxMessages("100%同意").length, 1);
    // unescaped, "1%同" would wildcard-match "100%同意" — escaped it must not
    assert.equal(corp.searchInboxMessages("1%同").length, 0);
});

check("calendar events: overlap window query", () => {
    corp.upsertCalendarCal({ cal_id: "cal-1", title: "仕事", source: "local" });
    corp.upsertCalendarEvent({
        event_id: "e-in",
        cal_id: "cal-1",
        title: "定例会議",
        starts_at: "2026-06-12T09:00:00Z",
        ends_at: "2026-06-12T10:00:00Z",
    });
    corp.upsertCalendarEvent({
        event_id: "e-out",
        cal_id: "cal-1",
        title: "来月の会議",
        starts_at: "2026-07-01T09:00:00Z",
        ends_at: "2026-07-01T10:00:00Z",
    });
    corp.upsertCalendarEvent({
        event_id: "e-span",
        cal_id: "cal-1",
        title: "またぐイベント",
        starts_at: "2026-06-11T23:00:00Z",
        ends_at: "2026-06-12T01:00:00Z",
    });
    const day = corp.listCalendarEvents("2026-06-12T00:00:00Z", "2026-06-13T00:00:00Z");
    assert.deepEqual(day.map((e) => e.event_id), ["e-span", "e-in"]);
});

check("ai cache upsert + read-back", () => {
    corp.upsertEmailAiCache({ message_id: "m-1", summary: "見積もり提示", urgency: "normal" });
    const c = corp.getEmailAiCache("m-1");
    assert.equal(c.urgency, "normal");
    corp.upsertEmailAiCache({ message_id: "m-1", urgency: "urgent" });
    assert.equal(corp.getEmailAiCache("m-1").urgency, "urgent");
});

check("Edu⟂Corp separation: edu sees NOTHING of the corp inbox/calendar", () => {
    assert.equal(edu.listInboxThreads().length, 0);
    assert.equal(edu.getInboxThread("t-new"), null);
    assert.equal(edu.listThreadMessages("t-new").length, 0);
    assert.equal(edu.searchInboxMessages("見積もり").length, 0);
    assert.equal(edu.listCalendarEvents("2026-01-01T00:00:00Z", "2027-01-01T00:00:00Z").length, 0);
    assert.equal(edu.getEmailAiCache("m-1"), null);
    assert.equal(edu.listEmailAccounts().length, 0);
});

check("foreign-tenant wall on the same product", () => {
    const other = getDb().open("tenant-other", "corporate");
    assert.equal(other.getInboxThread("t-new"), null);
    assert.equal(other.searchInboxMessages("見積もり").length, 0);
});

// Close the singleton before removing its directory. POSIX unlinks an open file happily,
// so this was invisible on Linux; Windows refuses with EBUSY and the smoke died on teardown
// after every assertion had already passed.
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninbox-store.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninbox-store.smoke: ALL GREEN");
