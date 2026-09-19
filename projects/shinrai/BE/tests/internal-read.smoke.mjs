/**
 * internal-read.smoke.mjs — the runtime→BE read channel is fail-closed,
 * key-gated, tunnel-cut, ns-walled and edge-truncated (P9·4 task 3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createServer } from "node:http";

const dir = mkdtempSync(join(tmpdir(), "shinrai-iread-"));
process.env.SHINRAI_DB_PATH = join(dir, "iread.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
const SERVICE_KEY = "k".repeat(48);

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");

const corp = getDb().open("tenant-ir", "corporate");
corp.upsertInboxThread({
    thread_id: "t-1",
    account_id: "acc-1",
    subject: "見積もり",
    last_message_at: "2026-06-12T03:00:00Z",
});
corp.upsertInboxMessage({
    message_id: "m-1",
    thread_id: "t-1",
    from_addr: "sato@example.co.jp",
    sent_at: "2026-06-12T03:00:00Z",
    body_text: "本文".repeat(5000), // 10k chars — must be edge-truncated
});
corp.upsertCalendarEvent({
    event_id: "e-1",
    cal_id: "c-1",
    title: "定例",
    starts_at: "2026-06-12T09:00:00Z",
    ends_at: "2026-06-12T10:00:00Z",
});

// E0.1 document read surface: one file per namespace, so every doc assertion
// below also proves the Edu⟂Corp wall on the SAME id space.
corp.insertFile({
    file_id: "corp-doc-1",
    name: "契約書.pdf",
    kind: "contract",
    folder: "/",
    size_bytes: 2048,
    meta: "{}",
});
const edu = getDb().open("tenant-ir", "education");
edu.insertFile({
    file_id: "edu-sub-1",
    name: "answer-sheet-01.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 4096,
    meta: "{}",
});
edu.insertFile({
    file_id: "edu-rubric-1",
    name: "rubric.pdf",
    kind: "exam_source",
    folder: "/rubrics",
    size_bytes: 512,
    meta: "{}",
});

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

const H = (over = {}) => ({
    "x-shinrai-service-key": SERVICE_KEY,
    "x-shinrai-tenant": "tenant-ir",
    "x-shinrai-product": "corporate",
    ...over,
});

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

await check("unconfigured key → every route 503s (fail-closed)", async () => {
    delete process.env.SHINRAI_RUNTIME_SERVICE_KEY;
    const r = await fetch(`${BE}/internal/read/inbox/threads`, { headers: H() });
    assert.equal(r.status, 503);
});

process.env.SHINRAI_RUNTIME_SERVICE_KEY = SERVICE_KEY;

await check("wrong key → 401; short key env → 503", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/threads`, {
        headers: H({ "x-shinrai-service-key": "x".repeat(48) }),
    });
    assert.equal(r.status, 401);
    process.env.SHINRAI_RUNTIME_SERVICE_KEY = "short";
    const r2 = await fetch(`${BE}/internal/read/inbox/threads`, { headers: H() });
    assert.equal(r2.status, 503);
    process.env.SHINRAI_RUNTIME_SERVICE_KEY = SERVICE_KEY;
});

await check("tunnel-marked request → 404 even WITH the right key", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/threads`, {
        headers: H({ "cf-ray": "deadbeef-NRT" }),
    });
    assert.equal(r.status, 404);
});

await check("happy path: threads + messages (edge truncation)", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/threads`, { headers: H() });
    assert.equal(r.status, 200);
    const { threads } = await r.json();
    assert.equal(threads.length, 1);
    const r2 = await fetch(`${BE}/internal/read/inbox/threads/t-1/messages`, { headers: H() });
    const { messages } = await r2.json();
    assert.equal(messages.length, 1);
    assert.ok(messages[0].body_text.length < 4100, "body must be truncated at the edge");
    assert.ok(messages[0].body_text.endsWith("…[truncated]"));
});

await check("search + calendar window", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/search?q=${encodeURIComponent("本文")}`, { headers: H() });
    assert.equal((await r.json()).messages.length, 1);
    const r2 = await fetch(
        `${BE}/internal/read/calendar/events?from=2026-06-12T00:00:00Z&to=2026-06-13T00:00:00Z`,
        { headers: H() },
    );
    assert.equal((await r2.json()).events.length, 1);
});

await check("ns wall: edu product + foreign tenant see nothing / 404", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/threads`, {
        headers: H({ "x-shinrai-product": "education" }),
    });
    assert.equal((await r.json()).threads.length, 0);
    const r2 = await fetch(`${BE}/internal/read/inbox/threads/t-1/messages`, {
        headers: H({ "x-shinrai-tenant": "tenant-other" }),
    });
    assert.equal(r2.status, 404);
});

await check("invalid product / missing tenant → 422", async () => {
    const r = await fetch(`${BE}/internal/read/inbox/threads`, {
        headers: H({ "x-shinrai-product": "corp" }),
    });
    assert.equal(r.status, 422);
    const r2 = await fetch(`${BE}/internal/read/inbox/threads`, {
        headers: H({ "x-shinrai-tenant": "" }),
    });
    assert.equal(r2.status, 422);
});

// ── E0.1: the document read surface ────────────────────────────────────────
const EDU = (over = {}) => H({ "x-shinrai-product": "education", ...over });

await check("files: ns-scoped list + kind filter", async () => {
    const r = await fetch(`${BE}/internal/read/files`, { headers: EDU() });
    assert.equal(r.status, 200);
    const { files, count } = await r.json();
    assert.equal(count, 2, "education sees its 2 files");
    assert.ok(files.every((f) => f.file_id !== "corp-doc-1"), "never a corporate file");
    const r2 = await fetch(`${BE}/internal/read/files?kind=submission`, { headers: EDU() });
    const { files: subs } = await r2.json();
    assert.equal(subs.length, 1);
    assert.equal(subs[0].file_id, "edu-sub-1");
    assert.equal(subs[0].name, "answer-sheet-01.pdf");
});

await check("files: the corporate ns sees only its own", async () => {
    const { files } = await (await fetch(`${BE}/internal/read/files`, { headers: H() })).json();
    assert.equal(files.length, 1);
    assert.equal(files[0].file_id, "corp-doc-1");
});

await check("file text: own id → 200 paged shape; GBrain absent → empty, not a throw", async () => {
    const r = await fetch(`${BE}/internal/read/files/edu-sub-1/text`, { headers: EDU() });
    assert.equal(r.status, 200);
    const body = await r.json();
    assert.equal(body.file_id, "edu-sub-1");
    assert.equal(body.kind, "submission");
    assert.equal(body.total_chars, 0, "no GBrain configured → fail-soft empty");
    assert.equal(body.next_offset, null);
});

await check("file text: foreign ns id → 404-as-separation (never reaches GBrain)", async () => {
    // Positive control in THE SAME check: a missing route 404s everyone, which
    // used to make this assertion pass vacuously (E-010). Own-ns 200 first
    // proves the text path exists; then foreign ids must still 404.
    const own = await fetch(`${BE}/internal/read/files/edu-sub-1/text`, { headers: EDU() });
    assert.equal(own.status, 200, "positive control: the text route must exist");
    const r = await fetch(`${BE}/internal/read/files/corp-doc-1/text`, { headers: EDU() });
    assert.equal(r.status, 404);
    const r2 = await fetch(`${BE}/internal/read/files/edu-sub-1/text`, { headers: H() });
    assert.equal(r2.status, 404, "corporate must not read an education submission");
});

await check("brain search: q required; foreign document_id scope → 404", async () => {
    const r = await fetch(`${BE}/internal/read/brain/search`, { headers: EDU() });
    assert.equal(r.status, 422);
    const r2 = await fetch(
        `${BE}/internal/read/brain/search?q=rubric&document_id=corp-doc-1`,
        { headers: EDU() },
    );
    assert.equal(r2.status, 404, "a scope id the ns does not own is refused, not forwarded");
});

await check("brain search: own scope id is accepted (grounding off → empty results)", async () => {
    const r = await fetch(
        `${BE}/internal/read/brain/search?q=${encodeURIComponent("配点")}&document_id=edu-sub-1`,
        { headers: EDU() },
    );
    assert.equal(r.status, 200);
    assert.deepEqual((await r.json()).results, []);
});

// A stub GBrain, so the paging arithmetic is proven on real text rather than
// on the fail-soft empty path. 9000 chars > BODY_CAP(4000) → exactly 3 pages.
const DOC_CHARS = 9000;
const stubBrain = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
        res.setHeader("Content-Type", "application/json");
        if (req.url === "/document/text") {
            const { document_id } = JSON.parse(body || "{}");
            res.end(JSON.stringify({
                ok: true,
                document_id,
                text: "答".repeat(DOC_CHARS),
                char_count: DOC_CHARS,
                truncated: false,
            }));
            return;
        }
        res.end(JSON.stringify({ results: [] }));
    });
}).listen(0, "127.0.0.1");
await new Promise((r) => stubBrain.on("listening", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${stubBrain.address().port}`;

await check("file text: pages a long document exactly, then stops", async () => {
    const pages = [];
    let offset = 0;
    for (let guard = 0; guard < 10; guard++) {
        const r = await fetch(`${BE}/internal/read/files/edu-sub-1/text?offset=${offset}`, {
            headers: EDU(),
        });
        assert.equal(r.status, 200);
        const body = await r.json();
        assert.equal(body.total_chars, DOC_CHARS);
        assert.ok(body.text.length <= 4000, "no page may exceed the channel's edge cap");
        pages.push(body.text);
        if (body.next_offset === null) break;
        assert.equal(body.next_offset, offset + body.text.length, "next_offset must be contiguous");
        offset = body.next_offset;
    }
    assert.equal(pages.length, 3, "9000 chars at a 4000 cap = 3 pages");
    assert.equal(pages.join("").length, DOC_CHARS, "pages reassemble the whole document, no gaps or overlap");
    assert.equal(pages.join(""), "答".repeat(DOC_CHARS));
});

await check("file text: an offset past the end returns empty, not an error", async () => {
    const r = await fetch(`${BE}/internal/read/files/edu-sub-1/text?offset=99999`, { headers: EDU() });
    assert.equal(r.status, 200);
    const body = await r.json();
    assert.equal(body.text, "");
    assert.equal(body.next_offset, null);
});

delete process.env.SHINRAI_BRAIN_URL;

await check("doc routes inherit the channel's gates (key + tunnel cut)", async () => {
    const r = await fetch(`${BE}/internal/read/files`, {
        headers: EDU({ "x-shinrai-service-key": "x".repeat(48) }),
    });
    assert.equal(r.status, 401);
    const r2 = await fetch(`${BE}/internal/read/files/edu-sub-1/text`, {
        headers: EDU({ "cf-ray": "deadbeef-NRT" }),
    });
    assert.equal(r2.status, 404, "tunnel-marked request must not reach a document");
});

server.close();
stubBrain.close();
// Close the singleton before removing its directory. POSIX unlinks an open file happily,
// so this was invisible on Linux; Windows refuses with EBUSY and the smoke died on teardown
// after every assertion had already passed.
getDb().close();
rmSync(dir, { recursive: true, force: true });
if (failures > 0) {
    console.error(`\ninternal-read.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninternal-read.smoke: ALL GREEN");
