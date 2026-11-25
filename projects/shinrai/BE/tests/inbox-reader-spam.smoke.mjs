/**
 * inbox-reader-spam.smoke.mjs — opening a thread the store does not hold yet never shows what Gmail put in Spam.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The reader fetches a thread live from Gmail when the store does not hold it, stores its inbox messages (sync.ts
 * inboxMessagesOf), and answered with what Gmail gave: a stranger's reply that Gmail put in Spam was shown inside the
 * conversation on the first open and hidden on every later one. The first open is answered from the store too now; a thread
 * the inbox does not hold (opened from Sent or Trash) is still shown as Gmail gave it.
 * Real routes, store and sync writer; fake Gmail and a faked token refresh.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");

const dir = mkdtempSync(join(tmpdir(), "shinrai-reader-spam-"));
process.env.SHINRAI_DB_PATH = join(dir, "r.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
process.env.SHINRAI_MOAT_SECRET = "test-moat-secret-0123456789abcdef";
process.env.GOOGLE_OAUTH_CLIENT_ID = "smoke-client";
process.env.GOOGLE_OAUTH_CLIENT_SECRET = "smoke-secret";
process.env.GOOGLE_OAUTH_REDIRECT_URI = "https://smoke.invalid/callback";
const JWT_SECRET = "r".repeat(48);
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_EMAIL_INGEST = "0";
process.env.SHINRAI_SYNC_ENABLED = "0";

// ── fake Gmail ───────────────────────────────────────────────────────────────────────────────────────────────────────
const b64 = (s) => Buffer.from(s, "utf8").toString("base64url");
const message = (threadId, id, minute, labelIds, from, text) => ({
    id,
    threadId,
    internalDate: String(Date.parse("2026-10-30T09:00:00Z") + minute * 60_000),
    labelIds,
    payload: {
        headers: [
            { name: "From", value: from },
            { name: "To", value: "me@example.co.jp" },
            { name: "Subject", value: `件名 ${threadId}` },
        ],
        mimeType: "text/plain",
        body: { data: b64(text) },
    },
});
const threads = new Map([
    [
        "th-mixed",
        [
            message("th-mixed", "mx-1", 0, ["INBOX"], "Sato <sato@example.co.jp>", "INBOX-MARKER: the quote you asked for."),
            message("th-mixed", "mx-2", 5, ["SPAM", "UNREAD"], "attacker@evil.example", "SPAM-MARKER: pay to the new account."),
        ],
    ],
    ["th-binned", [message("th-binned", "bn-1", 0, ["TRASH"], "Ito <ito@example.co.jp>", "BIN-MARKER: thrown away.")]],
]);
const fakeGmail = createServer((req, res) => {
    const url = new URL(req.url, "http://x");
    const send = (obj, code = 200) => {
        res.writeHead(code, { "content-type": "application/json" });
        res.end(JSON.stringify(obj));
    };
    const m = /^\/gmail\/v1\/users\/me\/threads\/([^/]+)$/.exec(url.pathname);
    const id = m ? decodeURIComponent(m[1]) : "";
    if (m && threads.has(id)) return send({ id, messages: threads.get(id) });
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

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { encryptSecret } = await import("../src/lib/google/tokenStore.ts");
const { forgetGoogleLogin } = await import("../src/lib/google/client.ts");

const TENANT = "tenant-reader-spam";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const token = jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const auth = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const open = async (id) => {
    const r = await fetch(`${BE}/agent/inbox/threads/${encodeURIComponent(id)}?locale=en`, { headers: auth });
    assert.equal(r.status, 200, `opening ${id} answered ${r.status}: ${await r.clone().text()}`);
    return (await r.json()).thread;
};
ns().upsertGoogleAccount({ email: "me@example.co.jp", encrypted_refresh: encryptSecret("refresh-token"), scopes: "gmail.modify" });
forgetGoogleLogin?.(TENANT, "corporate");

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
console.log("inbox-reader-spam.smoke");

await check("the first open of an inbox thread shows its inbox messages, not the spam reply in it, and every open agrees", async () => {
    assert.equal(ns().getInboxThread("th-mixed"), null, "precondition: the store does not hold it");
    const first = await open("th-mixed");
    const bodies = (t) => t.messages.map((m) => m.body_text).join("\n");
    assert.equal(first.messages.length, 1, `one message shown: ${bodies(first)}`);
    assert.ok(bodies(first).includes("INBOX-MARKER"));
    assert.ok(!bodies(first).includes("SPAM-MARKER"), "the spam reply is not shown");
    assert.deepEqual(ns().listThreadMessages("th-mixed").map((m) => m.message_id), ["mx-1"]);
    const again = await open("th-mixed");
    assert.equal(bodies(again), bodies(first), "the first open and a later one show the same conversation");
});

await check("a thread the inbox does not hold (opened from the Trash) is shown as Gmail gave it, and is not stored", async () => {
    const t = await open("th-binned");
    assert.ok(t.messages.some((m) => m.body_text.includes("BIN-MARKER")));
    assert.equal(ns().getInboxThread("th-binned"), null);
});

app.close();
fakeGmail.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninbox-reader-spam.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninbox-reader-spam.smoke: ALL GREEN");
process.exit(0);
