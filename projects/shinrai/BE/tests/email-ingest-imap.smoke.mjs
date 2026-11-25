/**
 * email-ingest-imap.smoke.mjs — the IMAP sync loop feeds the Brain correctly (real loop, stubbed mailbox).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Runs the REAL syncImapInboxOnce and the REAL mailparser against an in-memory mailbox that stands in for the
 * `imapflow` package (tests/_imapflow-stub.mjs, wired in by a resolve hook). The Brain is a fake that behaves like
 * GBrain where it matters: indexing a document id REPLACES everything held under it, and an id over 256 code
 * points or with a control character is refused (shinrai_gbrain/guards.py).
 *
 * What this is for: the IMAP lane had no test at all. Three things only a real loop can show:
 *   - a thread index must hold EVERY message of the thread, not just the one synced last (a re-index replaces);
 *   - "everything after my cursor" returns the newest message again when there is no new mail (RFC 3501: `n:*`
 *     always matches the highest UID), so an unguarded loop re-processes it on every tick;
 *   - a thread id derived from a Message-ID (the sender's to write) can be longer than the Brain accepts, or hold a control
 *     character.
 *
 * NOT covered: the IMAP wire protocol (TLS, STARTTLS, LOGIN) — that is imapflow's, stubbed here.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { register } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-email-imap-"));
process.env.SHINRAI_DB_PATH = join(dir, "imap.db"); // blobs live beside the DB, so this isolates them too
process.env.SHINRAI_MOAT_SECRET = "imap-smoke-moat-secret-0123456789abcdef"; // >= 32 chars: derives the credential key
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_CRED_ENC_KEY", "SHINRAI_INGEST_CONTEXTUAL_PREFIX", "SHINRAI_INGEST_IDENTITY_LLM"]) {
    delete process.env[k];
}

// ── fake Brain + ingest sidecar (one loopback server) ─────────────────────────────────────────────
const brainState = new Map(); // document_id -> the payload GBrain would now hold (replace semantics)
const brainAttempts = []; // every POST /index: { document_id, status }
const sidecarCalls = [];
const hasControlChars = (s) => /[\u0000-\u001f\u007f-\u009f]/.test(s);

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
        // shinrai_gbrain/guards.py require_doc_id
        const bad = typeof p.document_id !== "string" || !p.document_id.trim() || Array.from(p.document_id).length > 256 || hasControlChars(p.document_id);
        brainAttempts.push({ document_id: p.document_id, status: bad ? 422 : 200 });
        if (bad) return send({ detail: "document_id is invalid" }, 422);
        brainState.set(p.document_id, p); // replace_document: the old rows vanish, the new set lands
        return send({ ok: true, chunks_indexed: p.chunks.length });
    }
    if (req.method === "POST" && url.pathname === "/ingest") {
        const text = (await readBody(req)).toString("utf8");
        const filename = /filename="([^"]+)"/.exec(text)?.[1] ?? "";
        const start = text.indexOf("\r\n\r\n", text.indexOf('name="file"')) + 4;
        const fileText = text.slice(start, text.indexOf("\r\n--", start));
        sidecarCalls.push({ filename, text: fileText });
        return send({
            source_kind: "text",
            page_count: 1,
            ocr_used: false,
            chunks: [{ index: 0, content: fileText.slice(0, 1500), char_start: 0, char_end: fileText.length, page_start: 1, page_end: 1 }],
            regions: [],
        });
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fake.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${fake.address().port}`;
process.env.SHINRAI_BRAIN_URL = base;
process.env.SHINRAI_INGEST_URL = base;

// ── the stubbed mailbox, then the real code ───────────────────────────────────────────────────────
register("./_imapflow-hook.mjs", import.meta.url); // BEFORE the IMAP client is imported
const stub = await import("./_imapflow-stub.mjs");
const { getDb } = await import("../src/db/shinraiDb.ts");
const { openCredentialStore, openMirrorStore } = await import("../src/lib/localFirst/index.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { syncImapInboxOnce } = await import("../src/lib/imap/imapClient.ts");

const TENANT = "tenant-imap";
const USER = "you@example.co.jp";
const PASSWORD = "stub-password-not-a-secret";
stub.mailbox.users.set(USER, PASSWORD);
function connectAccount(product) {
    openCredentialStore(TENANT, product).upsertImapAccount({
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
}
connectAccount("corporate");

// ── RFC 822 fixtures ─────────────────────────────────────────────────────────────────────────────
const CRLF = "\r\n";
const wrap64 = (buf) => buf.toString("base64").match(/.{1,76}/g).join(CRLF);
const at = (minute) => `Sat, 03 Oct 2026 ${String(9 + Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}:00 +0000`;
const head = ({ from, subject, minute, id, inReplyTo }) => [
    `From: ${from}`,
    `To: ${USER}`,
    `Subject: ${subject}`,
    `Date: ${at(minute)}`,
    `Message-ID: <${id}@example.com>`,
    // A reply names the message it answers: that, not its subject, threads it (imapClient.ts referencedMessageIds).
    ...(inReplyTo ? [`In-Reply-To: <${inReplyTo}@example.com>`, `References: <${inReplyTo}@example.com>`] : []),
    "MIME-Version: 1.0",
];
const plain = (o, text) => [...head(o), "Content-Type: text/plain; charset=utf-8", "", text, ""].join(CRLF);
const htmlOnly = (o, html) => [...head(o), "Content-Type: text/html; charset=utf-8", "", html, ""].join(CRLF);
/** HTML body with an inline logo (multipart/related) plus a document attachment, inside multipart/mixed. */
function htmlWithLogoAndDoc(o, html, logo, doc) {
    const outer = `OUT-${o.id}`;
    const inner = `IN-${o.id}`;
    return [
        ...head(o),
        `Content-Type: multipart/mixed; boundary="${outer}"`,
        "",
        `--${outer}`,
        `Content-Type: multipart/related; boundary="${inner}"`,
        "",
        `--${inner}`,
        "Content-Type: text/html; charset=utf-8",
        "",
        html,
        "",
        `--${inner}`,
        'Content-Type: image/png; name="logo.png"',
        'Content-Disposition: inline; filename="logo.png"',
        "Content-ID: <logo@example.com>",
        "Content-Transfer-Encoding: base64",
        "",
        wrap64(logo),
        "",
        `--${inner}--`,
        "",
        `--${outer}`,
        `Content-Type: text/markdown; name="${doc.name}"`,
        `Content-Disposition: attachment; filename="${doc.name}"`,
        "Content-Transfer-Encoding: base64",
        "",
        wrap64(doc.bytes),
        "",
        `--${outer}--`,
        "",
    ].join(CRLF);
}

