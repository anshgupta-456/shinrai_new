/**
 * header_backfill.test.mts — recipients and the signal headers reach the store, for new mail and for mail already stored.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Real Gmail client + real store + real sync writer, against a fake Gmail that counts its calls. Pinned: a To line is stored
 * one address per entry, Cc is stored, the kept headers are stored ('{}' for a person's mail), a later write that did not read
 * headers keeps them, and the backfill fills old rows a metadata call per thread, newest first, until none is left.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-headers-"));
process.env.SHINRAI_DB_PATH = join(dir, "h.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_EMAIL_INGEST = "0";

// ── fake Gmail ───────────────────────────────────────────────────────────────────────────────────────────────────────
const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");
const calls: { id: string; format: string; headers: string[] }[] = [];
const gone = new Set<string>();
/** Threads the fake answers as bulk mail (besides any whose id says "bulk"). */
const bulkIds = new Set<string>();
function message(threadId: string, n: number, bulk: boolean) {
    const headers = [
        { name: "From", value: bulk ? "Digest <digest@news.example>" : "Lead <lead@acme.co.jp>" },
        { name: "To", value: `"Sato, Taro" <taro@acme.co.jp>, Ansh <ansh@acme.co.jp>` },
        { name: "Cc", value: "Ops <ops@acme.co.jp>" },
        { name: "Subject", value: `Subject ${threadId}` },
        ...(bulk
            ? [
                  { name: "List-Unsubscribe", value: "<mailto:u@news.example>" },
                  { name: "Precedence", value: "bulk" },
                  { name: "Reply-To", value: "noreply@news.example" },
              ]
            : []),
    ];
    return {
        id: `${threadId}-m${n}`,
        threadId,
        internalDate: String(Date.parse("2026-10-27T00:00:00Z") + n * 1000),
        labelIds: ["INBOX"],
        payload: { headers, mimeType: "text/plain", body: { data: b64("Could you send the figures?") } },
    };
}
const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    const m = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    const send = (o: unknown, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(o));
    };
    if (!m) return send({ error: "unknown" }, 404);
    const id = decodeURIComponent(m[1]!);
    calls.push({ id, format: url.searchParams.get("format") ?? "", headers: url.searchParams.getAll("metadataHeaders") });
    if (gone.has(id)) return send({ error: { code: 404, message: "Not Found" } }, 404);
    send({ id, messages: [message(id, 1, id.includes("bulk") || bulkIds.has(id))] });
});
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
process.env.SHINRAI_GMAIL_API_BASE = `http://127.0.0.1:${(server.address() as { port: number }).port}`;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const gmail = await import("../../src/lib/google/gmail.ts");
const { upsertThreadDetail, backfillSignalsOnce } = await import("../../src/lib/google/sync.ts");
const { classifyInbox } = await import("../../src/lib/google/smartCache.ts");

const TENANT = "tenant-headers";
const h = () => getDb().open(TENANT, "corporate");

test("a synced thread stores one address per entry, the Cc, and the kept headers", async () => {
    const detail = await gmail.getThread("token", "th-sync-1");
    assert.equal(detail.messages[0]!.cc, "Ops <ops@acme.co.jp>");
    upsertThreadDetail(h(), detail, { tenantId: TENANT, product: "corporate" });
    const row = h().listThreadMessages("th-sync-1")[0]!;
    assert.deepEqual(JSON.parse(row.to_addrs), [`"Sato, Taro" <taro@acme.co.jp>`, "Ansh <ansh@acme.co.jp>"]);
    assert.deepEqual(JSON.parse(row.cc_addrs), ["Ops <ops@acme.co.jp>"]);
    assert.equal(row.headers, "{}", "a person's mail: known, nothing found");

    const bulk = await gmail.getThread("token", "th-bulk-1");
    upsertThreadDetail(h(), bulk, { tenantId: TENANT, product: "corporate" });
    const brow = h().listThreadMessages("th-bulk-1")[0]!;
    assert.deepEqual(JSON.parse(brow.headers), { list_unsubscribe: true, precedence: "bulk", reply_to: "noreply@news.example" });
});

test("a later write that did not read headers (or Cc) keeps what the store knows", () => {
    const before = h().listThreadMessages("th-bulk-1")[0]!;
    h().upsertInboxMessage({ message_id: before.message_id, thread_id: "th-bulk-1", from_addr: before.from_addr, sent_at: before.sent_at, body_text: "edited" });
    const after = h().listThreadMessages("th-bulk-1")[0]!;
    assert.equal(after.headers, before.headers);
    assert.equal(after.cc_addrs, before.cc_addrs);
    assert.equal(after.body_text, "edited");
});

test("the backfill reads only headers (a metadata call), fills old rows newest first, and stops when none is left", async () => {
    // three threads as the old sync stored them: whole To line in one entry, no Cc, headers never read
    const old = (id: string, at: string) => {
        h().upsertInboxThread({ thread_id: id, account_id: "google-primary", subject: id, snippet: "", participants: "[]", labels: '["INBOX"]', unread: 1, message_count: 1, last_message_at: at });
        h().upsertInboxMessage({ message_id: `${id}-m1`, thread_id: id, from_addr: "Lead <lead@acme.co.jp>", to_addrs: JSON.stringify(["Lead <lead@acme.co.jp>, Ansh <ansh@acme.co.jp>"]), sent_at: at, body_text: "Hi" });
    };
    old("th-old-a", "2026-10-01T00:00:00.000Z");
    old("th-old-bulk", "2026-10-03T00:00:00.000Z");
    old("th-old-gone", "2026-10-02T00:00:00.000Z");
    gone.add("th-old-gone");
    assert.deepEqual(h().listThreadsMissingSignals(10), ["th-old-bulk", "th-old-gone", "th-old-a"], "newest first");

    calls.length = 0;
    const log = await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 });
    assert.match(log, /headers \+2/);
    assert.ok(calls.every((c) => c.format === "metadata"), "no bodies are downloaded");
    assert.ok(calls[0]!.headers.includes("List-Unsubscribe") && calls[0]!.headers.includes("Cc"));
    assert.deepEqual(calls.map((c) => c.id), ["th-old-bulk", "th-old-gone", "th-old-a"]);

    assert.equal(JSON.parse(h().listThreadMessages("th-old-bulk")[0]!.headers).list_unsubscribe, true);
    assert.deepEqual(JSON.parse(h().listThreadMessages("th-old-a")[0]!.cc_addrs), ["Ops <ops@acme.co.jp>"]);
    assert.equal(h().listThreadMessages("th-old-gone")[0]!.headers, "{}", "a thread Gmail no longer has leaves the queue");
    assert.deepEqual(h().listThreadsMissingSignals(10), []);

    calls.length = 0;
    assert.equal(await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 }), "", "nothing left to do");
    assert.equal(calls.length, 0);
});

