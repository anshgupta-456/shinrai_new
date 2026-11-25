/**
 * mail_sync_spam_trash.test.mts — Gmail mail in Spam or Trash never reaches the Inbox store, the Brain or Files.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The delta sync asks history.list for every changed thread, whatever the change: a stranger's spam delivery, a thread trashed
 * or archived in Gmail. Each was fetched and stored as it was, so spam reached the Inbox, the Brain catch-up and attachment
 * ingest, and a trashed thread came back. Labels belong to MESSAGES (one thread can hold an inbox message and a spam one), so
 * the store keeps only a thread's inbox messages, and forgets a thread — rows, Brain mark and Brain document — when none is left.
 *
 * Fakes on loopback: Gmail (threads + attachments), the Brain (index + delete) and the ingest sidecar. No mailbox, no model.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

process.env.SHINRAI_DB_PATH = join(mkdtempSync(join(tmpdir(), "shinrai-spam-trash-")), "s.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM", "SHINRAI_FASTLANE_URL"]) {
    delete process.env[k];
}

const b64 = (s: string) => Buffer.from(s, "utf8").toString("base64url");
const filler = "Filler paragraph so the document clears the minimum attachment size. ".repeat(30);
const DOC = (marker: string) => Buffer.from(`# ${marker}\n\n${marker} body.\n\n${filler}`, "utf8");

interface FakeMessage {
    id: string;
    labels?: string[];
    from?: string;
    body: string;
    minute: number;
    attachment?: { name: string; id: string; bytes: Buffer };
}
const threads = new Map<string, FakeMessage[]>();
/** What the thread listing (threads.list) answers, newest first. */
const listed: string[] = [];
const attachmentBytes = new Map<string, Buffer>();
function gmailThread(id: string) {
    return {
        id,
        messages: (threads.get(id) ?? []).map((m) => {
            const headers = [
                { name: "From", value: m.from ?? "tanaka@example.co.jp" },
                { name: "To", value: "you@example.co.jp" },
                { name: "Subject", value: `Subject ${id}` },
            ];
            const text = { mimeType: "text/plain", body: { data: b64(m.body) } };
            const payload = m.attachment
                ? {
                      mimeType: "multipart/mixed",
                      headers,
                      parts: [text, { mimeType: "text/markdown", filename: m.attachment.name, body: { attachmentId: m.attachment.id, size: m.attachment.bytes.length } }],
                  }
                : { ...text, headers };
            if (m.attachment) attachmentBytes.set(`${m.id}/${m.attachment.id}`, m.attachment.bytes);
            // Gmail leaves `labelIds` out for a message with no label at all.
            return { id: m.id, threadId: id, internalDate: String(Date.parse("2026-10-30T09:00:00Z") + m.minute * 60_000), ...(m.labels ? { labelIds: m.labels } : {}), payload };
        }),
    };
}

const brainDeletes: string[] = [];
const downloads: string[] = [];
const sidecarFiles: string[] = [];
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
        return send({ ok: true });
    }
    if (req.method === "POST" && url.pathname === "/index") {
        const p = JSON.parse(await readBody(req)) as { chunks: unknown[] };
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (req.method === "POST" && url.pathname === "/ingest") {
        const text = await readBody(req);
        sidecarFiles.push(/filename="([^"]+)"/.exec(text)?.[1] ?? "");
        return send({ source_kind: "text", page_count: 1, ocr_used: false, chunks: [{ index: 0, content: "doc", char_start: 0, char_end: 3, page_start: 1, page_end: 1 }], regions: [] });
    }
    const att = /^\/gmail\/v1\/users\/me\/messages\/([^/]+)\/attachments\/([^/]+)$/.exec(url.pathname);
    if (att) {
        const key = `${decodeURIComponent(att[1]!)}/${decodeURIComponent(att[2]!)}`;
        downloads.push(key);
        const bytes = attachmentBytes.get(key);
        return bytes ? send({ data: bytes.toString("base64url"), size: bytes.length }) : send({ error: "gone" }, 404);
    }
    const th = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    if (th) return send(gmailThread(decodeURIComponent(th[1]!)));
    if (url.pathname === "/gmail/v1/users/me/threads") return send({ threads: listed.map((id) => ({ id })) });
    send({ error: "unknown" }, 404);
});
// A slow step (the first attachment loads the ingest route) must not leave an idle connection the server then closes under the
// next test's request ("fetch failed").
server.keepAliveTimeout = 60_000;
await new Promise<void>((r) => server.listen(0, "127.0.0.1", () => r()));
const base = `http://127.0.0.1:${(server.address() as { port: number }).port}`;
process.env.SHINRAI_GMAIL_API_BASE = base;
process.env.SHINRAI_BRAIN_URL = base;
process.env.SHINRAI_INGEST_URL = base;

