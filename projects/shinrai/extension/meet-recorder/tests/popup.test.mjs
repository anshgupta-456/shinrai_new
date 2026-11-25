/**
 * popup.test.mjs — the toolbar popup against a fake page and a fake Chrome. Chrome reads the popup's files from disk every
 * time it opens, but keeps running the service worker it loaded until the extension is reloaded: after the files are
 * updated, an older worker answers the new popup. The popup must say so (and offer the reload) instead of offering a
 * "Start recording" that the old worker cannot carry out.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const logicSrc = readFileSync(join(root, "logic.js"), "utf8");
const popupSrc = readFileSync(join(root, "popup.js"), "utf8");
const MANIFEST = JSON.parse(readFileSync(join(root, "manifest.json"), "utf8"));
const BUILD = MANIFEST.version;
const MEET_TAB = { id: 9, url: "https://meet.google.com/abc-mnop-xyz?authuser=0" };

function element(tag) {
    return {
        tag,
        className: "",
        children: [],
        listeners: {},
        own: "",
        appendChild(c) {
            this.children.push(c);
            return c;
        },
        addEventListener(type, fn) {
            (this.listeners[type] = this.listeners[type] || []).push(fn);
        },
        click() {
            for (const fn of this.listeners.click || []) fn({ currentTarget: this });
        },
        set textContent(v) {
            this.own = String(v);
            this.children = [];
        },
        get textContent() {
            return this.own + this.children.map((c) => c.textContent).join("");
        },
    };
}

/** Opens the popup with the worker answering `popupState` (null: the worker does not answer). */
async function openPopup(popupState, opts = {}) {
    const statusEl = element("div");
    const actionsEl = element("div");
    const state = { sent: [], reloads: 0, closed: 0, requested: [], opened: [] };
    const chrome = {
        permissions: {
            // Chrome's own prompt: `opts.grant` is the person's answer
            request(p, cb) {
                state.requested.push(JSON.parse(JSON.stringify(p)));
                setTimeout(() => cb(opts.grant !== false), 0);
            },
        },
        runtime: {
            id: "hphilbchgnpjpgohnpppkpnbcgffobma",
            getManifest: () => MANIFEST,
            lastError: undefined,
            sendMessage(msg, cb) {
                state.sent.push(msg);
                setTimeout(() => {
                    if (msg.type === "popup-state" && popupState === null) {
                        chrome.runtime.lastError = { message: "Could not establish connection. Receiving end does not exist." };
                        cb(undefined);
                        chrome.runtime.lastError = undefined;
                        return;
                    }
                    if (msg.type === "popup-state") cb(JSON.parse(JSON.stringify(popupState)));
                    else cb(msg.type === "approve" && opts.approve ? opts.approve : { ok: true });
                }, 0);
            },
            reload() {
                state.reloads += 1;
            },
            openOptionsPage() {},
        },
        tabs: { query: async () => [MEET_TAB], create: (t) => state.opened.push(t.url) },
        storage: { local: { get: async () => ({}) } },
    };
    const context = vm.createContext({
        chrome,
        navigator: { language: opts.language || "en-US", platform: "Win32" },
        document: { getElementById: (id) => (id === "status" ? statusEl : actionsEl), createElement: element },
        window: { close: () => (state.closed += 1) },
        URL,
        Date,
        Promise,
        setTimeout,
        console,
        self: undefined,
    });
    context.self = context;
    vm.runInContext(logicSrc, context);
    vm.runInContext(popupSrc, context);
    await new Promise((r) => setTimeout(r, 30));
    const readLines = () => statusEl.children.map((p) => ({ cls: p.className, text: p.textContent }));
    const lines = readLines();
    const buttons = actionsEl.children;
    // `lines` / `text` are what the popup showed when it opened; `now()` is what it shows after a click
    return { lines, buttons, state, text: lines.map((l) => l.text).join("\n"), now: () => readLines().map((l) => l.text).join("\n") };
}

