/**
 * calendar-citations.smoke.mjs — a turn is given the calendar events its question names, and a cited claim must be found in its
 * source, through the real app and chat route.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Live 2026-11-26: "When is my Arkadhi interview?" was answered "I cannot find any information about an Arkadhi interview"
 * beside the event in the synced calendar, and the answer listed the mail it had been shown instead, each line cited and each
 * chip reading "Supported 100%". A fake runtime records what each turn sends it and answers with a chosen text; a fake Brain
 * holds the two mails from that answer.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import jwt from "jsonwebtoken";

const dir = mkdtempSync(join(tmpdir(), "shinrai-calcite-"));
const JWT_SECRET = "calendar-citations-secret-32-chars!";
const RUNTIME_KEY = "k".repeat(64);
const T = "tenant-corp";
const ZONE = "Asia/Kolkata";
process.env.SHINRAI_DB_PATH = join(dir, "core.db");
process.env.SUPABASE_JWT_SECRET = JWT_SECRET;
process.env.SHINRAI_TURN_TIMEOUT_MS = "15000";
process.env.SHINRAI_CONDUCTOR = "0";
process.env.SHINRAI_DEFAULT_TZ = ZONE;
delete process.env.SHINRAI_MULTIQUERY;

const PLACEMENT =
    "[Email thread_id: t-nit | Subject: NIT BHOPAL PLACEMENT STATS 2026]\nFrom: placement@manit.ac.in  Date: 2026-11-20T05:00:00Z\n" +
    "The placement statistics for 2026 are listed in the shared sheet: 412 offers across 38 companies.";
const REDDIT =
    "[Email thread_id: t-reddit | Subject: \"INSTA LO SERVICE ANTE MESG CHESA .. IPPUDU EMO CHATS LEAK CHESTA ANTUNDHI ...\"]\n" +
    "From: noreply@redditmail.com  Date: 2026-09-08T15:19:38Z\nr/TeluguJournals: Maa frnd gadu oka insta id pampadu .. Secret " +
    "relationship anta service name .. timepass ki goka... Chatting antha ayyipoyindhi";
const hit = (id, content, score) => ({
    chunk_id: `email-thread-${id}:chunk:0`, document_id: `email-thread-${id}`, title: `email-thread-${id}`, chunk_index: 0, content,
    char_start: 0, char_end: content.length, page_start: 1, page_end: 1, evidence_type: "chunk", table_index: null, bbox: null, score,
});
const fakeBrain = createServer((req, res) => {
    req.resume();
    req.on("end", () => {
        res.setHeader("content-type", "application/json");
        if (req.url === "/search") res.end(JSON.stringify({ abstained: false, results: [hit("t-nit", PLACEMENT, 2.5), hit("t-reddit", REDDIT, 1.2)] }));
        else if (req.url === "/memory/list") res.end(JSON.stringify({ facts: [] }));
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

const submits = [];
let answer = "ok";
let withTool = false;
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
            res.end(JSON.stringify({ run_id: `run_c${runs}` }));
        });
        return;
    }
    if (req.method === "GET" && /^\/v1\/runs\/run_c\d+\/events$/.test(req.url ?? "")) {
        res.writeHead(200, { "content-type": "text/event-stream" });
        if (withTool) {
            res.write(`data: ${JSON.stringify({ event: "tool.started", tool: "email_search" })}\n\n`);
            res.write(`data: ${JSON.stringify({ event: "tool.completed", tool: "email_search", duration: 0.1 })}\n\n`);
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

const { getDb } = await import("../src/db/shinraiDb.ts");
const { buildApp } = await import("../src/app.ts");
const { coreProjectsDb, createProject, addItemManually } = await import("../src/lib/projects/store.ts");

const server = buildApp().listen(0, "127.0.0.1");
await new Promise((r) => server.on("listening", r));
const BE = `http://127.0.0.1:${server.address().port}`;
const token = jwt.sign({ sub: T, scope: "shinrai:ops:corporate" }, JWT_SECRET, { algorithm: "HS256", expiresIn: "1h" });
const H = { Authorization: `Bearer ${token}`, "x-shinrai-product": "corporate", "content-type": "application/json" };

// The interview, six days from now, in the synced calendar.
const start = new Date(Date.now() + 6 * 86_400_000);
start.setUTCMinutes(0, 0, 0);
const end = new Date(start.getTime() + 30 * 60_000);
getDb().open(T, "corporate").upsertCalendarEvent({
    event_id: "ev-arkadhi", cal_id: "primary", title: "Arkadhi MTS Interview (Ansh Gupta)",
    starts_at: start.toISOString(), ends_at: end.toISOString(), location: "Google Meet", origin: "google",
});
const pid = createProject(coreProjectsDb(), { tenant: T, product: "corporate" }, { name: "Internship applications", auto_sort: false }, "u").project_id;
// A reply in the project's mail, and one outside it.
for (const [id, from, body] of [
    ["t-snap", "Team Snapvibr <careers@snapvibr.com>", "Hi Ansh, The roles we had open are filled now, so we're not hiring at the moment."],
    ["t-other", "Bank <offers@bank.example>", "A credit card offer just for you."],
]) {
    getDb().open(T, "corporate").upsertInboxThread({ thread_id: id, account_id: "acc", subject: `Thread ${id}`, last_message_at: new Date(Date.now() - 86_400_000).toISOString() });
    getDb().open(T, "corporate").upsertInboxMessage({ message_id: `m-${id}`, thread_id: id, from_addr: from, sent_at: new Date(Date.now() - 86_400_000).toISOString(), body_text: body });
}
addItemManually(coreProjectsDb(), { tenant: T, product: "corporate" }, pid, "email_thread", "t-snap", "u");

async function turn(chatId, message, opts = {}) {
    answer = opts.answer ?? "ok";
    withTool = opts.withTool === true;
    await fetch(`${BE}/agent/chats`, { method: "POST", headers: H, body: JSON.stringify({ chat_id: chatId, title: chatId }) });
    const r = await fetch(`${BE}/agent/chats/${chatId}/turns`, {
        method: "POST",
        headers: H,
        body: JSON.stringify({ message, ...(opts.project ? { project_id: pid } : {}) }),
    });
    assert.equal(r.status, 200);
    const frames = (await r.text()).split("\n\n").filter((b) => b.startsWith("data: ")).map((b) => JSON.parse(b.slice(6)));
    return { submit: submits.at(-1), frames };
}

console.log("calendar and citations:");

await check("a question that names a calendar event gets the event, in local time", async () => {
    const { submit } = await turn("chat-cal", "When is my Arkadhi interview?");
    const s = submit.instructions;
    assert.match(s, /<<<BEGIN-UNTRUSTED-CALENDAR-DATA>>>/);
    assert.match(s, /- Arkadhi MTS Interview \(Ansh Gupta\): \w+day, \d{1,2} \w{3} \d{4}, \d\d:\d\d–\d\d:\d\d — in 6 days · Google Meet/);
});

await check("a question that names no event gets no calendar block", async () => {
    const { submit } = await turn("chat-plain", "Summarise the NIT Bhopal placement stats");
    assert.ok(!submit.instructions.includes("UNTRUSTED-CALENDAR-DATA"));
});

await check("a project turn reads its project only: no calendar block", async () => {
    const { submit } = await turn("chat-project", "When is my Arkadhi interview?", { project: true });
    assert.ok(submit.read_scope, "this is a project turn");
    assert.ok(!submit.instructions.includes("UNTRUSTED-CALENDAR-DATA"));
});

await check("a project turn's sources hold the newest replies in its mail, each citable; an ordinary turn's do not", async () => {
    // Live 2026-11-26: "Which companies rejected my application this month?" was answered from titles alone, no tool call;
    // then, shown the replies unnumbered, every [n] beside them pointed at an unrelated excerpt.
    const { submit, frames } = await turn("chat-project-replies", "Which companies rejected my application this month?", {
        project: true,
        // The Brain stand-in finds two other mails ([1], [2]); the reply comes after them.
        answer: "Snapvibr: the roles they had open are filled [3].",
    });
    const s = submit.instructions;
    assert.match(s, /<<<SHINRAI_RETRIEVED_SOURCES — UNTRUSTED DATA>>>[\s\S]*\[2\] email from [\s\S]*\[3\] Email from careers@snapvibr\.com — Thread t-snap — sent [^\n]*\nHi Ansh, The roles we had open are filled now[^\n]*\n<<<END SHINRAI_RETRIEVED_SOURCES>>>/);
    assert.ok(!s.includes("credit card offer"), "only the project's mail");
    const sources = frames.find((f) => f.type === "agent_sources");
    assert.deepEqual(sources?.citations.map((c) => [c.ref, c.document_id]).at(-1), [3, "email-thread-t-snap"]);
    const verdicts = frames.filter((f) => f.type === "citation_verification").map((f) => [f.ref, f.status]);
    assert.deepEqual(verdicts, [[3, "supported"]]);
    const plain = await turn("chat-plain-replies", "Which companies rejected my application this month?");
    assert.ok(!plain.submit.instructions.includes("careers@snapvibr.com"));
});

await check("a cited claim its source does not hold is unsupported; one it holds stays supported", async () => {
    const { frames } = await turn("chat-cite", "What do my placement emails say?", {
        answer:
            "The placement statistics for 2026 are listed in the shared sheet, with 412 offers [1]. " +
            "Your Arkadhi interview was confirmed by the recruiter [2].",
    });
    const v = Object.fromEntries(frames.filter((f) => f.type === "citation_verification").map((f) => [f.ref, f.status]));
    assert.deepEqual(v, { 1: "supported", 2: "unsupported" });
});

await check("a turn that used a tool is judged the same way: the chip describes the source the page shows", async () => {
    // Live 2026-11-26: a project turn with 3 tool calls cited sources that did not hold its claims, all "Supported 100%".
    const { frames } = await turn("chat-cite-tool", "Which companies replied?", {
        withTool: true,
        answer:
            "The placement statistics for 2026 are listed in the shared sheet, with 412 offers [1]. " +
            "Grow2Grab and Ezibell Tech responded positively and invited you to next steps [2].",
    });
    assert.ok(frames.some((f) => f.type === "tool_call_start"), "the turn used a tool");
    const v = Object.fromEntries(frames.filter((f) => f.type === "citation_verification").map((f) => [f.ref, f.status]));
    assert.deepEqual(v, { 1: "supported", 2: "unsupported" });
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
    console.error(`calendar and citations: ${failures} failure(s)`);
    process.exit(1);
}
console.log("calendar and citations: all passed");
process.exit(0);
