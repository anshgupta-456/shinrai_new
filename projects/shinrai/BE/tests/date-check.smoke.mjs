/**
 * date-check.smoke.mjs — an answer that calls a past day "today" gets the date check under it, on the page and in the
 * stored turn; a correct answer is untouched.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The real app and chat route with a fake runtime. The runtime's answer is the one the 9B model gave live on
 * 2026-11-25 ("Your tndrr interview is today, Sunday 22 November"), dated three days before the test runs.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-datecheck-"));
const JWT_SECRET = "date-check-secret-padded-to-32-chars!";
const RUNTIME_KEY = "k".repeat(64);
const ZONE = "Asia/Kolkata";
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";
process.env.SHINRAI_CONDUCTOR = "0";
process.env.SHINRAI_DEFAULT_TZ = ZONE;
delete process.env.SHINRAI_MULTIQUERY;

// A fake Brain holding the tndrr mail, sent three days before the test runs: "your interview today".
const SENT = new Date(Date.now() - 3 * 86_400_000).toISOString();
const MAIL = `[Email thread_id: t1 | Subject: tndrr AI Internship – Your interview today at 3:00 PM]\nFrom: info@tndrr.in  Date: ${SENT}\nYour interview is scheduled for today at 3:00 PM.`;
const fakeBrain = createServer((req, res) => {
    req.resume();
    req.on("end", () => {
        res.setHeader("content-type", "application/json");
        if (req.url === "/search") {
            res.end(JSON.stringify({ abstained: false, results: [{ chunk_id: "email-thread-t1:chunk:0", document_id: "email-thread-t1", title: "email-thread-t1", chunk_index: 0, content: MAIL, char_start: 0, char_end: MAIL.length, page_start: 1, page_end: 1, evidence_type: "chunk", table_index: null, bbox: null, score: 2.5 }] }));
        } else if (req.url === "/memory/list") res.end(JSON.stringify({ facts: [] }));
        else res.end(JSON.stringify({ results: [] }));
    });
});
await new Promise((r) => fakeBrain.listen(0, "127.0.0.1", r));
process.env.SHINRAI_BRAIN_URL = `http://127.0.0.1:${fakeBrain.address().port}`;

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

const day = (offsetDays, withYear) =>
    new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, weekday: "long", day: "numeric", month: "long", ...(withYear ? { year: "numeric" } : {}) })
        .format(new Date(Date.now() + offsetDays * 86_400_000));
const THREE_DAYS_AGO = day(-3, true);
let answer = "";
let runs = 0;
const fakeRuntime = createServer((req, res) => {
    if ((req.headers.authorization ?? "") !== `Bearer ${RUNTIME_KEY}`) return void res.writeHead(401).end();
    if (req.method === "POST" && req.url === "/v1/runs") {
        req.resume();
        req.on("end", () => {
            runs += 1;
            res.writeHead(202, { "content-type": "application/json" });
            res.end(JSON.stringify({ run_id: `run_d${runs}` }));
        });
        return;
    }
    if (req.method === "GET" && /^\/v1\/runs\/run_d\d+\/events$/.test(req.url ?? "")) {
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

const { buildApp } = await import("../src/app.ts");
const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const token = jwt.sign({ sub: "tenant-corp", scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "application/json" };

async function turn(chatId, said) {
    answer = said;
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: chatId, title: chatId }) });
    const r = await fetch(`${BE}/agent/chats/${chatId}/turns`, { method: "POST", headers: H, body: JSON.stringify({ message: "When is my interview? Is it today?" }) });
    assert.equal(r.status, 200);
    const frames = (await r.text()).split("\n\n").filter((b) => b.startsWith("data: ")).map((b) => JSON.parse(b.slice(6)));
    const message = frames.find((f) => f.type === "message");
    const stored = (await (await fetch(`${BE}/agent/chats/${chatId}/turns`, { headers: H })).json()).turns.filter((t) => t.role === "assistant").at(-1);
    return { shown: message?.content ?? "", stored: stored?.content ?? "" };
}

console.log("date check:");

await check("a past day called 'today' gets the date check, on the page and in the stored turn", async () => {
    const said = `Your tndrr interview is today, ${THREE_DAYS_AGO}, at 3:00 PM IST.`;
    const { shown, stored } = await turn("chat-wrong", said);
    assert.ok(shown.startsWith(said), "the answer itself is not rewritten");
    assert.match(shown, /\n\n> \*\*Date check:\*\* today is \w+day, \d{1,2} \w{3} \d{4}\. \w+day, \d{1,2} \w{3} was 3 days ago, not today\.$/);
    assert.equal(stored, shown, "a reload shows the same");
});

await check("a correct answer is untouched", async () => {
    const said = `Your interview was on ${THREE_DAYS_AGO} — three days ago, so it is not today.`;
    const { shown, stored } = await turn("chat-right", said);
    assert.equal(shown, said);
    assert.equal(stored, said);
});

await check("an answer that calls today what its cited mail meant by 'today' gets the check from the source", async () => {
    // Live run 3: right by its own date, wrong by its source.
    const said = `Yes, your tndrr interview is today, ${day(0, true)}, at 3:00 PM IST [1].`;
    const { shown, stored } = await turn("chat-source", said);
    assert.ok(shown.startsWith(said));
    assert.match(shown, /\n\n> \*\*Date check:\*\* today is \w+day, \d{1,2} \w{3} \d{4}\. The "today" in source \[1\] means the day it was sent, \w+day, \d{1,2} \w{3} — 3 days ago\.$/);
    assert.equal(stored, shown);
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
    console.error(`date check: ${failures} failure(s)`);
    process.exit(1);
}
console.log("date check: all passed");
process.exit(0);