const filler = "Filler paragraph so the document clears the minimum attachment size. ".repeat(30);
const DOC = { name: "quasar9-warranty-terms.md", bytes: Buffer.from(`# Warranty\n\nIMAP-DOC-MARKER: 18 month warranty.\n\n${filler}`, "utf8") };
const LOGO = Buffer.alloc(40_000, 1); // above the image-size gate: only the inline/related rule can skip it

// A new conversation is a thread of its own, under its first message's id; a reply joins it by naming a message in it.
const threadOf = (id) => `imap-msg:<${id}@example.com>`;
const QUASAR = threadOf("m1");
const QUASAR_DOC = `email-thread-${QUASAR}`;
const LUNCH_DOC = `email-thread-${threadOf("m3")}`;

// ── helpers ──────────────────────────────────────────────────────────────────────────────────────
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
const attempts = (id) => brainAttempts.filter((a) => a.document_id === id).length;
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

// ── the checks ───────────────────────────────────────────────────────────────────────────────────
await check("bootstrap: three messages become two threads, and the thread index holds BOTH messages of the thread", async () => {
    stub.addMessage(
        htmlWithLogoAndDoc(
            { from: "Tanaka <tanaka@example.co.jp>", subject: "Quasar-9 warranty terms", minute: 0, id: "m1" },
            '<html><body><p>Please see the warranty terms. ORIGINAL-MARKER: unit price 4,250 yen.</p><img src="cid:logo@example.com"></body></html>',
            LOGO,
            DOC,
        ),
    );
    stub.addMessage(plain({ from: "Sato <sato@example.co.jp>", subject: "Re: Quasar-9 warranty terms", minute: 5, id: "m2", inReplyTo: "m1" }, "REPLY-MARKER: confirmed, renewal on 15 November."));
    stub.addMessage(plain({ from: "Ito <ito@example.co.jp>", subject: "Lunch on Friday", minute: 10, id: "m3" }, "LUNCH-MARKER: noon on Friday?"));

    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "bootstrap");
    assert.equal(r.messages_synced, 3);
    assert.equal(store().listInboxThreads().length, 2, "threading by reference: m2 answers m1, so they are one thread");
    assert.equal(store().listThreadMessages(QUASAR).length, 2);

    await until(() => brainState.has(QUASAR_DOC) && brainState.has(LUNCH_DOC), "both threads reach the Brain");
    await settle(800); // let any slower index call land, so a late overwrite cannot hide
    const text = docText(QUASAR_DOC);
    const evidence = `\n  stored bodies: ${JSON.stringify(store().listThreadMessages(QUASAR).map((m) => m.body_text.slice(0, 90)))}\n  brain holds:   ${JSON.stringify(text.slice(0, 400))}`;
    assert.ok(text.includes("ORIGINAL-MARKER"), `the original message must still be in the Brain after the reply is indexed${evidence}`);
    assert.ok(text.includes("REPLY-MARKER"), `the reply must be in the Brain${evidence}`);
    for (const c of brainState.get(QUASAR_DOC).chunks) {
        assert.ok(c.content.startsWith(`[Email thread_id: ${QUASAR} | Subject: Quasar-9 warranty terms]\n`), `unstamped chunk: ${c.content.slice(0, 90)}`);
    }
    assert.equal(brainState.get(QUASAR_DOC).title, "Quasar-9 warranty terms", "the title is the subject without the Re: prefix");
});

