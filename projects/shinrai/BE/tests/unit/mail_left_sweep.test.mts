/**
 * mail_left_sweep.test.mts — mail stored before Spam, Trash and archived threads were kept out leaves the Inbox and the Brain.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The sync now stores only a thread's inbox messages (sync.ts inboxMessagesOf), but only for threads Gmail names again: a spam
 * delivery or a trashed thread stored before that stayed in the Inbox and the Brain until Gmail's history happened to name it.
 * sweepLeftMailOnce is the one-time pass per Gmail mailbox over stored threads whose labels say they may have left: decided from
 * the stored message labels where they are known (no Gmail call), else read again from Gmail and stored by the same rule; a
 * thread Gmail no longer has is forgotten. Paced, bounded per tick, resumable, never throws, run once (a flag in sync_state).
 *
 * Fakes on loopback: Gmail (threads, history) and the Brain (index + delete). Core store, then the workspace catalog.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-left-sweep-")), "l.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL", "SHINRAI_LEFT_MAIL_SWEEP_PER_TICK"]) {
    delete process.env[k];
}

const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");
/** What Gmail holds now: each message's labels (undefined = Gmail leaves the field out: no label at all). */
const gmailNow = new Map<string, Array<{ id: string; labels?: string[] }>>();
/** Threads Gmail answers 404 for (deleted for good), and how many 500s a thread gets before it answers. */
const gone = new Set<string>();
const failing = new Map<string, number>();
/** Every full thread fetch, in order. */
const fetches: string[] = [];
const brainDeletes: string[] = [];
function gmailThread(id: string) {
    return {
        id,
        messages: (gmailNow.get(id) ?? []).map((m, i) => ({
            id: m.id,
            threadId: id,
            internalDate: String(Date.parse("2026-09-01T09:00:00Z") + i * 60_000),
            ...(m.labels ? { labelIds: m.labels } : {}),
            payload: {
                mimeType: "text/plain",
                headers: [
                    { name: "From", value: "tanaka@example.co.jp" },
                    { name: "To", value: "you@example.co.jp" },
                    { name: "Subject", value: `Subject ${id}` },
                ],
                body: { data: b64(`body of ${m.id}`) },
            },
        })),
    };
}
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
        brainDeletes.push((JSON.parse(await readBody(req)) as { document_id: string }).document_id);
        return send({ ok: true, removed: 1 });
    }
    if (req.method === "POST" && url.pathname === "/index") {
        const p = JSON.parse(await readBody(req)) as { chunks: unknown[] };
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (url.pathname === "/gmail/v1/users/me/history") return send({ historyId: "200", history: [] });
    const th = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    if (th) {
        const id = decodeURIComponent(th[1]!);
        fetches.push(id);
        if (gone.has(id)) return send({ error: { code: 404, message: "Not Found" } }, 404);
        const fails = failing.get(id) ?? 0;
        if (fails > 0) {
            failing.set(id, fails - 1);
            return send({ error: { code: 500, message: "backend error" } }, 500);
        }
        return send(gmailThread(id));
    }
    send({ error: "unknown" }, 404);
});
server.keepAliveTimeout = 60_000;
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
const base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
process.env.SHINRAI_GMAIL_API_BASE = base;
process.env.SHINRAI_BRAIN_URL = base;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const { openMirrorStore, resetLocalChatStoreCacheForTests } = await import("../../src/lib/localFirst/index.ts");
const { sweepLeftMailOnce, storedThreadVerdict, syncInboxOnce, gmailMailboxSteps } = await import("../../src/lib/google/sync.ts");
const { emailThreadDocumentId } = await import("../../src/lib/google/emailBrainIndex.ts");

