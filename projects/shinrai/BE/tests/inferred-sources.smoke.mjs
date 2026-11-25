/**
 * inferred-sources.smoke.mjs — a grounded turn whose answer carries no [n] marker still shows the sources it is made of.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Real routes, runtime and verifier; fake model runtime and fake Brain. Live 2026-10-16: "The official website is https://tnpfot.du.ac.in/
 * … 73%" was answered from two retrieved passages with no [n]; the verifier emitted nothing and the UI showed no Sources row.
 */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-inferred-"));
const JWT_SECRET = "inferred-smoke-secret-padded-32c!!";
const RUNTIME_KEY = "k".repeat(64);
process.env.SHINRAI_DB_PATH = join(dir, "i.db");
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

let answer = "";
let usedTool = null; // a tool name the fake run reports before its answer
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) return void res.writeHead(401).end();
    if (req.method === "POST" && req.url === "/v1/runs") {
        req.on("data", () => {});
        req.on("end", () => {
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: "run_i01" }));
        });
        return;
    }
    if (req.method === "GET" && req.url === "/v1/runs/run_i01/events") {
        res.writeHead(200, { "content-type": "text/event-stream" });
        if (usedTool) {
            res.write(`data: ${JSON.stringify({ event: "tool.started", tool: usedTool })}\n\n`);
            res.write(`data: ${JSON.stringify({ event: "tool.completed", tool: usedTool, duration: 0.1 })}\n\n`);
        }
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

const row = (i, content, title = "tpc_brochure") => ({
    chunk_id: `doc:chunk:${i}`, document_id: "doc", title, chunk_index: i, content, char_start: i * 100, char_end: i * 100 + 90,
    page_start: i + 1, page_end: i + 1, evidence_type: "chunk", table_index: null, bbox: null, score: 1 - i * 0.1,
});
const searchedFor = []; // every /search query the Brain received, in order
const fakeBrain = createServer((req, res) => {
    if (req.method === "POST" && req.url === "/search") {
        let raw = "";
        req.on("data", (c) => (raw += c));
        req.on("end", () => {
            try {
                searchedFor.push(JSON.parse(raw).query);
            } catch {
                searchedFor.push(null);
            }
            res.writeHead(200, { "content-type": "application/json" });
            res.end(JSON.stringify({ results: [
                row(0, "Training Placement Officer Our Website: https://tnpfot.du.ac.in/ 22"),
                row(1, "SPECIALIZATION DISTRIBUTION - CSE (2027 BATCH) AI&ML - 73% Software Engineering - 23%"),
                row(2, "Highest package 42 LPA across 283 candidates in the placement statistics"),
            ], dense_used: true, rerank_used: true }));
        });
        return;
    }
    res.writeHead(404).end();
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

const { buildApp } = await import("../src/app.ts");
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const token = jwt.sign({ sub: "tenant-corp", scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "application/json" };

async function turn(message) {
    const res = await fetch(`${BE}/agent/chats/chat-i/turns`, { method: "POST", headers: H, body: JSON.stringify({ message }) });
    assert.equal(res.status, 200);
    return (await res.text()).split("\n\n").filter((b) => b.startsWith("data: ")).map((b) => JSON.parse(b.slice(6)));
}
await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: "chat-i", title: "inferred" }) });

console.log("inferred-sources.smoke");

await check("no [n] in the answer: the passages holding its website and 73% are verified and stored", async () => {
    answer = "Based on the brochure:\n\n* The official website is https://tnpfot.du.ac.in/.\n* The share of the CSE batch specializing in AI&ML is 73%.";
    const events = await turn("what is the website on the contact page and the AI&ML share of CSE?");
    const v = events.filter((e) => e.type === "citation_verification");
    assert.deepEqual(v.map((e) => e.ref), [1, 2], JSON.stringify(v));
    assert.ok(v.every((e) => e.status === "supported" && e.trust_score === 1));
    const turns = await (await fetch(`${BE}/agent/chats/chat-i/turns`, { headers: H })).json();
    const last = turns.turns.filter((t) => t.role === "assistant").at(-1);
    assert.deepEqual(last.verifications.map((x) => x.ref), [1, 2], "stored with the turn, so a reload shows them");
});

