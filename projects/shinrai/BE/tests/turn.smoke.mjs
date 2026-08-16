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
import { sessionKey } from "../src/lib/agentRuntime.ts";
import { getDb } from "../src/db/shinraiDb.ts";

const dir = mkdtempSync(join(tmpdir(), "shinrai-turn-"));
const JWT_SECRET = "turn-smoke-secret-padded-to-32ch!";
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
// happy | failed | bad_runid (non-string run_id) | flood (oversized un-newlined line)
let scriptMode = "happy";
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
            // bad_runid: numeric run_id → the adapter must reject as a protocol
            // violation and NOT fire a /stop against the bogus id.
            const rid = scriptMode === "bad_runid" ? 12345 : "run_fake01";
            res.end(JSON.stringify({ run_id: rid, status: "started" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_fake01/events") {
        runtimeCalls.push({ kind: "events" });
        res.writeHead(200, { "content-type": "text/event-stream" });
        const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);
        res.write(`: keepalive\n\n`);
        if (scriptMode === "flood") {
            // A single `data: ` line that never ends in a newline — must trip the
            // MAX_SSE_LINE_BYTES guard, terminate, and stop the run.
            res.write("data: ");
            res.write("x".repeat(3 * 1024 * 1024));
            return; // intentionally never newline / close
        }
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
        runtimeCalls.push({ kind: "stop", url: req.url });
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ run_id: "run_fake01", status: "stopping" }));
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeRuntime.listen(0, "127.0.0.1", r));
const runtimePort = fakeRuntime.address().port;

const brainSearchCalls = [];
const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/search") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            brainSearchCalls.push(JSON.parse(body));
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ results: [] }));
        });
        return;
    }
    if (req.method === "POST" && req.url === "/memory/recall") {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ results: [] }));
        return;
    }
    if (req.method === "POST" && req.url === "/memory/list") {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ facts: [] }));
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
const brainPort = fakeBrain.address().port;

process.env.SHINRAI_AGENT_RUNTIME_URL_CORPORATE = `http://127.0.0.1:${runtimePort}`;
process.env.SHINRAI_AGENT_RUNTIME_KEY_CORPORATE = RUNTIME_KEY;
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${brainPort}`;
// education deliberately UNCONFIGURED (fail-closed case), reconfigured in test 7.

// ── boot the real app ────────────────────────────────────────────────────────
const { buildApp } = await import("../src/app.ts");
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const bePort = server.address().port;
const BE = `http://127.0.0.1:${bePort}`;

