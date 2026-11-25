/**
 * email-imap-wire.verify.mjs — the IMAP sync loop against a REAL IMAP server over the REAL wire protocol.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * email-ingest-imap.smoke.mjs runs the real sync loop against an in-memory stand-in for the `imapflow` package, so
 * everything between the two — TLS / STARTTLS, LOGIN, SELECT, UID FETCH, the semantics of `n:*`, literals, real MIME
 * over the wire — was assumed. This runs the real `imapflow` against hoodiecrow-imap, a strict IMAP4rev1 server for
 * client testing (same maintainers as imapflow; it answers BAD to what a lenient production server would let through).
 *
 * Not in the `npm test` chain: it needs a dev-only package that is not a dependency of this project.
 *   npm i --no-save hoodiecrow-imap && node --experimental-strip-types tests/email-imap-wire.verify.mjs
 * (or point HOODIECROW_DIR at an install). It prints what it could not check instead of passing quietly.
 *
 * NOT covered: a real provider's quirks (Gmail's X-GM extensions, Exchange, a corporate TLS chain) — the bundled
 * server certificate is self-signed, so this sets NODE_TLS_REJECT_UNAUTHORIZED=0 for ITS OWN process only.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const requireHere = createRequire(import.meta.url);
let hoodiecrow;
for (const base of [process.env.HOODIECROW_DIR, import.meta.url].filter(Boolean)) {
    try {
        hoodiecrow = createRequire(base.startsWith("file:") ? base : join(base, "x.js"))("hoodiecrow-imap");
        break;
    } catch {
        /* try the next place */
    }
}
if (!hoodiecrow) {
    console.error("email-imap-wire.verify: hoodiecrow-imap is not installed — run `npm i --no-save hoodiecrow-imap` (or set HOODIECROW_DIR)");
    process.exit(2);
}
const { ImapFlow } = requireHere("imapflow");