test("what the backfill learns changes the classification at once (the cached result is dropped)", async () => {
    // stored the old way: it reads like a stranger's question, so the rules put it in Needs Reply
    h().upsertInboxThread({ thread_id: "th-old-2", account_id: "google-primary", subject: "News", snippet: "", participants: "[]", labels: '["INBOX"]', unread: 1, message_count: 1, last_message_at: "2026-10-03T12:00:00.000Z" });
    h().upsertInboxMessage({ message_id: "th-old-2-m1", thread_id: "th-old-2", from_addr: "News Team <team.news@news.example>", to_addrs: JSON.stringify(["ansh@acme.co.jp"]), sent_at: "2026-10-03T12:00:00.000Z", body_text: "Could you send the figures?" });
    bulkIds.add("th-old-2"); // ...but its headers say it is a mailing
    const view = () =>
        classifyInbox(h(), { ns: `${TENANT}:corporate`, threads: [h().getInboxThread("th-old-2")!], myAddress: "ansh@acme.co.jp", nowIso: "2026-10-04T00:00:00.000Z" })
            .byThread.get("th-old-2")!;
    assert.ok(view().buckets.includes("needs_reply"), JSON.stringify(view()));
    await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 });
    assert.ok(view().buckets.includes("newsletters"), JSON.stringify(view()));
    assert.ok(!view().buckets.includes("needs_reply"));
});

test("a stored message Gmail no longer lists in its thread leaves the queue: the thread is not fetched again", async () => {
    // 2026-11-26: a draft sent under a new id stayed in the store with no headers; its thread was fetched on every tick,
    // "headers +2" every 3 minutes, and each pass dropped the whole mailbox's classifications.
    const at = "2026-10-05T00:00:00.000Z";
    h().upsertInboxThread({ thread_id: "th-draft", account_id: "google-primary", subject: "dbms", snippet: "", participants: "[]", labels: '["INBOX"]', unread: 0, message_count: 2, last_message_at: at });
    h().upsertInboxMessage({ message_id: "th-draft-m1", thread_id: "th-draft", from_addr: "Ansh <ansh@acme.co.jp>", sent_at: at, body_text: "sent" });
    h().upsertInboxMessage({ message_id: "th-draft-old", thread_id: "th-draft", from_addr: "Ansh <ansh@acme.co.jp>", sent_at: at, body_text: "draft" });
    assert.deepEqual(h().listThreadsMissingSignals(10), ["th-draft"]);
    calls.length = 0;
    assert.match(await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 }), /headers \+1/);
    assert.deepEqual(calls.map((c) => c.id), ["th-draft"]);
    assert.deepEqual(h().listThreadMessages("th-draft").map((m) => [m.message_id, m.headers]).sort(), [["th-draft-m1", "{}"], ["th-draft-old", "{}"]]);
    assert.deepEqual(h().listThreadsMissingSignals(10), []);
    calls.length = 0;
    assert.equal(await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 }), "", "nothing left to do");
    assert.equal(calls.length, 0);
});

test("the backfill drops only the threads it read from the classification cache", async () => {
    const ns = `${TENANT}:corporate`;
    const at = "2026-10-06T00:00:00.000Z";
    for (const id of ["th-kept", "th-read"]) {
        h().upsertInboxThread({ thread_id: id, account_id: "google-primary", subject: id, snippet: "", participants: "[]", labels: '["INBOX"]', unread: 1, message_count: 1, last_message_at: at });
        h().upsertInboxMessage({ message_id: `${id}-m1`, thread_id: id, from_addr: "Lead <lead@acme.co.jp>", sent_at: at, body_text: "Could you send the figures?" });
    }
    h().setInboxMessageSignals("th-kept-m1", "[]", "{}"); // its headers are known: not in the queue
    const read: string[] = [];
    const store = Object.create(h(), { listThreadMessagesLite: { value: (id: string) => (read.push(id), h().listThreadMessagesLite(id)) } });
    const threads = () => ["th-kept", "th-read"].map((id) => h().getInboxThread(id)!);
    const opts = { ns, myAddress: "ansh@acme.co.jp", nowIso: "2026-10-07T00:00:00.000Z", staleHours: 0 };
    classifyInbox(store, { ...opts, threads: threads() });
    read.length = 0;
    classifyInbox(store, { ...opts, threads: threads() });
    assert.deepEqual(read, [], "both from the cache");
    await backfillSignalsOnce(TENANT, "corporate", { token: "token", pauseMs: 0 });
    classifyInbox(store, { ...opts, threads: threads() });
    assert.deepEqual(read, ["th-read"], "only the thread whose headers changed is computed again");
});

test.after(() => {
    server.close();
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