// Product-scoped ops tokens: unscoped sub-only tokens are denied by requireAuth,
// and a scope is exact — a corporate token can never address education.
const opsToken = (product) =>
    jwt.sign({ sub: "tenant-corp", scope: `shinrai:ops:${product}` }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const tokens = {
    corporate: opsToken("corporate"),
    education: opsToken("education"),
    factory: opsToken("factory"),
};
const H = (product) => ({
    Authorization: `Bearer ${tokens[product] ?? opsToken("corporate")}`,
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

await check("runtime received key, persona instructions, collision-free session", async () => {
    const submit = runtimeCalls.find((c) => c.kind === "submit");
    assert.ok(submit, "runtime must have been called");
    assert.equal(submit.body.input, "こんにちは");
    assert.match(submit.body.instructions, /SHINRAI Assistant persona/);
    // session id is the collision-free hash, NOT the ambiguous 'tenant--chat' join.
    assert.equal(submit.body.session_id, sessionKey("tenant-corp", "chat-1"));
    assert.match(submit.body.session_id, /^[0-9a-f]{64}$/);
});

await check("durable-run journal: run persisted + frames replayable (DURABLE-RUN-PLAN §3)", async () => {
    const h = getDb().open("tenant-corp", "corporate");
    const run = h.getRun("run_fake01");
    assert.ok(run, "run row must be persisted");
    assert.equal(run.status, "finished");
    assert.equal(run.chat_id, "chat-1");
    const evs = h.getRunEventsSince("run_fake01", 0);
    const kinds = evs.map((e) => e.event_type);
    assert.ok(kinds.includes("run_started"), "run_started journaled");
    assert.ok(kinds.includes("run_finished"), "run_finished journaled");
    // seq is a strictly-increasing run-level cursor (the reconnect primitive)
    evs.forEach((e, i) => assert.equal(e.seq, i + 1));
    // text deltas coalesce into ONE row whose delta == the full message content
    const textRows = evs.filter((e) => e.event_type === "text_delta");
    assert.equal(textRows.length, 1, "two text_delta frames coalesce to one row");
    assert.equal(JSON.parse(textRows[0].payload_json).delta, "こんにちは、SHINRAIです。");
    // ns isolation: a foreign ns sees nothing (404-as-separation)
    assert.equal(getDb().open("tenant-corp", "education").getRun("run_fake01"), null);
    assert.equal(getDb().open("tenant-other", "corporate").getRunEventsSince("run_fake01", 0).length, 0);
});

await check("resume: replay a completed run from the journal over SSE (DURABLE-RUN-PLAN §4)", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1/runs/run_fake01/events?after_seq=0`, {
        headers: H("corporate"),
    });
    assert.equal(res.status, 200);
    const events = await readSse(res); // terminal run → replay then close
    const types = events.map((e) => e.type);
    assert.ok(types.includes("run_started"), "replay includes run_started");
    assert.ok(types.includes("run_finished"), "replay includes run_finished");
    assert.ok(types.includes("text_delta"), "replay includes the coalesced text");
    // each replayed frame carries the RUN-LEVEL seq (the durable reconnect cursor)
    events.forEach((e) => assert.ok(typeof e.seq === "number" && e.seq >= 1));
    const text = events.find((e) => e.type === "text_delta");
    assert.equal(text.delta, "こんにちは、SHINRAIです。");
});

await check("resume + stop: ns-gated, foreign/unknown run → 404 (separation + fail-closed)", async () => {
    // wrong product (run lives in corporate) → 404
    assert.equal(
        (await fetch(`${BE}/agent/chats/chat-1/runs/run_fake01/events?after_seq=0`, { headers: H("education") })).status,
        404,
    );
    // unknown run id → 404
    assert.equal(
        (await fetch(`${BE}/agent/chats/chat-1/runs/nope/events?after_seq=0`, { headers: H("corporate") })).status,
        404,
    );
    // wrong chat for a real run → 404 (run_id must belong to the chat in-ns)
    assert.equal(
        (await fetch(`${BE}/agent/chats/other-chat/runs/run_fake01/events?after_seq=0`, { headers: H("corporate") })).status,
        404,
    );
    // stop: foreign ns → 404; valid → 200 (best-effort hermes /stop)
    assert.equal(
        (await fetch(`${BE}/agent/chats/chat-1/runs/run_fake01/stop`, { method: "POST", headers: H("education") })).status,
        404,
    );
    assert.equal(
        (await fetch(`${BE}/agent/chats/chat-1/runs/run_fake01/stop`, { method: "POST", headers: H("corporate") })).status,
        200,
    );
});

await check("active-run: returns null after the run finished (not active)", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1/active-run`, { headers: H("corporate") });
    assert.equal(res.status, 200);
    assert.equal((await res.json()).run, null);
});

await check("exact-answer turns skip Brain pre-grounding", async () => {
    await fetch(`${BE}/agent/chats`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ chat_id: "chat-exact", title: "Exact answer" }),
    });
    const before = brainSearchCalls.length;
    const res = await fetch(`${BE}/agent/chats/chat-exact/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "Reply with exactly SHINRAI_OK and nothing else." }),
    });
    assert.equal(res.status, 200);
    const events = await readSse(res);
    assert.equal(events.some((e) => e.type === "run_error"), false);
    assert.equal(brainSearchCalls.length, before, "exact-answer turns must not call /search");
});

await check("sessionKey is injective — no '--' delimiter collision", async () => {
    // The classic ambiguity: (t='a--b', c='c') vs (t='a', c='b--c') must NOT collide.
    assert.notEqual(sessionKey("a--b", "c"), sessionKey("a", "b--c"));
    // Distinct tenants, same chat id → distinct keys (the tenant wall inside hermes).
    assert.notEqual(sessionKey("tenant-A", "chat-1"), sessionKey("tenant-B", "chat-1"));
    // Deterministic (continuity across turns).
    assert.equal(sessionKey("t", "c"), sessionKey("t", "c"));
});

await check("chat preview persisted after the final message", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1`, { headers: H("corporate") });
    const { chat } = await res.json();
    assert.equal(chat.last_turn_preview, "こんにちは、SHINRAIです。");
});

