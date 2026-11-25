/**
 * inbox-forget-unindex.smoke.mjs — archiving or trashing a thread in SHINRAI takes it out of the Brain as well as the inbox.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The archive and trash routes deleted the thread's rows and left its Brain document and its Brain mark behind: the Assistant
 * kept retrieving and citing mail the user had thrown away, and a thread that came back was counted as already indexed. The
 * routes now forget a thread the way the sync does when Gmail reports the same change (sync.ts forgetInboxThread).
 * Runs the real app against a fake Brain on loopback, on an IMAP thread (no Google account needed).
 */
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const require = createRequire(import.meta.url);
const jwt = require("jsonwebtoken");
const dir = mkdtempSync(join(tmpdir(), "shinrai-inbox-forget-"));
process.env.SHINRAI_DB_PATH = join(dir, "f.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
const SECRET = "f".repeat(48);
process.env.SUPABASE_JWT_SECRET = SECRET;
process.env.SHINRAI_RESUME_INTERRUPTED = "0";
process.env.SHINRAI_SYNC_ENABLED = "0";

const brainDeletes = [];
let refuseDeletes = 0; // the next N deletes are refused (503), as when the Brain is restarting
const brain = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    if (req.method === "POST" && req.url === "/documents/delete") {
        brainDeletes.push(JSON.parse(Buffer.concat(chunks).toString("utf8")));
        if (refuseDeletes > 0) {
            refuseDeletes -= 1;
            res.writeHead(503, { "content-type": "application/json" });
            res.end('{"detail":"unavailable"}');
            return;
        }
    }
    res.writeHead(200, { "content-type": "application/json" });
    res.end("{}");
});
await new Promise((r) => brain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${brain.address().port}`;

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { retryBrainForgets } = await import("../src/lib/google/sync.ts");

const TENANT = "tenant-inbox-forget";
const app = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => app.on("listening", r));
const BE = `http://127.0.0.1:${app.address().port}`;
const token = jwt.sign({ sub: TENANT, scope: "shinrai:ops:corporate" }, SECRET, { algorithm: "HS256", expiresIn: "1h" });
const headers = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate" };
const ns = () => getDb().open(TENANT, "corporate");
const post = (id, action) => fetch(`${BE}/agent/inbox/threads/${encodeURIComponent(id)}/${action}`, { method: "POST", headers });
const AT = "2026-10-30T09:00:00.000Z";

/** A thread with one message, which the Brain already holds. */
function seedIndexed(thread_id) {
    ns().upsertInboxThread({ thread_id, account_id: "imap-acct", subject: "Pump order 4471", snippet: "hi", participants: "[]", labels: "[]", unread: 0, message_count: 1, last_message_at: AT });
    ns().upsertInboxMessage({ message_id: `<${thread_id}@example.co.jp>`, thread_id, from_addr: "carter@example.com", sent_at: AT, body_text: "FORGET-MARKER delivery on Friday" });
    ns().markThreadBrainIndexed(thread_id, AT);
}
const pending = () => ns().listThreadsPendingBrainIndex(100).map((t) => t.thread_id);
const until = async (cond, what, ms = 5000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
        if (cond()) return;
        await new Promise((r) => setTimeout(r, 40));
    }
    assert.fail(`timed out waiting for: ${what}`);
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

console.log("inbox-forget-unindex.smoke");

for (const action of ["archive", "trash"]) {
    await check(`${action}: the thread leaves the inbox and its Brain document is deleted`, async () => {
        const id = `imap-subj:pump order 4471 ${action}`;
        seedIndexed(id);
        assert.ok(!pending().includes(id), "precondition: the Brain holds it");
        const r = await post(id, action);
        assert.equal(r.status, 200, await r.clone().text());
        assert.equal(ns().getInboxThread(id), null);
        assert.equal(ns().listThreadMessages(id).length, 0);
        await until(() => brainDeletes.some((d) => d.document_id === `email-thread-${id}`), "a Brain delete for the thread's document");
        const d = brainDeletes.find((x) => x.document_id === `email-thread-${id}`);
        assert.equal(d.tenant_id, TENANT);
        assert.equal(d.product, "corporate");
    });
}

await check("archived while the Brain refuses: the delete is kept and tried again until the Brain confirms it", async () => {
    const id = "imap-subj:archived while the brain was away";
    const doc = `email-thread-${id}`;
    const asked = () => brainDeletes.filter((d) => d.document_id === doc).length;
    const queued = () => ns().listBrainForgetsDue(new Date(Date.now() + 86400e3).toISOString(), 100).find((t) => t.document_id === doc);
    seedIndexed(id);
    refuseDeletes = 1;
    const r = await post(id, "archive");
    assert.equal(r.status, 200, await r.clone().text());
    assert.equal(ns().getInboxThread(id), null, "out of the inbox at once");
    await until(() => queued()?.tries === 1, "the refused delete is remembered");
    assert.equal(await retryBrainForgets(TENANT, "corporate", Date.now() + 5 * 60_000), 1, "the poller's next try is confirmed");
    assert.equal(asked(), 2);
    assert.equal(queued(), undefined);
});

await check("a thread that comes back after being forgotten is indexed again", async () => {
    const id = "imap-subj:comes back";
    seedIndexed(id);
    const r = await post(id, "archive");
    assert.equal(r.status, 200);
    ns().upsertInboxThread({ thread_id: id, account_id: "imap-acct", subject: "Comes back", last_message_at: AT });
    ns().upsertInboxMessage({ message_id: `<${id}@example.co.jp>`, thread_id: id, from_addr: "carter@example.com", sent_at: AT, body_text: "back" });
    assert.ok(pending().includes(id), "the old mark must not hide it from the catch-up");
});

app.close();
brain.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninbox-forget-unindex.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninbox-forget-unindex.smoke: ALL GREEN");
process.exit(0);
