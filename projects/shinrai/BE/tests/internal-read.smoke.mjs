/**
 * internal-read.smoke.mjs — the runtime→BE read channel is fail-closed,
 * key-gated, tunnel-cut, ns-walled and edge-truncated (P9·4 task 3).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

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

server.close();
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