await check("explicit [n] markers are untouched: only what the model cited is verified", async () => {
    answer = "The website is https://tnpfot.du.ac.in/ [1].";
    const v = (await turn("website?")).filter((e) => e.type === "citation_verification");
    assert.deepEqual(v.map((e) => e.ref), [1]);
});

await check("a refusal gets no inferred sources", async () => {
    answer = "I cannot find the website on the Contact Us page. The brochure shows placement statistics and a specialization chart.";
    const v = (await turn("website?")).filter((e) => e.type === "citation_verification");
    assert.deepEqual(v, []);
});

await check("an answer nothing supports gets no sources", async () => {
    answer = "The warranty lasts 36 months and covers batteries.";
    const v = (await turn("warranty?")).filter((e) => e.type === "citation_verification");
    assert.deepEqual(v, []);
});

// Live 2026-11-06: a follow-up in a chat cited "[12]", a number from an EARLIER answer; this turn had no source 12.
await check("a stale number becomes this turn's passage that holds the claim, in the message and in the stored turn", async () => {
    answer = "The highest package in the placement statistics was 42 LPA [12].";
    const events = await turn("what was the highest package?");
    const message = events.find((e) => e.type === "message");
    assert.equal(message.content, "The highest package in the placement statistics was 42 LPA [3].");
    const v = events.filter((e) => e.type === "citation_verification");
    assert.deepEqual(v.map((e) => [e.ref, e.status]), [[3, "supported"]]);
    const turns = await (await fetch(`${BE}/agent/chats/chat-i/turns`, { headers: H })).json();
    const last = turns.turns.filter((t) => t.role === "assistant").at(-1);
    assert.equal(last.content, message.content, "a reload shows the repaired answer too");
});

await check("a stale number that nothing of this turn supports is removed", async () => {
    answer = "The warranty lasts 36 months [9].";
    const events = await turn("warranty?");
    assert.equal(events.find((e) => e.type === "message").content, "The warranty lasts 36 months.");
    assert.deepEqual(events.filter((e) => e.type === "citation_verification"), []);
});

await check("a turn that used a tool keeps its numbers (a tool's results are numbered on their own)", async () => {
    usedTool = "web_research";
    try {
        answer = "The highest package was 42 LPA [12].";
        const events = await turn("highest package?");
        assert.equal(events.find((e) => e.type === "message").content, answer);
        assert.deepEqual(events.filter((e) => e.type === "citation_verification").map((e) => [e.ref, e.status]), [[12, "unsupported"]]);
    } finally {
        usedTool = null;
    }
});

// Live 2026-11-06: "Where in the document does it say that?" searched alone retrieved unrelated mail.
await check("a follow-up that names no topic is searched together with the previous question", async () => {
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: "chat-f", title: "follow-up" }) });
    const ask = async (message) => {
        answer = "The highest package was 42 LPA.";
        const res = await fetch(`${BE}/agent/chats/chat-f/turns`, { method: "POST", headers: H, body: JSON.stringify({ message }) });
        assert.equal(res.status, 200);
        await res.text();
    };
    searchedFor.length = 0;
    await ask("What was the highest package in the placement statistics?");
    assert.deepEqual(searchedFor, ["What was the highest package in the placement statistics?"], "a first question is searched as typed");
    searchedFor.length = 0;
    await ask("Where in the document does it say that? Cite the source.");
    assert.deepEqual(searchedFor, ["What was the highest package in the placement statistics"]);
    searchedFor.length = 0;
    await ask("Which candidates were placed at Orion Systems in the 2027 batch?");
    assert.deepEqual(searchedFor, ["Which candidates were placed at Orion Systems in the 2027 batch?"], "a new topic is searched as typed");
    searchedFor.length = 0;
    await ask("Who wrote that?");
    assert.deepEqual(searchedFor, ["Which candidates were placed at Orion Systems in the 2027 batch"], "the NEWEST question, not the first");
});

server.close();
fakeRuntime.close();
fakeBrain.close();
if (failures > 0) {
    console.error(`\ninferred-sources.smoke: ${failures} FAILED`);
    process.exit(1);
}
console.log("\ninferred-sources.smoke: ALL GREEN");
process.exit(0);