await check("bootstrap: the document attachment is ingested once; the inline logo (a related part) is skipped", async () => {
    await until(() => sidecarCalls.length >= 1, "the attachment reaches the sidecar");
    await settle(500);
    assert.deepEqual(sidecarCalls.map((c) => c.filename), [DOC.name], "exactly one document, and not logo.png");
    assert.ok(sidecarCalls[0].text.includes("IMAP-DOC-MARKER"), "the real attachment bytes must reach the parser");
    // The Assistant is told who sent an attachment when it retrieves it: the file row names the sender, never an unknown one.
    const filed = store().listFiles().find((f) => f.name === DOC.name);
    assert.ok(filed, "the attachment is a file");
    assert.equal(JSON.parse(filed.meta || "{}").origin_from, "tanaka@example.co.jp", `origin: ${filed.meta}`);
});

await check("the cursor is stored, and the next tick asks only for what is after it", async () => {
    const state = JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state);
    assert.equal(state.last_uid, 3);
    assert.equal(state.uid_validity, 1);
});

await check("delta with no new mail: the newest message the server hands back again is not re-processed or re-indexed", async () => {
    stub.mailbox.log.length = 0;
    const before = brainAttempts.length;
    const sc = sidecarCalls.length;
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "delta");
    assert.ok(stub.mailbox.log.includes("fetch uid 4:*"), `expected a UID FETCH after the cursor, saw: ${stub.mailbox.log.join(" | ")}`);
    assert.equal(r.messages_synced, 0, "nothing is new; the server's `4:*` returning UID 3 again must not count");
    await settle(800);
    assert.equal(brainAttempts.length, before, "no Brain index call may happen on a tick with no new mail");
    assert.equal(sidecarCalls.length, sc);
});

await check("delta with a new reply: the thread index now holds all three messages, and the other thread is left alone", async () => {
    stub.addMessage(plain({ from: "Sato <sato@example.co.jp>", subject: "Re: Re: Quasar-9 warranty terms", minute: 20, id: "m4", inReplyTo: "m2" }, "SECOND-REPLY-MARKER: legal signed it."));
    const lunchBefore = attempts(LUNCH_DOC);
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "delta");
    assert.equal(r.messages_synced, 1);
    await until(() => docText(QUASAR_DOC).includes("SECOND-REPLY-MARKER"), "the new reply reaches the Brain");
    await settle(500);
    const text = docText(QUASAR_DOC);
    for (const marker of ["ORIGINAL-MARKER", "REPLY-MARKER", "SECOND-REPLY-MARKER"]) {
        assert.ok(text.includes(marker), `${marker} must survive in the thread's Brain entry`);
    }
    assert.equal(attempts(LUNCH_DOC), lunchBefore, "a thread with no new message must not be re-indexed");
});