process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0"; // the test server's bundled certificate is self-signed
process.env.SHINRAI_MAIL_ALLOW_LOOPBACK = "1"; // the test server is on 127.0.0.1, which the sync's host check refuses otherwise
const dir = mkdtempSync(join(tmpdir(), "shinrai-imap-wire-"));
process.env.SHINRAI_DB_PATH = join(dir, "wire.db");
process.env.SHINRAI_MOAT_SECRET = "imap-wire-moat-secret-0123456789abcdef";
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_EMAIL_INGEST = "0"; // the Brain is not under test here
delete process.env.SHINRAI_CRED_ENC_KEY;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { openCredentialStore, openMirrorStore } = await import("../src/lib/localFirst/index.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { syncImapInboxOnce, testImapConnection } = await import("../src/lib/imap/imapClient.ts");
const { smtpSendNew } = await import("../src/lib/imap/smtpSend.ts");

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}\n    ${err?.stack ?? err}`);
    }
}

// ── fixtures ─────────────────────────────────────────────────────────────────────────────────────
const CRLF = "\r\n";
const USER = "testuser";
const PASSWORD = "testpass";
const OWNER = "you@example.co.jp";
const at = (n) => `Sat, 03 Oct 2026 ${String(9 + Math.floor(n / 60)).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}:00 +0000`;
const head = ({ from, subject, n, id, inReplyTo }) => [
    `From: ${from}`,
    `To: ${OWNER}`,
    `Subject: ${subject}`,
    `Date: ${at(n)}`,
    `Message-ID: <${id}@example.com>`,
    // A reply names the message it answers: that, not its subject, threads it (imapClient.ts referencedMessageIds).
    ...(inReplyTo ? [`In-Reply-To: <${inReplyTo}@example.com>`, `References: <${inReplyTo}@example.com>`] : []),
    "MIME-Version: 1.0",
];
const plain = (o, text) => [...head(o), "Content-Type: text/plain; charset=utf-8", "", text].join(CRLF);
const b64 = (s) => Buffer.from(s, "utf8").toString("base64").match(/.{1,76}/g).join(CRLF);
const encodedWord = (s) => `=?UTF-8?B?${Buffer.from(s, "utf8").toString("base64")}?=`;
const japanese = (o, text) =>
    [...head({ ...o, subject: encodedWord(o.subject) }), "Content-Type: text/plain; charset=utf-8", "Content-Transfer-Encoding: base64", "", b64(text)].join(CRLF);
/** HTML body plus a document attachment, inside multipart/mixed — the shape that used to store an EMPTY body. */
const htmlWithDoc = (o, html) =>
    [
        ...head(o),
        'Content-Type: multipart/mixed; boundary="B1"',
        "",
        "--B1",
        "Content-Type: text/html; charset=utf-8",
        "",
        html,
        "--B1",
        'Content-Type: text/plain; name="price.txt"',
        'Content-Disposition: attachment; filename="price.txt"',
        "",
        "PRICE LIST",
        "--B1--",
        "",
    ].join(CRLF);

const FIRST = [
    plain({ from: "Ops <ops@example.com>", subject: "Wire check one", n: 1, id: "w1" }, "WIRE-ONE: the first message."),
    plain({ from: "Boss <boss@example.com>", subject: "Re: Wire check one", n: 2, id: "w2", inReplyTo: "w1" }, "WIRE-TWO: a reply in the same thread."),
    japanese({ from: "Tanaka <tanaka@example.co.jp>", subject: "見積依頼：ポンプ部品", n: 3, id: "w3" }, "WIRE-JA: 田中です。ポンプ部品120個の見積をお願いします。"),
    htmlWithDoc({ from: "Sales <sales@example.com>", subject: "HTML with a document", n: 4, id: "w4" }, "<html><body><p>WIRE-HTML <b>bold</b> body</p></body></html>"),
];

// ── a real server, a real account ─────────────────────────────────────────────────────────────────
let server;
async function startServer({ secure, uidvalidity, messages, port = 0 }) {
    server = hoodiecrow({
        plugins: ["ID", "IDLE", "ENABLE", "UIDPLUS", "NAMESPACE", "SPECIAL-USE", ...(secure ? [] : ["STARTTLS"])],
        secureConnection: secure,
        users: { [USER]: { password: PASSWORD } },
        storage: { INBOX: { uidvalidity, messages: messages.map((raw) => ({ raw })) } },
    });
    await new Promise((resolve, reject) => {
        server.on("error", reject);
        server.listen(port, "127.0.0.1", resolve);
    });
    return server.address().port;
}
const stopServer = () => new Promise((resolve) => (server ? server.close(() => resolve()) : resolve()));

const TENANT = "tenant-imap-wire";
function connectAccount(port, secure, password = PASSWORD) {
    openCredentialStore(TENANT, "corporate").upsertImapAccount({
        address: OWNER,
        imap_host: "127.0.0.1",
        imap_port: port,
        imap_secure: secure ? 1 : 0,
        smtp_host: "127.0.0.1",
        smtp_port: 465,
        smtp_secure: 1,
        username: USER,
        encrypted_password: encryptSecret(password),
    });
}
const store = () => openMirrorStore(TENANT, "corporate");
const state = () => JSON.parse(openCredentialStore(TENANT, "corporate").getImapAccount().sync_state || "{}");
/** A second, independent client delivers mail the way an MTA would: APPEND over the wire. */
async function deliver(port, secure, raw) {
    const c = new ImapFlow({ host: "127.0.0.1", port, secure, auth: { user: USER, pass: PASSWORD }, logger: false, ...(secure ? {} : { doSTARTTLS: true }) });
    await c.connect();
    try {
        await c.append("INBOX", raw);
    } finally {
        await c.logout();
    }
}

console.log("email-imap-wire.verify");

for (const secure of [true, false]) {
    const label = secure ? "implicit TLS (993-style)" : "STARTTLS (143-style, doSTARTTLS)";
    console.log(`\n  — ${label}`);
    const port = await startServer({ secure, uidvalidity: 11, messages: FIRST });
    connectAccount(port, secure);
    // Each transport starts from an empty namespace: new tenant mirror via a fresh account state.
    openCredentialStore(TENANT, "corporate").setImapSyncState("{}");
    for (const t of store().listInboxThreads(500)) store().deleteInboxThread(t.thread_id);

    await check("testImapConnection accepts the account", async () => {
        await testImapConnection({
            imapHost: "127.0.0.1",
            imapPort: port,
            imapSecure: secure ? 1 : 0,
            username: USER,
            password: PASSWORD,
        });
    });

    await check("a wrong password is refused with an error, not a hang", async () => {
        const t0 = Date.now();
        await assert.rejects(
            testImapConnection({ imapHost: "127.0.0.1", imapPort: port, imapSecure: secure ? 1 : 0, username: USER, password: "nope" }),
        );
        assert.ok(Date.now() - t0 < 10_000, "must fail fast");
    });

    await check("bootstrap reads every message, threads by reference, decodes Japanese and HTML-with-attachment", async () => {
        const r = await syncImapInboxOnce(TENANT, "corporate");
        assert.equal(r.mode, "bootstrap");
        assert.equal(r.messages_synced, 4);
        const threads = store().listInboxThreads(500);
        // A new conversation is a thread of its own, under its first message's id; the reply names it (In-Reply-To).
        const one = threads.find((t) => t.thread_id === "imap-msg:<w1@example.com>");
        assert.ok(one, `thread ids: ${threads.map((t) => t.thread_id).join(" | ")}`);
        const ja = threads.find((t) => t.subject === "見積依頼：ポンプ部品");
        assert.ok(ja, "the RFC 2047 Japanese subject must decode");
        const msgs = (tid) => store().listThreadMessages(tid);
        const jaBody = msgs(ja.thread_id).map((m) => m.body_text).join("\n");
        assert.match(jaBody, /ポンプ部品120個/, "base64 UTF-8 body must decode");
        const htmlThread = threads.find((t) => t.subject === "HTML with a document");
        assert.match(msgs(htmlThread.thread_id).map((m) => m.body_text).join("\n"), /WIRE-HTML bold body/, "HTML under multipart/mixed must not store an empty body");
        assert.equal(msgs(one.thread_id).length, 2, "the reply joins its original's thread");
        assert.equal(state().uid_validity, 11);
        assert.equal(state().last_uid, 4);
    });

    await check("`UID n:*` on a quiet mailbox: nothing is re-processed (the RFC 3501 rule, from a real server)", async () => {
        const before = JSON.stringify(state());
        const r = await syncImapInboxOnce(TENANT, "corporate");
        assert.equal(r.mode, "delta");
        assert.equal(r.messages_synced, 0, "the newest message must not come back as new");
        assert.equal(state().last_uid, JSON.parse(before).last_uid);
    });

    await check("mail delivered over the wire arrives as exactly one delta message", async () => {
        await deliver(port, secure, plain({ from: "New <new@example.com>", subject: "Wire check two", n: 9, id: "w5" }, "WIRE-FIVE: delivered after the first sync."));
        const r = await syncImapInboxOnce(TENANT, "corporate");
        assert.equal(r.mode, "delta");
        assert.equal(r.messages_synced, 1);
        assert.equal(state().last_uid, 5);
        assert.ok(store().listInboxThreads(500).some((t) => t.thread_id === "imap-msg:<w5@example.com>"));
        assert.equal((await syncImapInboxOnce(TENANT, "corporate")).messages_synced, 0, "and not again on the next tick");
    });

    await check("a reset mailbox (new UIDVALIDITY, UIDs renumbered from 1) is read again from the start", async () => {
        await stopServer();
        const again = await startServer({
            secure,
            uidvalidity: 12,
            port,
            messages: [plain({ from: "Ops <ops@example.com>", subject: "After the reset", n: 20, id: "w6" }, "WIRE-RESET: the mailbox was rebuilt.")],
        });
        assert.equal(again, port);
        const r = await syncImapInboxOnce(TENANT, "corporate");
        assert.equal(r.mode, "bootstrap", "a changed UIDVALIDITY invalidates the cursor");
        assert.equal(r.messages_synced, 1, "UID 1 is below the old high-water mark and must still be read");
        assert.equal(state().uid_validity, 12);
        assert.equal(state().last_uid, 1);
        assert.ok(store().listInboxThreads(500).some((t) => t.thread_id === "imap-msg:<w6@example.com>"));
    });

    await stopServer();
}

await check("a server that offers no TLS never receives the password (STARTTLS required, on the wire)", async () => {
    const { createServer } = await import("node:net");
    const seen = [];
    const sockets = new Set();
    const plaintextOnly = createServer((sock) => {
        sockets.add(sock);
        sock.write("* OK [CAPABILITY IMAP4rev1 AUTH=PLAIN] plaintext-only test server\r\n");
        sock.on("data", (d) => {
            const text = d.toString("latin1");
            seen.push(text);
            for (const line of text.split("\r\n").filter(Boolean)) {
                const [tag, cmd] = line.split(" ");
                if (/^CAPABILITY$/i.test(cmd)) sock.write(`* CAPABILITY IMAP4rev1 AUTH=PLAIN\r\n${tag} OK done\r\n`);
                else if (/^ID$/i.test(cmd)) sock.write(`* ID NIL\r\n${tag} OK done\r\n`);
                else sock.write(`${tag} BAD refused by the test server\r\n`);
            }
        });
        sock.on("error", () => undefined);
    });
    await new Promise((r) => plaintextOnly.listen(0, "127.0.0.1", r));
    const port = plaintextOnly.address().port;
    try {
        connectAccount(port, false);
        openCredentialStore(TENANT, "corporate").setImapSyncState("{}");
        await assert.rejects(syncImapInboxOnce(TENANT, "corporate"));
        const wire = seen.join("");
        const b64Auth = Buffer.from(`\0${USER}\0${PASSWORD}`).toString("base64");
        assert.ok(!wire.includes(PASSWORD) && !wire.includes(b64Auth), `credentials crossed a plaintext connection:\n${wire}`);
        assert.ok(!/\bLOGIN\b|\bAUTHENTICATE\b/i.test(wire), `an authentication command was sent in the clear:\n${wire}`);
    } finally {
        for (const sock of sockets) sock.destroy();
        await new Promise((r) => plaintextOnly.close(r));
    }
});

await check("SMTP: a server that offers no STARTTLS never receives the password or the message", async () => {
    const { createServer } = await import("node:net");
    const seen = [];
    const sockets = new Set();
    const plaintextSmtp = createServer((sock) => {
        sockets.add(sock);
        sock.write("220 plaintext-only test ESMTP\r\n");
        sock.on("data", (d) => {
            const text = d.toString("latin1");
            seen.push(text);
            for (const line of text.split("\r\n").filter(Boolean)) {
                if (/^(EHLO|HELO)/i.test(line)) sock.write("250-plaintext-only\r\n250 AUTH PLAIN LOGIN\r\n");
                else if (/^QUIT/i.test(line)) sock.end("221 bye\r\n");
                else sock.write("502 not implemented\r\n");
            }
        });
        sock.on("error", () => undefined);
    });
    await new Promise((r) => plaintextSmtp.listen(0, "127.0.0.1", r));
    try {
        const account = {
            address: OWNER,
            smtp_host: "127.0.0.1",
            smtp_port: plaintextSmtp.address().port,
            smtp_secure: 0,
            username: USER,
        };
        await assert.rejects(smtpSendNew(account, PASSWORD, { to: "to@example.com", subject: "SMTP-WIRE-SUBJECT", body_text: "SMTP-WIRE-BODY" }));
        const wire = seen.join("");
        const clientCommands = wire.split("\r\n").filter((l) => !/^(EHLO|HELO|QUIT)\b/i.test(l));
        assert.ok(!clientCommands.some((l) => /^AUTH\b/i.test(l)), `an AUTH command crossed a plaintext connection:\n${wire}`);
        for (const secret of [PASSWORD, Buffer.from(`\0${USER}\0${PASSWORD}`).toString("base64"), Buffer.from(USER).toString("base64"), Buffer.from(PASSWORD).toString("base64"), "SMTP-WIRE-BODY"]) {
            assert.ok(!wire.includes(secret), `${secret} crossed a plaintext connection:\n${wire}`);
        }
    } finally {
        for (const sock of sockets) sock.destroy();
        await new Promise((r) => plaintextSmtp.close(r));
    }
});

await check("a server that is not there fails the sync with an error, not a hang", async () => {
    const t0 = Date.now();
    await assert.rejects(syncImapInboxOnce(TENANT, "corporate"));
    assert.ok(Date.now() - t0 < 15_000);
});

console.log(
    "\n  not checked here: a real provider (Gmail / Exchange quirks), a CA-signed certificate chain, OAuth2 login, IDLE-driven push.",
);
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-imap-wire.verify: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-imap-wire.verify: ALL GREEN");
process.exit(0);
