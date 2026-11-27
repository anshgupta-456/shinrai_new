/**
 * projects-read-scope.smoke.mjs — a project page's turn: the runtime's read tools see only that project.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The real read channel (`/internal/read`, the routes the Assistant's mail / calendar / files / Brain tools call) with a
 * fake GBrain. Pinned: no scope header → the whole namespace, exactly as before; Core's scope → only the project's
 * threads, messages, search hits, events, files (and its meetings' transcripts) and Brain documents; a scope Core did not
 * issue, one that expired, one malformed, or one issued to another namespace is REFUSED (403), never read as "no scope".
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dir = mkdtempSync(join(tmpdir(), "shinrai-readscope-"));
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SUPABASE_JWT_SECRET = "a".repeat(48);
const SERVICE_KEY = "k".repeat(48);
process.env.SHINRAI_RUNTIME_SERVICE_KEY = SERVICE_KEY;

// A fake GBrain that records what it was asked to search inside.
const brainCalls = [];
const brain = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
        const j = JSON.parse(body || "{}");
        brainCalls.push(j);
        const ids = j.document_ids ?? (j.document_id ? [j.document_id] : ["email-thread-t-out", "email-thread-t-in"]);
        res.setHeader("content-type", "application/json");
        res.end(JSON.stringify({
            results: ids.map((d, i) => ({ chunk_id: `${d}:chunk:0`, document_id: d, title: d, chunk_index: 0, content: "x", char_start: 0, char_end: 1, page_start: 1, page_end: 1, evidence_type: "chunk", table_index: null, bbox: null, score: 1 - i * 0.1 })),
        }));
    });
});
await new Promise((r) => brain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${brain.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { coreProjectsDb, createProject, addItemManually } = await import("../src/lib/projects/store.ts");
const { mintReadScope, READ_SCOPE_TTL_MS } = await import("../src/lib/projects/readScope.ts");

const T = "tenant-rs";
const corp = getDb().open(T, "corporate");
for (const [id, subject] of [["t-in", "Orion budget"], ["t-out", "Lunch on Friday"]]) {
    corp.upsertInboxThread({ thread_id: id, account_id: "acc", subject, last_message_at: "2026-11-20T03:00:00Z" });
    corp.upsertInboxMessage({ message_id: `m-${id}`, thread_id: id, from_addr: "a@b.com", sent_at: "2026-11-20T03:00:00Z", body_text: `budget notes for ${subject}` });
}
for (const [id, title] of [["ev-in", "Orion review"], ["ev-out", "Dentist"]]) {
    corp.upsertCalendarEvent({ event_id: id, cal_id: "c", title, starts_at: "2026-11-21T09:00:00Z", ends_at: "2026-11-21T10:00:00Z" });
}
corp.insertFile({ file_id: "f-in", name: "orion-deck.pdf", kind: "doc", folder: "/", size_bytes: 1, meta: "{}" });
corp.insertFile({ file_id: "f-out", name: "budget-personal.pdf", kind: "doc", folder: "/", size_bytes: 1, meta: "{}" });
corp.insertFile({ file_id: "tr-in", name: "transcript:ev-in", kind: "transcript", folder: "/", size_bytes: 1, meta: JSON.stringify({ meeting_id: "ev-in" }) });

const db = coreProjectsDb();
const ns = { tenant: T, product: "corporate" };
const pid = createProject(db, ns, { name: "Orion", auto_sort: false }, "u").project_id;
for (const [kind, id] of [["email_thread", "t-in"], ["file", "f-in"], ["meeting", "ev-in"]]) addItemManually(db, ns, pid, kind, id, "u");

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}/internal/read`;
const H = (scope, over = {}) => ({
    "x-shinrai-service-key": SERVICE_KEY,
    "x-shinrai-tenant": T,
    "x-shinrai-product": "corporate",
    ...(scope ? { "x-shinrai-read-scope": scope } : {}),
    ...over,
});
const get = async (path, scope, over) => {
    const r = await fetch(`${BE}${path}`, { headers: H(scope, over) });
    return { status: r.status, json: await r.json().catch(() => null) };
};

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

console.log("project read scope:");
const scope = mintReadScope(ns, pid);

await check("no scope header: the whole namespace, as before", async () => {
    assert.deepEqual((await get("/inbox/threads")).json.threads.map((t) => t.thread_id).sort(), ["t-in", "t-out"]);
    assert.equal((await get("/inbox/threads/t-out/messages")).status, 200);
    assert.equal((await get("/files/f-out/text")).status, 200);
    brainCalls.length = 0;
    await get("/brain/search?q=budget");
    assert.equal(brainCalls[0].document_ids, undefined);
});

await check("scoped: mail list, thread, and search show only the project's threads", async () => {
    assert.deepEqual((await get("/inbox/threads", scope)).json.threads.map((t) => t.thread_id), ["t-in"]);
    assert.equal((await get("/inbox/threads/t-in/messages", scope)).status, 200);
    assert.equal((await get("/inbox/threads/t-out/messages", scope)).status, 404);
    assert.deepEqual((await get("/inbox/search?q=budget", scope)).json.messages.map((m) => m.thread_id), ["t-in"]);
});

await check("a search with alternatives finds each, as written, and keeps the project's wall", async () => {
    // Live 2026-11-26: `not selected | not shortlisted | …` was matched as one string, found nothing, and the answer said
    // no company had rejected the user.
    const q = (s) => `/inbox/search?q=${encodeURIComponent(s)}`;
    assert.deepEqual((await get(q("for Orion | for Lunch"))).json.messages.map((m) => m.thread_id).sort(), ["t-in", "t-out"]);
    assert.deepEqual((await get(q('"for Lunch" OR "for Orion"'), scope)).json.messages.map((m) => m.thread_id), ["t-in"]);
    assert.deepEqual((await get(q("Orion Friday"))).json.messages, [], "words without an alternative are still one text");
});

await check("scoped: calendar, files, the meeting's transcript, and file text", async () => {
    const ev = await get("/calendar/events?from=2026-11-01T00:00:00Z&to=2026-12-01T00:00:00Z", scope);
    assert.deepEqual(ev.json.events.map((e) => e.event_id), ["ev-in"]);
    // Free-slot finding still sees every meeting's time (a slot is free only if nothing holds it) — and nothing else.
    const busy = await get("/calendar/events?from=2026-11-01T00:00:00Z&to=2026-12-01T00:00:00Z&busy=1", scope);
    assert.equal(busy.json.events.length, 2);
    assert.deepEqual(Object.keys(busy.json.events[0]).sort(), ["ends_at", "starts_at"], "no title, id or attendees from outside the project");
    assert.deepEqual((await get("/files", scope)).json.files.map((f) => f.file_id).sort(), ["f-in", "tr-in"]);
    assert.deepEqual((await get("/files?q=budget", scope)).json.files, [], "a file outside the project is not found by name either");
    assert.equal((await get("/files/f-out/text", scope)).status, 404);
});

await check("scoped: the Brain searches only the project's documents", async () => {
    brainCalls.length = 0;
    const r = await get("/brain/search?q=budget", scope);
    assert.equal(r.status, 200);
    assert.deepEqual(brainCalls[0].document_ids.sort(), ["email-thread-t-in", "f-in", "tr-in"]);
    assert.equal((await get("/brain/search?q=budget&document_id=f-out", scope)).status, 404);
});

await check("a scope Core did not issue, a malformed one, another namespace's, or an expired one is refused", async () => {
    assert.equal((await get("/inbox/threads", `rs_${"0".repeat(32)}`)).status, 403);
    assert.equal((await get("/inbox/threads", "rs_short")).status, 403);
    const eduScope = mintReadScope({ tenant: T, product: "education" }, pid);
    assert.equal((await get("/inbox/threads", eduScope)).status, 403, "issued for Education, presented with Corporate");
    const otherTenant = mintReadScope({ tenant: "tenant-other", product: "corporate" }, pid);
    assert.equal((await get("/inbox/threads", otherTenant)).status, 403, "issued to another tenant");
    const old = mintReadScope(ns, pid, Date.now() - READ_SCOPE_TTL_MS - 1000);
    const r = await get("/inbox/threads", old);
    assert.equal(r.status, 403);
    assert.equal(r.json.reason, "expired");
});

server.close();
brain.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows may hold the db a moment longer */
}
if (failures) {
    console.error(`project read scope: ${failures} failure(s)`);
    process.exit(1);
}
console.log("project read scope: all passed");
