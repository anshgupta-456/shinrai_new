/**
 * turn.smoke.mjs — the BE↔hermes adapter contract (P4·4d), hermetic.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Boots the REAL Express app + a FAKE hermes runtime (implements the verified
 * /v1/runs contract: 202 {run_id}; data-only SSE with the event name inside the
 * JSON; keepalive comments) and proves, over live HTTP:
 *   1. happy path — run_started → thinking_delta → tool frames → text_delta* →
 *      message → run_finished, every frame seq-stamped + schema-valid;
 *   2. the runtime receives the Bearer key + persona instructions + stable session;
 *   3. chat preview persisted after the final message;
 *   4. fail-closed: unconfigured product → plain HTTP 503 (no stream);
 *   5. 404-as-separation: a cross-ns chat id never reaches the runtime;
 *   6. run.failed → run_error{agent_failed};
 *   7. unreachable runtime (env set, nothing listening) → run_error{runtime_unreachable}.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-turn-"));
const JWT_SECRET = "turn-smoke-secret";
const RUNTIME_KEY = "k".repeat(64);

process.env.SHINRAI_DB_PATH = join(dir, "turn.db");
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

// ── the FAKE hermes runtime ──────────────────────────────────────────────────
const runtimeCalls = [];
let scriptMode = "happy"; // happy | failed
const fakeRuntime = createServer((req, res) => {
    const auth = req.headers.authorization ?? "";
    if (auth !== `Bearer ${RUNTIME_KEY}`) {
        res.writeHead(401, { "content-type": "application/json" });
        res.end(JSON.stringify({ error: { code: "invalid_api_key" } }));
        return;
    }
    if (req.method === "POST" && req.url === "/v1/runs") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            runtimeCalls.push({ kind: "submit", body: JSON.parse(body) });
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: "run_fake01", status: "started" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_fake01/events") {
        runtimeCalls.push({ kind: "events" });
        res.writeHead(200, { "content-type": "text/event-stream" });
        const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);
        res.write(`: keepalive\n\n`);
        if (scriptMode === "happy") {
            send({ event: "reasoning.available", run_id: "run_fake01", timestamp: 1, text: "considering…" });
            send({ event: "tool.started", run_id: "run_fake01", timestamp: 2, tool: "memory", preview: "recalling" });
            send({ event: "tool.completed", run_id: "run_fake01", timestamp: 3, tool: "memory", duration: 0.123, error: false });
            send({ event: "message.delta", run_id: "run_fake01", timestamp: 4, delta: "こんにちは、" });
            send({ event: "message.delta", run_id: "run_fake01", timestamp: 5, delta: "SHINRAIです。" });
            send({ event: "run.completed", run_id: "run_fake01", timestamp: 6, output: "こんにちは、SHINRAIです。", usage: { input_tokens: 10, output_tokens: 5, total_tokens: 15 } });
        } else {
            send({ event: "run.failed", run_id: "run_fake01", timestamp: 2, error: "genius exploded" });
        }
        res.write(`: stream closed\n\n`);
        res.end();
        return;
    }
    if (req.method === "POST" && req.url?.endsWith("/stop")) {
        runtimeCalls.push({ kind: "stop" });
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ run_id: "run_fake01", status: "stopping" }));
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
const runtimePort = fakeRuntime.address().port;

process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${runtimePort}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;
// education deliberately UNCONFIGURED (fail-closed case), reconfigured in test 7.

// ── boot the real app ────────────────────────────────────────────────────────
const { buildApp } = await import("../src/app.ts");
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const bePort = server.address().port;
const BE = `http://127.0.0.1:${bePort}`;

const token = jwt.sign({ sub: "tenant-corp" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = (product) => ({
    Authorization: `Bearer ${token}`,
    "x-shinrai-product": product,
    "content-type": "application/json",
});

async function readSse(res) {
    const text = await res.text();
    return text
        .split("\n\n")
        .filter((b) => b.startsWith("data: "))
        .map((b) => JSON.parse(b.slice(6)));
}

console.log("turn.smoke — BE↔hermes adapter contract");

// Seed one corporate chat through the real route.
await fetch(`${BE}/agent/chats`, {
    method: "POST",
    headers: H("corporate"),
    body: JSON.stringify({ chat_id: "chat-1", title: "Smoke chat" }),
});

await check("happy path: full ShinraiEvent stream, ordered + stamped", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "こんにちは" }),
    });
    assert.equal(res.status, 200);
    assert.match(res.headers.get("content-type") ?? "", /text\/event-stream/);
    const events = await readSse(res);
    const types = events.map((e) => e.type);
    assert.deepEqual(types, [
        "run_started",
        "thinking_delta",
        "tool_call_start",
        "tool_call_done",
        "text_delta",
        "text_delta",
        "message",
        "run_finished",
    ]);
    assert.equal(events[0].run_id, "run_fake01");
    assert.equal(events[0].persona, "assistant");
    assert.equal(events[1].delta, "considering…");
    assert.equal(events[2].name, "memory");
    assert.equal(events[3].ok, true);
    assert.equal(events[3].elapsed_ms, 123);
    assert.equal(events[6].content, "こんにちは、SHINRAIです。");
    // seq strictly monotone from 0; ts present
    events.forEach((e, i) => {
        assert.equal(e.seq, i);
        assert.ok(typeof e.ts === "string" && e.ts.length > 0);
    });
});

await check("runtime received key, persona instructions, stable session", async () => {
    const submit = runtimeCalls.find((c) => c.kind === "submit");
    assert.ok(submit, "runtime must have been called");
    assert.equal(submit.body.input, "こんにちは");
    assert.match(submit.body.instructions, /SHINRAI Assistant persona/);
    assert.equal(submit.body.session_id, "tenant-corp--chat-1");
});

await check("chat preview persisted after the final message", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1`, { headers: H("corporate") });
    const { chat } = await res.json();
    assert.equal(chat.last_turn_preview, "こんにちは、SHINRAIです。");
});

await check("fail-closed: unconfigured product → plain HTTP 503, runtime untouched", async () => {
    const before = runtimeCalls.length;
    // The edu chat must exist in the edu ns for the route to reach the runtime
    // resolution step at all — create it, then expect 503.
    await fetch(`${BE}/agent/chats`, {
        method: "POST",
        headers: H("education"),
        body: JSON.stringify({ chat_id: "chat-edu", title: "Edu chat" }),
    });
    const res = await fetch(`${BE}/agent/chats/chat-edu/turns`, {
        method: "POST",
        headers: H("education"),
        body: JSON.stringify({ message: "hi" }),
    });
    assert.equal(res.status, 503);
    const body = await res.json();
    assert.equal(body.error, "agent_runtime_unavailable");
    assert.equal(runtimeCalls.length, before, "runtime must NOT be called");
});

await check("404-as-separation: cross-ns chat id never reaches the runtime", async () => {
    const before = runtimeCalls.length;
    // chat-1 lives in corporate; ask for it from education.
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("education"),
        body: JSON.stringify({ message: "leak?" }),
    });
    assert.equal(res.status, 404);
    assert.equal(runtimeCalls.length, before, "runtime must NOT be called");
});

await check("run.failed maps to run_error{agent_failed}", async () => {
    scriptMode = "failed";
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "explode please" }),
    });
    const events = await readSse(res);
    const last = events.at(-1);
    assert.equal(last.type, "run_error");
    assert.equal(last.code, "agent_failed");
    assert.match(last.message, /genius exploded/);
    scriptMode = "happy";
});

await check("unreachable runtime → run_error{runtime_unreachable} on-stream", async () => {
    process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION = "http://127.0.0.1:1"; // nothing listens
    process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION = RUNTIME_KEY;
    const res = await fetch(`${BE}/agent/chats/chat-edu/turns`, {
        method: "POST",
        headers: H("education"),
        body: JSON.stringify({ message: "hi" }),
    });
    assert.equal(res.status, 200); // pre-flight passed (env set); failure is mid-stream
    const events = await readSse(res);
    const last = events.at(-1);
    assert.equal(last.type, "run_error");
    assert.equal(last.code, "runtime_unreachable");
    delete process.env.SHINRAI_AGENT_RUNTIME_URL_EDUCATION;
    delete process.env.SHINRAI_AGENT_RUNTIME_KEY_EDUCATION;
});

server.close();
fakeRuntime.close();
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`turn.smoke: ${failures} FAILURE(S)`);
    process.exit(1);
}
console.log("turn.smoke: ALL GREEN");
process.exit(0);
