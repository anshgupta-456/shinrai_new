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
// Threads Gmail answers 500 for (a passing server error): the tick stops there and the rest waits.
const failThreads = new Set();
// A test replaces this to script the thread LISTING (the backfill's paged walk); null = the default two threads.
let listScript = null;
let profileHistoryId = null; // when set, the profile reports a LATER id than the history answer
const b64 = (s) => Buffer.from(s, "utf8").toString("base64url");
const thread = (id, body) => ({
    id,
    messages: [
        {
            id: `${id}-m1`,
            threadId: id,
            internalDate: "1781200000000",
            // An inbox message, as Gmail labels it: a thread with no INBOX message left is not the inbox's (sync.ts inboxMessagesOf).
            labelIds: ["INBOX"],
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
        if (listScript) return send(listScript(url));
        return send({ threads: [{ id: "th-1" }, { id: "th-2" }] });
    }
    if (url.pathname.startsWith("/gmail/v1/users/me/threads/")) {
        const id = decodeURIComponent(url.pathname.split("/").pop());
        if (goneThreads.has(id)) return send({ error: "not found" }, 404);
        if (failThreads.has(id)) return send({ error: { code: 500, message: "backend error" } }, 500);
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
const { syncInboxOnce, syncCalendarOnce, backfillInboxOnce, runMailboxTick } = await import("../src/lib/google/sync.ts");
// No pause between fetches in the test (production paces about one a second); T10 = a per-tick limit of 10.
const T = { token: "tok", env: { SHINRAI_SYNC_PAUSE_MS: "0" } };
const T10 = { token: "tok", env: { SHINRAI_SYNC_PAUSE_MS: "0", SHINRAI_SYNC_THREADS_PER_TICK: "10" } };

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
    const first = await syncInboxOnce("tenant-sync", "corporate", T10);
    assert.ok(first.threads_synced < 15, "one tick stays bounded");
    historyScript = () => histBody([], { historyId: "4001" });
    for (let i = 0; i < 5; i++) await syncInboxOnce("tenant-sync", "corporate", T10);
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

// ── a backlog (after an expired login, a laptop asleep) ─────────────────────
const fetchedOrder = () => calls.filter((c) => c.startsWith("/gmail/v1/users/me/threads/")).map((c) => c.split("/").pop());

await check("a backlog: up to 100 changed threads in one tick, the most recent conversations first", async () => {
    const ids = Array.from({ length: 30 }, (_, i) => `th-b${String(i).padStart(2, "0")}`); // history: oldest change first
    historyScript = () => histBody(ids, { historyId: "6000" });
    listScript = () => ({ threads: [...ids].reverse().map((id) => ({ id })) }); // Gmail lists the newest first
    calls = [];
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(r.threads_synced, 30, "the whole backlog in one tick (the limit is 100)");
    assert.deepEqual(fetchedOrder().slice(0, 3), ["th-b29", "th-b28", "th-b27"], "today's mail is not behind last week's");
    assert.equal(syncState().pending_thread_ids, undefined);
    listScript = null;
});

await check("with a per-tick limit, the newest come in first and the rest wait — none are dropped", async () => {
    const ids = Array.from({ length: 25 }, (_, i) => `th-c${String(i).padStart(2, "0")}`);
    historyScript = () => histBody(ids, { historyId: "6100" });
    listScript = () => ({ threads: [...ids].reverse().map((id) => ({ id })) });
    const r = await syncInboxOnce("tenant-sync", "corporate", T10);
    assert.equal(r.threads_synced, 10);
    const h = getDb().open("tenant-sync", "corporate");
    assert.ok(h.getInboxThread("th-c24") && h.getInboxThread("th-c15"), "the 10 newest arrived first");
    assert.ok(!h.getInboxThread("th-c14"));
    assert.equal(syncState().pending_thread_ids.length, 15);
    historyScript = () => histBody([], { historyId: "6101" });
    listScript = null;
    await syncInboxOnce("tenant-sync", "corporate", T10);
    await syncInboxOnce("tenant-sync", "corporate", T10);
    for (const id of ids) assert.ok(h.getInboxThread(id), `${id} reached the store`);
});

await check("a server error halfway keeps what was fetched and queues the rest; the next tick finishes", async () => {
    const ids = Array.from({ length: 6 }, (_, i) => `th-f${i}`);
    historyScript = () => histBody(ids, { historyId: "6200" });
    failThreads.add("th-f3");
    await assert.rejects(() => syncInboxOnce("tenant-sync", "corporate", T), /500/);
    const h = getDb().open("tenant-sync", "corporate");
    assert.ok(h.getInboxThread("th-f0") && h.getInboxThread("th-f2"), "fetched before the error: kept");
    assert.deepEqual(syncState().pending_thread_ids, ["th-f3", "th-f4", "th-f5"]);
    failThreads.clear();
    historyScript = () => histBody([], { historyId: "6201" });
    await syncInboxOnce("tenant-sync", "corporate", T);
    for (const id of ids) assert.ok(h.getInboxThread(id), `${id} reached the store`);
    historyScript = null;
});

await check("a lost cursor restarts the older-mail walk (the mail of a long gap is refilled); a normal tick keeps it", async () => {
    const h = getDb().open("tenant-sync", "corporate");
    const setWalkDone = () =>
        h.upsertEmailAccount({
            account_id: "google-primary",
            address: "",
            provider: "google",
            sync_state: JSON.stringify({ ...syncState(), backfill: { done: true, days: 90, stored: 5 } }),
        });
    setWalkDone();
    historyScript = () => histBody([], { historyId: "6300" });
    await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(syncState().backfill?.done, true, "an ordinary tick leaves the finished walk alone");
    historyScript = null;
    expireCursorOnce = true;
    const r = await syncInboxOnce("tenant-sync", "corporate", T);
    assert.equal(r.mode, "bootstrap");
    assert.equal(syncState().backfill, undefined, "the walk starts again");
});

// ── older mail: the 90-day backfill ──────────────────────────────────────────
const bfState = () => JSON.parse(getDb().open("tenant-bf", "corporate").getEmailAccount("google-primary").sync_state);
const BF = { token: "tok", env: { SHINRAI_BACKFILL_DAYS: "90", SHINRAI_BACKFILL_PER_TICK: "20", SHINRAI_BACKFILL_BUDGET_S: "120", SHINRAI_BACKFILL_PAUSE_MS: "0" } };
const TOTAL = 130; // threads in the window, listed 100 to a page
const listedUrls = [];
const window90 = (url) => {
    listedUrls.push(url.search);
    const start = Number(url.searchParams.get("pageToken") || 0);
    const size = Number(url.searchParams.get("maxResults"));
    const ids = Array.from({ length: Math.min(size, TOTAL - start) }, (_, i) => ({ id: `bf-${start + i}` }));
    return { threads: ids, ...(start + size < TOTAL ? { nextPageToken: String(start + size) } : {}) };
};

await check("backfill waits for the first sync (no delta cursor yet) and does nothing before it", async () => {
    listScript = window90;
    const out = await backfillInboxOnce("tenant-bf", "corporate", BF);
    assert.equal(out, "");
    assert.equal(listedUrls.length, 0);
    listScript = null;
    await syncInboxOnce("tenant-bf", "corporate", T); // bootstrap: th-1, th-2
    assert.ok(bfState().history_id);
});

await check("backfill: walks the whole 90-day window page by page, 20 threads a tick, no cap on the total", async () => {
    listScript = window90;
    const h = getDb().open("tenant-bf", "corporate");
    let ticks = 0;
    for (; ticks < 30; ticks++) {
        const out = await backfillInboxOnce("tenant-bf", "corporate", BF);
        if (ticks === 0) assert.match(out, /backfill 90d: \+20/);
        if (bfState().backfill?.done) break;
        // a delta sync in between (new mail keeps arriving) must not erase the walk's progress
        historyScript = () => histBody([], { historyId: String(6000 + ticks) });
        await syncInboxOnce("tenant-bf", "corporate", T);
        assert.ok(bfState().backfill, "the delta sync kept the backfill state");
    }
    historyScript = null;
    assert.equal(bfState().backfill.done, true);
    assert.ok(ticks >= 6 && ticks <= 8, `130 threads at 20 a tick: 7 ticks, took ${ticks + 1}`);
    for (let i = 0; i < TOTAL; i++) {
        const msgs = h.listThreadMessages(`bf-${i}`);
        assert.equal(msgs.length, 1, `bf-${i} has its body in the store`);
        assert.ok(msgs[0].body_text.includes("見積もり"));
    }
    assert.ok(listedUrls.every((q) => q.includes("newer_than%3A90d") && q.includes("labelIds=INBOX")), "every page asks for INBOX and the 90-day window");
    assert.equal(listedUrls.length, 2, "130 threads = a page of 100 and a page of 30, each listed once");
    assert.ok(bfState().history_id, "the delta cursor is still there");
});

await check("backfill: finished means finished — no listing, no fetch on later ticks", async () => {
    calls = [];
    const out = await backfillInboxOnce("tenant-bf", "corporate", BF);
    assert.equal(out, "");
    assert.equal(calls.length, 0);
});

await check("backfill: a Gmail refusal mid-walk keeps the place and the next tick carries on", async () => {
    // a wider window restarts the walk; the threads already stored are skipped for free
    listScript = window90;
    const before = listedUrls.length;
    let refuse = true;
    const inner = listScript;
    listScript = (url) => (refuse ? ((refuse = false), null) : inner(url));
    const wide = { token: "tok", env: { SHINRAI_BACKFILL_DAYS: "180", SHINRAI_BACKFILL_PER_TICK: "20", SHINRAI_BACKFILL_BUDGET_S: "120", SHINRAI_BACKFILL_PAUSE_MS: "0" } };
    await assert.rejects(backfillInboxOnce("tenant-bf", "corporate", wide)); // list answered with an empty body: no progress
    listScript = inner;
    for (let i = 0; i < 5 && !bfState().backfill.done; i++) await backfillInboxOnce("tenant-bf", "corporate", wide);
    assert.equal(bfState().backfill.days, 180);
    assert.equal(bfState().backfill.done, true);
    assert.ok(listedUrls.length > before);
    listScript = null;
});

await check("backfill: switched off (days 0) does nothing; the tick runs it isolated and never throws", async () => {
    const off = await backfillInboxOnce("tenant-bf", "corporate", { token: "tok", env: { SHINRAI_BACKFILL_DAYS: "0" } });
    assert.equal(off, "");
    const logs = [];
    await runMailboxTick(
        "t/c",
        {
            sync: async () => "synced",
            backfill: async () => {
                throw new Error("Gmail listThreadIdsPage failed: 429");
            },
            triage: async () => ({ triaged: 0, suggested: 0 }),
            catchUp: async () => {},
            log: (m) => logs.push(m),
        },
        { triage: true, failurePrefix: "sync failed" },
    );
    assert.ok(logs.some((m) => /backfill paused/.test(m) && /429/.test(m)));
    assert.ok(logs.some((m) => m.includes("synced")), "the rest of the tick still ran");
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