await check("a very long Message-ID cannot make a thread unindexable (the Brain refuses ids over 256 characters)", async () => {
    const subject = `Annual maintenance schedule ${"for the northern warehouse ".repeat(12)}`.trim();
    assert.ok(subject.length > 300);
    stub.addMessage(plain({ from: "Ops <ops@example.co.jp>", subject, minute: 30, id: `m5-${"x".repeat(300)}` }, "LONGSUBJECT-MARKER: inspection in March."));
    await syncImapInboxOnce(TENANT, "corporate");
    const long = store().listInboxThreads().find((t) => t.subject.startsWith("Annual maintenance"));
    assert.ok(long && long.thread_id.length > 256, `precondition: a thread id over the Brain's limit, got ${long?.thread_id.length}`);
    await until(() => [...brainState.values()].some((p) => p.chunks.some((c) => c.content.includes("LONGSUBJECT-MARKER"))), "the long-id thread reaches the Brain");
    assert.equal(brainAttempts.filter((a) => a.status === 422).length, 0, "no index call may be refused by the Brain's document-id guard");
});

await check("a control character in the Message-ID cannot make a thread unindexable either", async () => {
    stub.addMessage(plain({ from: "Ops <ops@example.co.jp>", subject: "Tabbed\tsubject\u0007bell", minute: 35, id: "m6\tid\u0007bell" }, "CONTROLCHAR-MARKER: see attached."));
    await syncImapInboxOnce(TENANT, "corporate");
    // Precondition: the parser really did hand us a thread id with a control character in it. If it ever
    // sanitises them away, this check would pass for the wrong reason, so it must say so.
    const odd = store().listInboxThreads().find((t) => t.subject.includes("Tabbed"));
    assert.ok(odd, "the message was not synced");
    assert.ok(/[\u0000-\u001f\u007f-\u009f]/.test(odd.thread_id), `precondition: expected a control character in the thread id, got ${JSON.stringify(odd.thread_id)}`);
    await until(() => [...brainState.values()].some((p) => p.chunks.some((c) => c.content.includes("CONTROLCHAR-MARKER"))), "the thread reaches the Brain");
    assert.equal(brainAttempts.filter((a) => a.status === 422).length, 0);
});

await check("html-only mail: the Brain gets the text, never the markup", async () => {
    stub.addMessage(
        htmlOnly(
            { from: "Air <air@example.com>", subject: "Your itinerary", minute: 40, id: "m7" },
            '<html><head><style>body{font-family:Arial}</style></head><body><div class="x"><p>HTML-MARKER: flight <b>NH 205</b> at 09:40.</p></div></body></html>',
        ),
    );
    await syncImapInboxOnce(TENANT, "corporate");
    await until(() => docText(`email-thread-${threadOf("m7")}`).includes("HTML-MARKER"), "the thread reaches the Brain");
    const text = docText(`email-thread-${threadOf("m7")}`);
    assert.ok(text.includes("flight NH 205 at 09:40"));
    for (const markup of ["<style", "<div", "<b>", "font-family"]) assert.ok(!text.includes(markup), `markup leaked into the Brain: ${markup}`);
});

await check("a burst larger than the per-tick cap (40) is drained over two ticks, and no message is skipped", async () => {
    const before = openCredentialStore(TENANT, "corporate").getImapAccount().sync_state;
    const firstUid = JSON.parse(before).last_uid + 1;
    for (let i = 1; i <= 45; i++) {
        stub.addMessage(plain({ from: "Bulk <bulk@example.co.jp>", subject: `Bulk ${String(i).padStart(2, "0")}`, minute: 100 + i, id: `bulk${i}` }, `BULK-${i}`));
    }
    const r1 = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r1.messages_synced, 40, "one tick takes at most MAX_FETCH (40) messages");
    assert.equal(JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state).last_uid, firstUid + 39,
        "the cursor stops at the last message actually processed, not at one it stopped in front of");
    const r2 = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r2.messages_synced, 5, "the next tick picks up exactly the remainder");
    const bulk = store().listInboxThreads(500).filter((t) => t.subject.startsWith("Bulk "));
    assert.equal(bulk.length, 45, "every message must have been stored: none skipped, none duplicated");
});

