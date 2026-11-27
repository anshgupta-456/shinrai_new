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
const { catchUpBrain } = await import("../src/lib/google/sync.ts");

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

/** `n` threads a minute apart for `tenant`, ids `<prefix>-001`… (oldest first). */
function backlog(tenant, prefix, n) {
    const h = getDb().open(tenant, "corporate");
    for (let i = 1; i <= n; i++) {
        const id = `${prefix}-${String(i).padStart(3, "0")}`;
        const at = new Date(Date.UTC(2026, 9, 1, 0, i)).toISOString();
        h.upsertInboxThread({ thread_id: id, account_id: "acct", subject: `Re: Subject ${id}`, last_message_at: at });
        h.upsertInboxMessage({ message_id: `${id}-m0`, thread_id: id, from_addr: "a@example.com", sent_at: at, body_text: `body ${i}` });
    }
}

await check("newest first, in passes of a batch, and a run keeps going until the backlog is gone", async () => {
    // At 25 a ~3-minute tick, a 1,532-thread re-index took ~3 h (2026-11-26): a full pass is now followed by another at once.
    const B = "tenant-b";
    backlog(B, "b", 110);
    const r1 = await catchUpEmailBrainIndex(B, "corporate");
    assert.equal(r1.indexed, 110, "one run: a full pass of 100, then the remaining 10");
    const order = indexed.filter((p) => p.tenant_id === B).map((p) => p.document_id);
    assert.equal(order[0], "email-thread-b-110", "the newest thread goes first");
    assert.deepEqual(order, [...order].sort().reverse(), "newest first throughout");
    const r2 = await catchUpEmailBrainIndex(B, "corporate");
    assert.equal(r2.indexed, 0);
});

await check("a run stops after 50 passes; the next run goes on", async () => {
    const B = "tenant-b2";
    backlog(B, "b2", 60);
    const r1 = await catchUpEmailBrainIndex(B, "corporate", { batch: 1 });
    assert.equal(r1.indexed, 50);
    const r2 = await catchUpEmailBrainIndex(B, "corporate", { batch: 1 });
    assert.equal(r2.indexed, 10);
});

await check("a thread with no text is marked and never blocks the queue", async () => {
    const C = "tenant-c";
    thread(C, "corporate", "c-empty", 9, [""]);
    thread(C, "corporate", "c-text", 1, ["has text"]);
    const r = await catchUpEmailBrainIndex(C, "corporate", { batch: 1 });
    // The empty (newest) thread takes the first pass's one slot; that pass was full, so the next one runs and moves past it.
    assert.deepEqual(r, { indexed: 1, brain_down: false });
    assert.equal(docsFor("c-empty").length, 0, "nothing to index, nothing sent");
    assert.ok(deleted.includes("email-thread-c-empty"), "an earlier version with text is taken out, confirmed");
    assert.equal(docsFor("c-text").length, 1, "the thread behind it is indexed in the same run");
    const r2 = await catchUpEmailBrainIndex(C, "corporate", { batch: 1 });
    assert.deepEqual(r2, { indexed: 0, brain_down: false }, "and nothing is left for the next run");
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

await check("the mail poller's Brain step does not wait for the index catch-up", async () => {
    // Waited for, a backlog held the mailbox's tick, and the next mail sync was skipped while it ran.
    const E = "tenant-e";
    backlog(E, "e", 3);
    delayMs = 400;
    const started = Date.now();
    await catchUpBrain(E, "corporate");
    const took = Date.now() - started;
    assert.ok(took < 300, `the step returned after ${took} ms`);
    for (let i = 0; i < 100 && indexed.filter((p) => p.tenant_id === E).length < 3; i++) await new Promise((r) => setTimeout(r, 50));
    delayMs = 0;
    assert.equal(indexed.filter((p) => p.tenant_id === E).length, 3, "and the threads are still indexed");
});

await check("Factory mail reaches Factory's own Brain, one batch a run; Education mail never does", async () => {
    // 2026-11-27: Factory's Assistant answers from its own mail. Its mailbox is the same Gmail account Corporate's index
    // holds, so its backlog trickles (one batch a run) instead of holding the shared embedder.
    for (const d of [1, 2, 3]) thread("tenant-f", "factory", `f-${d}`, d, [`factory mail ${d}`]);
    const first = await catchUpEmailBrainIndex("tenant-f", "factory", { batch: 2 });
    assert.deepEqual(first, { indexed: 2, brain_down: false }, "one pass, though the batch came back full");
    assert.deepEqual(docsFor("f-3").concat(docsFor("f-2")).map((p) => [p.tenant_id, p.product]), [["tenant-f", "factory"], ["tenant-f", "factory"]],
        "newest first, into Factory's namespace");
    assert.equal(docsFor("f-1").length, 0, "the rest waits for the next run");
    assert.deepEqual(await catchUpEmailBrainIndex("tenant-f", "factory", { batch: 2 }), { indexed: 1, brain_down: false });
    assert.equal(docsFor("f-1").length, 1);
    // Corporate's backlog still runs pass after pass in one run.
    for (const d of [1, 2, 3]) thread("tenant-c", "corporate", `c-${d}`, d, [`corporate mail ${d}`]);
    assert.deepEqual(await catchUpEmailBrainIndex("tenant-c", "corporate", { batch: 2 }), { indexed: 3, brain_down: false });

    thread("tenant-e", "education", "e-1", 1, ["education mail"]);
    assert.deepEqual(await catchUpEmailBrainIndex("tenant-e", "education"), { indexed: 0, brain_down: false });
    assert.equal(docsFor("e-1").length, 0);
});

await check("the kill switch stops it and lifting it backfills", async () => {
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