const AT = "2026-09-01T09:00:00.000Z";
const store = (tenant: string, product: "corporate" | "education" = "corporate") => openMirrorStore(tenant, product);
const settle = (ms = 300) => new Promise((r) => setTimeout(r, ms));
async function until(cond: () => boolean, what: string, ms = 8000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await settle(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
}

/**
 * A stored thread as an older sync left it: thread labels = its newest message's, every message stored whatever its labels.
 * A message without `labels` was stored before message labels were kept ('[]'). Headers are known ('{}'), so the header
 * backfill has nothing to do.
 */
function seed(
    tenant: string,
    threadId: string,
    threadLabels: string[],
    messages: Array<{ id: string; labels?: string[] }>,
    opts: { account?: string; product?: "corporate" | "education" } = {},
) {
    const h = store(tenant, opts.product);
    h.upsertInboxThread({ thread_id: threadId, account_id: opts.account ?? "google-primary", subject: `Subject ${threadId}`, labels: JSON.stringify(threadLabels), last_message_at: AT });
    messages.forEach((m, i) =>
        h.upsertInboxMessage({
            message_id: m.id,
            thread_id: threadId,
            from_addr: "tanaka@example.co.jp",
            sent_at: `2026-09-01T09:0${i}:00.000Z`,
            body_text: `stored body of ${m.id}`,
            headers: "{}",
            ...(m.labels ? { labels: JSON.stringify(m.labels) } : {}),
        }),
    );
}
function synced(tenant: string, product: "corporate" | "education" = "corporate") {
    store(tenant, product).upsertEmailAccount({ account_id: "google-primary", address: "you@example.co.jp", provider: "google", sync_state: JSON.stringify({ history_id: "100" }) });
}
const syncState = (tenant: string, product: "corporate" | "education" = "corporate") =>
    JSON.parse(store(tenant, product).getEmailAccount("google-primary")!.sync_state) as { history_id?: string; left_mail_sweep?: { after?: string; done?: boolean } };
const fetchedSince = (n: number) => fetches.slice(n).sort();

test.after(() => {
    server.close();
    resetLocalChatStoreCacheForTests();
    getDb().close();
});

test("pure: the stored labels decide only when they are known, by the same rule as a fresh fetch", () => {
    const j = (...ls: string[][]) => ls.map((l) => JSON.stringify(l));
    assert.equal(storedThreadVerdict([]), "keep", "nothing stored to judge");
    assert.equal(storedThreadVerdict(j([])), "fetch", "stored before labels were kept (or no label at all): only Gmail can tell");
    assert.equal(storedThreadVerdict(j(["INBOX", "UNREAD"], ["SENT"])), "keep", "the owner answered last: still the inbox's");
    assert.equal(storedThreadVerdict(j(["SENT"])), "keep", "a conversation only the owner has written in");
    assert.equal(storedThreadVerdict(j(["TRASH"], ["TRASH"])), "forget");
    assert.equal(storedThreadVerdict(j(["SPAM", "UNREAD"])), "forget");
    assert.equal(storedThreadVerdict(j(["SENT"], ["CATEGORY_UPDATES"])), "forget", "archived after an answer came");
    assert.equal(storedThreadVerdict(j(["INBOX"], ["SPAM"])), "fetch", "only part of it left: the rest is written again");
    assert.equal(storedThreadVerdict(j(["INBOX"], [])), "fetch", "one message not known");
    assert.equal(storedThreadVerdict(["not json"]), "fetch");
    assert.equal(storedThreadVerdict(['{"a":1}']), "fetch");
    assert.equal(storedThreadVerdict(["[1]"]), "fetch");
});

test("[core] the one-time pass: spam, trash, archived and deleted threads leave the inbox and the Brain; the rest stays", async () => {
    const T = "tenant-left-core";
    // Stored before message labels were kept: only Gmail can say. What Gmail holds now is in gmailNow.
    seed(T, "lg-spam", ["SPAM", "UNREAD"], [{ id: "lg-spam-1" }]);
    gmailNow.set("lg-spam", [{ id: "lg-spam-1", labels: ["SPAM", "UNREAD"] }]);
    seed(T, "lg-trash", ["TRASH"], [{ id: "lg-trash-1" }]);
    gmailNow.set("lg-trash", [{ id: "lg-trash-1", labels: ["TRASH"] }]);
    seed(T, "lg-archived", ["CATEGORY_UPDATES"], [{ id: "lg-archived-1" }]);
    gmailNow.set("lg-archived", [{ id: "lg-archived-1" }]);
    seed(T, "lg-gone", ["TRASH"], [{ id: "lg-gone-1" }]);
    gone.add("lg-gone");
    seed(T, "lg-replied", ["SENT"], [{ id: "lg-replied-1" }, { id: "lg-replied-2" }]);
    gmailNow.set("lg-replied", [{ id: "lg-replied-1", labels: ["INBOX"] }, { id: "lg-replied-2", labels: ["SENT"] }]);
    seed(T, "lg-mixed", ["SPAM"], [{ id: "lg-mixed-1" }, { id: "lg-mixed-2" }]);
    gmailNow.set("lg-mixed", [{ id: "lg-mixed-1", labels: ["INBOX"] }, { id: "lg-mixed-2", labels: ["SPAM"] }]);
    // Not a candidate: in the inbox by its labels. Never fetched.
    seed(T, "lg-inbox", ["INBOX"], [{ id: "lg-inbox-1" }]);
    // Stored with message labels: decided here, no Gmail call.
    seed(T, "kn-trash", ["TRASH"], [{ id: "kn-trash-1", labels: ["TRASH"] }]);
    seed(T, "kn-replied", ["SENT"], [{ id: "kn-replied-1", labels: ["INBOX"] }, { id: "kn-replied-2", labels: ["SENT"] }]);
    // In the inbox by its thread labels, but one stored message is spam: only part of it left, so it is written again.
    seed(T, "kn-mixed", ["INBOX"], [{ id: "kn-mixed-1", labels: ["INBOX"] }, { id: "kn-mixed-2", labels: ["SPAM"] }]);
    gmailNow.set("kn-mixed", [{ id: "kn-mixed-1", labels: ["INBOX"] }, { id: "kn-mixed-2", labels: ["SPAM"] }]);
    // Not Gmail's: an IMAP mailbox's thread is never touched.
    seed(T, "imap-msg:<x@acme.co.jp>", [], [{ id: "<x@acme.co.jp>" }], { account: "you@acme.co.jp" });

    // Before the first sync: nothing happens (the first sync and its cursor come first).
    const f0 = fetches.length;
    assert.equal(await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 }), "");
    assert.deepEqual(fetchedSince(f0), []);
    assert.ok(store(T).getInboxThread("lg-spam"), "nothing forgotten before the first sync");

    synced(T);
    const f1 = fetches.length;
    const out = await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 });
    assert.match(out, /left mail 5 out of 9 looked at \(done\)/);
    assert.deepEqual(
        fetchedSince(f1),
        ["kn-mixed", "lg-archived", "lg-gone", "lg-mixed", "lg-replied", "lg-spam", "lg-trash"],
        "only the threads the stored labels cannot decide",
    );

    for (const id of ["lg-spam", "lg-trash", "lg-archived", "lg-gone", "kn-trash"]) {
        assert.equal(store(T).getInboxThread(id), null, `${id}: out of the inbox`);
        assert.equal(store(T).listThreadMessages(id).length, 0, `${id}: no rows left`);
        await until(() => brainDeletes.includes(emailThreadDocumentId(id)), `${id}: its Brain document is deleted`);
    }
    for (const id of ["lg-replied", "lg-inbox", "kn-replied", "imap-msg:<x@acme.co.jp>"]) assert.ok(store(T).getInboxThread(id), `${id}: stays`);
    assert.deepEqual(
        store(T).listThreadMessages("lg-replied").map((m) => JSON.parse(m.labels)),
        [["INBOX"], ["SENT"]],
        "read again: its messages now carry their labels (the owner's SENT is what correspondents.ts counts)",
    );
    assert.deepEqual(store(T).listThreadMessages("lg-mixed").map((m) => m.message_id), ["lg-mixed-1"], "the spam message left; the inbox one stays");
    assert.deepEqual(store(T).listThreadMessages("kn-mixed").map((m) => m.message_id), ["kn-mixed-1"]);
    assert.equal(store(T).listThreadMessages("lg-inbox").length, 1);
    assert.equal(syncState(T).left_mail_sweep?.done, true, "done, and recorded");
    assert.equal(syncState(T).history_id, "100", "the rest of sync_state is kept");

    // Once: a later tick does nothing, and a delta sync (which rewrites sync_state) keeps the flag.
    const f2 = fetches.length;
    assert.equal(await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 }), "");
    const r = await syncInboxOnce(T, "corporate", { token: "tok", env: { SHINRAI_SYNC_PAUSE_MS: "0" } });
    assert.equal(r.mode, "delta");
    assert.equal(syncState(T).history_id, "200");
    assert.equal(syncState(T).left_mail_sweep?.done, true, "the delta sync carried the flag");
    seed(T, "lg-late", ["TRASH"], [{ id: "lg-late-1" }]);
    gmailNow.set("lg-late", [{ id: "lg-late-1", labels: ["TRASH"] }]);
    assert.equal(await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 }), "");
    assert.deepEqual(fetchedSince(f2), [], "no Gmail call once the pass is done");
});

