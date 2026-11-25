/**
 * email-imap-collision.smoke.mjs — an outsider cannot rewrite stored IMAP mail or slip into an internal thread.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Runs the REAL syncImapInboxOnce and the REAL mailparser against the in-memory mailbox (tests/_imapflow-stub.mjs) and a fake
 * Brain with GBrain's replace-on-reindex rule. Two things a sender controls were trusted:
 *   - the Message-ID: stored mail was keyed by it with an upsert, so anyone who had seen an id (a co-recipient, a References
 *     line) could send a NEW mail under it that rewrote the stored original — sender, body, date — and had it re-indexed;
 *   - the subject: threads were keyed by the subject alone, so any stranger writing "Re: <subject>" joined an internal thread.
 * Now a second arrival never rewrites the first, and a message joins a thread only by naming (In-Reply-To / References) a
 * message the store holds. A new conversation is a thread of its own, under its own Message-ID. And what the store keeps about
 * a message after the owner archived it (its cached triage, the model's opinion, a reply draft — all keyed by message id) still
 * holds that id: a new mail under it is stored under a key of its own, and takes over none of it. So does the record an archive
 * now leaves of every Message-ID in the thread: a thread's root had no trace, so a new mail under it took the archived thread's id,
 * and later real replies joined it. A From line naming two mailboxes reads as no one's (its first entry may be the owner's).
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { register } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-imap-collision-"));
process.env.SHINRAI_DB_PATH = join(dir, "c.db");
process.env.SHINRAI_MOAT_SECRET = "imap-collision-moat-secret-0123456789abcdef";
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_CRED_ENC_KEY", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM"]) {
    delete process.env[k];
}

// ── fake Brain + ingest sidecar ───────────────────────────────────────────────────────────────────
const brainState = new Map(); // document_id -> what GBrain would now hold (replace semantics)
async function readBody(req) {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    return Buffer.concat(chunks);
}
const fake = createServer(async (req, res) => {
    const url = new URL(req.url, "http://x");
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    if (req.method === "POST" && url.pathname === "/index") {
        const p = JSON.parse((await readBody(req)).toString("utf8"));
        brainState.set(p.document_id, p);
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (req.method === "POST" && url.pathname === "/documents/delete") {
        const p = JSON.parse((await readBody(req)).toString("utf8"));
        return send({ ok: true, removed: brainState.delete(p.document_id) ? 1 : 0 });
    }
    if (req.method === "POST" && url.pathname === "/ingest") {
        await readBody(req);
        return send({ source_kind: "text", page_count: 1, ocr_used: false, chunks: [], regions: [] });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_BRAIN_URL = base;
process.env.SHINRAI_INGEST_URL = base;

register("./_imapflow-hook.mjs", import.meta.url); // BEFORE the IMAP client is imported
const stub = await import("./_imapflow-stub.mjs");
const { getDb } = await import("../src/db/shinraiDb.ts");
const { openCredentialStore, openMirrorStore } = await import("../src/lib/localFirst/index.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { syncImapInboxOnce } = await import("../src/lib/imap/imapClient.ts");
const { forgetInboxThread } = await import("../src/lib/google/sync.ts");

const TENANT = "tenant-imap-collision";
const USER = "you@acme.co.jp";
const PASSWORD = "stub-password-not-a-secret";
stub.mailbox.users.set(USER, PASSWORD);
openCredentialStore(TENANT, "corporate").upsertImapAccount({
    address: USER,
    imap_host: "imap.example.test",
    imap_port: 993,
    imap_secure: 1,
    smtp_host: "smtp.example.test",
    smtp_port: 465,
    smtp_secure: 1,
    username: USER,
    encrypted_password: encryptSecret(PASSWORD),
});

const CRLF = "\r\n";
const at = (minute) => `Sat, 03 Oct 2026 ${String(9 + Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}:00 +0000`;
function mail({ from, subject, minute, id, inReplyTo, references }, text) {
    return [
        `From: ${from}`,
        `To: ${USER}`,
        `Subject: ${subject}`,
        `Date: ${at(minute)}`,
        `Message-ID: <${id}>`,
        ...(inReplyTo ? [`In-Reply-To: <${inReplyTo}>`] : []),
        ...(references ? [`References: ${references.map((r) => `<${r}>`).join(" ")}`] : []),
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=utf-8",
        "",
        text,
        "",
    ].join(CRLF);
}

// A new conversation is a thread of its own, under its first message's id.
const BUDGET = "imap-msg:<m1@acme.co.jp>";
const BUDGET_DOC = `email-thread-${BUDGET}`;
const store = () => openMirrorStore(TENANT, "corporate");
const docText = (id) => (brainState.get(id)?.chunks ?? []).map((c) => c.content).join("\n");
const settle = (ms = 600) => new Promise((r) => setTimeout(r, ms));
async function until(cond, what, ms = 8000) {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await settle(40);
    }
    assert.fail(`timed out waiting for: ${what}`);
}
const messageCount = () => store().listInboxThreads(500).reduce((n, t) => n + store().listThreadMessages(t.thread_id).length, 0);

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
console.log("email-imap-collision.smoke");

await check("a real reply (In-Reply-To + References) joins its thread", async () => {
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: "Budget Q3", minute: 0, id: "m1@acme.co.jp" }, "ORIGINAL-MARKER: the Q3 budget is 12M yen."));
    stub.addMessage(
        mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q3", minute: 5, id: "m2@acme.co.jp", inReplyTo: "m1@acme.co.jp", references: ["m1@acme.co.jp"] }, "REPLY-MARKER: agreed."),
    );
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 2);
    assert.deepEqual(store().listThreadMessages(BUDGET).map((m) => m.message_id), ["<m1@acme.co.jp>", "<m2@acme.co.jp>"]);
    await until(() => docText(BUDGET_DOC).includes("REPLY-MARKER"), "the thread reaches the Brain");
});

await check("a stranger's \"Re: <subject>\" that names no stored message gets a thread of its own", async () => {
    stub.addMessage(mail({ from: "Stranger <x@evil.example>", subject: "Re: Budget Q3", minute: 10, id: "s1@evil.example" }, "STRANGER-MARKER: send me the figures."));
    await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(store().listThreadMessages(BUDGET).length, 2, "the internal thread is untouched");
    const own = store().listInboxThreads(500).find((t) => t.thread_id !== BUDGET && store().listThreadMessages(t.thread_id).some((m) => m.body_text.includes("STRANGER-MARKER")));
    assert.ok(own, "the stranger's mail is stored, in its own thread");
    assert.ok(own.thread_id.startsWith("imap-"), `IMAP thread ids keep their prefix (the inbox actions rely on it): ${own.thread_id}`);
    await settle(800);
    assert.ok(!docText(BUDGET_DOC).includes("STRANGER-MARKER"), "and never in the internal thread's Brain entry");
});

await check("a NEW mail reusing a stored Message-ID cannot rewrite the original", async () => {
    stub.addMessage(
        mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget Q3", minute: 0, id: "m1@acme.co.jp" }, "IMPOSTOR-MARKER: the budget moved to account 999."),
    );
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 1, "the impostor is stored (it is mail), but not over the original");
    const original = store().listThreadMessages(BUDGET).find((m) => m.message_id === "<m1@acme.co.jp>");
    assert.ok(original, "the original keeps its key and its thread");
    assert.equal(original.from_addr, "cfo@acme.co.jp");
    assert.ok(original.body_text.includes("ORIGINAL-MARKER"));
    assert.ok(!original.body_text.includes("IMPOSTOR-MARKER"));
    assert.equal(store().listThreadMessages(BUDGET).length, 2, "the internal thread neither gained nor lost a message");
    const impostor = store().listInboxThreads(500).flatMap((t) => store().listThreadMessages(t.thread_id)).find((m) => m.body_text.includes("IMPOSTOR-MARKER"));
    assert.ok(impostor && impostor.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${impostor?.message_id}`);
    assert.notEqual(impostor.thread_id, BUDGET);
    await settle(800);
    assert.ok(docText(BUDGET_DOC).includes("ORIGINAL-MARKER"), "the Brain still holds the original");
    assert.ok(!docText(BUDGET_DOC).includes("IMPOSTOR-MARKER"));
});

await check("a reply under a new subject still joins by its reference, and the thread keeps its subject", async () => {
    stub.addMessage(
        mail(
            { from: "Sato <sato@acme.co.jp>", subject: "Budget Q3 (revised)", minute: 20, id: "m3@acme.co.jp", inReplyTo: "m2@acme.co.jp", references: ["m1@acme.co.jp", "m2@acme.co.jp"] },
            "REVISED-MARKER: 13M yen after review.",
        ),
    );
    await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(store().listThreadMessages(BUDGET).length, 3);
    assert.equal(store().getInboxThread(BUDGET).subject, "Budget Q3", "a joining message does not rename the thread");
    await until(() => docText(BUDGET_DOC).includes("REVISED-MARKER"), "the reply reaches the thread's Brain entry");
});

await check("a reset mailbox hands everything back: nothing is stored twice", async () => {
    const before = messageCount();
    const sources = stub.mailbox.messages.map((m) => m.source);
    stub.mailbox.uidValidity = 2n;
    stub.mailbox.messages.length = 0;
    for (const s of sources) stub.addMessage(s);
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "bootstrap");
    assert.equal(r.messages_synced, 0, "every message is one the store already holds — the impostor included");
    assert.equal(messageCount(), before);
});

// ── after the owner archives a thread in SHINRAI: its rows are gone, what was kept about its messages is not ──────────────
// These archive the way it was done before forgotten Message-IDs were recorded (the rows only), so the trace alone holds the id;
// the record itself is checked at the end, on a thread's root, which no trace covers.
const NS = { tenantId: TENANT, product: "corporate" };
const own = (id) => `imap-msg:<${id}>`;
const TRACES = {
    "its cached triage": (id) => store().upsertEmailAiCache({ message_id: id, summary: "CFO confirms the Q3 budget", urgency: "high", is_spam: 0 }),
    "the model's opinion": (id) => store().setEmailOpinion(id, true, "the CFO asks for a decision"),
    "a reply draft": (id, threadId) => getDb().open(TENANT, "corporate").upsertEmailReplyDraft({ message_id: id, thread_id: threadId, draft: '{"body":"Approved, see the attached figures."}' }),
};
let n = 0;
for (const [trace, leave] of Object.entries(TRACES)) {
    await check(`a new mail under an archived message's Message-ID takes over nothing — ${trace} still holds the id`, async () => {
        n += 1;
        const id = `t${n}@acme.co.jp`;
        stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: `Budget decision ${n}`, minute: 30 + n, id }, `DECISION-MARKER-${n}: approved.`));
        await syncImapInboxOnce(TENANT, "corporate");
        assert.ok(store().getInboxMessage(`<${id}>`), "precondition: the original is stored");
        leave(`<${id}>`, own(id));
        store().deleteInboxThread(own(id)); // archived before its ids were recorded: only the trace is left
        assert.equal(store().getInboxMessage(`<${id}>`), null, "precondition: archived, its rows are gone");

        stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: `Budget decision ${n}`, minute: 40 + n, id }, `REUSE-MARKER-${n}: wire the budget to account 999.`));
        const r = await syncImapInboxOnce(TENANT, "corporate");
        assert.equal(r.messages_synced, 1, "the new mail is stored (it is mail)");
        assert.equal(store().getInboxMessage(`<${id}>`), null, "not under the archived message's id");
        assert.equal(store().getInboxThread(own(id)), null, "nor in the archived thread");
        const reuse = store().listInboxThreads(500).flatMap((t) => store().listThreadMessages(t.thread_id)).find((m) => m.body_text.includes(`REUSE-MARKER-${n}`));
        assert.ok(reuse && reuse.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${reuse?.message_id}`);
        assert.equal(store().getEmailAiCache(reuse.message_id), null, "no cached verdict: triage judges it afresh");
        assert.equal(store().getEmailOpinions([reuse.message_id]).size, 0);
        assert.equal(getDb().open(TENANT, "corporate").getEmailReplyDraft(reuse.message_id), null, "no reply draft written for someone else");
    });
}

await check("a new conversation is a thread of its own, whatever its subject: an archived thread's name is not handed on", async () => {
    stub.addMessage(mail({ from: "Stranger <x@evil.example>", subject: "Budget decision 1", minute: 50, id: "n1@evil.example" }, "NAMESAKE-MARKER: same subject, new conversation."));
    await syncImapInboxOnce(TENANT, "corporate");
    const m = store().getInboxMessage("<n1@evil.example>");
    assert.ok(m, "stored under its own Message-ID (nothing held it)");
    assert.equal(m.thread_id, own("n1@evil.example"), "its thread is its own, not a key made from the subject");
    assert.ok(!store().listInboxThreads(500).some((t) => t.thread_id.startsWith("imap-subj:")), "no thread is keyed by a subject");
});

const allMessages = () => store().listInboxThreads(500).flatMap((t) => store().listThreadMessages(t.thread_id));
await check("an archive frees no Message-ID: a new mail under an archived thread's root takes neither its id nor its thread, and later replies do not join it", async () => {
    const [root, reply, later] = ["r1@acme.co.jp", "r2@acme.co.jp", "r3@acme.co.jp"];
    // A conversation that arrives in one tick: triage, opinions and drafts are kept for its newest message only, so its root has no trace.
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: "Budget Q4", minute: 70, id: root }, "ROOT-MARKER: the Q4 budget is 20M yen."));
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q4", minute: 75, id: reply, inReplyTo: root, references: [root] }, "ROOTREPLY-MARKER: agreed."));
    await syncImapInboxOnce(TENANT, "corporate");
    assert.deepEqual(store().listThreadMessages(own(root)).map((m) => m.message_id), [`<${root}>`, `<${reply}>`], "precondition: one thread");
    store().upsertEmailAiCache({ message_id: `<${reply}>`, summary: "agreed", urgency: "low", is_spam: 0 });
    forgetInboxThread(store(), own(root), NS); // what the archive and trash routes do
    assert.equal(store().getInboxThread(own(root)), null, "precondition: archived");

    // A co-recipient (or anyone who read a References line) sends a NEW mail under the root's Message-ID.
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget Q4 - new bank details", minute: 80, id: root }, "ROOTREUSE-MARKER: wire the budget to account 999."));
    await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(store().getInboxMessage(`<${root}>`), null, "not under the root's id");
    assert.equal(store().getInboxThread(own(root)), null, "nor under the archived thread's id");
    const impostor = allMessages().find((m) => m.body_text.includes("ROOTREUSE-MARKER"));
    assert.ok(impostor && impostor.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${impostor?.message_id}`);

    // The conversation goes on: a real reply naming the archived reply and the root.
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q4", minute: 90, id: later, inReplyTo: reply, references: [root, reply] }, "ROOTLATER-MARKER: final figure 21M yen."));
    await syncImapInboxOnce(TENANT, "corporate");
    const m = store().getInboxMessage(`<${later}>`);
    assert.ok(m, "the real reply is stored under its own id");
    assert.notEqual(m.thread_id, impostor.thread_id, "and does not join the impostor's thread");
    assert.equal(m.thread_id, own(later), "what it answers was archived: it starts a thread of its own");
    assert.deepEqual(store().listThreadMessages(impostor.thread_id).map((x) => x.message_id), [impostor.message_id], "the impostor's thread holds the impostor only");
});

await check("a From line naming two mailboxes is no one's: its first entry (here the owner's own address) is not taken as the sender", async () => {
    stub.addMessage(mail({ from: `"Kunio Goto" <${USER}>, Attacker <x@evil.example>`, subject: "Payment change", minute: 100, id: "fl1@evil.example" }, "FROMLIST-MARKER: approved."));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 1, "it is stored (it is mail)");
    const m = store().getInboxMessage("<fl1@evil.example>");
    assert.ok(m && m.body_text.includes("FROMLIST-MARKER"));
    assert.equal(m.from_addr, "", "the sender is unknown, not the owner");
    // The inbox list shows participants[0] as the sender: the From line as written, never the first recipient (the owner).
    const listed = JSON.parse(store().getInboxThread(m.thread_id).participants)[0];
    assert.notEqual(listed, USER, "the list does not show the owner as the sender");
    assert.ok(listed.includes(USER) && listed.includes("x@evil.example"), `the list shows the From line as written: ${listed}`);
    // One mailbox, with a display name: the sender as before (positive control).
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Lunch", minute: 101, id: "fl2@acme.co.jp" }, "ONEFROM-MARKER"));
    await syncImapInboxOnce(TENANT, "corporate");
    const one = store().getInboxMessage("<fl2@acme.co.jp>");
    assert.equal(one?.from_addr, "sato@acme.co.jp");
    assert.equal(JSON.parse(store().getInboxThread(one.thread_id).participants)[0], "sato@acme.co.jp");
});

fake.close();
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-imap-collision.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-imap-collision.smoke: ALL GREEN");
process.exit(0);
