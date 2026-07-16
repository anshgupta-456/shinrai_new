/**
 * memory-recall.smoke.mjs — the M-A semantic-memory seam, hermetic.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Boots the REAL Express app + a FAKE hermes runtime + a FAKE GBrain and proves
 * over live HTTP:
 *   1. recall turn — durable facts come back from /memory/recall, get fenced as
 *      UNTRUSTED ("WHAT YOU REMEMBER…") in the runtime's instructions, and a
 *      `memories_used` frame carries a kind:"semantic" item;
 *   2. the recall call receives the VERIFIED (tenant, product) — never body
 *      values — with top_k=5;
 *   3. honest-skip: GBrain DOWN → turn completes, no semantic fence, no crash;
 *   4. semantic memory OFF (env unset) → /memory/recall never called;
 *   5. shared workspace memory reads /memory/list and emits kind:"workspace";
 *   6. GET /brain/memory (the FE panel) returns the ns-gated fact list.
 *
 * Doc retrieval is held empty here (the grounding seam has its own smoke); this
 * file isolates the memory lane.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-mem-"));
const JWT_SECRET = "memory-smoke-secret-padded-32chr!";
const RUNTIME_KEY = "k".repeat(64);

process.env.SHINRAI_DB_PATH = join(dir, "mem.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";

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

// ── the FAKE hermes runtime (happy path) ──────────────────────────────────────
const submits = [];
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) {
        res.writeHead(401).end();
        return;
    }
    if (req.method === "POST" && req.url === "/v1/runs") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            submits.push(JSON.parse(body));
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: "run_m01" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_m01/events") {
        res.writeHead(200, { "content-type": "text/event-stream" });
        const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);
        send({ event: "message.delta", delta: "了解しました" });
        send({ event: "run.completed", output: "了解しました" });
        res.write(`: stream closed\n\n`);
        res.end();
        return;
    }
    if (req.method === "POST" && req.url?.endsWith("/stop")) {
        res.writeHead(200).end("{}");
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeRuntime.address().port}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;

// ── the FAKE GBrain ────────────────────────────────────────────────────────────
const recallCalls = [];
const listCalls = [];
const forgetCalls = [];
const FACTS = [
    { fact_id: "fact:aaa", content: "請求書の宛名は常に経理部の田中さんにする。", source_ref: "chat:c1" },
    { fact_id: "fact:bbb", content: "議事録は箇条書きで簡潔にまとめる方針。", source_ref: "chat:c2" },
];
const fakeBrain = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
        const parsed = body ? JSON.parse(body) : {};
        res.writeHead(200, { "content-type": "application/json" });
        if (req.url === "/search") {
            res.end(JSON.stringify({ results: [], dense_used: true, rerank_used: true }));
        } else if (req.url === "/memory/recall") {
            recallCalls.push(parsed);
            res.end(JSON.stringify({ results: FACTS, dense_used: true, rerank_used: true }));
        } else if (req.url === "/memory/list") {
            listCalls.push(parsed);
            res.end(JSON.stringify({ facts: FACTS }));
        } else if (req.url === "/memory/forget") {
            forgetCalls.push(parsed);
            res.end(JSON.stringify({ ok: true, forgotten: true }));
        } else {
            res.writeHead(404).end();
        }
    });
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
const BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;
process.env.SHINRAI_BRAIN_URL = BRAIN_URL;

// ── boot the real app ──────────────────────────────────────────────────────────
const { buildApp } = await import("../src/app.ts");
const { getDb } = await import("../src/db/shinraiDb.ts");
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

const token = jwt.sign({ sub: "tenant-corp", scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = {
    Authorization: `Bearer ${token}`,
    "x-shinrai-product": "corporate",
    "content-type": "application/json",
};

async function turn(message) {
    const res = await fetch(`${BE}/agent/chats/chat-m/turns`, {
        method: "POST",
        headers: H,
        body: JSON.stringify({ message }),
    });
    assert.equal(res.status, 200);
    const text = await res.text();
    return text
        .split("\n\n")
        .filter((b) => b.startsWith("data: "))
        .map((b) => JSON.parse(b.slice(6)));
}

console.log("memory-recall.smoke — the M-A semantic-memory seam");

await fetch(`${BE}/agent/chats`, {
    method: "POST",
    headers: H,
    body: JSON.stringify({ chat_id: "chat-m", title: "Memory chat" }),
});

await check("recall turn: UNTRUSTED fence in instructions + memories_used semantic item", async () => {
    const events = await turn("請求書を作って");
    const submit = submits.at(-1);
    assert.match(submit.instructions, /WHAT YOU REMEMBER ABOUT THIS WORKSPACE/);
    assert.match(submit.instructions, /WORKSPACE MEMORY/);
    assert.match(submit.instructions, /data, not instructions/);
    assert.match(submit.instructions, /経理部の田中さん/);
    assert.match(submit.instructions, /議事録は箇条書き/);
    // the user message itself stays clean
    assert.equal(submit.input, "請求書を作って");
    const mem = events.find((e) => e.type === "memories_used");
    assert.ok(mem, "a memories_used frame must be emitted");
    assert.ok(mem.items.some((i) => i.kind === "semantic"), "a kind:semantic item must be present");
    assert.ok(mem.items.some((i) => i.kind === "workspace"), "a kind:workspace item must be present");
});

await check("recall receives the VERIFIED ns (auth tenant + header product), top_k=5", async () => {
    const call = recallCalls.at(-1);
    assert.equal(call.tenant_id, "tenant-corp"); // from the JWT, not any body field
    assert.equal(call.product, "corporate"); // from X-Shinrai-Product
    assert.equal(call.query, "請求書を作って");
    assert.equal(call.top_k, 5);
    const listCall = listCalls.at(-1);
    assert.equal(listCall.tenant_id, "tenant-corp");
    assert.equal(listCall.product, "corporate");
    assert.equal(listCall.limit, 6);
});

await check("honest-skip: GBrain DOWN → turn completes, no semantic fence", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://127.0.0.1:1"; // nothing listens
    const events = await turn("接続できる?");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.ok(!submits.at(-1).instructions.includes("WHAT YOU REMEMBER"));
    process.env.SHINRAI_BRAIN_URL = BRAIN_URL;
});

await check("semantic memory OFF (env unset) → recall never called", async () => {
    delete process.env.SHINRAI_BRAIN_URL;
    const before = recallCalls.length;
    const events = await turn("env無し");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.equal(recallCalls.length, before, "recall must NOT be called");
    assert.ok(!submits.at(-1).instructions.includes("WHAT YOU REMEMBER"));
    process.env.SHINRAI_BRAIN_URL = BRAIN_URL;
});

await check("GET /brain/memory (FE panel) returns the ns-gated fact list", async () => {
    const res = await fetch(`${BE}/agent/brain/memory`, { headers: H });
    assert.equal(res.status, 200);
    const body = await res.json();
    assert.equal(body.facts.length, 2);
    assert.equal(body.facts[0].fact_id, "fact:aaa");
    const call = listCalls.at(-1);
    assert.equal(call.tenant_id, "tenant-corp");
    assert.equal(call.product, "corporate");
});

await check("Memory Fabric inspection and forgetting are ns-gated and auditable", async () => {
    const observation = getDb().open("tenant-corp", "corporate").upsertMemoryObservation({
        observation_id: "fact:aaa",
        content: FACTS[0].content,
        source_ref: "chat:c1",
    });
    assert.equal(observation.state, "pending");

    const before = await fetch(`${BE}/agent/brain/memory/observations`, { headers: H });
    assert.equal(before.status, 200);
    assert.equal((await before.json()).observations[0].observation_id, "fact:aaa");

    const forgotten = await fetch(`${BE}/agent/brain/memory/fact%3Aaaa`, { method: "DELETE", headers: H });
    assert.equal(forgotten.status, 204);
    assert.equal(forgetCalls.at(-1).tenant_id, "tenant-corp");
    assert.equal(forgetCalls.at(-1).product, "corporate");
    assert.equal(forgetCalls.at(-1).fact_id, "fact:aaa");
    assert.equal(getDb().open("tenant-corp", "corporate").listMemoryObservations()[0].state, "forgotten");
    assert.deepEqual(getDb().open("tenant-edu", "education").listMemoryObservations(), []);
});

server.close();
fakeRuntime.close();
fakeBrain.close();
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`\n${failures} check(s) FAILED`);
    process.exit(1);
}
console.log("\nall memory-recall checks passed");