const IN_CALL = { paired: true, email: "operator@shinrai.local", recording: null, seen: { code: "abc-mnop-xyz", inCall: true, how: "button", at: Date.now() } };

test("an older worker (no build in its answer) gets a warning and a reload button, not a Start recording button", async () => {
    const p = await openPopup(IN_CALL); // what 0.1.0 answers: no build
    const warn = p.lines.find((l) => /older copy/.test(l.text));
    assert.ok(warn, p.text);
    assert.equal(warn.cls, "bad");
    assert.match(p.text, /reload the Meet tab \(F5\)/);
    assert.deepEqual(p.buttons.map((b) => b.textContent), ["Reload the recorder"]);
    p.buttons[0].click();
    assert.equal(p.state.reloads, 1, "the button reloads the extension from its files");
    assert.ok(!p.state.sent.some((m) => m.type === "approve"), "nothing is started on the old worker");
});

test("a worker of another build is an older copy too", async () => {
    const p = await openPopup({ ...IN_CALL, build: "0.1.9" });
    assert.match(p.text, /older copy/);
});

test("when a recording is running on the older copy, the warning says the reload stops it", async () => {
    const p = await openPopup({ ...IN_CALL, recording: { state: "recording", code: "abc-mnop-xyz" } });
    assert.match(p.text, /stops the recording in progress/);
});

test("the current worker gets no warning, and the popup offers to start recording", async () => {
    const p = await openPopup({ ...IN_CALL, build: BUILD });
    assert.doesNotMatch(p.text, /older copy/);
    assert.deepEqual(p.buttons.map((b) => b.textContent), ["Start recording this meeting"]);
    p.buttons[0].click();
    await new Promise((r) => setTimeout(r, 10));
    assert.ok(p.state.sent.some((m) => m.type === "approve" && m.tabId === 9), "Start asks the worker");
    assert.equal(p.state.reloads, 0);
});

test("a start that fails shows its real reason, not the bare word 'failed'", async () => {
    const p = await openPopup({ ...IN_CALL, build: BUILD, server: "ok" }, { approve: { ok: false, reason: "failed", message: "the extension did not answer — reload this Meet tab" } });
    p.buttons[0].click();
    await new Promise((r) => setTimeout(r, 20));
    assert.match(p.now(), /Could not start: the extension did not answer — reload this Meet tab/);
    assert.equal(p.state.closed, 0, "the popup stays open to show it");
    // a reason the popup knows keeps its own explanation
    const q = await openPopup({ ...IN_CALL, build: BUILD, server: "ok" }, { approve: { ok: false, reason: "needs_click" } });
    q.buttons[0].click();
    await new Promise((r) => setTimeout(r, 20));
    assert.match(q.now(), /click “Record” on the Meet page/);
});

test("the server's own answer decides 'Connected': a refused or silent server is said, with what to do", async () => {
    let p = await openPopup({ ...IN_CALL, build: BUILD, server: "ok" });
    assert.ok(p.lines.some((l) => l.cls === "ok" && /^Connected as operator@shinrai\.local/.test(l.text)), p.text);
    p = await openPopup({ ...IN_CALL, build: BUILD, server: "refused" });
    assert.ok(!p.lines.some((l) => /^Connected as/.test(l.text)), "not 'connected' when the server refuses the pairing");
    assert.ok(p.lines.some((l) => l.cls === "bad" && /no longer accepts/.test(l.text) && /Connect the Meet recorder/.test(l.text)), p.text);
    p = await openPopup({ ...IN_CALL, build: BUILD, server: "unreachable", apiBase: "http://127.0.0.1:3001" });
    assert.ok(!p.lines.some((l) => /^Connected as/.test(l.text)));
    assert.ok(p.lines.some((l) => l.cls === "bad" && /not answering/.test(l.text) && /127\.0\.0\.1:3001/.test(l.text)), p.text);
});

