/**
 * offscreen.test.mjs — the sender: pieces from the Meet tab reach the paired SHINRAI server with their own numbers, the
 * recorder-only token and the meeting; the server is told to finish only after the last one; a reopened sender carries on
 * from what the messages carry; a late "finish" waits for the tab's last piece.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const logicSrc = readFileSync(join(root, "logic.js"), "utf8");
const offSrc = readFileSync(join(root, "offscreen.js"), "utf8");

/** `opts.answer(path, seq)` is the server's status for a request (0 = no connection); `opts.fastTimers` shortens the waits between tries. */
function makeSender(opts = {}) {
    const s = { fetches: [], reports: [], listener: null };
    const chrome = {
        runtime: {
            onMessage: { addListener: (fn) => (s.listener = fn) },
            sendMessage: (m) => {
                s.reports.push(JSON.parse(JSON.stringify(m)));
                return Promise.resolve();
            },
        },
    };
    const fetchImpl = async (url, init) => {
        const u = new URL(String(url));
        s.fetches.push({ path: u.pathname, q: Object.fromEntries(u.searchParams), headers: init.headers, body: init.body ? [...init.body] : null });
        const status = opts.answer ? opts.answer(u.pathname, Number(u.searchParams.get("seq"))) : 202;
        if (status === 0) throw new TypeError("Failed to fetch");
        return { status };
    };
    const timer = opts.fastTimers ? (fn, ms) => setTimeout(fn, ms >= 1000 ? 15 : ms) : setTimeout;
    const context = vm.createContext({ chrome, fetch: fetchImpl, setTimeout: timer, clearTimeout, URL, Date, Promise, Math, btoa, atob, console });
    context.self = context;
    vm.runInContext(logicSrc, context);
    vm.runInContext(offSrc, context);
    const send = (msg) =>
        new Promise((resolve) => {
            s.listener({ target: "offscreen", ...msg }, {}, (r) => resolve(JSON.parse(JSON.stringify(r))));
        });
    return { s, send };
}

const CFG = { apiBase: "http://127.0.0.1:3001", token: "rec-token-0123456789abcdef", meetingId: "ev-1", code: "abc-mnop-xyz", mime: "audio/webm" };
const b64 = (arr) => Buffer.from(arr).toString("base64");
const until = async (cond, ms = 3000) => {
    const t0 = Date.now();
    while (!cond() && Date.now() - t0 < ms) await new Promise((r) => setTimeout(r, 10));
    assert.ok(cond());
};

test("pieces go to the paired server with their own numbers and the recorder token; finish comes after the last", async () => {
    const { s, send } = makeSender();
    assert.deepEqual(await send({ type: "open", session: "rx-1", cfg: CFG }), { ok: true });
    assert.deepEqual(await send({ type: "piece", session: "rx-1", seq: 0, data: b64([1, 2, 3]), cfg: CFG }), { ok: true });
    assert.deepEqual(await send({ type: "piece", session: "rx-1", seq: 1, data: b64([4]), cfg: CFG }), { ok: true });
    await send({ type: "finish", session: "rx-1", delayMs: 0 });
    await until(() => s.reports.some((r) => r.event === "finished"));
    const chunks = s.fetches.filter((f) => f.path === "/agent/recorder/chunk");
    assert.deepEqual(chunks.map((f) => Number(f.q.seq)), [0, 1]);
    assert.deepEqual(chunks[0].body, [1, 2, 3]);
    assert.deepEqual(chunks[0].q, { session: "rx-1", seq: "0", meeting: "ev-1", code: "abc-mnop-xyz", mime: "audio/webm" });
    assert.equal(chunks[0].headers.Authorization, "Bearer " + CFG.token);
    assert.equal(chunks[0].headers["x-shinrai-product"], "corporate");
    assert.equal(s.fetches.at(-1).path, "/agent/recorder/finish", "finished only after every piece");
    // after finishing, a late piece is refused (the server would refuse it too)
    await send({ type: "open", session: "rx-2", cfg: CFG });
    await send({ type: "finish", session: "rx-2", delayMs: 0 });
    assert.equal((await send({ type: "piece", session: "rx-2", seq: 0, data: b64([1]), cfg: CFG })).reason, "finished");
});

test("a reopened sender carries on from what each piece carries, keeping the recorder's numbers", async () => {
    const { s, send } = makeSender();
    assert.deepEqual(await send({ type: "piece", session: "rx-9", seq: 41, data: b64([7]), cfg: CFG }), { ok: true });
    await until(() => s.fetches.length === 1);
    assert.equal(s.fetches[0].q.seq, "41", "never renumbered from 0 (that would overwrite the start of the meeting)");
    assert.equal((await send({ type: "piece", session: "rx-unknown", seq: 0, data: b64([7]) })).reason, "no_session", "nothing to send it with");
});

