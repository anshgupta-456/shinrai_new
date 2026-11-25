/**
 * email-brain-catchup.smoke.mjs — synced mail reaches the Brain even when the Brain was down at sync time.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * GBrain refuses to index while its embedder is unreachable (503, nothing stored — by design, it never half-indexes),
 * and the model tunnel drops often. The old hooks indexed each synced thread once, fire-and-forget, so a thread synced
 * during an outage stayed out of the Brain until its next new message — the Assistant could not find or cite it. Now
 * a thread whose Brain entry is missing or older than its newest message is "pending", and catchUpEmailBrainIndex()
 * indexes pending threads newest first, a bounded batch per run, stopping at the first refusal. This drives it
 * against a fake Brain that can be taken down; threads are written straight into the store.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-email-catchup-"));
process.env.SHINRAI_DB_PATH = join(dir, "catchup.db");
process.env.SHINRAI_LOCAL_FIRST = "0";
for (const k of ["SHINRAI_EMAIL_INGEST", "SHINRAI_FACTORY_BRAIN_URL"]) delete process.env[k];

let down = false;
let delayMs = 0;
const indexed = []; // every POST /index the fake ACCEPTED
const deleted = []; // every POST /documents/delete's document id
let attempts = 0;
const brain = createServer(async (req, res) => {
    const chunks = [];
    for await (const c of req) chunks.push(c);
    if (req.method === "POST" && req.url === "/index") {
        attempts += 1;
        if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
        if (down) {
            res.writeHead(503, { "content-type": "application/json" });
            return res.end(JSON.stringify({ error: { en: "embedding backend unavailable — document not indexed" } }));
        }
        const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
        indexed.push(body);
        res.writeHead(200, { "content-type": "application/json" });
        return res.end(JSON.stringify({ ok: true, chunks_indexed: body.chunks.length }));
    }
    if (req.method === "POST" && req.url === "/documents/delete") {
        // GBrain answers 200 whether or not it held the document; the catch-up marks a thread with no text only then.
        deleted.push(JSON.parse(Buffer.concat(chunks).toString("utf8")).document_id);
        res.writeHead(down ? 503 : 200, { "content-type": "application/json" });
        return res.end(JSON.stringify(down ? { error: "down" } : { removed: 0 }));
    }
    res.writeHead(404).end();
});
await new Promise((r) => brain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${brain.address().port}`;

const { getDb, getFactoryDb } = await import("../src/db/shinraiDb.ts");
const { catchUpEmailBrainIndex } = await import("../src/lib/google/emailBrainIndex.ts");

const t = (n) => `2026-10-${String(n).padStart(2, "0")}T09:00:00.000Z`;
function thread(tenant, product, id, day, bodies) {
    const h = (product === "factory" ? getFactoryDb() : getDb()).open(tenant, product);
    h.upsertInboxThread({ thread_id: id, account_id: "acct", subject: `Re: Subject ${id}`, last_message_at: t(day) });
    bodies.forEach((body, i) =>
        h.upsertInboxMessage({ message_id: `${id}-m${i}`, thread_id: id, from_addr: "a@example.com", sent_at: t(day - bodies.length + 1 + i), body_text: body }),
    );
}
const docsFor = (id) => indexed.filter((p) => p.document_id === `email-thread-${id}`);

let failures = 0;
async function check(name, fn) {
    try {
        await fn();
        console.log(`  ✓ ${name}`);
    } catch (err) {
        failures += 1;
        console.error(`  ✗ ${name}:`, err.message);
    }
}

console.log("email-brain-catchup.smoke");
const A = "tenant-a";
thread(A, "corporate", "th-1", 1, ["first thread body"]);
thread(A, "corporate", "th-2", 2, ["second thread body"]);
thread(A, "corporate", "th-3", 3, ["third thread body"]);

await check("with the Brain down nothing is marked indexed; when it is back every pending thread is indexed", async () => {
    down = true;
    const r1 = await catchUpEmailBrainIndex(A, "corporate");
    assert.deepEqual(r1, { indexed: 0, brain_down: true });
    assert.equal(attempts, 1, "stops at the first refusal instead of hammering a dead Brain");
    down = false;
    const r2 = await catchUpEmailBrainIndex(A, "corporate");
    assert.deepEqual(r2, { indexed: 3, brain_down: false });
    for (const id of ["th-1", "th-2", "th-3"]) assert.equal(docsFor(id).length, 1, `${id} reached the Brain`);
    assert.equal(docsFor("th-1")[0].source_kind, "email");
    assert.equal(docsFor("th-1")[0].title, "Subject th-1", "the title drops the reply prefix");
    assert.ok(docsFor("th-1")[0].chunks[0].content.startsWith("[Email thread_id: th-1 | Subject: Subject th-1]"));
});

await check("a thread already in the Brain is not indexed again", async () => {
    const before = indexed.length;
    const r = await catchUpEmailBrainIndex(A, "corporate");
    assert.deepEqual(r, { indexed: 0, brain_down: false });
    assert.equal(indexed.length, before);
});

await check("a new message re-indexes its thread once, with every message", async () => {
    thread(A, "corporate", "th-1", 5, ["first thread body", "a reply that arrived later"]);
    const r = await catchUpEmailBrainIndex(A, "corporate");
    assert.deepEqual(r, { indexed: 1, brain_down: false });
    const latest = docsFor("th-1").at(-1);
    const text = latest.chunks.map((c) => c.content).join("\n");
    assert.ok(text.includes("first thread body") && text.includes("a reply that arrived later"), "the whole thread, not just the reply");
});

await check("newest first, a bounded batch per run, and the next run continues", async () => {
    const B = "tenant-b";
    for (let i = 1; i <= 30; i++) thread(B, "corporate", `b-${String(i).padStart(2, "0")}`, i, [`body ${i}`]);
    const r1 = await catchUpEmailBrainIndex(B, "corporate");
    assert.equal(r1.indexed, 25);
    const first = indexed.filter((p) => p.tenant_id === B).map((p) => p.document_id);
    assert.equal(first[0], "email-thread-b-30", "the newest thread goes first");
    assert.ok(!first.includes("email-thread-b-01"), "the oldest waits for the next run");
    const r2 = await catchUpEmailBrainIndex(B, "corporate");
    assert.equal(r2.indexed, 5);
    assert.equal(indexed.filter((p) => p.tenant_id === B).length, 30);
});

await check("a thread with no text is marked and never blocks the queue", async () => {
    const C = "tenant-c";
    thread(C, "corporate", "c-empty", 9, [""]);
    thread(C, "corporate", "c-text", 1, ["has text"]);
    const r = await catchUpEmailBrainIndex(C, "corporate", { batch: 1 });
    assert.deepEqual(r, { indexed: 0, brain_down: false }, "the empty (newest) thread took the one slot");
    assert.equal(docsFor("c-empty").length, 0, "nothing to index, nothing sent");
    assert.ok(deleted.includes("email-thread-c-empty"), "an earlier version with text is taken out, confirmed");
    const r2 = await catchUpEmailBrainIndex(C, "corporate", { batch: 1 });
    assert.deepEqual(r2, { indexed: 1, brain_down: false }, "and the next run moves past it");
});

await check("a listed thread whose messages are not fetched yet waits, and is indexed when they arrive", async () => {
    // Gmail's bootstrap writes a metadata row for every listed thread BEFORE fetching any message. Marking such a
    // row "nothing to index" would hide the thread for good once its messages arrived with the same date.
    const H = "tenant-h";
    const h = getDb().open(H, "corporate");
    h.upsertInboxThread({ thread_id: "h-1", account_id: "acct", subject: "Listed only", last_message_at: t(4) });
    assert.deepEqual(await catchUpEmailBrainIndex(H, "corporate"), { indexed: 0, brain_down: false });
    h.upsertInboxMessage({ message_id: "h-1-m0", thread_id: "h-1", from_addr: "a@example.com", sent_at: t(4), body_text: "now fetched" });
    assert.deepEqual(await catchUpEmailBrainIndex(H, "corporate"), { indexed: 1, brain_down: false });
    assert.equal(docsFor("h-1").length, 1);
});

await check("two runs at once for one mailbox never index the same thread twice", async () => {
    const D = "tenant-d";
    for (let i = 1; i <= 4; i++) thread(D, "corporate", `d-${i}`, i, [`d body ${i}`]);
    delayMs = 60;
    const [x, y] = await Promise.all([catchUpEmailBrainIndex(D, "corporate"), catchUpEmailBrainIndex(D, "corporate")]);
    delayMs = 0;
    assert.equal(x.indexed + y.indexed, 4);
    assert.equal(indexed.filter((p) => p.tenant_id === D).length, 4);
});

await check("Education and Factory mail is never indexed; the kill switch stops it and lifting it backfills", async () => {
    thread("tenant-e", "education", "e-1", 1, ["education mail"]);
    thread("tenant-f", "factory", "f-1", 1, ["factory mail"]);
    assert.deepEqual(await catchUpEmailBrainIndex("tenant-e", "education"), { indexed: 0, brain_down: false });
    assert.deepEqual(await catchUpEmailBrainIndex("tenant-f", "factory"), { indexed: 0, brain_down: false });
    assert.equal(docsFor("e-1").length + docsFor("f-1").length, 0);
    const G = "tenant-g";
    thread(G, "corporate", "g-1", 1, ["synced while the switch was off"]);
    process.env.SHINRAI_EMAIL_INGEST = "0";
    assert.deepEqual(await catchUpEmailBrainIndex(G, "corporate"), { indexed: 0, brain_down: false });
    assert.equal(docsFor("g-1").length, 0);
    delete process.env.SHINRAI_EMAIL_INGEST;
    assert.deepEqual(await catchUpEmailBrainIndex(G, "corporate"), { indexed: 1, brain_down: false });
    assert.equal(docsFor("g-1").length, 1, "mail synced while it was off is indexed once it is lifted");
});

brain.close();
getDb().close();
getFactoryDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\nemail-brain-catchup.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nemail-brain-catchup.smoke: ALL GREEN");
process.exit(0);
