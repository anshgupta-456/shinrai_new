/**
 * background.test.mjs — the service worker's flow against a fake Chrome: pairing is checked with the server before it is
 * kept and only from allowed pages; a recording begins only for a Meet tab, for the right SHINRAI meeting; its pieces are
 * relayed to the sender only from the tab that owns them; the SHINRAI page's "Record this Meet", the toolbar, the shortcut
 * and the right-click item all start the recorder IN the Meet tab (no tab capture); leaving or closing the tab finishes it.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const logicSrc = readFileSync(join(root, "logic.js"), "utf8");
const bgSrc = readFileSync(join(root, "background.js"), "utf8");

function makeBrowser(opts = {}) {
    const store = { local: {}, session: {} };
    const area = (name) => ({
        async get(keys) {
            const s = store[name];
            if (keys === null || keys === undefined) return { ...s };
            const out = {};
            for (const k of Array.isArray(keys) ? keys : [keys]) if (k in s) out[k] = s[k];
            return out;
        },
        async set(obj) {
            Object.assign(store[name], JSON.parse(JSON.stringify(obj)));
        },
        async remove(keys) {
            for (const k of Array.isArray(keys) ? keys : [keys]) delete store[name][k];
        },
    });
    const state = {
        toOffscreen: [],
        badges: [],
        tabMessages: [],
        offscreen: [],
        injected: [],
        fetches: [],
        // what a Meet tab's recorder answers to "start-now" (null = no script there)
        tabReply: opts.tabReply === undefined ? { ok: true } : opts.tabReply,
        tabs: opts.tabs ?? [],
        googleExpected: opts.googleExpected ?? false,
        // how the SHINRAI server behaves: "ok" | "refuse" (401 to everything) | "down" (no connection) | "hang" (never answers)
        server: opts.server ?? "ok",
        // addresses Chrome is withholding from the extension (its "site access" set to on-click or to specific sites)
        withheld: opts.withheld ?? [],
    };
    let onMessage;
    let onRemoved;
    let onUpdated;
    let onCommand;
    let onMenu;
    const chrome = {
        storage: { local: area("local"), session: area("session") },
        runtime: {
            getManifest: () => ({ version: "0.2.0" }),
            getURL: (p) => `chrome-extension://id/${p}`,
            getContexts: async () => (state.offscreen.length > 0 ? [{}] : []),
            onMessage: { addListener: (fn) => (onMessage = fn) },
            onInstalled: { addListener: () => {} },
            sendMessage: (msg) => {
                state.toOffscreen.push(JSON.parse(JSON.stringify(msg)));
                return Promise.resolve({ ok: true });
            },
        },
        permissions: { contains: async (p) => (p.origins || []).every((o) => !state.withheld.includes(o)) },
        offscreen: { createDocument: async (d) => void state.offscreen.push(d) },
        commands: { onCommand: { addListener: (fn) => (onCommand = fn) } },
        contextMenus: { removeAll: (cb) => cb(), create: () => {}, onClicked: { addListener: (fn) => (onMenu = fn) } },
        scripting: {
            executeScript: async (inj) => {
                state.injected.push(inj);
                if (state.tabReply === null && opts.injectFixes) state.tabReply = { ok: true };
            },
        },
        action: { setBadgeText: (b) => state.badges.push(b.text), setBadgeBackgroundColor: () => {} },
        tabs: {
            onRemoved: { addListener: (fn) => (onRemoved = fn) },
            onUpdated: { addListener: (fn) => (onUpdated = fn) },
            query: async () => state.tabs,
            sendMessage: (id, m) => {
                state.tabMessages.push([id, JSON.parse(JSON.stringify(m))]);
                if (m.type === "start-now" || m.type === "stop-now") return state.tabReply === null ? Promise.reject(new Error("no receiver")) : Promise.resolve(state.tabReply);
                return Promise.resolve();
            },
            create: () => {},
        },
    };
    const fetchImpl = async (url, init) => {
        state.fetches.push({ url: String(url), headers: init?.headers });
        const u = new URL(String(url));
        const json = (status, body) => ({ status, ok: status < 400, json: async () => body });
        if (state.server === "down") throw new TypeError("Failed to fetch");
        if (state.server === "hang") return new Promise((_, reject) => init?.signal?.addEventListener("abort", () => reject(new Error("aborted"))));
        if (state.server === "refuse") return json(401, { error: "unauthorized" });
        if (u.pathname.endsWith("/recorder/status")) {
            return init?.headers?.Authorization === "Bearer good-recorder-token-0123456789" ? json(200, { ok: true, email: "me@x.co.jp" }) : json(401, {});
        }
        if (u.pathname.endsWith("/recorder/lookup")) {
            return json(200, { meeting_id: "ev-from-lookup", title: "From calendar", matched: true, google_transcript_expected: state.googleExpected });
        }
        return json(404, {});
    };
    const context = vm.createContext({
        chrome,
        fetch: fetchImpl,
        console,
        // a test of a server that never answers shortens the waits (1 s and more) instead of sitting through them
        setTimeout: opts.fastTimers ? (fn, ms) => setTimeout(fn, ms >= 1000 ? 15 : ms) : setTimeout,
        clearTimeout,
        AbortController,
        URL,
        Date,
        JSON,
        Promise,
        Number,
        btoa,
        atob,
        self: undefined,
        importScripts: () => {
            vm.runInContext(logicSrc, context);
        },
    });
    context.self = context;
    vm.runInContext(bgSrc, context);
    const send = (msg, sender = {}) =>
        new Promise((resolve) => {
            const keep = onMessage(msg, sender, (r) => resolve(JSON.parse(JSON.stringify(r))));
            assert.equal(keep, true, "async handlers keep the channel open");
        });
    const settle = () => new Promise((r) => setTimeout(r, 20));
    return {
        send,
        settle,
        state,
        store,
        offscreen: (type) => state.toOffscreen.filter((m) => m.target === "offscreen" && m.type === type),
        onRemoved: (id) => onRemoved(id),
        onUpdated: (id, change) => onUpdated(id, change),
        command: (name, tab) => onCommand(name, tab),
        menu: (info, tab) => onMenu(info, tab),
    };
}

const PAGE = { origin: "http://localhost:3137", tab: { id: 5 } };
const GOOD = { type: "pair", token: "good-recorder-token-0123456789", apiBase: "http://127.0.0.1:3001/", email: "me@x.co.jp" };
const MEET = { tab: { id: 9 }, origin: "https://meet.google.com" };
const CODE = "abc-mnop-xyz";
const MEET_TAB = { id: 9, url: `https://meet.google.com/${CODE}?authuser=0` };

test("pairing is verified with the server first, accepted only from allowed SHINRAI pages, and keeps no bad address or token", async () => {
    const b = makeBrowser();
    assert.deepEqual(await b.send(GOOD, { origin: "https://evil.example", tab: { id: 1 } }), { ok: false, error: "origin_not_allowed" });
    assert.deepEqual(await b.send({ ...GOOD, token: "x" }, PAGE), { ok: false, error: "bad_pairing" });
    assert.deepEqual(await b.send({ ...GOOD, apiBase: "javascript:alert(1)" }, PAGE), { ok: false, error: "bad_pairing" });
    assert.deepEqual(await b.send({ ...GOOD, token: "wrong-recorder-token-0123456789" }, PAGE), { ok: false, error: "token_refused" });
    assert.equal(b.store.local.pairing, undefined, "nothing kept so far");
    assert.deepEqual(await b.send(GOOD, PAGE), { ok: true, email: "me@x.co.jp" });
    assert.equal(b.store.local.pairing.apiBase, "http://127.0.0.1:3001", "trailing slash trimmed");
    assert.equal((await b.send({ type: "ping" }, PAGE)).paired, true);
    assert.ok(b.offscreen("update-token").length > 0, "a recording waiting for a token carries on");
});

test("a Meet page cannot pair, announce a meeting or ask for a recording (only SHINRAI pages may)", async () => {
    const b = makeBrowser();
    assert.equal((await b.send(GOOD, MEET)).error, "origin_not_allowed");
    assert.equal((await b.send({ type: "expect", code: CODE, meetingId: "m", title: "t" }, MEET)).error, "origin_not_allowed");
    await b.send(GOOD, PAGE);
    assert.equal((await b.send({ type: "record", code: CODE, meetingId: "m", title: "t" }, MEET)).error, "origin_not_allowed");
});

test("begin: not paired → refused; paired → a session for the meeting SHINRAI announced, and the sender is opened — no tab capture", async () => {
    const b = makeBrowser();
    assert.equal((await b.send({ type: "begin", code: CODE, mime: "audio/webm;codecs=opus" }, MEET)).reason, "not_paired");
    await b.send(GOOD, PAGE);
    await b.send({ type: "expect", code: CODE, meetingId: "ev-weekly", title: "Weekly sync" }, PAGE);
    assert.equal((await b.send({ type: "begin", code: CODE }, PAGE)).reason, "not_a_meet_tab", "only a Meet tab records");
    const r = await b.send({ type: "begin", code: CODE, mime: "audio/webm;codecs=opus" }, MEET);
    assert.equal(r.ok, true);
    assert.equal(r.meetingId, "ev-weekly");
    assert.match(r.session, /^rx-[0-9a-f]{32}$/);
    assert.equal(b.state.offscreen.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(b.state.offscreen[0].reasons)), ["BLOBS"], "the offscreen page only sends audio; it captures nothing");
    const open = b.offscreen("open")[0];
    assert.equal(open.session, r.session);
    assert.deepEqual(open.cfg, { apiBase: "http://127.0.0.1:3001", token: "good-recorder-token-0123456789", meetingId: "ev-weekly", code: CODE, mime: "audio/webm" });
    assert.ok(!/tabCapture|getMediaStreamId|desktopCapture/.test(bgSrc), "no capture API anywhere in the worker");
    // a second begin from the same tab is the same recording
    const again = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.equal(again.already, true);
    assert.equal(again.session, r.session);
});

test("a join that did not come from SHINRAI is matched to its calendar event by the server, with the recorder token", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const r = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.equal(r.meetingId, "ev-from-lookup");
    assert.ok(b.state.fetches.some((f) => f.url.includes(`/agent/recorder/lookup?code=${CODE}`)));
    for (const f of b.state.fetches) {
        assert.equal(f.headers.Authorization, "Bearer good-recorder-token-0123456789");
        assert.equal(f.headers["x-shinrai-product"], "corporate");
    }
});

test("pieces are relayed to the sender only from the tab that is recording that session, in the shape the sender expects", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const { session } = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.deepEqual(await b.send({ type: "piece", session, seq: 0, data: "AAEC" }, MEET), { ok: true });
    const piece = b.offscreen("piece")[0];
    assert.equal(piece.session, session);
    assert.equal(piece.seq, 0);
    assert.equal(piece.data, "AAEC");
    assert.equal(piece.cfg.meetingId, "ev-from-lookup", "every piece carries what a reopened sender needs");
    // another tab, another session, a page that is not Meet, or a bad number: refused
    assert.equal((await b.send({ type: "piece", session, seq: 1, data: "AA" }, { tab: { id: 10 }, origin: "https://meet.google.com" })).ok, false);
    assert.equal((await b.send({ type: "piece", session: "rx-other", seq: 1, data: "AA" }, MEET)).ok, false);
    assert.equal((await b.send({ type: "piece", session, seq: 1, data: "AA" }, { tab: { id: 9 }, origin: "https://evil.example" })).ok, false);
    assert.equal((await b.send({ type: "piece", session, seq: -1, data: "AA" }, MEET)).reason, "bad_piece");
    assert.equal(b.offscreen("piece").length, 1);
});

test("the recorder's events drive the badge; the tab's end, leaving the meeting or closing the tab finishes it", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const { session } = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-started", session, mic: true }, MEET);
    assert.ok(b.state.badges.includes("REC"));
    assert.equal((await b.send({ type: "state", code: CODE }, MEET)).recording, true);

    // the tab says it stopped and sent its last piece: finish at once
    await b.send({ type: "end", session }, MEET);
    assert.equal(b.offscreen("finish").at(-1).delayMs, 0);
    assert.equal(b.offscreen("finish").at(-1).session, session);
    assert.equal((await b.send({ type: "state", code: CODE }, MEET)).recording, false, "finishing: no longer recording");
    await b.send({ type: "rec-event", session, event: "finished" }, {});
    assert.equal(b.store.session["rec:9"], undefined);
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "rec-status", status: "finished" }]);

    // leaving the meeting in the tab: finished after a grace period for the last piece
    const second = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.onUpdated(9, { url: `https://meet.google.com/${CODE}?authuser=2` });
    await b.settle();
    assert.equal(b.offscreen("finish").filter((m) => m.session === second.session).length, 0, "still the same meeting: nothing");
    await b.onUpdated(9, { url: "https://meet.google.com/landing" });
    await b.settle();
    const fin = b.offscreen("finish").filter((m) => m.session === second.session);
    assert.equal(fin.length, 1);
    assert.ok(fin[0].delayMs > 0, "the tab gets time to send its last piece");

    // closing the tab: at once
    const third = makeBrowser();
    await third.send(GOOD, PAGE);
    const s3 = await third.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await third.onRemoved(9);
    await third.settle();
    const f3 = third.offscreen("finish").filter((m) => m.session === s3.session);
    assert.equal(f3.length, 1);
    assert.equal(f3[0].delayMs, 0);
});

test("a recording that could not start is finished with what got through, and the reason is kept for the popup", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const { session } = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-failed", session, message: "NotReadableError" }, MEET);
    assert.equal(b.store.local.lastError.message, "NotReadableError");
    assert.equal(b.offscreen("finish").length, 1);
    assert.ok(b.state.badges.includes("!"));
});

test("the popup is told whether the server still accepts the pairing (a stored pairing alone is not 'connected')", async () => {
    const b = makeBrowser({ fastTimers: true });
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).server, "", "not paired: nothing to ask");
    await b.send(GOOD, PAGE);
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).server, "ok");
    b.state.server = "refuse";
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).server, "refused");
    b.state.server = "down";
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).server, "unreachable");
    b.state.server = "hang";
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).server, "unreachable", "a server that never answers does not hold the popup");
});

test("audio that is not reaching the server is kept with the recording, shown on the Meet tab and remembered", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const { session } = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-started", session, mic: true }, MEET);
    // the server refuses the recorder's token
    await b.send({ type: "rec-event", session, event: "needs_pairing", status: 401 }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "refused");
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "rec-status", status: "upload", problem: "refused" }]);
    assert.match(b.store.local.lastError.message, /refus/i);
    assert.equal(b.state.badges.at(-1), "!");
    // the server stops answering
    await b.send({ type: "rec-event", session, event: "upload", problem: "unreachable", status: 0 }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "unreachable");
    assert.match(b.store.local.lastError.message, /did not answer/i);
    // it gets through again: the trouble is gone from the tab and the badge
    await b.send({ type: "rec-event", session, event: "upload", problem: "" }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "");
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "rec-status", status: "upload", problem: "" }]);
    assert.equal(b.state.badges.at(-1), "REC");
    // an unknown problem word from the sender is not passed on
    await b.send({ type: "rec-event", session, event: "upload", problem: "<b>x</b>" }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "");
});

test("a meeting whose audio never reached the server is said so afterwards, a meeting that arrived is not", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const first = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-event", session: first.session, event: "finished", sent: 12, unsent: 0 }, {});
    assert.equal(b.store.local.lastError, undefined, "it arrived: nothing to report");
    const second = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-event", session: second.session, event: "stopped", sent: 0, unsent: 7 }, {});
    assert.match(b.store.local.lastError.message, /No audio of this meeting reached SHINRAI/);
    const third = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-event", session: third.session, event: "finished", sent: 9, unsent: 2 }, {});
    assert.match(b.store.local.lastError.message, /9 .*sent.*2 .*not/i);
});

test("a start that fails is remembered with its real reason (toolbar, shortcut, right-click or the page's own button)", async () => {
    const b = makeBrowser({ tabReply: { ok: false, reason: "failed", message: "the microphone is busy" } });
    await b.send(GOOD, PAGE);
    const r = await b.send({ type: "approve", tabId: 9, code: CODE }, {});
    assert.equal(r.message, "the microphone is busy");
    assert.equal(b.store.local.lastError.message, "the microphone is busy");
    // waiting for the person's click on the page is not a problem
    const c = makeBrowser({ tabReply: { ok: false, reason: "needs_click" } });
    await c.send(GOOD, PAGE);
    await c.send({ type: "approve", tabId: 9, code: CODE }, {});
    assert.equal(c.store.local.lastError, undefined);
    // the page's own Record button failed before a session existed
    await c.send({ type: "start-failed", message: "this browser cannot record audio" }, MEET);
    assert.equal(c.store.local.lastError.message, "this browser cannot record audio");
    // only the Meet tab may say so
    const d = makeBrowser();
    await d.send({ type: "start-failed", message: "x" }, { origin: "https://evil.example", tab: { id: 3 } });
    assert.equal(d.store.local.lastError, undefined);
});

test("a server that never answers the meeting lookup does not hold up the start of the recording", async () => {
    const b = makeBrowser({ fastTimers: true });
    await b.send(GOOD, PAGE);
    b.state.server = "hang";
    const r = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.equal(r.ok, true);
    assert.match(r.meetingId, new RegExp(`^gmeet-${CODE}-\\d{4}-\\d{2}-\\d{2}$`), "it records under the meeting's own code");
});

test("site access withheld by Chrome is told apart from a server that is away, and no recording is started into the void", async () => {
    // Chrome's "site access" for the extension set to "on click" (or to specific sites) withholds the server's address:
    // every call to it fails at once inside the browser. It read as "the server is not answering" — it never left Chrome.
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const callsBefore = b.state.fetches.length;
    b.state.withheld = ["http://127.0.0.1:3001/*"];
    const st = await b.send({ type: "popup-state", tabId: 9 }, {});
    assert.equal(st.server, "blocked");
    assert.equal(b.state.fetches.length, callsBefore, "no call is made that Chrome would block");
    const r = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.deepEqual(r, { ok: false, reason: "server_blocked" });
    assert.equal(b.store.session["rec:9"], undefined, "nothing is recorded that could not be saved");
    assert.match(b.store.local.lastError.message, /site access/i);
    // Meet itself withheld: the recorder is not on Meet pages by itself
    b.state.withheld = ["https://meet.google.com/*"];
    const st2 = await b.send({ type: "popup-state", tabId: 9 }, {});
    assert.equal(st2.server, "ok");
    assert.equal(st2.meetAllowed, false);
    b.state.withheld = [];
    const st3 = await b.send({ type: "popup-state", tabId: 9 }, {});
    assert.equal(st3.meetAllowed, true);
    assert.equal(st3.server, "ok");
    assert.equal((await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET)).ok, true, "allowed again: it records");
});

test("audio that stops arriving because Chrome withdrew site access mid-meeting is called that, not 'the server is away'", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const { session } = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "rec-started", session, mic: true }, MEET);
    b.state.withheld = ["http://127.0.0.1:3001/*"];
    await b.send({ type: "rec-event", session, event: "upload", problem: "unreachable", status: 0 }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "blocked");
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "rec-status", status: "upload", problem: "blocked" }]);
    assert.match(b.store.local.lastError.message, /site access/i);
    // with the address allowed, the same report is a server that is away
    b.state.withheld = [];
    await b.send({ type: "rec-event", session, event: "upload", problem: "unreachable", status: 0 }, {});
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).recording.problem, "unreachable");
});

test("Not now / Stop are remembered for that meeting in that tab", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    await b.send({ type: "decide", code: "other-code-abc", decision: "declined" }, MEET);
    assert.equal((await b.send({ type: "state", code: "other-code-abc" }, MEET)).decision, "declined");
    await b.send({ type: "decide", code: CODE, decision: "approved" }, MEET);
    assert.equal((await b.send({ type: "state", code: CODE }, MEET)).decision, "approved");
});

test("'Record this Meet' on the SHINRAI page records the open Meet tab now, and a Meet joined later by itself", async () => {
    const b = makeBrowser({ tabs: [MEET_TAB, { id: 11, url: "https://meet.google.com/zzz-zzzz-zzz" }] });
    assert.equal((await b.send({ type: "record", code: CODE, meetingId: "ev-weekly", title: "Weekly" }, PAGE)).error, "not_paired");
    await b.send(GOOD, PAGE);
    const r = await b.send({ type: "record", code: CODE, meetingId: "ev-weekly", title: "Weekly" }, PAGE);
    assert.deepEqual(r, { ok: true, tabs: 1, started: 1 });
    assert.deepEqual(b.state.tabMessages.filter((m) => m[1].type === "start-now").map((m) => m[0]), [9], "only the tab of that meeting");
    // a tab that joins the meeting later (or reloads) is told it is approved
    assert.equal((await b.send({ type: "state", code: CODE }, { tab: { id: 12 }, origin: "https://meet.google.com" })).decision, "approved");
    // ...unless the person said Stop there
    await b.send({ type: "decide", code: CODE, decision: "declined" }, { tab: { id: 12 }, origin: "https://meet.google.com" });
    assert.equal((await b.send({ type: "state", code: CODE }, { tab: { id: 12 }, origin: "https://meet.google.com" })).decision, "declined");
    // and it records into the meeting the page named
    const begun = await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    assert.equal(begun.meetingId, "ev-weekly");
});

test("the toolbar's Start, the shortcut and the right-click item start the recorder in the Meet tab; a tab without it gets it", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    const r = await b.send({ type: "approve", tabId: 9, code: CODE }, {});
    assert.equal(r.ok, true);
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "start-now" }]);

    await b.command("some-other-command", MEET_TAB);
    await b.command("record-meeting", { id: 4, url: "https://meet.google.com/landing" });
    const before = b.state.tabMessages.length;
    assert.equal(b.state.tabMessages.filter((m) => m[0] === 4).length, 0, "not a meeting: nothing");
    await b.command("record-meeting", MEET_TAB);
    assert.equal(b.state.tabMessages.length, before + 1);
    assert.equal((await b.send({ type: "state", code: CODE }, MEET)).decision, "approved");
    await b.menu({ menuItemId: "shinrai-record" }, MEET_TAB);
    await b.settle();
    assert.equal(b.state.tabMessages.filter((m) => m[1].type === "start-now").length, 3);

    // a Meet tab opened before the extension was installed has no recorder: it is put there, then asked again
    const c = makeBrowser({ tabReply: null, injectFixes: true });
    await c.send(GOOD, PAGE);
    const rc = await c.send({ type: "approve", tabId: 9, code: CODE }, {});
    assert.equal(rc.ok, true);
    assert.deepEqual(c.state.injected.map((i) => [i.files.join(","), i.world ?? "ISOLATED"]), [["meet-hook.js", "MAIN"], ["logic.js,content.js", "ISOLATED"]]);
    // not paired: the popup says so instead of starting
    const d = makeBrowser();
    assert.equal((await d.send({ type: "approve", tabId: 9, code: CODE }, {})).reason, "not_paired");
});

test("Stop from the popup stops the recorder in the tab; a tab that no longer answers is finished from here", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    await b.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await b.send({ type: "stop", tabId: 9, code: CODE }, {});
    assert.deepEqual(b.state.tabMessages.at(-1), [9, { type: "stop-now" }]);
    assert.equal(b.offscreen("finish").length, 0, "the tab finishes it after its last piece");

    const c = makeBrowser({ tabReply: null });
    await c.send(GOOD, PAGE);
    await c.send({ type: "begin", code: CODE, mime: "audio/webm" }, MEET);
    await c.send({ type: "stop", tabId: 9, code: CODE }, {});
    assert.equal(c.offscreen("finish").length, 1);
});

test("the server's Workspace flag reaches the Meet page (it waits longer before asking), looked up once per meeting", async () => {
    const b = makeBrowser({ googleExpected: true });
    await b.send(GOOD, PAGE);
    assert.equal((await b.send({ type: "state", code: CODE, inCall: false }, MEET)).googleExpected, false, "not in the call yet: not asked");
    assert.equal((await b.send({ type: "state", code: CODE, inCall: true }, MEET)).googleExpected, true);
    assert.equal((await b.send({ type: "state", code: CODE, inCall: true }, MEET)).googleExpected, true);
    assert.equal(b.state.fetches.filter((f) => f.url.includes("/lookup")).length, 1, "cached");
    const personal = makeBrowser({ googleExpected: false });
    await personal.send(GOOD, PAGE);
    assert.equal((await personal.send({ type: "state", code: CODE, inCall: true }, MEET)).googleExpected, false);
});

test("what the Meet page reports is kept per tab and shown by the popup (so a silent page can be diagnosed)", async () => {
    const b = makeBrowser();
    await b.send(GOOD, PAGE);
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).seen, null);
    await b.send({ type: "state", code: CODE, inCall: true, how: "page", googleTranscribing: false }, MEET);
    const seen = (await b.send({ type: "popup-state", tabId: 9 }, {})).seen;
    assert.equal(seen.code, CODE);
    assert.equal(seen.inCall, true);
    assert.equal(seen.how, "page");
    assert.equal((await b.send({ type: "popup-state", tabId: 10 }, {})).seen, null, "another tab has its own report");
});

test("the worker tells the popup which build it is running (so an older copy Chrome kept can be told apart)", async () => {
    const b = makeBrowser();
    const manifest = JSON.parse(readFileSync(join(root, "manifest.json"), "utf8"));
    assert.equal((await b.send({ type: "popup-state", tabId: 9 }, {})).build, manifest.version);
});

test("an unknown message is answered, never ignored", async () => {
    const b = makeBrowser();
    assert.deepEqual(await b.send({ type: "format-the-disk" }, PAGE), { ok: false, error: "unknown_message" });
});