test("a finish asked with a grace period waits for the tab's last piece, then finishes once", async () => {
    const { s, send } = makeSender();
    await send({ type: "open", session: "rx-3", cfg: CFG });
    await send({ type: "finish", session: "rx-3", delayMs: 80 });
    assert.deepEqual(await send({ type: "piece", session: "rx-3", seq: 0, data: b64([5]), cfg: CFG }), { ok: true }, "still accepted meanwhile");
    await send({ type: "finish", session: "rx-3", delayMs: 0 }); // the tab's own end arrives: at once
    await until(() => s.reports.some((r) => r.session === "rx-3" && r.event === "finished"));
    await new Promise((r) => setTimeout(r, 150));
    assert.equal(s.fetches.filter((f) => f.path === "/agent/recorder/finish").length, 1, "finished once");
    assert.ok(s.fetches.findIndex((f) => f.path === "/agent/recorder/chunk") < s.fetches.findIndex((f) => f.path === "/agent/recorder/finish"));
});

test("a refused token is reported with the server's answer; after pairing again the kept piece goes and the trouble is called off", async () => {
    let status = 401;
    const { s, send } = makeSender({ answer: (path) => (path.endsWith("/chunk") ? status : 202) });
    await send({ type: "piece", session: "rx-5", seq: 0, data: b64([1]), cfg: CFG });
    await until(() => s.reports.some((r) => r.event === "needs_pairing"));
    assert.equal(s.reports.find((r) => r.event === "needs_pairing").status, 401);
    status = 202;
    await send({ type: "update-token", token: "new-token-0123456789abcdef" });
    await until(() => s.reports.some((r) => r.event === "upload" && r.problem === ""));
    assert.equal(s.fetches.filter((f) => f.path === "/agent/recorder/chunk").length, 2, "the same piece, sent again");
});

test("a server that does not answer is reported after three tries in a row (not at the first blip), and called off when it answers", async () => {
    let status = 0;
    const { s, send } = makeSender({ fastTimers: true, answer: (path) => (path.endsWith("/chunk") ? status : 202) });
    await send({ type: "piece", session: "rx-6", seq: 0, data: b64([1]), cfg: CFG });
    await until(() => s.reports.some((r) => r.event === "upload" && r.problem === "unreachable"));
    assert.ok(s.fetches.filter((f) => f.path === "/agent/recorder/chunk").length >= 3);
    assert.equal(s.reports.filter((r) => r.event === "upload" && r.problem === "unreachable").length, 1, "said once, not at every try");
    status = 202;
    await until(() => s.reports.some((r) => r.event === "upload" && r.problem === ""));
});

test("a piece the server will never accept is reported as a gap in the recording, not dropped silently", async () => {
    const { s, send } = makeSender({ answer: (path, seq) => (path.endsWith("/chunk") && seq === 0 ? 400 : 202) });
    await send({ type: "piece", session: "rx-7", seq: 0, data: b64([1]), cfg: CFG });
    await send({ type: "piece", session: "rx-7", seq: 1, data: b64([2]), cfg: CFG });
    await until(() => s.reports.some((r) => r.event === "upload" && r.problem === "dropped"));
    assert.equal(s.reports.find((r) => r.event === "upload" && r.problem === "dropped").status, 400);
    await send({ type: "finish", session: "rx-7", delayMs: 0 });
    await until(() => s.reports.some((r) => r.event === "finished"));
    const end = s.reports.find((r) => r.event === "finished");
    assert.equal(end.sent, 1, "how much arrived is part of the last report");
    assert.equal(end.unsent, 0);
    assert.equal(end.dropped, 1);
});

test("a meeting whose audio never arrived ends as 'stopped' with nothing sent", async () => {
    const { s, send } = makeSender({ answer: (path) => (path.endsWith("/chunk") ? 401 : 404) });
    await send({ type: "piece", session: "rx-8", seq: 0, data: b64([1]), cfg: CFG });
    await until(() => s.reports.some((r) => r.event === "needs_pairing"));
    await send({ type: "finish", session: "rx-8", delayMs: 0 });
    await until(() => s.reports.some((r) => r.event === "stopped"));
    const end = s.reports.find((r) => r.event === "stopped");
    assert.equal(end.sent, 0);
    assert.equal(end.unsent, 1);
});
