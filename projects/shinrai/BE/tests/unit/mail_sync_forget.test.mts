/**
 * mail_sync_forget.test.mts — a thread the inbox forgets leaves the Brain for good, even when the Brain is away at the time.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two gaps behind the archive / trash / spam forgetting (sync.ts forgetInboxThread):
 *   - its Brain delete was fired and forgotten AFTER the thread's rows and its Brain mark were gone, so a delete the Brain missed
 *     (down, refusing) was never tried again and the document stayed retrievable and citable. Now a tombstone is written before
 *     the rows go and cleared only when the Brain confirms; the poller tries again with a bounded backoff (retryBrainForgets);
 *   - a thread Gmail answers 404 for (deleted for good: Spam and Trash are emptied after 30 days) was skipped, not forgotten,
 *     so it stayed in the Inbox and the Brain.
 *
 * Fakes on loopback: Gmail (history, threads, listing) and the Brain (index + delete, which can be told to refuse).
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-mail-forget-")), "f.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL"]) {
    delete process.env[k];
}

const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");
/** Threads Gmail answers 404 for: deleted for good, still named by the history and the listing. */
const gone = new Set<string>();
let historyIds: string[] = [];
let listed: string[] = [];
function gmailThread(id: string) {
    return {
        id,
        messages: [
            {
                id: `${id}-m1`,
                threadId: id,
                internalDate: String(Date.parse("2026-10-30T09:00:00Z")),
                labelIds: ["INBOX"],
                payload: {
                    mimeType: "text/plain",
                    headers: [
                        { name: "From", value: "tanaka@example.co.jp" },
                        { name: "To", value: "you@example.co.jp" },
                        { name: "Subject", value: `Subject ${id}` },
                    ],
                    body: { data: b64(`body of ${id}`) },
                },
            },
        ],
    };
}

/** Every Brain delete asked for, in order, and how many of the next ones the Brain refuses (503, as when it is restarting). */
const deletes: string[] = [];
let refuseDeletes = 0;
/** What a refused delete is answered with: 503 by default, 404 for a route that is not there (a wrong URL, a proxy). */
let refuseStatus = 503;
async function readBody(req: import("node:http").IncomingMessage): Promise<string> {
    const chunks: Buffer[] = [];
    for await (const c of req) chunks.push(c as Buffer);
    return Buffer.concat(chunks).toString("utf8");
}
const server = createServer(async (req, res) => {
    const url = new URL(req.url ?? "/", "http://x");
    const send = (o: unknown, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(o));
    };
    if (req.method === "POST" && url.pathname === "/documents/delete") {
        deletes.push((JSON.parse(await readBody(req)) as { document_id: string }).document_id);
        if (refuseDeletes > 0) {
            refuseDeletes -= 1;
            return send({ detail: "unavailable" }, refuseStatus);
        }
        return send({ ok: true, removed: 1 });
    }
    if (req.method === "POST" && url.pathname === "/index") {
        const p = JSON.parse(await readBody(req)) as { chunks: unknown[] };
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (url.pathname === "/gmail/v1/users/me/history") {
        return send({ historyId: "200", history: historyIds.map((threadId) => ({ messages: [{ threadId }] })) });
    }
    if (url.pathname === "/gmail/v1/users/me/threads") return send({ threads: listed.map((id) => ({ id })) });
    const th = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    if (th) {
        const id = decodeURIComponent(th[1]!);
        return gone.has(id) ? send({ error: { code: 404, message: "Not Found" } }, 404) : send(gmailThread(id));
    }
    send({ error: "unknown" }, 404);
});
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
const base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
process.env.SHINRAI_GMAIL_API_BASE = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const {
    forgetInboxThread,
    retryBrainForgets,
    catchUpBrain,
    forgetRetryDelayMs,
    syncInboxOnce,
    backfillInboxOnce,
    gmailMailboxSteps,
    imapMailboxSteps,
} = await import("../../src/lib/google/sync.ts");
const { emailThreadDocumentId } = await import("../../src/lib/google/emailBrainIndex.ts");