test("while recording, the popup says when the audio is not reaching SHINRAI", async () => {
    const rec = { state: "recording", code: "abc-mnop-xyz", title: "Weekly" };
    let p = await openPopup({ ...IN_CALL, build: BUILD, server: "ok", recording: { ...rec, problem: "refused" } });
    assert.ok(p.lines.some((l) => l.cls === "bad" && /nothing is being saved/i.test(l.text)), p.text);
    p = await openPopup({ ...IN_CALL, build: BUILD, server: "ok", recording: { ...rec, problem: "" } });
    assert.doesNotMatch(p.text, /nothing is being saved|cannot be reached/i);
    assert.match(p.text, /Recording this meeting/);
});

test("when Chrome withholds site access the popup says so and offers Allow and the settings page, not a Start that cannot be saved", async () => {
    const blocked = { ...IN_CALL, build: BUILD, server: "blocked", meetAllowed: false, apiBase: "http://127.0.0.1:3001" };
    const p = await openPopup(blocked);
    assert.ok(p.lines.some((l) => l.cls === "bad" && /Chrome is not letting this recorder reach SHINRAI/.test(l.text) && /127\.0\.0\.1:3001/.test(l.text)), p.text);
    assert.match(p.text, /Site access/);
    assert.ok(!p.lines.some((l) => /^Connected as/.test(l.text)), "not 'connected' while Chrome blocks it");
    assert.deepEqual(p.buttons.map((b) => b.textContent), ["Allow", "Open the extension's settings"]);
    const asksBefore = p.state.sent.filter((m) => m.type === "popup-state").length;
    p.buttons[0].click();
    assert.equal(p.state.requested.length, 1, "Chrome is asked at once, in the click itself");
    const asked = p.state.requested[0].origins;
    assert.ok(asked.includes("http://127.0.0.1:3001/*"), "the paired server");
    assert.ok(asked.includes("https://meet.google.com/*"), "and Meet");
    await new Promise((r) => setTimeout(r, 30));
    assert.ok(p.state.sent.filter((m) => m.type === "popup-state").length > asksBefore, "allowed: the popup looks again");
    p.buttons[1].click();
    assert.equal(p.state.opened[0], "chrome://extensions/?id=hphilbchgnpjpgohnpppkpnbcgffobma");
    // the person says no: it stays, and says what to do by hand
    const q = await openPopup(blocked, { grant: false });
    q.buttons[0].click();
    await new Promise((r) => setTimeout(r, 30));
    assert.match(q.now(), /not allowed/i);
});

test("the server is reachable but Chrome keeps the recorder off Meet pages: said, with Allow, and Start still offered", async () => {
    const p = await openPopup({ ...IN_CALL, build: BUILD, server: "ok", meetAllowed: false, apiBase: "http://127.0.0.1:3001" });
    assert.ok(p.lines.some((l) => l.cls === "warn" && /only after you click this icon/.test(l.text)), p.text);
    assert.deepEqual(p.buttons.map((b) => b.textContent), ["Allow on Google Meet", "Start recording this meeting"]);
    p.buttons[0].click();
    assert.deepEqual(p.state.requested[0].origins, ["https://meet.google.com/*"]);
    // nothing withheld: no such line, no such button
    const q = await openPopup({ ...IN_CALL, build: BUILD, server: "ok", meetAllowed: true });
    assert.doesNotMatch(q.text, /only after you click this icon|not letting/);
    assert.deepEqual(q.buttons.map((b) => b.textContent), ["Start recording this meeting"]);
});

test("a worker that does not answer is not called an older copy", async () => {
    const p = await openPopup(null);
    assert.doesNotMatch(p.text, /older copy/);
    assert.equal(p.state.reloads, 0);
});

test("the warning is in Japanese for a Japanese browser", async () => {
    const p = await openPopup(IN_CALL, { language: "ja" });
    assert.match(p.text, /古い版/);
    assert.deepEqual(p.buttons.map((b) => b.textContent), ["レコーダーを再読み込み"]);
});
