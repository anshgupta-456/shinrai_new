/**
 * sync.smoke.mjs — Gmail/Calendar sync fills the ns-gated read plane
 * (P9·4 task 2): bootstrap → delta → expired-cursor resync, quota-shaped.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-sync-"));
process.env.SHINRAI_DB_PATH = join(dir, "sync.db");

// ── fake Google APIs ─────────────────────────────────────────────────────────
let calls = [];
let historyId = "1000";
let expireCursorOnce = false;
// A test replaces this to script the history endpoint; null = the default one-thread answer.
let historyScript = null;
// Threads Gmail answers 404 for (deleted for good): they still appear in history.
const goneThreads = new Set();
let profileHistoryId = null; // when set, the profile reports a LATER id than the history answer
const b64 = (s) => Buffer.from(s, "utf8").toString("base64url");
const thread = (id, body) => ({
    id,
    messages: [
        {
            id: `${id}-m1`,
            threadId: id,
            internalDate: "1781200000000",
            payload: {
                headers: [
                    { name: "From", value: "sato@example.co.jp" },
                    { name: "To", value: "you@example.co.jp" },
                    { name: "Subject", value: `件名 ${id}` },
                ],
                mimeType: "text/plain",
                body: { data: b64(body) },
            },
        },
    ],
});

const fake = createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    calls.push(url.pathname);
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (url.pathname === "/gmail/v1/users/me/threads") {
        return send({ threads: [{ id: "th-1" }, { id: "th-2" }] });
    }
    if (url.pathname.startsWith("/gmail/v1/users/me/threads/")) {
        const id = decodeURIComponent(url.pathname.split("/").pop());
        if (goneThreads.has(id)) return send({ error: "not found" }, 404);
        return send(thread(id, `本文 ${id}: 見積もりは200万円です。`));
    }
    if (url.pathname === "/gmail/v1/users/me/profile") {
        return send({ historyId: profileHistoryId ?? historyId });
    }
    if (url.pathname === "/gmail/v1/users/me/history") {
        if (expireCursorOnce) {
            expireCursorOnce = false;
            return send({ error: "expired" }, 404);
        }
        if (historyScript) return send(historyScript(url));
        return send({ historyId, history: [{ messages: [{ threadId: "th-3" }] }] });
    }
    if (url.pathname === "/calendar/v3/calendars/primary/events") {
        return send({
            items: [
                {
                    id: "ev-1",
                    summary: "定例会議",
                    start: { dateTime: "2026-06-15T09:00:00+09:00" },
                    end: { dateTime: "2026-06-15T10:00:00+09:00" },
                },
            ],
        });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_GMAIL_API_BASE = base;
process.env.SHINRAI_GCAL_API_BASE = base;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { syncInboxOnce, syncCalendarOnce } = await import("../src/lib/google/sync.ts");
const T = { token: "tok" };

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

await check("bootstrap: lists threads, bodies for newest few, cursor stored", async () => {
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(r.mode, "bootstrap");
    const h = getDb().open("tenant-sync", "corporate");
    assert.equal(h.listInboxThreads().length, 2);
    const msgs = h.listThreadMessages("th-1");
    assert.equal(msgs.length, 1);
    assert.ok(msgs[0].body_text.includes("見積もり"));
    const acct = h.getEmailAccount("google-primary");
    assert.ok(acct.sync_state.includes('"history_id":"1000"'));
});

await check("delta: history cursor drives changed-thread fetch only", async () => {
    calls = [];
    historyId = "1001";
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(r.mode, "delta");
    assert.equal(r.threads_synced, 1);
    // quota shape: history + 1 thread full + profile — NO full thread listing
    assert.ok(calls.includes("/gmail/v1/users/me/history"));
    assert.ok(!calls.includes("/gmail/v1/users/me/threads"));
    const h = getDb().open("tenant-sync", "corporate");
    assert.equal(h.listInboxThreads().length, 3); // th-3 arrived
    assert.ok(h.getEmailAccount("google-primary").sync_state.includes('"history_id":"1001"'));
});

await check("expired cursor → full resync (404 handled, never thrown)", async () => {
    expireCursorOnce = true;
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(r.mode, "bootstrap");
});

const syncState = () => JSON.parse(getDb().open("tenant-sync", "corporate").getEmailAccount("google-primary").sync_state);
const histBody = (ids, extra = {}) => ({ history: ids.map((t) => ({ messages: [{ threadId: t }] })), ...extra });

await check("history is read page by page: a change on page 2 is not lost, and the cursor is the last page's", async () => {
    historyScript = (url) =>
        url.searchParams.get("pageToken") === "p2"
            ? histBody(["th-p2"], { historyId: "2000" })
            : histBody(["th-p1"], { historyId: "1500", nextPageToken: "p2" });
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    const h = getDb().open("tenant-sync", "corporate");
    assert.equal(r.threads_synced, 2);
    assert.ok(h.getInboxThread("th-p1") && h.getInboxThread("th-p2"));
    assert.equal(syncState().history_id, "2000");
});

await check("the cursor is the one history answered with, not a later profile id (changes in between are not skipped)", async () => {
    historyScript = () => histBody(["th-r1"], { historyId: "3000" });
    profileHistoryId = "3005";
    await syncInboxOnce("tenant-sync", "corporate", T);
    profileHistoryId = null;
    assert.equal(syncState().history_id, "3000");
});

await check("more changed threads than one tick fetches are carried to the next tick, never dropped", async () => {
    const ids = Array.from({ length: 15 }, (_, i) => `th-o${i}`);
    historyScript = () => histBody(ids, { historyId: "4000" });
    const first = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.ok(first.threads_synced < 15, "one tick stays bounded");
    historyScript = () => histBody([], { historyId: "4001" });
    for (let i = 0; i < 5; i++) await syncInboxOnce("tenant-sync", "corporate", T);
    const h = getDb().open("tenant-sync", "corporate");
    for (const id of ids) assert.ok(h.getInboxThread(id), `${id} reached the store`);
});

await check("a thread deleted for good (404) does not block the rest of the sync or the cursor", async () => {
    goneThreads.add("th-gone");
    historyScript = () => histBody(["th-gone", "th-live"], { historyId: "5000" });
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    const h = getDb().open("tenant-sync", "corporate");
    assert.ok(h.getInboxThread("th-live"));
    assert.equal(r.threads_synced, 1);
    assert.equal(syncState().history_id, "5000");
    historyScript = null;
});

await check("calendar: windowed snapshot upserts events", async () => {
    const n = await syncCalendarOnce("tenant-sync", "corporate", T);
    assert.equal(n, 1);
    const h = getDb().open("tenant-sync", "corporate");
    const evs = h.listCalendarEvents("2026-06-14T00:00:00Z", "2026-06-16T00:00:00Z");
    assert.equal(evs.length, 1);
    assert.equal(evs[0].origin, "google");
});

await check("ns wall: nothing leaked into edu or a foreign tenant", async () => {
    assert.equal(getDb().open("tenant-sync", "education").listInboxThreads().length, 0);
    assert.equal(getDb().open("tenant-other", "corporate").listInboxThreads().length, 0);
});

fake.close();
// Close the singleton before removing its directory. POSIX unlinks an open file happily,
// so this was invisible on Linux; Windows refuses with EBUSY and the smoke died on teardown
// after every assertion had already passed.
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nsync.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nsync.smoke: ALL GREEN");