const TENANT = "tenant-mail-forget";
const NS = { tenantId: TENANT, product: "corporate" as const };
const h = () => getDb().open(TENANT, "corporate");
const AT = "2026-10-30T09:00:00.000Z";
const FAR = () => Date.now() + 24 * 3600_000;
const settle = (ms = 300) => new Promise((r) => setTimeout(r, ms));
async function until(cond: () => boolean, what: string, ms = 8000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await settle(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
}
/** A stored thread with one message, which the Brain holds. */
function seedIndexed(threadId: string) {
    h().upsertInboxThread({ thread_id: threadId, account_id: "google-primary", subject: `Subject ${threadId}`, last_message_at: AT });
    h().upsertInboxMessage({ message_id: `${threadId}-m1`, thread_id: threadId, from_addr: "tanaka@example.co.jp", sent_at: AT, body_text: "the delivery date" });
    h().markThreadBrainIndexed(threadId, AT);
}
const tombstone = (threadId: string) => h().listBrainForgetsDue(new Date(FAR()).toISOString(), 500).find((t) => t.thread_id === threadId);
const tries = (doc: string) => deletes.filter((d) => d === doc).length;
const pending = () => h().listThreadsPendingBrainIndex(100).map((t) => t.thread_id);

test.after(() => {
    server.close();
    getDb().close();
});

test("pure: a forgotten document is tried again after a minute, doubling, at most an hour apart", () => {
    assert.deepEqual([0, 1, 2, 3, 4, 5, 6, 7, 30].map((n) => forgetRetryDelayMs(n) / 60_000), [1, 2, 4, 8, 16, 32, 60, 60, 60]);
    assert.equal(forgetRetryDelayMs(-3), 60_000);
});

test("a delete the Brain refuses is kept and tried again, with backoff, until the Brain confirms it", async () => {
    const id = "th-refused";
    const doc = emailThreadDocumentId(id);
    seedIndexed(id);
    refuseDeletes = 2;
    forgetInboxThread(h(), id, NS);
    assert.equal(h().getInboxThread(id), null, "out of the inbox at once");
    await until(() => tombstone(id)?.tries === 1, "the refused first try is counted");
    assert.equal(tries(doc), 1);

    // Not due yet (the next try is two minutes out): a tick now does not ask again.
    assert.equal(await retryBrainForgets(TENANT, "corporate"), 0);
    assert.equal(tries(doc), 1);

    assert.equal(await retryBrainForgets(TENANT, "corporate", Date.now() + 3 * 60_000), 0, "refused again");
    assert.equal(tombstone(id)?.tries, 2);
    assert.equal(await retryBrainForgets(TENANT, "corporate", Date.now() + 10 * 60_000), 1, "confirmed");
    assert.equal(tries(doc), 3);
    assert.equal(tombstone(id), undefined, "a confirmed delete leaves the queue");
    assert.equal(await retryBrainForgets(TENANT, "corporate", FAR()), 0, "and is never asked for again");
    assert.equal(tries(doc), 3);
});

test("a 404 is not a confirmed delete: GBrain never answers it for a missing document, so the route is missing and the tombstone stays", async () => {
    const id = "th-no-route";
    const doc = emailThreadDocumentId(id);
    seedIndexed(id);
    refuseDeletes = 1;
    refuseStatus = 404;
    try {
        forgetInboxThread(h(), id, NS);
        await until(() => tombstone(id)?.tries === 1, "the 404 is counted as a failed try");
    } finally {
        refuseStatus = 503;
    }
    assert.equal(tries(doc), 1);
    assert.ok(tombstone(id), "still queued: the document may still be served");
    assert.equal(await retryBrainForgets(TENANT, "corporate", FAR()), 1, "confirmed once the Brain answers 2xx");
    assert.equal(tombstone(id), undefined);
});

test("the poller's Brain step retries a due delete (one a crash left before it was confirmed)", async () => {
    const id = "th-crashed";
    const doc = emailThreadDocumentId(id);
    h().queueBrainForget(id, doc, new Date(Date.now() - 60_000).toISOString());
    await catchUpBrain(TENANT, "corporate");
    assert.equal(tries(doc), 1);
    assert.equal(tombstone(id), undefined);
});

test("the steps the poller runs for each mailbox include that retry, Gmail and IMAP alike (not only the index catch-up)", async () => {
    for (const [kind, steps] of [
        ["gmail", gmailMailboxSteps],
        ["imap", imapMailboxSteps],
    ] as const) {
        const id = `th-poller-${kind}`;
        const doc = emailThreadDocumentId(id);
        h().queueBrainForget(id, doc, new Date(Date.now() - 60_000).toISOString());
        await steps(TENANT, "corporate", (run) => run()).catchUp();
        assert.equal(tries(doc), 1, `${kind}: the due delete is asked for`);
        assert.equal(tombstone(id), undefined, `${kind}: and leaves the queue once confirmed`);
    }
});

test("one refusal stops the pass: the Brain is away, and the other deletes wait for their own next try", async () => {
    const [a, b] = ["th-queue-a", "th-queue-b"];
    const due = new Date(Date.now() - 60_000).toISOString();
    h().queueBrainForget(a, emailThreadDocumentId(a), due);
    h().queueBrainForget(b, emailThreadDocumentId(b), due);
    const before = deletes.length;
    refuseDeletes = 1;
    assert.equal(await retryBrainForgets(TENANT, "corporate"), 0);
    assert.equal(deletes.length, before + 1, "one ask, not one per document");
    assert.equal(await retryBrainForgets(TENANT, "corporate"), 1, "the other one, now first in line");
    assert.equal(await retryBrainForgets(TENANT, "corporate", Date.now() + 3 * 60_000), 1, "the refused one, when due");
    assert.equal(tombstone(a), undefined);
    assert.equal(tombstone(b), undefined);
});

test("a thread back in the inbox before its delete was confirmed is indexed again, not counted as held", async () => {
    const id = "th-back";
    seedIndexed(id);
    refuseDeletes = 1;
    forgetInboxThread(h(), id, NS);
    await until(() => tombstone(id)?.tries === 1, "the refused first try is counted");
    // Moved back to the inbox, and indexed again by the catch-up — before the old document's delete was confirmed.
    seedIndexed(id);
    assert.ok(!pending().includes(id));
    assert.equal(await retryBrainForgets(TENANT, "corporate", FAR()), 1);
    assert.ok(pending().includes(id), "the confirmed delete took the document: the thread must be indexed again");
});

test("grounding off: no tombstone is left (there is no Brain to ask)", async () => {
    const id = "th-off";
    seedIndexed(id);
    const before = deletes.length;
    delete process.env.SHINRAI_BRAIN_URL;
    try {
        forgetInboxThread(h(), id, NS);
        assert.equal(await retryBrainForgets(TENANT, "corporate", FAR()), 0);
    } finally {
        process.env.SHINRAI_BRAIN_URL = base;
    }
    assert.equal(h().getInboxThread(id), null);
    assert.equal(tombstone(id), undefined);
    await settle();
    assert.equal(deletes.length, before);
});

test("a stored thread Gmail answers 404 for (deleted for good) is forgotten by the delta sync: inbox and Brain", async () => {
    const id = "th-404";
    seedIndexed(id);
    h().upsertEmailAccount({ account_id: "google-primary", address: "", provider: "google", sync_state: JSON.stringify({ history_id: "100" }) });
    gone.add(id);
    historyIds = [id];
    const r = await syncInboxOnce(TENANT, "corporate", { token: "tok", env: { SHINRAI_SYNC_PAUSE_MS: "0" } });
    historyIds = [];
    assert.equal(r.mode, "delta");
    assert.equal(h().getInboxThread(id), null, "out of the inbox");
    assert.equal(h().listThreadMessages(id).length, 0);
    await until(() => tries(emailThreadDocumentId(id)) === 1, "its Brain document is deleted");
    await until(() => tombstone(id) === undefined, "and the delete is confirmed");
    assert.equal(JSON.parse(h().getEmailAccount("google-primary")!.sync_state).history_id, "200", "the cursor still moves on");
});

test("a thread Gmail no longer has is forgotten by the older-mail walk too", async () => {
    const id = "th-404-walk";
    // Listed by the first sync (a summary row, no body yet), deleted for good before the walk fetched it.
    h().upsertInboxThread({ thread_id: id, account_id: "google-primary", subject: "listed, never fetched", last_message_at: AT });
    gone.add(id);
    listed = [id];
    const out = await backfillInboxOnce(TENANT, "corporate", {
        token: "tok",
        env: { SHINRAI_BACKFILL_DAYS: "90", SHINRAI_BACKFILL_PER_TICK: "5", SHINRAI_BACKFILL_BUDGET_S: "30", SHINRAI_BACKFILL_PAUSE_MS: "0" },
    });
    listed = [];
    assert.match(out, /backfill 90d/);
    assert.equal(h().getInboxThread(id), null, "out of the inbox");
});