test("[core] bounded per tick, resumable, and a Gmail refusal stops the tick without throwing; the next tick retries that thread", async () => {
    const T = "tenant-left-bounded";
    for (const n of [1, 2, 3, 4, 5]) {
        seed(T, `b-${n}`, ["TRASH"], [{ id: `b-${n}-m` }]);
        gmailNow.set(`b-${n}`, [{ id: `b-${n}-m`, labels: ["TRASH"] }]);
    }
    failing.set("b-3", 1);
    synced(T);
    const tick = async () => {
        const f = fetches.length;
        const out = await sweepLeftMailOnce(T, "corporate", { token: "tok", perTick: 2, pauseMs: 0 });
        return { out, fetched: fetchedSince(f) };
    };
    const left = () => [1, 2, 3, 4, 5].map((n) => `b-${n}`).filter((id) => store(T).getInboxThread(id) !== null);

    let t = await tick();
    assert.deepEqual(t.fetched, ["b-1", "b-2"], "at most perTick fetches");
    assert.doesNotMatch(t.out, /done/);
    assert.deepEqual(syncState(T).left_mail_sweep, { after: "b-2" });
    assert.deepEqual(left(), ["b-3", "b-4", "b-5"]);

    t = await tick();
    assert.deepEqual(t.fetched, ["b-3"], "the refusal ends the tick's share");
    assert.match(t.out, /stopped/);
    assert.deepEqual(syncState(T).left_mail_sweep, { after: "b-2" }, "the cursor stays before the refused thread");

    t = await tick();
    assert.deepEqual(t.fetched, ["b-3", "b-4"]);
    t = await tick();
    assert.deepEqual(t.fetched, ["b-5"]);
    assert.match(t.out, /\(done\)/);
    assert.deepEqual(left(), []);
    assert.equal(syncState(T).left_mail_sweep?.done, true);
});

