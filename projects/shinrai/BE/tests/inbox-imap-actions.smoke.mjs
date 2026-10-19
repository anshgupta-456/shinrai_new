/**
 * inbox-imap-actions.smoke.mjs — an IMAP/SMTP mailbox's threads can be marked read/unread, archived and trashed, and the label
 * list answers, WITHOUT a Google account.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Found live 2026-10-16 on Corporate → Email: every one of these answered 502 `google_not_connected` (they all demanded a Gmail
 * token) although the namespace's mail is IMAP/SMTP; opening a thread threw "Uncaught (in promise) Error: google_not_connected"
 * in the browser. A Gmail thread (a hex id) with no Google connection must still fail closed with that 502.
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");
const dir = mkdtempSync(join(tmpdir(), "shinrai-inbox-imap-"));
process.env.SHINRAI_DB_PATH = join(dir, "i.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const SECRET = "q".repeat(48);
process.env.SUPABASE_JWT_SECRET = SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_SYNC_ENABLED = "0";

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");

const TENANT = "tenant-imap-actions";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const token = jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, SECRET, { algorithm: "HS256", expiresIn: "1h" });
const headers = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const post = (id, action) => fetch(`${BE}/agent/inbox/threads/${encodeURIComponent(id)}/${action}`, { method: "POST", headers });

function seed(thread_id, unread = 1) {
    ns().upsertInboxThread({ thread_id, account_id: "imap-acct", subject: "Delivery schedule", snippet: "hi", participants: "[]", labels: "[]", unread, message_count: 1, last_message_at: new Date().toISOString() });
}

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

console.log("inbox-imap-actions.smoke");
const IMAP = "imap-subj:delivery schedule for pump order 4471";

await check("marking an IMAP thread read works without Google and clears its unread flag", async () => {
    seed(IMAP, 1);
    const r = await post(IMAP, "read");
    assert.equal(r.status, 200, await r.clone().text());
    assert.equal((await r.json()).ok, true);
    assert.equal(ns().getInboxThread(IMAP).unread, 0);
});

await check("marking it unread again sets the flag", async () => {
    const r = await post(IMAP, "unread");
    assert.equal(r.status, 200);
    assert.equal(ns().getInboxThread(IMAP).unread, 1);
});

await check("archive and trash remove an IMAP thread from the inbox", async () => {
    for (const action of ["archive", "trash"]) {
        seed(IMAP, 0);
        const r = await post(IMAP, action);
        assert.equal(r.status, 200, `${action}: ${await r.clone().text()}`);
        assert.equal(ns().getInboxThread(IMAP), null, `${action} removed it`);
    }
});

await check("a Gmail thread (hex id) with no Google connection still fails closed with 502 google_not_connected", async () => {
    const gmail = "18c3f2a9b1d4e5f6";
    seed(gmail, 1);
    for (const action of ["read", "unread", "archive", "trash"]) {
        const r = await post(gmail, action);
        assert.equal(r.status, 502, action);
        assert.equal((await r.json()).error, "google_not_connected");
    }
    assert.equal(ns().getInboxThread(gmail).unread, 1, "nothing changed locally either");
});

await check("the label list answers (empty) when no Google account is connected, instead of a 502", async () => {
    const r = await fetch(`${BE}/agent/inbox/labels`, { headers });
    assert.equal(r.status, 200, await r.clone().text());
    assert.deepEqual((await r.json()).labels, []);
});

app.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninbox-imap-actions.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninbox-imap-actions.smoke: ALL GREEN");
process.exit(0);