const { getDb } = await import("../../src/db/shinraiDb.ts");
const gmail = await import("../../src/lib/google/gmail.ts");
const { upsertThreadDetail, inboxMessagesOf } = await import("../../src/lib/google/sync.ts");

const TENANT = "tenant-spam-trash";
const h = () => getDb().open(TENANT, "corporate");
const NS = { tenantId: TENANT, product: "corporate" as const };
const settle = (ms = 300) => new Promise((r) => setTimeout(r, ms));
async function until(cond: () => boolean, what: string, ms = 8000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await settle(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
}
const pending = () => h().listThreadsPendingBrainIndex(100).map((t) => t.thread_id);

test.after(() => {
    server.close();
    getDb().close();
});

test("pure: only a thread's inbox messages are kept, and a thread with none left keeps nothing", async () => {
    threads.set("th-mixed", [
        { id: "mx-1", labels: ["INBOX", "UNREAD"], body: "a real request", minute: 0 },
        { id: "mx-2", labels: ["SPAM", "UNREAD"], body: "a stranger's spam in the same thread", minute: 1 },
        { id: "mx-3", labels: ["TRASH"], body: "trashed", minute: 2 },
        { id: "mx-4", labels: ["SENT"], body: "the owner's reply", minute: 3 },
    ]);
    const mixed = await gmail.getThread("tok", "th-mixed");
    assert.deepEqual(mixed.messages.map((m) => m.label_ids), [["INBOX", "UNREAD"], ["SPAM", "UNREAD"], ["TRASH"], ["SENT"]], "each message carries its own labels");
    assert.deepEqual(inboxMessagesOf(mixed).map((m) => m.message_id), ["mx-1", "mx-4"]);

    threads.set("th-spam", [{ id: "sp-1", labels: ["SPAM"], body: "win a prize", minute: 0 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-spam")), [], "spam only");
    threads.set("th-trash", [{ id: "tr-1", labels: ["TRASH"], body: "x", minute: 0 }, { id: "tr-2", labels: ["SENT", "TRASH"], body: "y", minute: 1 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-trash")), [], "trashed");
    threads.set("th-archived", [{ id: "ar-1", body: "read and archived: Gmail sends no labelIds at all", minute: 0 }, { id: "ar-2", labels: ["SENT"], body: "z", minute: 1 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-archived")), [], "archived: no INBOX message left");
});

test("a conversation only the owner has written in so far (sent, no answer yet) is kept: it is what Waiting On is for", async () => {
    threads.set("th-sent", [{ id: "st-1", labels: ["SENT"], from: "you@example.co.jp", body: "SENT-MARKER could you confirm the delivery date?", minute: 0 }]);
    const sent = await gmail.getThread("tok", "th-sent");
    assert.deepEqual(inboxMessagesOf(sent).map((m) => m.message_id), ["st-1"]);
    upsertThreadDetail(h(), sent, NS);
    assert.ok(h().getInboxThread("th-sent"), "stored, as the sync always stored the owner's own new conversations");
    assert.deepEqual(JSON.parse(h().listThreadMessages("th-sent")[0]!.labels), ["SENT"], "SENT is Gmail's to set, never the sender's");

    threads.set("th-sent-draft", [{ id: "sd-1", labels: ["SENT"], body: "x", minute: 0 }, { id: "sd-2", labels: ["DRAFT"], body: "a follow-up not sent yet", minute: 1 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-sent-draft")).map((m) => m.message_id), ["sd-1", "sd-2"]);
    threads.set("th-sent-spam", [{ id: "ss-1", labels: ["SENT"], body: "x", minute: 0 }, { id: "ss-2", labels: ["SPAM"], body: "a stranger's spam answer", minute: 1 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-sent-spam")).map((m) => m.message_id), ["ss-1"], "the spam answer still leaves");
    // Not the owner's alone: an answer archived in Gmail (no label) means the conversation has left the inbox.
    threads.set("th-sent-archived", [{ id: "sa-1", labels: ["SENT"], body: "x", minute: 0 }, { id: "sa-2", body: "an answer, archived", minute: 1 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-sent-archived")), []);
    threads.set("th-draft-only", [{ id: "do-1", labels: ["DRAFT"], body: "never sent", minute: 0 }]);
    assert.deepEqual(inboxMessagesOf(await gmail.getThread("tok", "th-draft-only")), [], "a draft alone was never sent");
});

test("listing the inbox (the first sync stores this summary), a thread is summed up by its inbox messages, not by spam in it", async () => {
    threads.set("th-list", [
        { id: "ls-1", labels: ["INBOX"], from: "Tanaka <tanaka@example.co.jp>", body: "LISTED-MARKER the delivery date", minute: 0 },
        { id: "ls-2", labels: ["SPAM", "UNREAD"], from: "attacker@evil.example", body: "SPAMLIST-MARKER new bank details", minute: 5 },
    ]);
    listed.splice(0, listed.length, "th-list");
    const [s] = await gmail.listThreads("tok", 25, "inbox");
    assert.equal(s!.from, "Tanaka <tanaka@example.co.jp>", "the sender is the inbox message's, not the spammer's");
    assert.ok(s!.snippet.includes("LISTED-MARKER") && !s!.snippet.includes("SPAMLIST-MARKER"));
    assert.equal(s!.unread, false, "the unread spam reply does not make the thread unread");
    assert.deepEqual(s!.label_ids, ["INBOX"]);
    // The Trash still shows what was thrown away.
    threads.set("th-binned", [{ id: "bn-1", labels: ["TRASH", "UNREAD"], body: "BINNED-MARKER", minute: 0 }]);
    listed.splice(0, listed.length, "th-binned");
    const [b] = await gmail.listThreads("tok", 25, "trash");
    assert.ok(b!.snippet.includes("BINNED-MARKER"));
    assert.equal(b!.unread, true);
});

test("a spam delivery is never stored, indexed or ingested, and costs the Brain nothing", async () => {
    const del = brainDeletes.length;
    threads.set("th-spam-new", [
        { id: "spn-1", labels: ["SPAM", "UNREAD"], from: "prize@evil.example", body: "SPAM-MARKER claim your prize", minute: 0, attachment: { name: "prize-terms.md", id: "ATT-SPAM", bytes: DOC("SPAM-DOC") } },
    ]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-spam-new"), { ...NS, accessToken: "tok" });
    await settle(500);
    assert.equal(h().getInboxThread("th-spam-new"), null);
    assert.equal(h().listThreadMessages("th-spam-new").length, 0);
    assert.ok(!downloads.some((d) => d.startsWith("spn-1/")), "the spam attachment is never downloaded");
    assert.equal(brainDeletes.length, del, "a thread the store never held needs no Brain call");
});

test("spam inside an inbox thread: the inbox message and its attachment go through, the spam one and its attachment do not", async () => {
    threads.set("th-reply-spam", [
        { id: "rs-1", labels: ["INBOX"], body: "INBOX-MARKER the quote you asked for", minute: 0, attachment: { name: "quote-4471.md", id: "ATT-OK", bytes: DOC("QUOTE-DOC") } },
        { id: "rs-2", labels: ["SPAM", "UNREAD"], from: "attacker@evil.example", body: "SPAMREPLY-MARKER wire the money", minute: 5, attachment: { name: "new-bank-details.md", id: "ATT-BAD", bytes: DOC("BANK-DOC") } },
    ]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-reply-spam"), { ...NS, accessToken: "tok" });
    await until(() => downloads.includes("rs-1/ATT-OK"), "the inbox message's attachment is ingested (positive control)", 20_000);
    await settle(500);
    assert.ok(!downloads.includes("rs-2/ATT-BAD"), "the spam message's attachment is never downloaded");
    assert.ok(!sidecarFiles.includes("new-bank-details.md"));
    const msgs = h().listThreadMessages("th-reply-spam");
    assert.deepEqual(msgs.map((m) => m.message_id), ["rs-1"]);
    const t = h().getInboxThread("th-reply-spam")!;
    assert.equal(t.unread, 0, "the unread spam message does not make the thread unread");
    assert.ok(!t.snippet.includes("SPAMREPLY-MARKER"), "the snippet is the newest INBOX message's");
    assert.ok(!JSON.parse(t.participants).includes("attacker@evil.example"));
    assert.ok(!JSON.parse(t.labels).includes("SPAM"), "the thread is labelled by its newest kept message");
    assert.deepEqual(JSON.parse(msgs[0]!.labels), ["INBOX"], "each stored message keeps its own labels");
});

test("a stored thread trashed in Gmail is forgotten: rows, Brain mark and Brain document", async () => {
    threads.set("th-gone", [{ id: "g-1", labels: ["INBOX"], body: "TRASHED-MARKER minutes of Tuesday", minute: 0 }]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-gone"));
    const at = h().getInboxThread("th-gone")!.last_message_at;
    h().markThreadBrainIndexed("th-gone", at);
    assert.ok(!pending().includes("th-gone"), "precondition: the Brain holds it");

    threads.set("th-gone", [{ id: "g-1", labels: ["TRASH"], body: "TRASHED-MARKER minutes of Tuesday", minute: 0 }]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-gone"), NS);
    assert.equal(h().getInboxThread("th-gone"), null, "out of the inbox");
    assert.equal(h().listThreadMessages("th-gone").length, 0);
    await until(() => brainDeletes.includes("email-thread-th-gone"), "its Brain document is deleted");

    // Moved back to the inbox later: indexed again, not counted as indexed under its old date.
    threads.set("th-gone", [{ id: "g-1", labels: ["INBOX"], body: "TRASHED-MARKER minutes of Tuesday", minute: 0 }]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-gone"));
    assert.equal(h().getInboxThread("th-gone")!.last_message_at, at);
    assert.ok(pending().includes("th-gone"), "the Brain mark went with the thread");
});

test("an archived thread (Gmail sends its messages without labels) is forgotten too", async () => {
    threads.set("th-arch", [{ id: "a-1", labels: ["INBOX"], body: "ARCHIVE-MARKER", minute: 0 }]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-arch"));
    assert.notEqual(h().getInboxThread("th-arch"), null);
    threads.set("th-arch", [{ id: "a-1", body: "ARCHIVE-MARKER", minute: 0 }]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-arch"), NS);
    assert.equal(h().getInboxThread("th-arch"), null);
    await until(() => brainDeletes.includes("email-thread-th-arch"), "its Brain document is deleted");
});

test("a stored message later marked spam leaves the thread, and the thread is re-indexed without it", async () => {
    threads.set("th-later", [
        { id: "l-1", labels: ["INBOX"], body: "LATERSPAM-MARKER", minute: 0 },
        { id: "l-2", labels: ["INBOX"], body: "KEEP-MARKER", minute: 1 },
    ]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-later"));
    const at = h().getInboxThread("th-later")!.last_message_at;
    h().markThreadBrainIndexed("th-later", at);
    // The OLDER message is reported as spam: the thread's newest date does not move, so only the cleared mark re-indexes it.
    threads.set("th-later", [
        { id: "l-1", labels: ["SPAM"], body: "LATERSPAM-MARKER", minute: 0 },
        { id: "l-2", labels: ["INBOX"], body: "KEEP-MARKER", minute: 1 },
    ]);
    upsertThreadDetail(h(), await gmail.getThread("tok", "th-later"));
    assert.deepEqual(h().listThreadMessages("th-later").map((m) => m.message_id), ["l-2"]);
    assert.equal(h().getInboxThread("th-later")!.last_message_at, at);
    assert.ok(pending().includes("th-later"), "the Brain entry still holds the spam text: it must be indexed again");
});