await check("locale gate: defaults to EN when the FE sends no locale", async () => {
    const before = runtimeCalls.filter((c) => c.kind === "submit").length;
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "no locale field" }),
    });
    await readSse(res);
    const submits = runtimeCalls.filter((c) => c.kind === "submit");
    const submit = submits[submits.length - 1];
    assert.equal(submits.length, before + 1);
    assert.match(submit.body.instructions, /UI LOCALE: EN \(English\)/);
    assert.doesNotMatch(submit.body.instructions, /UI LOCALE: JA/);
});

await check("locale gate: JA locale from the FE reaches the persona instructions", async () => {
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "with locale", locale: "ja" }),
    });
    await readSse(res);
    const submits = runtimeCalls.filter((c) => c.kind === "submit");
    const submit = submits[submits.length - 1];
    assert.match(submit.body.instructions, /UI LOCALE: JA \(日本語\)/);
    // UI locale drives all assistant answer language (not the query language).
    assert.match(submit.body.instructions, /ANSWER LANGUAGE \(non-negotiable\)/);
    assert.match(submit.body.instructions, /CITATION MARKERS \(TRUST\)/);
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

await check("malformed run_id → run_error{runtime_protocol}, NO spurious /stop", async () => {
    scriptMode = "bad_runid";
    const before = runtimeCalls.filter((c) => c.kind === "stop").length;
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "bad runid" }),
    });
    const events = await readSse(res);
    const last = events.at(-1);
    assert.equal(last.type, "run_error");
    assert.equal(last.code, "runtime_protocol");
    // runId never assigned (rejected before assignment) → no /stop fired.
    const after = runtimeCalls.filter((c) => c.kind === "stop").length;
    assert.equal(after, before, "must NOT POST /stop against a bogus run_id");
    scriptMode = "happy";
});

await check("oversized un-newlined SSE line → run_error{runtime_protocol}, fail-closed", async () => {
    scriptMode = "flood";
    const t0 = Date.now();
    const res = await fetch(`${BE}/agent/chats/chat-1/turns`, {
        method: "POST",
        headers: H("corporate"),
        body: JSON.stringify({ message: "flood me" }),
    });
    const events = await readSse(res);
    const last = events.at(-1);
    assert.equal(last.type, "run_error");
    assert.equal(last.code, "runtime_protocol");
    // Terminated by the buffer cap, NOT the 15s turn timeout.
    assert.ok(Date.now() - t0 < 10000, "must terminate well before the turn timeout");
    scriptMode = "happy";
});

server.close();
fakeRuntime.close();
fakeBrain.close();
// Close the singleton before removing its directory. POSIX unlinks an open file happily,
// so this was invisible on Linux; Windows refuses with EBUSY and the smoke died on teardown
// after every assertion had already passed.
getDb().close();
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`turn.smoke: ${failures} FAILURE(S)`);
    process.exit(1);
}
console.log("turn.smoke: ALL GREEN");
process.exit(0);