await check("UIDVALIDITY change (a reset mailbox): a full resync, no error, and the cursor follows the new numbering", async () => {
    stub.mailbox.uidValidity = 2n;
    stub.mailbox.messages.length = 0;
    stub.addMessage(plain({ from: "New <new@example.co.jp>", subject: "Fresh start", minute: 50, id: "m8" }, "FRESH-MARKER: the mailbox was migrated."));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.mode, "bootstrap");
    assert.equal(r.messages_synced, 1);
    const state = JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state);
    assert.equal(state.uid_validity, 2);
    assert.equal(state.last_uid, 1);
    await until(() => docText(`email-thread-${threadOf("m8")}`).includes("FRESH-MARKER"), "the new thread reaches the Brain");
});

await check("auth failure: the sync fails loudly and leaves the cursor and the inbox untouched", async () => {
    const threads = store().listInboxThreads().length;
    const stateBefore = openCredentialStore(TENANT, "corporate").getImapAccount().sync_state;
    stub.mailbox.users.set(USER, "the-password-was-changed");
    await assert.rejects(() => syncImapInboxOnce(TENANT, "corporate"), /Invalid credentials/);
    stub.mailbox.users.set(USER, PASSWORD);
    assert.equal(store().listInboxThreads().length, threads);
    assert.equal(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state, stateBefore);
});

await check("kill switch: SHINRAI_EMAIL_INGEST=0 stops indexing from the IMAP loop, and lifting it resumes for new mail", async () => {
    await settle(800); // let any fire-and-forget index call from an earlier check land, so it cannot be blamed on the switch
    process.env.SHINRAI_EMAIL_INGEST = "0";
    const marker = brainAttempts.length;
    try {
        stub.addMessage(plain({ from: "X <x@example.co.jp>", subject: "While switched off", minute: 55, id: "m9" }, "OFF-MARKER: indexed while the switch was on?"));
        await syncImapInboxOnce(TENANT, "corporate");
        await settle(800);
        assert.equal(brainAttempts.length, marker, "nothing may be indexed while the switch is off");
        assert.ok(store().listInboxThreads().some((t) => t.thread_id === threadOf("m9")), "sync itself must still run");
    } finally {
        delete process.env.SHINRAI_EMAIL_INGEST;
    }
    stub.addMessage(plain({ from: "X <x@example.co.jp>", subject: "After it is lifted", minute: 58, id: "m10" }, "ON-MARKER: indexed again."));
    await syncImapInboxOnce(TENANT, "corporate");
    await until(() => docText(`email-thread-${threadOf("m10")}`).includes("ON-MARKER"), "new mail is indexed once the switch is lifted");
});

await check("one unreadable message is skipped; the mail after it is still synced and the cursor passes it", async () => {
    const before = JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state).last_uid;
    stub.addMessage(plain({ from: "A <a@example.co.jp>", subject: "Before the bad one", minute: 60, id: "p1" }, "BEFORE-MARKER"));
    const badUid = stub.addPoison();
    stub.addMessage(plain({ from: "B <b@example.co.jp>", subject: "After the bad one", minute: 61, id: "p2" }, "AFTER-MARKER"));
    const r = await syncImapInboxOnce(TENANT, "corporate");
    assert.equal(r.messages_synced, 2, "the two readable messages are stored");
    assert.ok(store().listInboxThreads().some((t) => t.thread_id === threadOf("p2")));
    const last = JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state).last_uid;
    assert.equal(last, before + 3);
    assert.ok(last > badUid, "the cursor is past the unreadable message, so it is not fetched forever");
    await settle(800); // its fire-and-forget Brain index must not land inside the next check's window
});

await check("scope: an Education mailbox is synced into the inbox but never indexed", async () => {
    connectAccount("education");
    const idx = brainAttempts.length;
    const sc = sidecarCalls.length;
    stub.mailbox.messages.length = 0;
    stub.mailbox.uidValidity = 3n;
    stub.addMessage(htmlWithLogoAndDoc({ from: "Teacher <t@example.co.jp>", subject: "Class notes", minute: 0, id: "e1" }, "<p>EDU-MARKER</p>", LOGO, DOC));
    const r = await syncImapInboxOnce(TENANT, "education");
    assert.equal(r.messages_synced, 1);
    await settle(800);
    assert.equal(brainAttempts.length, idx, "no Brain call for Education mail");
    assert.equal(sidecarCalls.length, sc, "no attachment ingest for Education mail");
});

fake.close();
// Close the singleton before removing its directory: Windows refuses to delete an open SQLite file (EBUSY).
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-ingest-imap.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-ingest-imap.smoke: ALL GREEN");
process.exit(0);
