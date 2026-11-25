/**
 * projects-turn-memory.smoke.mjs — a project page's turn remembers only the project.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Live 2026-11-24: asked from the "Internship applications" project, the Assistant answered with "your workspace memory
 * notes … HDFC Bank maintenance" — durable memory learned in unrelated chats reached a turn whose tools were limited to
 * one project. Boots the REAL app, a FAKE runtime and a FAKE GBrain, and pins what each turn sends the runtime:
 *   - an ordinary turn gets every memory, workspace fact, handover and open action, exactly as before;
 *   - a project turn keeps only durable facts learned in the project's own chats, only open actions on the project's
 *     own emails and meetings, and no handovers between page assistants (they are about the whole workspace).
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-prjmem-"));
const JWT_SECRET = "project-memory-secret-padded-32c!";
const RUNTIME_KEY = "k".repeat(64);
const T = "tenant-corp";
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";
process.env.SHINRAI_CONDUCTOR = "0";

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

// ── the fake runtime: records each run body ────────────────────────────────────
const submits = [];
let runs = 0;
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) return void res.writeHead(401).end();
    if (req.method === "POST" && req.url === "/v1/runs") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            submits.push(JSON.parse(body));
            runs += 1;
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: `run_p${runs}` }));
        });
        return;
    }
    if (req.method === "GET" && /^\/v1\/runs\/run_p\d+\/events$/.test(req.url ?? "")) {
        res.writeHead(200, { "content-type": "text/event-stream" });
        res.write(`data: ${JSON.stringify({ event: "message.delta", delta: "ok" })}\n\n`);
        res.write(`data: ${JSON.stringify({ event: "run.completed", output: "ok" })}\n\n`);
        res.end();
        return;
    }
    if (req.method === "POST" && req.url?.endsWith("/stop")) return void res.writeHead(200).end("{}");
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeRuntime.address().port}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;

// ── the fake GBrain: one fact learned in a project chat, two learned elsewhere ─
const recallCalls = [];
const FACTS = [
    { fact_id: "fact:other", content: "HDFC Bank maintenance is on 14 November.", source_ref: "chat:chat-elsewhere" },
    { fact_id: "fact:proj", content: "The KorInno interview was moved online.", source_ref: "chat:chat-old" },
    { fact_id: "fact:none", content: "The user prefers short answers.", source_ref: "" },
    { fact_id: "fact:this", content: "Galoy asked for a portfolio link.", source_ref: "chat:chat-project" },
];
const fakeBrain = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
        const parsed = body ? JSON.parse(body) : {};
        res.writeHead(200, { "content-type": "application/json" });
        if (req.url === "/search") res.end(JSON.stringify({ results: [] }));
        else if (req.url === "/memory/recall") {
            recallCalls.push(parsed);
            res.end(JSON.stringify({ results: FACTS }));
        } else if (req.url === "/memory/list") res.end(JSON.stringify({ facts: FACTS }));
        else res.end("{}");
    });
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { coreProjectsDb, createProject, addItemManually } = await import("../src/lib/projects/store.ts");

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const token = jwt.sign({ sub: T, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "application/json" };

// ── the workspace: two threads, one handover, an open action on each thread ────
const corp = getDb().open(T, "corporate");
for (const [id, subject] of [["t-in", "KorInno interview"], ["t-out", "HDFC card statement"]]) {
    corp.upsertInboxThread({ thread_id: id, account_id: "acc", subject, last_message_at: "2026-11-20T03:00:00Z" });
    corp.upsertInboxMessage({ message_id: `m-${id}`, thread_id: id, from_addr: "a@b.com", sent_at: "2026-11-20T03:00:00Z", body_text: subject });
}
corp.upsertAgentArtifact({ artifact_id: "ho-1", from_persona: "inbox", to_persona: "assistant", content: "⇄ Handover from inbox: Pay the HDFC credit card bill" });
const now = "2026-11-20T03:00:00.000Z";
for (const [id, thread, title] of [["act-in", "t-in", "Confirm the KorInno interview link"], ["act-out", "t-out", "Pay the HDFC card bill"]]) {
    corp.upsertAction({
        tenant_id: T, product: "corporate", id, title, description: title, action_type: "reply", source: "Gmail",
        source_connector: "gmail", source_reference: JSON.stringify({ kind: "email_thread", id: thread }), owner: "me@x.com",
        assignee: "me@x.com", priority: "normal", deadline: null, created_at: now, updated_at: now, status: "suggested",
        confidence: 0.9, evidence: JSON.stringify([{ kind: "message", ref: `m-${thread}` }]), reasoning: "asked", suggested_by: "deterministic",
        accepted_by: null, completed_at: null,
    });
}
for (const id of ["chat-old", "chat-plain", "chat-project"]) {
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: id, title: id }) });
}
const ns = { tenant: T, product: "corporate" };
const db = coreProjectsDb();
const pid = createProject(db, ns, { name: "Internship applications", auto_sort: false }, "u").project_id;
addItemManually(db, ns, pid, "email_thread", "t-in", "u");
addItemManually(db, ns, pid, "chat", "chat-old", "u");

async function turn(chatId, message, project) {
    const r = await fetch(`${BE}/agent/chats/${chatId}/turns`, {
        method: "POST",
        headers: H,
        body: JSON.stringify({ message, ...(project ? { project_id: pid } : {}) }),
    });
    assert.equal(r.status, 200);
    const events = (await r.text()).split("\n\n").filter((b) => b.startsWith("data: ")).map((b) => JSON.parse(b.slice(6)));
    return { submit: submits.at(-1), events, recall: recallCalls.at(-1) };
}

console.log("project turn memory:");

const plain = await turn("chat-plain", "What should I do today?", false);
const proj = await turn("chat-project", "What should I do today?", true);

await check("an ordinary turn: every memory, handover and open action, as before", async () => {
    const s = plain.submit.instructions;
    for (const t of ["HDFC Bank maintenance", "KorInno interview was moved online", "prefers short answers", "TEAM MEMORY", "Pay the HDFC credit card bill", "Confirm the KorInno interview link", "Pay the HDFC card bill"]) {
        assert.ok(s.includes(t), `missing from an ordinary turn: ${t}`);
    }
    assert.equal(plain.recall.top_k, 5);
});

await check("a project turn: only facts learned in the project's own chats", async () => {
    const s = proj.submit.instructions;
    assert.ok(proj.submit.read_scope, "this is a project turn");
    assert.ok(s.includes("KorInno interview was moved online"), "the project chat's fact is kept");
    assert.ok(s.includes("Galoy asked for a portfolio link"), "a fact learned earlier in this same chat is kept");
    assert.ok(!s.includes("HDFC Bank maintenance"), "a fact from an unrelated chat is not");
    assert.ok(!s.includes("prefers short answers"), "a fact with no source chat is not");
    // asked for more, because most of the nearest facts are filtered away
    assert.ok(proj.recall.top_k > 5, `recall top_k ${proj.recall.top_k}`);
    const mem = proj.events.find((e) => e.type === "memories_used");
    assert.ok(mem?.items.some((i) => i.kind === "semantic"), "the kept fact still shows as a memory used");
});

await check("a project turn: no handovers, and only open actions on the project's own items", async () => {
    const s = proj.submit.instructions;
    assert.ok(!s.includes("TEAM MEMORY") && !s.includes("Pay the HDFC credit card bill"), "no handover");
    assert.ok(s.includes("Confirm the KorInno interview link"), "the project thread's action is kept");
    assert.ok(!s.includes("Pay the HDFC card bill"), "another thread's action is not");
});

await check("history shows what the user typed, not the page context Core attached for the model", async () => {
    // Live 2026-11-25: the project dock's history showed "<<<UNTRUSTED-PAGE-CONTEXT — …>>>" and the 40-line overview
    // under an earlier question.
    assert.match(proj.submit.input ?? proj.submit.instructions, /UNTRUSTED-PAGE-CONTEXT|Project: Internship applications/);
    const r = await fetch(`${BE}/agent/chats/chat-project/turns`, { headers: H });
    const turns = (await r.json()).turns;
    const asked = turns.filter((t) => t.role === "user").map((t) => t.content);
    assert.deepEqual(asked, ["What should I do today?"]);
});

server.close();
fakeRuntime.close();
fakeBrain.close();
try {
    rmSync(dir, { recursive: true, force: true });
} catch {
    /* Windows may hold the db a moment longer */
}
if (failures) {
    console.error(`project turn memory: ${failures} failure(s)`);
    process.exit(1);
}
console.log("project turn memory: all passed");
process.exit(0);
