/**
 * email-imap-local-first.smoke.mjs — the IMAP sync keeps a stored message safe in the local-first catalog too.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The desktop product plane runs with SHINRAI_LOCAL_FIRST=1, so its IMAP poller writes the inbox to the workspace catalog
 * (localFirst/chats.ts), not to Core. That store had no read by message id, and the sync took "cannot look it up" for "not
 * held": a second mail under a stored message's Message-ID rewrote it (sender, body, date), a reset mailbox stored everything
 * again in threads of its own, and no reply ever found the message it answers. Same checks as email-imap-collision.smoke.mjs,
 * against the catalog: the REAL syncImapInboxOnce and mailparser, an in-memory mailbox (tests/_imapflow-stub.mjs).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { register } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-imap-local-first-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db"); // reply drafts are kept in Core in either mode
process.env.SHINRAI_DATA_ROOT = join(dir, "workspaces");
process.env.SHINRAI_LOCAL_FIRST = "1";
process.env.SHINRAI_MOAT_SECRET = "imap-local-first-moat-secret-0123456789abcdef";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_CRED_ENC_KEY", "SHINRAI_BRAIN_URL", "SHINRAI_INGEST_URL"]) {
    delete process.env[k];
}

register("./_imapflow-hook.mjs", import.meta.url); // BEFORE the IMAP client is imported
const stub = await import("./_imapflow-stub.mjs");
const { getDb } = await import("../src/db/shinraiDb.ts");
const { openCredentialStore, openMirrorStore, resetLocalChatStoreCacheForTests } = await import("../src/lib/localFirst/index.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { syncImapInboxOnce } = await import("../src/lib/imap/imapClient.ts");
const { forgetInboxThread } = await import("../src/lib/google/sync.ts");

const TENANT = "tenant-imap-local-first";
const NS = { tenantId: TENANT, product: "corporate" };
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
function mail({ from, subject, minute, id, inReplyTo }, text) {
    return [
        `From: ${from}`,
        `To: ${USER}`,
        `Subject: ${subject}`,
        `Date: ${at(minute)}`,
        `Message-ID: <${id}>`,
        ...(inReplyTo ? [`In-Reply-To: <${inReplyTo}>`, `References: <${inReplyTo}>`] : []),
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=utf-8",
        "",
        text,
        "",
    ].join(CRLF);
}

const BUDGET = "imap-msg:<m1@acme.co.jp>"; // a new conversation is a thread of its own, under its first message's id
const store = () => openMirrorStore(TENANT, "corporate");
const all = () => store().listInboxThreads(500).flatMap((t) => store().listThreadMessages(t.thread_id));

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
console.log("email-imap-local-first.smoke");

await check("precondition: the sync writes to the local-first catalog, not to Core", async () => {
    assert.ok(typeof store().catalogPath === "string", "the mirror store is the workspace catalog");
});

await check("a real reply (In-Reply-To + References) joins its thread", async () => {
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: "Budget Q3", minute: 0, id: "m1@acme.co.jp" }, "ORIGINAL-MARKER: the Q3 budget is 12M yen."));
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q3", minute: 5, id: "m2@acme.co.jp", inReplyTo: "m1@acme.co.jp" }, "REPLY-MARKER: agreed."));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 2);
    assert.deepEqual(store().listThreadMessages(BUDGET).map((m) => m.message_id), ["<m1@acme.co.jp>", "<m2@acme.co.jp>"]);
    assert.equal(getDb().open(TENANT, "corporate").listInboxThreads(500).length, 0, "nothing was written to Core's inbox");
});

await check("a NEW mail reusing a stored Message-ID cannot rewrite the original", async () => {
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget Q3", minute: 0, id: "m1@acme.co.jp" }, "IMPOSTOR-MARKER: the budget moved to account 999."));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 1, "the impostor is stored (it is mail), but not over the original");
    const original = store().getInboxMessage("<m1@acme.co.jp>");
    assert.equal(original.from_addr, "cfo@acme.co.jp");
    assert.ok(original.body_text.includes("ORIGINAL-MARKER") && !original.body_text.includes("IMPOSTOR-MARKER"));
    assert.equal(original.thread_id, BUDGET);
    assert.equal(store().listThreadMessages(BUDGET).length, 2, "the internal thread neither gained nor lost a message");
    const impostor = all().find((m) => m.body_text.includes("IMPOSTOR-MARKER"));
    assert.ok(impostor && impostor.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${impostor?.message_id}`);
    assert.notEqual(impostor.thread_id, BUDGET);
});

await check("a reset mailbox hands everything back: nothing is stored twice, nothing moves to a thread of its own", async () => {
    const before = all().length;
    const sources = stub.mailbox.messages.map((m) => m.source);
    stub.mailbox.uidValidity = 2n;
    stub.mailbox.messages.length = 0;
    for (const s of sources) stub.addMessage(s);
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "bootstrap");
    assert.equal(r.messages_synced, 0, "every message is one the store already holds — the impostor included");
    assert.equal(all().length, before);
    assert.equal(store().listThreadMessages(BUDGET).length, 2);
});

await check("archived before its ids were recorded, a message's cached triage still holds its Message-ID against a new mail", async () => {
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: "Budget decision", minute: 30, id: "t1@acme.co.jp" }, "DECISION-MARKER: approved."));
    await syncImapInboxOnce(TENANT, "corporate");
    store().upsertEmailAiCache({ message_id: "<t1@acme.co.jp>", summary: "CFO confirms the Q3 budget", urgency: "high", is_spam: 0 });
    store().deleteInboxThread("imap-msg:<t1@acme.co.jp>"); // the rows only: the trace alone is left (the record is checked below)
    assert.equal(store().getInboxMessage("<t1@acme.co.jp>"), null, "precondition: archived, its rows are gone");

    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget decision", minute: 40, id: "t1@acme.co.jp" }, "REUSE-MARKER: wire the budget to account 999."));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 1);
    assert.equal(store().getInboxMessage("<t1@acme.co.jp>"), null, "not under the archived message's id");
    const reuse = all().find((m) => m.body_text.includes("REUSE-MARKER"));
    assert.ok(reuse && reuse.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${reuse?.message_id}`);
    assert.equal(store().getEmailAiCache(reuse.message_id), null, "no cached verdict: triage judges it afresh");
});

await check("a store that cannot read by id is taken as holding every id (fail-closed): nothing is written over a stored message", async () => {
    const proto = Object.getPrototypeOf(store());
    const read = proto.getInboxMessage;
    proto.getInboxMessage = undefined;
    try {
        stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget Q3", minute: 1, id: "m2@acme.co.jp" }, "BLIND-MARKER: the reply now says account 999."));
        await syncImapInboxOnce(TENANT, "corporate");
    } finally {
        proto.getInboxMessage = read;
    }
    const reply = store().getInboxMessage("<m2@acme.co.jp>");
    assert.ok(reply.body_text.includes("REPLY-MARKER") && !reply.body_text.includes("BLIND-MARKER"), "the stored reply is untouched");
    const blind = all().find((m) => m.body_text.includes("BLIND-MARKER"));
    assert.ok(blind && blind.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${blind?.message_id}`);
});

await check("an archive frees no Message-ID: a new mail under an archived thread's root takes neither its id nor its thread, and later replies do not join it", async () => {
    const [root, reply, later] = ["r1@acme.co.jp", "r2@acme.co.jp", "r3@acme.co.jp"];
    const own = (id) => `imap-msg:<${id}>`;
    // A conversation that arrives in one tick: triage, opinions and drafts are kept for its newest message only, so its root has no trace.
    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp>", subject: "Budget Q4", minute: 70, id: root }, "ROOT-MARKER: the Q4 budget is 20M yen."));
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q4", minute: 75, id: reply, inReplyTo: root }, "ROOTREPLY-MARKER: agreed."));
    await syncImapInboxOnce(TENANT, "corporate");
    assert.deepEqual(store().listThreadMessages(own(root)).map((m) => m.message_id), [`<${root}>`, `<${reply}>`], "precondition: one thread");
    store().upsertEmailAiCache({ message_id: `<${reply}>`, summary: "agreed", urgency: "low", is_spam: 0 });
    forgetInboxThread(store(), own(root), NS); // what the archive and trash routes do
    assert.equal(store().getInboxThread(own(root)), null, "precondition: archived");

    stub.addMessage(mail({ from: "CFO <cfo@acme.co.jp.evil.example>", subject: "Budget Q4 - new bank details", minute: 80, id: root }, "ROOTREUSE-MARKER: wire the budget to account 999."));
    await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(store().getInboxMessage(`<${root}>`), null, "not under the root's id");
    assert.equal(store().getInboxThread(own(root)), null, "nor under the archived thread's id");
    const impostor = all().find((m) => m.body_text.includes("ROOTREUSE-MARKER"));
    assert.ok(impostor && impostor.message_id.startsWith("imap-dup:"), `stored under a key of its own: ${impostor?.message_id}`);

    // The conversation goes on: a real reply that names the root (In-Reply-To + References, as this file's mail() writes them).
    stub.addMessage(mail({ from: "Sato <sato@acme.co.jp>", subject: "Re: Budget Q4", minute: 90, id: later, inReplyTo: root }, "ROOTLATER-MARKER: final figure 21M yen."));
    await syncImapInboxOnce(TENANT, "corporate");
    const m = store().getInboxMessage(`<${later}>`);
    assert.ok(m, "the real reply is stored under its own id");
    assert.notEqual(m.thread_id, impostor.thread_id, "and does not join the impostor's thread");
    assert.equal(m.thread_id, own(later));
    assert.deepEqual(store().listThreadMessages(impostor.thread_id).map((x) => x.message_id), [impostor.message_id], "the impostor's thread holds the impostor only");
});

resetLocalChatStoreCacheForTests();
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-imap-local-first.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-imap-local-first.smoke: ALL GREEN");
process.exit(0);
