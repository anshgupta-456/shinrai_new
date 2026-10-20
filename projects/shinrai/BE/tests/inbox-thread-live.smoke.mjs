/**
 * inbox-thread-live.smoke.mjs — opening a thread asks Gmail at most once.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The reader's first open took 3–4 s because the route fetched the thread live from Gmail almost every time: it read "a message with no
 * attachments" as "attachments unknown", and a plain-text mail re-fetched for HTML on every open. A stored message now says whether it was
 * fetched in full ('' never, a JSON array — possibly '[]' — yes); a thread needs the network only for a message never fetched in full,
 * once. Real routes, store and sync writer; fake Gmail and a faked token refresh. The Gmail calls are counted.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-threadlive-"));
process.env.SHINRAI_DB_PATH = join(dir, "t.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_MOAT_SECRET = "test-moat-secret-0123456789abcdef";
process.env.GOOGLE_OAUTH_CLIENT_ID = "smoke-client";
process.env.GOOGLE_OAUTH_CLIENT_SECRET = "smoke-secret";
process.env.GOOGLE_OAUTH_REDIRECT_URI = "https://smoke.invalid/callback";
const JWT_SECRET = "q".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_EMAIL_INGEST = "0";
process.env.SHINRAI_SYNC_ENABLED = "0";

// ── fake Gmail: counts every full-thread fetch ───────────────────────────────────────────────────────────────────────
const b64 = (s) => Buffer.from(s, "utf8").toString("base64url");
const gmail = { fetches: [], refuse: new Set() };
const threadBody = (id, withAttachment) => ({
    id,
    messages: [
        {
            id: `${id}-m1`,
            threadId: id,
            internalDate: "1781200000000",
            labelIds: ["INBOX"],
            payload: {
                headers: [
                    { name: "From", value: "Sato <sato@example.co.jp>" },
                    { name: "To", value: "me@example.co.jp" },
                    { name: "Subject", value: `件名 ${id}` },
                ],
                mimeType: "multipart/mixed",
                parts: [
                    { mimeType: "text/plain", body: { data: b64(`本文 ${id}`) } },
                    ...(withAttachment ? [{ filename: "quote.pdf", mimeType: "application/pdf", body: { attachmentId: "att-1", size: 2048 } }] : []),
                ],
            },
        },
    ],
});
const fakeGmail = createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    const m = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    if (m && url.searchParams.get("format") === "full") {
        const id = decodeURIComponent(m[1]);
        gmail.fetches.push(id);
        if (gmail.refuse.has(id)) return send({ error: { code: 403, message: "refused" } }, 403);
        return send(threadBody(id, id.includes("att")));
    }
    send({ error: "unknown" }, 404);
});
await new Promise((r) => fakeGmail.listen(0, "127.0.0.1", r));
process.env.SHINRAI_GMAIL_API_BASE = `http://127.0.0.1:${fakeGmail.address().port}`;

// the token refresh goes to Google: answer it locally
const realFetch = globalThis.fetch;
globalThis.fetch = (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (url.startsWith("https://oauth2.googleapis.com/token")) {
        return Promise.resolve(new Response(JSON.stringify({ access_token: "fake-access", expires_in: 3600 }), { status: 200, headers: { "content-type": "application/json" } }));
    }
    return realFetch(input, init);
};

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { upsertThreadDetail } = await import("../src/lib/google/sync.ts");
const { forgetGoogleLogin } = await import("../src/lib/google/client.ts");

const TENANT = "tenant-threadlive";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const token = jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const auth = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const open = async (id) => {
    const r = await fetch(`${BE}/agent/inbox/threads/${encodeURIComponent(id)}?locale=en`, { headers: auth });
    assert.equal(r.status, 200, `opening ${id} answered ${r.status}`);
    return (await r.json()).thread;
};

// the mailbox: a connected Google account and threads as the OLD sync stored them (attachments never recorded)
ns().upsertGoogleAccount({ email: "me@example.co.jp", encrypted_refresh: encryptSecret("refresh-token"), scopes: "gmail.modify" });
forgetGoogleLogin?.(TENANT, "corporate");
const storeOld = (id) => {
    ns().upsertInboxThread({ thread_id: id, account_id: "google-primary", subject: `件名 ${id}`, snippet: "", participants: "[]", labels: '["INBOX"]', unread: 0, message_count: 1, last_message_at: "2026-10-01T00:00:00.000Z" });
    ns().upsertInboxMessage({ message_id: `${id}-m1`, thread_id: id, from_addr: "Sato <sato@example.co.jp>", to_addrs: '["me@example.co.jp"]', sent_at: "2026-10-01T00:00:00.000Z", snippet: "", body_text: `本文 ${id}`, body_html: "" });
};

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
console.log("inbox-thread-live.smoke");

await check("a thread stored the old way is fetched ONCE: its attachments come back, and every later open is answered from the store", async () => {
    storeOld("th-att-1");
    const first = await open("th-att-1");
    assert.equal(gmail.fetches.length, 1, "one live fetch");
    assert.equal(first.messages[0].attachments?.[0]?.filename, "quote.pdf");
    for (let i = 0; i < 3; i++) {
        const again = await open("th-att-1");
        assert.equal(again.messages[0].attachments?.[0]?.filename, "quote.pdf", "the attachment is still there, now from the store");
    }
    assert.equal(gmail.fetches.length, 1, "no further call to Gmail");
    assert.notEqual(ns().listThreadMessages("th-att-1")[0].attachments, "", "the store now knows");
});

await check("a plain-text mail with no attachments and no HTML is fetched once, not on every open", async () => {
    gmail.fetches.length = 0;
    storeOld("th-plain-1");
    const a = await open("th-plain-1");
    assert.equal(a.messages[0].attachments, undefined);
    assert.equal(gmail.fetches.length, 1);
    await open("th-plain-1");
    await open("th-plain-1");
    assert.equal(gmail.fetches.length, 1, "'no attachments' is now a fact the store holds");
    assert.equal(ns().listThreadMessages("th-plain-1")[0].attachments, "[]");
});

await check("a thread the sync stored (a full fetch) needs no Gmail call at all", async () => {
    gmail.fetches.length = 0;
    const detail = threadBody("th-synced-1", false);
    // what sync.ts upsertThreadDetail receives from gmail.getThread: map through the real client
    const { getThread } = await import("../src/lib/google/gmail.ts");
    const live = await getThread("fake-access", "th-synced-1");
    gmail.fetches.length = 0;
    upsertThreadDetail(ns(), live, { tenantId: TENANT, product: "corporate" });
    void detail;
    const t = await open("th-synced-1");
    assert.equal(t.messages.length, 1);
    assert.equal(gmail.fetches.length, 0, "answered from the store");
});

await check("a thread Gmail refuses is served from the store, and not asked again for a while", async () => {
    gmail.fetches.length = 0;
    storeOld("th-refused-1");
    gmail.refuse.add("th-refused-1");
    const a = await open("th-refused-1");
    assert.match(a.messages[0].body_text, /本文/, "the stored text is served");
    assert.equal(gmail.fetches.length, 1);
    await open("th-refused-1");
    await open("th-refused-1");
    assert.equal(gmail.fetches.length, 1, "no retry on every open");
});

await check("a mailbox with no usable Google login still opens its threads from the store", async () => {
    storeOld("th-nologin-1");
    const o = ns().getGoogleAccount();
    ns().upsertGoogleAccount({ email: o.email, encrypted_refresh: "not-a-valid-blob", scopes: o.scopes });
    forgetGoogleLogin?.(TENANT, "corporate");
    gmail.fetches.length = 0;
    const t = await open("th-nologin-1");
    assert.match(t.messages[0].body_text, /本文/);
    assert.equal(gmail.fetches.length, 0);
});

app.close();
fakeGmail.close();
globalThis.fetch = realFetch;
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninbox-thread-live.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninbox-thread-live.smoke: ALL GREEN");
