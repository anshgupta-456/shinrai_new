/**
 * smart_cache.test.mts — classify once, not on every request.
 * The cache may only change HOW OFTEN the rules run, never what they answer; each input that changes an answer must change the key.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-smartcache-"));
process.env.SHINRAI_DB_PATH = join(dir, "sc.db");

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { classifyThread } = await import("../../src/lib/google/smartInbox.ts");
const { classifyThreadCached, classifyInbox, classifyInboxAsync, warmSmartCache, forgetClassifications, cachedClassifications, REQUEST_STALE_HOURS, WHOLE_INBOX } =
    await import("../../src/lib/google/smartCache.ts");
const { correspondentsFrom, forgetCorrespondents } = await import("../../src/lib/google/correspondents.ts");
const { buildBriefing } = await import("../../src/lib/google/briefing.ts");

const ME = "ansh@shristyverse.com";
const NOW = "2026-10-20T09:00:00.000Z";
const iso = (daysAgo: number) => new Date(Date.parse(NOW) - daysAgo * 86_400_000).toISOString();

type Thread = Parameters<typeof classifyThreadCached>[0]["thread"];
const thread = (over: Partial<Thread> = {}): Thread => ({
    thread_id: "t1",
    subject: "About next month",
    snippet: "The venue is fixed.",
    labels: '["INBOX"]',
    unread: 1,
    last_message_at: iso(1),
    message_count: 1,
    ...over,
});
const messages = (body = "Could you confirm the venue?") => [
    { from_addr: "Tanaka <tanaka@partner.example>", to_addrs: JSON.stringify([ME]), sent_at: iso(1), body_text: body, snippet: "" },
];

function counted(msgs = messages()) {
    let loads = 0;
    return { get loads() { return loads; }, load: () => (loads++, msgs) };
}
const args = (over: Record<string, unknown> = {}, loader = counted()) => ({
    ns: "sc:corporate",
    thread: thread(),
    loadMessages: loader.load,
    myAddress: ME,
    nowIso: NOW,
    ...over,
});

test("the cached answer is exactly the uncached one, and an unchanged thread reads no messages the second time", () => {
    forgetClassifications();
    const l = counted();
    const a = classifyThreadCached(args({}, l));
    const direct = classifyThread({ thread: thread(), messages: messages(), myAddress: ME, nowIso: NOW });
    assert.deepEqual(a, direct);
    assert.equal(l.loads, 1);
    const b = classifyThreadCached(args({}, l));
    assert.deepEqual(b, a);
    assert.equal(l.loads, 1, "a hit does not touch the messages");
});

test("everything that can change an answer changes the key: the thread row, the owner, correspondents, opinion, urgency, the hour", () => {
    const corrA = correspondentsFrom([JSON.stringify(["a@x.example"])], ME);
    const corrB = correspondentsFrom([JSON.stringify(["a@x.example", "b@x.example"])], ME);
    const cases: Array<[string, Record<string, unknown>]> = [
        ["a new message (last_message_at)", { thread: thread({ last_message_at: iso(0.5) }) }],
        ["read state", { thread: thread({ unread: 0 }) }],
        ["labels", { thread: thread({ labels: '["INBOX","CATEGORY_PROMOTIONS"]' }) }],
        ["message count", { thread: thread({ message_count: 2 }) }],
        ["subject", { thread: thread({ subject: "Invoice 1042" }) }],
        ["snippet", { thread: thread({ snippet: "changed" }) }],
        ["the owner's address", { myAddress: "other@shristyverse.com" }],
        ["the model's opinion", { aiNeedsReply: true }],
        ["cached urgency", { cachedUrgency: "urgent" }],
        ["the hour (age windows move)", { nowIso: "2026-10-20T10:05:00.000Z" }],
        ["follow-up threshold", { followUpAfterDays: 7 }],
        ["who the owner writes to", { correspondents: corrA }],
    ];
    forgetClassifications();
    for (const [what, over] of cases) {
        const l = counted();
        classifyThreadCached(args({}, l)); // baseline in the cache (or a hit)
        const before = l.loads;
        classifyThreadCached(args(over, l));
        assert.equal(l.loads, before + 1, `${what} must recompute`);
        forgetClassifications();
    }
    // …and a different correspondents SET is a different key, an equal set (read again, e.g. after the minute's cache expired) is the same key
    forgetClassifications();
    const l = counted();
    classifyThreadCached(args({ correspondents: corrA }, l));
    classifyThreadCached(args({ correspondents: corrB }, l));
    assert.equal(l.loads, 2);
    classifyThreadCached(args({ correspondents: correspondentsFrom([JSON.stringify(["a@x.example", "b@x.example"])], ME) }, l));
    assert.equal(l.loads, 2, "an equal set read again is the same version, so nothing is recomputed");
});

test("correspondents.version depends on the members, not on the order they were read in", () => {
    const a = correspondentsFrom([JSON.stringify(["a@x.example", "b@y.example"])], ME);
    const b = correspondentsFrom([JSON.stringify(["b@y.example"]), JSON.stringify(["a@x.example"])], ME);
    assert.equal(a.version, b.version);
    assert.notEqual(a.version, correspondentsFrom([JSON.stringify(["a@x.example"])], ME).version);
});

test("an answer that changes with the change is served: a new reply flips Needs Reply to Waiting On", () => {
    forgetClassifications();
    const first = classifyThreadCached(args());
    assert.ok(first.buckets.includes("needs_reply"));
    const mine = [{ from_addr: ME, to_addrs: JSON.stringify(["tanaka@partner.example"]), sent_at: iso(0.2), body_text: "Confirmed.", snippet: "" }];
    const second = classifyThreadCached(args({ thread: thread({ last_message_at: iso(0.2), message_count: 2, unread: 0 }) }, counted(mine)));
    assert.ok(!second.buckets.includes("needs_reply"));
    assert.ok(second.buckets.includes("waiting_on"));
});

// ── against a real store ────────────────────────────────────────────────────────────────────────────────────────────

function seed(tenant: string, n: number) {
    const h = getDb().open(tenant, "corporate");
    h.upsertGoogleAccount({ email: ME, encrypted_refresh: "x", scopes: "" });
    for (let i = 0; i < n; i++) {
        const at = iso(1 + (i % 10));
        const bulk = i % 3 === 0;
        h.upsertInboxThread({
            thread_id: `th${i}`,
            account_id: "google-primary",
            subject: bulk ? `Weekly digest ${i}` : `Question ${i}`,
            snippet: "",
            participants: "[]",
            labels: bulk ? '["INBOX","CATEGORY_PROMOTIONS"]' : '["INBOX"]',
            unread: i % 2,
            message_count: 1,
            last_message_at: at,
        });
        h.upsertInboxMessage({
            message_id: `m${i}`,
            thread_id: `th${i}`,
            from_addr: bulk ? "Digest <hello@mailer.example>" : "Tanaka <tanaka@partner.example>",
            to_addrs: JSON.stringify([ME]),
            sent_at: at,
            snippet: "",
            body_text: bulk ? "Unsubscribe here" : "Could you confirm the venue?",
            body_html: `<html>${"x".repeat(5000)}</html>`,
        });
    }
    return h;
}

test("classifyInbox over a real store gives the same answers as classifying each thread directly, and a second call reads no message", () => {
    forgetClassifications();
    forgetCorrespondents();
    const h = seed("sc-a", 60);
    const threads = h.listInboxThreads(100);
    const view = classifyInbox(h, { ns: "sc-a:corporate", threads, myAddress: ME, nowIso: NOW });
    for (const t of threads) {
        const direct = classifyThread({ thread: t, messages: h.listThreadMessages(t.thread_id), myAddress: ME, nowIso: NOW });
        assert.deepEqual(view.byThread.get(t.thread_id)!.buckets, direct.buckets, t.thread_id);
    }
    assert.equal(cachedClassifications("sc-a:corporate"), 60);
    // the second call: break the message read, it must not be needed
    const spy = Object.create(h, { listThreadMessagesLite: { value: () => { throw new Error("read a message on a warm cache"); } } });
    const again = classifyInbox(spy as typeof h, { ns: "sc-a:corporate", threads, myAddress: ME, nowIso: NOW });
    assert.equal(again.byThread.size, 60);
});

test("the list, the header counts and the briefing see the same classification: one function, one cache", () => {
    forgetClassifications();
    const h = seed("sc-b", 30);
    const all = h.listInboxThreads(100);
    const page = h.listInboxThreads(10);
    const a = classifyInbox(h, { ns: "sc-b:corporate", threads: all, myAddress: ME, nowIso: NOW });
    const b = classifyInbox(h, { ns: "sc-b:corporate", threads: page, myAddress: ME, nowIso: NOW });
    for (const t of page) assert.deepEqual(b.byThread.get(t.thread_id), a.byThread.get(t.thread_id));
});

test("the lean message read has no HTML, caps the text, and keeps everything classification uses", () => {
    const h = seed("sc-c", 3);
    h.upsertInboxMessage({ message_id: "big", thread_id: "th0", from_addr: "x@y.example", to_addrs: "[]", sent_at: iso(0.1), snippet: "s", body_text: "t".repeat(120_000), body_html: "<p>h</p>".repeat(10_000) });
    const lite = h.listThreadMessagesLite("th0");
    const full = h.listThreadMessages("th0");
    assert.equal(lite.length, full.length);
    assert.ok(lite.every((m) => m.body_html === ""), "no HTML");
    assert.equal(lite.find((m) => m.message_id === "big")!.body_text.length, 80_000, "text capped at 80,000");
    assert.ok(full.find((m) => m.message_id === "big")!.body_html.length > 10_000);
    for (const f of ["message_id", "thread_id", "from_addr", "to_addrs", "sent_at", "snippet"] as const) {
        assert.deepEqual(lite.map((m) => m[f]), full.map((m) => m[f]), f);
    }
});

test("the warm-up fills the cache for the whole mailbox and lets other work run between chunks", async () => {
    forgetClassifications();
    const h = seed("sc-d", 55);
    let ticked = 0;
    const timer = setInterval(() => ticked++, 0);
    const held = await warmSmartCache(h, { ns: "sc-d:corporate", myAddress: ME, chunk: 10, nowIso: NOW });
    clearInterval(timer);
    assert.equal(held, 55);
    assert.ok(ticked >= 1, "the event loop was not held for the whole warm-up");
    assert.equal(await warmSmartCache(h, { ns: "sc-d:corporate", myAddress: "", chunk: 10 }), 0, "no mailbox address: nothing is classified");
    assert.equal(cachedClassifications("sc-d:corporate"), 55, "and what was held is left alone");
});

test("a slow cold-cache warm-up serves other work before its first batch finishes", async () => {
    forgetClassifications();
    const h = seed("sc-slow", 8);
    const waitBuffer = new Int32Array(new SharedArrayBuffer(4));
    let reads = 0;
    let readsWhenServed = 0;
    const slow = Object.create(h, {
        listThreadMessagesLite: { value: (id: string) => {
            if (++reads === 1) setImmediate(() => { readsWhenServed = reads; });
            Atomics.wait(waitBuffer, 0, 0, 16);
            return h.listThreadMessagesLite(id);
        } },
    }) as typeof h;
    const held = await warmSmartCache(slow, { ns: "sc-slow:corporate", myAddress: ME, chunk: 100, nowIso: NOW });
    assert.equal(held, 8);
    assert.ok(readsWhenServed > 0 && readsWhenServed < held, `other work was served after ${readsWhenServed} reads`);
});

// ── the hour turning, a cold cache, and a mailbox larger than 5,000 ─────────────────────────────────────────────────

const later = (hours: number) => new Date(Date.parse(NOW) + hours * 3_600_000).toISOString();

test("when only the hour moved, a request may reuse an answer up to REQUEST_STALE_HOURS old; never one from a later hour", () => {
    forgetClassifications();
    const l = counted();
    classifyThreadCached(args({}, l));
    assert.equal(l.loads, 1);
    classifyThreadCached(args({ nowIso: later(1) }, l), REQUEST_STALE_HOURS);
    assert.equal(l.loads, 1, "an hour later, nothing else changed: the answer stands");
    classifyThreadCached(args({ nowIso: later(REQUEST_STALE_HOURS) }, l), REQUEST_STALE_HOURS);
    assert.equal(l.loads, 1, "still within the allowance");
    classifyThreadCached(args({ nowIso: later(REQUEST_STALE_HOURS + 1) }, l), REQUEST_STALE_HOURS);
    assert.equal(l.loads, 2, "past the allowance it is computed again");
    // the entry now carries NOW+7h; asking for NOW (an earlier hour) never takes an answer from the future
    classifyThreadCached(args({}, l), REQUEST_STALE_HOURS);
    assert.equal(l.loads, 3);
    // strict (the default, and the warm-up): the hour alone recomputes
    classifyThreadCached(args({ nowIso: later(1) }, l));
    assert.equal(l.loads, 4);
    // anything else that changed is never excused by the allowance
    classifyThreadCached(args({ nowIso: later(2), thread: thread({ unread: 0 }) }, l), REQUEST_STALE_HOURS);
    assert.equal(l.loads, 5, "a changed thread is computed again, whatever the allowance");
});

test("the first page load after the hour turns reads no message; the warm-up refreshes those answers for the new hour", async () => {
    forgetClassifications();
    forgetCorrespondents();
    const h = seed("sc-e", 40);
    const threads = h.listInboxThreads(100);
    classifyInbox(h, { ns: "sc-e:corporate", threads, myAddress: ME, nowIso: NOW });
    const noReads = Object.create(h, { listThreadMessagesLite: { value: () => { throw new Error("read a message after the hour turned"); } } });
    const view = classifyInbox(noReads as typeof h, { ns: "sc-e:corporate", threads, myAddress: ME, nowIso: later(1) });
    assert.equal(view.byThread.size, 40);
    let reads = 0;
    const counting = Object.create(h, { listThreadMessagesLite: { value: (id: string) => (reads++, h.listThreadMessagesLite(id)) } });
    await warmSmartCache(counting as typeof h, { ns: "sc-e:corporate", myAddress: ME, chunk: 10, nowIso: later(1) });
    assert.equal(reads, 40, "the warm-up is strict about the hour: every answer is brought up to date");
    reads = 0;
    classifyInbox(counting as typeof h, { ns: "sc-e:corporate", threads, myAddress: ME, nowIso: later(1), staleHours: 0 });
    assert.equal(reads, 0, "and the refreshed answers hold for the new hour");
});

test("classifyInboxAsync gives classifyInbox's answers, and on a cold cache lets other work run while it computes", async () => {
    forgetClassifications();
    forgetCorrespondents();
    const h = seed("sc-f", 120);
    const threads = h.listInboxThreads(200);
    let ticked = 0;
    const timer = setInterval(() => ticked++, 0);
    const cold = await classifyInboxAsync(h, { ns: "sc-f:corporate", threads, myAddress: ME, nowIso: NOW, yieldEvery: 10 });
    clearInterval(timer);
    assert.ok(ticked >= 1, "the event loop was not held while 120 threads were computed");
    forgetClassifications();
    const direct = classifyInbox(h, { ns: "sc-f:corporate", threads, myAddress: ME, nowIso: NOW });
    for (const t of threads) assert.deepEqual(cold.byThread.get(t.thread_id), direct.byThread.get(t.thread_id), t.thread_id);
    assert.deepEqual([...cold.latestByThread], [...direct.latestByThread]);
});

test("classifyInboxAsync also lets other work run between the store reads every thread shares", async () => {
    forgetClassifications();
    forgetCorrespondents();
    const h = seed("sc-h", 20);
    const threads = h.listInboxThreads(50);
    // A heartbeat on the check phase: it advances only when the event loop gets a turn.
    let beats = 0;
    let on = true;
    const beat = () => {
        beats++;
        if (on) setImmediate(beat);
    };
    setImmediate(beat);
    await new Promise<void>((r) => setImmediate(r));
    const seen: number[] = [];
    const spy = Object.create(h, {
        mapLatestMessageIdsForThreads: { value: (ids: string[]) => (seen.push(beats), h.mapLatestMessageIdsForThreads(ids)) },
        getEmailAiCaches: { value: (ids: string[]) => (seen.push(beats), h.getEmailAiCaches(ids)) },
        listRecipientsOfMessagesFrom: { value: (a: string, f: (x: string) => boolean) => (seen.push(beats), h.listRecipientsOfMessagesFrom(a, f)) },
    });
    await classifyInboxAsync(spy as typeof h, { ns: "sc-h:corporate", threads, myAddress: ME, nowIso: NOW });
    const asyncSeen = [...seen];
    seen.length = 0;
    forgetCorrespondents();
    classifyInbox(spy as typeof h, { ns: "sc-h:corporate", threads, myAddress: ME, nowIso: NOW });
    on = false;
    // the latest-message map, the AI caches, the correspondents, then the opinions (which read the map again)
    assert.ok(asyncSeen.length >= 3, `${asyncSeen}`);
    for (let i = 1; i < asyncSeen.length; i++) {
        assert.ok(asyncSeen[i]! > asyncSeen[i - 1]!, `the loop ran between the reads: ${asyncSeen}`);
    }
    assert.ok(seen.every((b) => b === seen[0]), `the synchronous pass holds the loop, as before: ${seen}`);
});

test("a mailbox larger than 5,000 threads is classified whole: the briefing scans every synced thread", async () => {
    forgetClassifications();
    forgetCorrespondents();
    const n = 5_012;
    const h = getDb().open("sc-g", "corporate");
    h.upsertGoogleAccount({ email: ME, encrypted_refresh: "x", scopes: "" });
    for (let i = 0; i < n; i++) {
        const at = new Date(Date.parse(NOW) - (i + 1) * 60_000).toISOString();
        h.upsertInboxThread({ thread_id: `g${i}`, account_id: "google-primary", subject: `Note ${i}`, snippet: "", participants: "[]", labels: '["INBOX"]', unread: 1, message_count: 1, last_message_at: at });
        h.upsertInboxMessage({ message_id: `gm${i}`, thread_id: `g${i}`, from_addr: "Tanaka <tanaka@partner.example>", to_addrs: JSON.stringify([ME]), sent_at: at, snippet: "", body_text: "Could you confirm?" });
    }
    assert.ok(WHOLE_INBOX >= n);
    const briefing = await buildBriefing("sc-g", "corporate", { nowIso: NOW });
    assert.equal(briefing.scanned, n, "every thread, not the newest 5,000");
    assert.equal(briefing.unread, n);
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