test("[core] off when SHINRAI_LEFT_MAIL_SWEEP_PER_TICK=0; a store or token failure never throws", async () => {
    const T = "tenant-left-off";
    seed(T, "o-1", ["TRASH"], [{ id: "o-1-m" }]);
    gmailNow.set("o-1", [{ id: "o-1-m", labels: ["TRASH"] }]);
    synced(T);
    const f = fetches.length;
    process.env.SHINRAI_LEFT_MAIL_SWEEP_PER_TICK = "0";
    try {
        assert.equal(await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 }), "");
    } finally {
        delete process.env.SHINRAI_LEFT_MAIL_SWEEP_PER_TICK;
    }
    assert.ok(store(T).getInboxThread("o-1"), "untouched while off");
    // No Google login: the fetch cannot start, the tick says so, nothing throws, and the thread waits for the next tick.
    const out = await sweepLeftMailOnce(T, "corporate", { pauseMs: 0 });
    assert.match(out, /stopped/);
    assert.deepEqual(fetchedSince(f), []);
    assert.ok(store(T).getInboxThread("o-1"));
    assert.equal(syncState(T).left_mail_sweep?.done, undefined);
});

test("[core] the steps the poller runs for each Gmail mailbox include the pass", async () => {
    const T = "tenant-left-poller";
    // Education: no Meet import in this step. Stored labels decide, so no Google login is needed.
    seed(T, "p-trash", ["TRASH"], [{ id: "p-trash-1", labels: ["TRASH"] }], { product: "education" });
    synced(T, "education");
    process.env.SHINRAI_BACKFILL_DAYS = "0";
    try {
        const out = await gmailMailboxSteps(T, "education", (run) => run()).backfill!();
        assert.match(out, /left mail 1 out of 1 looked at \(done\)/);
    } finally {
        delete process.env.SHINRAI_BACKFILL_DAYS;
    }
    assert.equal(store(T, "education").getInboxThread("p-trash"), null);
    assert.equal(syncState(T, "education").left_mail_sweep?.done, true);
});

