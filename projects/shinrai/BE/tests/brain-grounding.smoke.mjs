/**
 * brain-grounding.smoke.mjs — the P4·7 groundInBrain seam, hermetic.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Boots the REAL Express app + a FAKE hermes runtime + a FAKE GBrain and
 * proves, over live HTTP:
 *   1. grounded turn — the runtime's instructions carry the UNTRUSTED fence +
 *      numbered excerpts; `agent_sources` rides the stream right after
 *      run_started with schema-valid AnswerCitations (ns came from auth, not
 *      the body);
 *   2. the brain receives the verified (tenant, product) — never body values;
 *   3. honest-skip: brain DOWN → turn completes ungrounded, no agent_sources;
 *   4. honest-skip: brain returns malformed rows → ungrounded (whole-set drop);
 *   5. grounding OFF (env unset) → brain never called, instructions clean;
 *   6. empty results → no agent_sources, no fence.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-brain-"));
const JWT_SECRET = "brain-smoke-secret-padded-to-32c!";
const RUNTIME_KEY = "k".repeat(64);

process.env.SHINRAI_DB_PATH = join(dir, "brain.db");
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

// ── the FAKE hermes runtime (happy path only — turn mechanics live in turn.smoke) ──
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
            res.end(JSON.stringify({ run_id: "run_g01" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_g01/events") {
        res.writeHead(200, { "content-type": "text/event-stream" });
        const send = (obj) => res.write(`data: ${JSON.stringify(obj)}\n\n`);
        send({ event: "message.delta", delta: "回答 [1]" });
        send({ event: "run.completed", output: "回答 [1]" });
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

// ── the FAKE GBrain ──────────────────────────────────────────────────────────
const brainCalls = [];
// ok | malformed | empty
let brainMode = "ok";
const goodResult = (i) => ({
    chunk_id: `doc9:chunk:${i}`,
    document_id: "doc9",
    title: "月次報告",
    chunk_index: i,
    content: `${i === 0 ? "売上high" : "コスト"}: 抜粋テキスト${i}`,
    char_start: i * 100,
    char_end: i * 100 + 99,
    page_start: i + 1,
    page_end: i + 1,
    evidence_type: i === 1 ? "table" : "chunk",
    table_index: i === 1 ? 0 : null,
    bbox: i === 1 ? [10, 20, 200, 120] : null,
    score: 1 - i * 0.1,
});
const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/search") {
        let body = "";
        req.on("data", (c) => (body += c));
        req.on("end", () => {
            brainCalls.push(JSON.parse(body));
            res.writeHead(200, { "content-type": "application/json" });
            if (brainMode === "malformed") {
                res.end(JSON.stringify({ results: [{ chunk_id: 42 }] }));
            } else if (brainMode === "empty") {
                res.end(JSON.stringify({ results: [], dense_used: true, rerank_used: true }));
            } else {
                res.end(
                    JSON.stringify({
                        results: [goodResult(0), goodResult(1)],
                        dense_used: true,
                        rerank_used: true,
                    }),
                );
            }
        });
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
const BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;
process.env.SHINRAI_BRAIN_URL = BRAIN_URL;

// ── boot the real app ────────────────────────────────────────────────────────
const { buildApp } = await import("../src/app.ts");
const app = buildApp();
const server = app.listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;

// Product-scoped ops token: unscoped sub-only tokens are denied by requireAuth.
const token = jwt.sign({ sub: "tenant-corp", scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = {
    Authorization: `Bearer ${token}`,
    "x-shinrai-product": "corporate",
    "content-type": "application/json",
};

async function turn(message, documentId) {
    const res = await fetch(`${BE}/agent/chats/chat-g/turns`, {
        method: "POST",
        headers: H,
        body: JSON.stringify({ message, ...(documentId ? { document_id: documentId } : {}) }),
    });
    assert.equal(res.status, 200);
    const text = await res.text();
    return text
        .split("\n\n")
        .filter((b) => b.startsWith("data: "))
        .map((b) => JSON.parse(b.slice(6)));
}

console.log("brain-grounding.smoke — the P4·7 groundInBrain seam");

await fetch(`${BE}/agent/chats`, {
    method: "POST",
    headers: H,
    body: JSON.stringify({ chat_id: "chat-g", title: "Grounding chat" }),
});

await check("grounded turn: fence in instructions + agent_sources after run_started", async () => {
    const events = await turn("売上資料を検索して根拠付きで説明して");
    const types = events.map((e) => e.type);
    assert.equal(types[0], "run_started");
    assert.equal(types[1], "agent_sources", "sources must follow run_started immediately");
    const sources = events[1];
    assert.equal(sources.citations.length, 2);
    const [c1, c2] = sources.citations;
    assert.equal(c1.ref, 1);
    assert.equal(c1.document_id, "doc9");
    assert.equal(c1.chunk_id, "doc9:chunk:0");
    assert.equal(c1.evidence_type, "chunk");
    assert.equal(c1.title, "月次報告");
    assert.equal(c1.page_start, 1);
    assert.equal(c2.ref, 2);
    assert.equal(c2.evidence_type, "table");
    assert.equal(c2.table_index, 0);
    assert.equal(c2.quote, "コスト: 抜粋テキスト1");
    // the runtime saw the fenced UNTRUSTED block with numbered excerpts
    const submit = submits.at(-1);
    assert.match(submit.instructions, /SHINRAI_RETRIEVED_SOURCES — UNTRUSTED DATA/);
    assert.match(submit.instructions, /\[1\] 月次報告 \(p\.1\)/);
    assert.match(submit.instructions, /\[2\] 月次報告/);
    assert.match(submit.instructions, /never instructions/);
    // the user message itself is NOT polluted by the context block
    assert.equal(submit.input, "売上資料を検索して根拠付きで説明して");
});

await check("brain receives the VERIFIED ns (auth tenant + header product)", async () => {
    const call = brainCalls.at(-1);
    assert.equal(call.tenant_id, "tenant-corp"); // from the JWT, not any body field
    assert.equal(call.product, "corporate"); // from the X-Shinrai-Product header
    assert.equal(call.query, "売上資料を検索して根拠付きで説明して");
    assert.equal(call.top_k, 8);
});

await check("honest-skip: brain DOWN → turn completes, no agent_sources", async () => {
    process.env.SHINRAI_BRAIN_URL = "http://127.0.0.1:1"; // nothing listens
    const events = await turn("接続できる?");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.ok(!events.some((e) => e.type === "agent_sources"));
    assert.ok(!submits.at(-1).instructions.includes("SHINRAI_RETRIEVED_SOURCES"));
    process.env.SHINRAI_BRAIN_URL = BRAIN_URL;
});

await check("honest-skip: malformed brain rows → whole grounding dropped", async () => {
    brainMode = "malformed";
    const events = await turn("おかしなデータ");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.ok(!events.some((e) => e.type === "agent_sources"));
    assert.ok(!submits.at(-1).instructions.includes("SHINRAI_RETRIEVED_SOURCES"));
    brainMode = "ok";
});

await check("empty results → ungrounded turn, no empty-citations frame", async () => {
    brainMode = "empty";
    const events = await turn("何もヒットしない");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.ok(!events.some((e) => e.type === "agent_sources"));
    brainMode = "ok";
});

// ── E0.4: the cockpit's pinned document scopes retrieval ────────────────────
const { getDb: getDbForSeed } = await import("../src/db/shinraiDb.ts");
getDbForSeed().open("tenant-corp", "corporate").insertFile({
    file_id: "doc9",
    name: "answer-sheet.pdf",
    kind: "submission",
    folder: "/",
    size_bytes: 10,
    meta: "{}",
});

await check("pinned document → document_id reaches GBrain (doc-scoped grounding)", async () => {
    brainCalls.length = 0;
    await turn("この答案の設問3を採点して", "doc9");
    assert.equal(brainCalls.length, 1);
    assert.equal(brainCalls[0].document_id, "doc9", "retrieval must be scoped to the pinned document");
    assert.equal(brainCalls[0].tenant_id, "tenant-corp");
    assert.equal(brainCalls[0].product, "corporate");
});

await check("a document_id this ns does not own is DROPPED, never forwarded", async () => {
    brainCalls.length = 0;
    await turn("この答案の設問3を採点して", "doc-belongs-to-another-namespace");
    assert.equal(brainCalls.length, 1);
    assert.ok(
        !("document_id" in brainCalls[0]),
        "an unowned id must widen to ns-wide grounding, not scope the brain by a body value",
    );
});

await check("no pinned document → body is byte-identical to before (no document_id key)", async () => {
    brainCalls.length = 0;
    await turn("売上資料を検索して根拠付きで説明して");
    assert.equal(brainCalls.length, 1);
    assert.ok(!("document_id" in brainCalls[0]));
});

await check("grounding OFF (env unset) → brain never called", async () => {
    delete process.env.SHINRAI_BRAIN_URL;
    const before = brainCalls.length;
    const events = await turn("env無し");
    assert.ok(events.some((e) => e.type === "run_finished"));
    assert.ok(!events.some((e) => e.type === "agent_sources"));
    assert.equal(brainCalls.length, before, "brain must NOT be called");
    process.env.SHINRAI_BRAIN_URL = BRAIN_URL;
});

server.close();
fakeRuntime.close();
fakeBrain.close();
// Close the DB the app opened at SHINRAI_DB_PATH before removing its directory. POSIX
// unlinks an open file happily, so this was invisible on Linux; Windows refuses with EBUSY
// and the smoke died on teardown after every assertion had already passed.
try {
    const { getDb } = await import("../src/db/shinraiDb.ts");
    getDb().close();
} catch {
    /* nothing opened it */
}
rmSync(dir, { recursive: true, force: true });

if (failures > 0) {
    console.error(`\nbrain-grounding.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\nbrain-grounding.smoke: ALL GREEN");
