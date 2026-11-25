/**
 * runtime-stateless.smoke.mjs — an agent runtime that keeps nothing still has the whole conversation.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * 2026-11-08: the agent runtimes moved to the shared GPU server, and the user's rule is that the server stores no data — chat
 * history stays in Core on the laptop. With SHINRAI_RUNTIME_STATELESS=1 Core sends every run its conversation so far
 * (`conversation_history`, the same window local-first mode builds), and a run with no conversation (a routine, the first
 * turn) sends an EMPTY one: Hermes attaches its session store only when the key is absent. Unset, runs are unchanged.
 * The runtime's read channel back to Core gets a listener of its own that serves /internal/read and nothing else, so the
 * reverse tunnel exposes only that key-gated route on the server's loopback.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-stateless-"));
const JWT_SECRET = "stateless-smoke-secret-padded-32c!!";
const RUNTIME_KEY = "r".repeat(64);
process.env.SHINRAI_DB_PATH = join(dir, "s.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";
process.env.SHINRAI_RUNTIME_SERVICE_KEY = "s".repeat(48);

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

const runs = []; // every POST /v1/runs body
let answerNo = 0;
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) return void res.writeHead(401).end();
    if (req.method === "POST" && req.url === "/v1/runs") {
        let raw = "";
        req.on("data", (c) => (raw += c));
        req.on("end", () => {
            runs.push(JSON.parse(raw));
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: "run_s01" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_s01/events") {
        answerNo += 1;
        const answer = `Answer number ${answerNo}.`;
        res.writeHead(200, { "content-type": "text/event-stream" });
        res.write(`data: ${JSON.stringify({ event: "message.delta", delta: answer })}\n\n`);
        res.write(`data: ${JSON.stringify({ event: "run.completed", output: answer })}\n\n`);
        res.end();
        return;
    }
    if (req.method === "POST" && req.url?.endsWith("/stop")) return void res.writeHead(200).end("{}");
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${fakeRuntime.address().port}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;
process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION = `http://127.0.0.1:${fakeRuntime.address().port}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION = RUNTIME_KEY;
process.env.SHINRAI_BRAIN_URL = "http://127.0.0.1:1"; // no Brain: these turns are not grounded

const { buildApp, buildInternalReadApp } = await import("../src/app.ts");
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const token = jwt.sign({ sub: "tenant-corp", scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "application/json" };

async function turn(chatId, message) {
    const res = await fetch(`${BE}/agent/chats/${chatId}/turns`, { method: "POST", headers: H, body: JSON.stringify({ message }) });
    assert.equal(res.status, 200);
    await res.text();
    return runs.at(-1);
}

console.log("runtime-stateless.smoke");

await check("stateless: the first turn sends an empty conversation, the next ones the conversation so far", async () => {
    process.env.SHINRAI_RUNTIME_STATELESS = "1";
    try {
        await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: "chat-s", title: "s" }) });
        const first = await turn("chat-s", "Where is the budget review?");
        assert.deepEqual(first.conversation_history, [], "the key is present (empty), so the runtime opens no session store");
        const second = await turn("chat-s", "And who should get the figures?");
        assert.deepEqual(second.conversation_history, [
            { role: "user", content: "Where is the budget review?" },
            { role: "assistant", content: "Answer number 1." },
        ]);
        const third = await turn("chat-s", "Thanks.");
        assert.equal(third.conversation_history.length, 4);
        assert.equal(third.input, "Thanks.", "the current message rides `input`, never the history");
    } finally {
        delete process.env.SHINRAI_RUNTIME_STATELESS;
    }
});

await check("unset: runs carry no conversation_history (the runtime's own session store, as before)", async () => {
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: "chat-d", title: "d" }) });
    await turn("chat-d", "First question?");
    const second = await turn("chat-d", "Second question?");
    assert.equal(Object.prototype.hasOwnProperty.call(second, "conversation_history"), false);
});

// Found live 2026-11-08: asked which workspace it was in, the Education assistant said "the SHINRAI corporate workspace" and
// offered email and calendar — the one shared persona describes Corporate's tools. Every run now names its product.
await check("every run names its product, so the Education assistant knows it is not Corporate", async () => {
    const corp = await turn("chat-s", "Hello again.");
    assert.match(corp.instructions, /SHINRAI Corporate/);
    const eduToken = jwt.sign({ sub: "tenant-edu", scope: "shinrai:ops:education" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
    const E = { Authorization: `Bearer ${eduToken}`, "x-shinrai-product": "education", "content-type": "application/json" };
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: E, body: JSON.stringify({ chat_id: "chat-e", title: "e" }) });
    const res = await fetch(`${BE}/agent/chats/chat-e/turns`, { method: "POST", headers: E, body: JSON.stringify({ message: "Which workspace is this?" }) });
    assert.equal(res.status, 200);
    await res.text();
    const edu = runs.at(-1);
    assert.match(edu.instructions, /SHINRAI Education/);
    assert.match(edu.instructions, /not available here/i, "it says what this product does NOT have");
    assert.doesNotMatch(edu.instructions, /SHINRAI Corporate\b(?! product)/, "never introduced as Corporate");
});

await check("the runtime's own listener serves /internal/read and nothing else", async () => {
    const internal = buildInternalReadApp().listen(0, "127.0.0.1");
    await new Promise((r) => internal.on("listening", r));
    const base = `http://127.0.0.1:${internal.address().port}`;
    try {
        const noKey = await fetch(`${base}/internal/read/files`, { headers: { "x-shinrai-tenant": "tenant-corp", "x-shinrai-product": "corporate" } });
        assert.equal(noKey.status, 401, "key-gated as on the main port");
        const withKey = await fetch(`${base}/internal/read/files`, {
            headers: { "x-shinrai-service-key": process.env.SHINRAI_RUNTIME_SERVICE_KEY, "x-shinrai-tenant": "tenant-corp", "x-shinrai-product": "corporate" },
        });
        assert.equal(withKey.status, 200);
        for (const path of ["/agent/chats", "/auth/login", "/health", "/"]) {
            const r = await fetch(`${base}${path}`, { headers: H });
            assert.equal(r.status, 404, `${path} must not exist on the runtime's listener`);
        }
    } finally {
        internal.close();
    }
});

server.close();
fakeRuntime.close();
if (failures > 0) {
    console.error(`\nruntime-stateless.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nruntime-stateless.smoke: ALL GREEN");
process.exit(0);