test("[local-first] the same pass over the workspace catalog", async () => {
    process.env.SHINRAI_LOCAL_FIRST = "1";
    process.env.SHINRAI_DATA_ROOT = mkdtempSync(join(tmpdir(), "shinrai-left-sweep-lf-"));
    try {
        const T = "tenant-left-lf";
        seed(T, "lf-spam", ["SPAM"], [{ id: "lf-spam-1" }]);
        gmailNow.set("lf-spam", [{ id: "lf-spam-1", labels: ["SPAM"] }]);
        seed(T, "lf-gone", ["TRASH"], [{ id: "lf-gone-1" }]);
        gone.add("lf-gone");
        seed(T, "lf-known", ["TRASH"], [{ id: "lf-known-1", labels: ["TRASH"] }]);
        seed(T, "lf-replied", ["SENT"], [{ id: "lf-replied-1" }, { id: "lf-replied-2" }]);
        gmailNow.set("lf-replied", [{ id: "lf-replied-1", labels: ["INBOX"] }, { id: "lf-replied-2", labels: ["SENT"] }]);
        seed(T, "lf-mixed", ["INBOX"], [{ id: "lf-mixed-1", labels: ["INBOX"] }, { id: "lf-mixed-2", labels: ["TRASH"] }]);
        gmailNow.set("lf-mixed", [{ id: "lf-mixed-1", labels: ["INBOX"] }, { id: "lf-mixed-2", labels: ["TRASH"] }]);
        seed(T, "lf-inbox", ["INBOX"], [{ id: "lf-inbox-1" }]);
        seed(T, "imap-msg:<y@acme.co.jp>", [], [{ id: "<y@acme.co.jp>" }], { account: "you@acme.co.jp" });
        synced(T);
        const f = fetches.length;
        const out = await sweepLeftMailOnce(T, "corporate", { token: "tok", pauseMs: 0 });
        assert.match(out, /left mail 3 out of 5 looked at \(done\)/);
        assert.deepEqual(fetchedSince(f), ["lf-gone", "lf-mixed", "lf-replied", "lf-spam"]);
        for (const id of ["lf-spam", "lf-gone", "lf-known"]) assert.equal(store(T).getInboxThread(id), null, `${id}: out of the inbox`);
        assert.ok(store(T).getInboxThread("lf-replied"));
        assert.ok(store(T).getInboxThread("lf-inbox"));
        assert.deepEqual(store(T).listThreadMessages("lf-mixed").map((m) => m.message_id), ["lf-mixed-1"], "the trashed message left");
        assert.ok(store(T).getInboxThread("imap-msg:<y@acme.co.jp>"));
        assert.equal(syncState(T).left_mail_sweep?.done, true);
        await settle();
    } finally {
        process.env.SHINRAI_LOCAL_FIRST = "0";
        delete process.env.SHINRAI_DATA_ROOT;
    }
});
