/**
 * content.test.mjs — the recorder in the Meet tab, against a fake page: it records the other participants' audio Meet
 * plays plus this person's microphone (following Meet's mute), never Meet's own copy of the microphone twice; it sends
 * numbered pieces in order and says "end" only after the last one; it never stops a track of the call; and when the browser
 * wants a click first it waits for the person's Record click instead of retrying.
 */
import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const logicSrc = readFileSync(join(root, "logic.js"), "utf8");
const contentSrc = readFileSync(join(root, "content.js"), "utf8");

class FakeEl {
    constructor(tag) {
        this.tag = tag;
        this.children = [];
        this.attrs = {};
        this.style = {};
        this.listeners = {};
        this._text = "";
        this.parent = null;
        this.srcObject = null;
    }
    get textContent() {
        return this._text + this.children.map((c) => c.textContent).join("");
    }
    set textContent(v) {
        this.children = [];
        this._text = String(v);
    }
    setAttribute(k, v) {
        this.attrs[k] = String(v);
    }
    getAttribute(k) {
        return k in this.attrs ? this.attrs[k] : null;
    }
    appendChild(c) {
        c.parent = this;
        this.children.push(c);
        return c;
    }
    addEventListener(t, fn) {
        (this.listeners[t] ||= []).push(fn);
    }
    attachShadow() {
        this.shadow = new FakeEl("#shadow");
        return this.shadow;
    }
    remove() {
        if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this);
        this.parent = null;
    }
    contains(n) {
        return n === this || this.children.some((c) => c.contains(n));
    }
    all() {
        return [this, ...this.children.flatMap((c) => c.all())];
    }
}

function track(id, label = "") {
    return { id, kind: "audio", label, readyState: "live", stopped: false, stop() { this.stopped = true; }, addEventListener() {} };
}
class FakeMediaStream {
    constructor(tracks = []) {
        this.tracks = tracks;
    }
    getAudioTracks() {
        return this.tracks.filter((t) => t.kind === "audio");
    }
    getTracks() {
        return this.tracks;
    }
}
function media(tag, tracks) {
    const el = new FakeEl(tag);
    el.srcObject = new FakeMediaStream(tracks);
    return el;
}

function makePage(opts = {}) {
    const s = {
        sent: [],
        intervals: [],
        contexts: [],
        recorders: [],
        gains: [],
        events: [],
        allowAudio: opts.allowAudio ?? true,
        inCall: true,
        decision: opts.decision ?? null,
        icons: [Object.assign(new FakeEl("i"), { _text: "call_end" })],
        mediaEls: opts.mediaEls ?? [],
        muteButtons: opts.muteButtons ?? [],
        mic: opts.noMic ? null : new FakeMediaStream([track("own-mic", "Mic A")]),
        clock: { t: 1_000_000 },
        listener: null,
    };
    const html = new FakeEl("html");
    const document = {
        documentElement: html,
        createElement: (tag) => new FakeEl(tag),
        querySelectorAll(sel) {
            if (sel === "button i, button span") return s.inCall ? s.icons : [];
            if (sel === "audio, video") return s.mediaEls;
            if (sel === "[data-is-muted]") return s.muteButtons;
            return [];
        },
        querySelector(sel) {
            if (/Leave call/.test(sel)) return null;
            if (sel.startsWith("video")) return s.inCall ? {} : null;
            return null;
        },
        dispatchEvent: (ev) => s.events.push(ev.type),
    };
    class FakeCtx {
        constructor() {
            this.state = "suspended";
            this.sources = [];
            s.contexts.push(this);
        }
        async resume() {
            if (s.allowAudio) this.state = "running";
        }
        createMediaStreamDestination() {
            return { stream: { id: "mixed" } };
        }
        createMediaStreamSource(stream) {
            const n = { stream, disconnected: false, connect() {}, disconnect() { this.disconnected = true; } };
            this.sources.push(n);
            return n;
        }
        createGain() {
            const g = { gain: { value: 1 }, connect() {} };
            s.gains.push(g);
            return g;
        }
        async close() {
            this.state = "closed";
        }
    }
    class FakeRecorder {
        static isTypeSupported(m) {
            return m.startsWith("audio/webm");
        }
        constructor(stream, o) {
            this.stream = stream;
            this.opts = o;
            this.state = "inactive";
            this.stopListeners = [];
            s.recorders.push(this);
        }
        start(ms) {
            this.state = "recording";
            this.timeslice = ms;
        }
        emit(bytes) {
            this.ondataavailable({ data: { size: bytes.length, arrayBuffer: async () => new Uint8Array(bytes).buffer } });
        }
        stop() {
            this.emit([9, 9]); // the last partial piece
            this.state = "inactive";
            this.stopListeners.forEach((f) => f());
        }
        addEventListener(t, f) {
            if (t === "stop") this.stopListeners.push(f);
        }
    }
    const background = (msg) => {
        if (msg.type === "begin") return opts.begin ?? { ok: true, session: "rx-session-1", meetingId: "ev-1", title: "Weekly" };
        if (msg.type === "state") return { paired: true, recording: false, decision: s.decision, googleExpected: false };
        return { ok: true };
    };
    const chrome = {
        runtime: {
            id: "ext",
            lastError: undefined,
            sendMessage: (msg, cb) => {
                s.sent.push(JSON.parse(JSON.stringify(msg))); // in the order the page sends them
                // a test may hold the answers to pieces (a slow server), as the last piece after Stop can be
                const held = msg.type === "piece" && s.pieceHold ? s.pieceHold : Promise.resolve();
                held.then(() => setTimeout(() => cb(background(msg)), 0));
            },
            onMessage: { addListener: (fn) => (s.listener = fn) },
        },
    };
    const context = vm.createContext({
        chrome,
        document,
        location: { pathname: "/abc-mnop-xyz" },
        navigator: {
            language: "en-US",
            platform: "Win32",
            mediaDevices: {
                getUserMedia: async () => {
                    if (!s.mic) throw new Error("NotAllowedError");
                    return s.mic;
                },
                enumerateDevices: async () => [{ kind: "audioinput", label: "Mic A" }],
            },
        },
        AudioContext: FakeCtx,
        MediaRecorder: FakeRecorder,
        MediaStream: FakeMediaStream,
        MutationObserver: class {
            observe() {}
        },
        CustomEvent: class {
            constructor(type) {
                this.type = type;
            }
        },
        setInterval: (fn, ms) => {
            const i = { fn, ms, cleared: false };
            s.intervals.push(i);
            return i;
        },
        clearInterval: (i) => {
            if (i) i.cleared = true;
        },
        setTimeout,
        clearTimeout,
        Date: { now: () => s.clock.t },
        btoa,
        atob,
        console,
    });
    context.window = context;
    context.self = context;
    vm.runInContext(logicSrc, context);
    vm.runInContext(contentSrc, context);
    const settle = (ms = 15) => new Promise((r) => setTimeout(r, ms));
    const loop = s.intervals.find((i) => i.ms === 2000);
    return {
        s,
        settle,
        tick: async () => {
            loop.fn();
            await settle();
        },
        message: (msg) =>
            new Promise((resolve) => {
                // (objects made inside the page's sandbox have another prototype: compare their contents)
                const keep = s.listener(msg, {}, (r) => resolve(r === undefined ? r : JSON.parse(JSON.stringify(r))));
                if (!keep) resolve(undefined);
            }),
        bar: () => (html.children[0] && html.children[0].shadow ? html.children[0].shadow.all() : []),
        timer: (ms) => s.intervals.filter((i) => i.ms === ms && !i.cleared).at(-1),
        sentOf: (type) => s.sent.filter((m) => m.type === type),
    };
}

test("Record: the others' audio (once each) and this person's microphone, never Meet's copy of it; pieces in order; end after the last", async () => {
    const remote1 = track("remote-1", "8f2c-remote");
    const meetMic = track("meet-mic", "Mic A");
    const p = makePage({
        mediaEls: [media("audio", [remote1]), media("audio", [remote1]), media("video", [meetMic])],
        muteButtons: [Object.assign(new FakeEl("button"), { attrs: { "aria-label": "Turn off microphone (ctrl + d)", "data-is-muted": "false" } })],
    });
    await p.tick(); // the page reads its meeting and that the person is in the call
    const r = await p.message({ type: "start-now" });
    assert.equal(r.ok, true);
    assert.equal(p.sentOf("begin")[0].mime, "audio/webm;codecs=opus");
    assert.deepEqual(p.sentOf("rec-started")[0], { type: "rec-started", session: "rx-session-1", mic: true });
    assert.ok(p.s.events.includes("shinrai-expose-audio"), "the Meet-page hook is asked to make the others' audio reachable");

    const ctx = p.s.contexts[0];
    const recorded = ctx.sources.map((n) => n.stream.tracks[0].id);
    assert.deepEqual(recorded.sort(), ["own-mic", "remote-1"], "the remote track once, and our microphone — not Meet's copy of it");
    assert.equal(p.s.recorders[0].timeslice, 5000);
    assert.equal(p.s.gains[0].gain.value, 1);

    // muted in Meet → silent in the recording
    p.s.muteButtons[0].attrs["data-is-muted"] = "true";
    p.timer(700).fn();
    assert.equal(p.s.gains[0].gain.value, 0);
    // a participant who joins later is picked up
    const remote2 = track("remote-2", "9a1d-remote");
    p.s.mediaEls.push(media("audio", [remote2]));
    const scan = p.s.intervals.filter((i) => i.ms === 2000 && !i.cleared)[1]; // [0] is the page loop
    scan.fn();
    assert.ok(ctx.sources.some((n) => n.stream.tracks[0].id === "remote-2"));
    assert.equal(ctx.sources.filter((n) => n.stream.tracks[0].id === "remote-1").length, 1, "a track already in it is not added again");

    p.s.recorders[0].emit([1, 2, 3]);
    p.s.recorders[0].emit([4]);
    await p.settle();
    const stopped = await p.message({ type: "stop-now" });
    assert.deepEqual(stopped, { ok: true });
    const pieces = p.sentOf("piece");
    assert.deepEqual(pieces.map((m) => m.seq), [0, 1, 2], "numbered in the order they were cut, the last partial piece included");
    assert.equal(pieces[0].data, Buffer.from([1, 2, 3]).toString("base64"));
    assert.ok(pieces.every((m) => m.session === "rx-session-1"));
    const order = p.s.sent.map((m) => m.type);
    assert.ok(order.lastIndexOf("piece") < order.indexOf("end"), "the server is told the meeting ended only after the last piece");

    assert.equal(remote1.stopped || remote2.stopped || meetMic.stopped, false, "no track of the call is ever stopped: Meet keeps playing it");
    assert.equal(p.s.mic.tracks[0].stopped, true, "our own microphone is let go");
    assert.equal(ctx.state, "closed");
    assert.ok(p.s.events.includes("shinrai-stop-exposing"));
});

test("asked to start right after it was put on the page (before its first look at it), it knows the meeting and starts", async () => {
    // The worker puts the recorder into a Meet tab that was open before the extension was (re)loaded and asks it to start
    // 300 ms later — the 2-second page loop has not run yet. It used to answer "not in a call" to a person who was in one.
    const p = makePage();
    const r = await p.message({ type: "start-now" });
    assert.equal(r.ok, true);
    assert.equal(p.sentOf("begin")[0].code, "abc-mnop-xyz");
});

test("while recording, audio that is not reaching SHINRAI stays on the bar until it gets through again", async () => {
    const p = makePage();
    await p.tick();
    await p.message({ type: "start-now" });
    const text = () => p.bar().map((e) => e._text).join(" ");
    assert.match(text(), /Recording by SHINRAI/);
    await p.message({ type: "rec-status", status: "upload", problem: "refused" });
    assert.match(text(), /nothing is being saved/i);
    await p.tick(); // the page loop must not put the plain "recording" bar back over it
    assert.match(text(), /nothing is being saved/i);
    assert.ok(p.bar().some((e) => e.attrs["data-act"] === "stop"), "Stop stays available");
    await p.message({ type: "rec-status", status: "upload", problem: "unreachable" });
    assert.match(text(), /cannot be reached/i);
    await p.message({ type: "rec-status", status: "upload", problem: "" });
    await p.tick();
    assert.doesNotMatch(text(), /cannot be reached|nothing is being saved/i);
    assert.match(text(), /Recording by SHINRAI/);
    // a new recording does not inherit the last one's trouble
    await p.message({ type: "rec-status", status: "upload", problem: "refused" });
    await p.message({ type: "stop-now" });
    await p.message({ type: "start-now" });
    assert.doesNotMatch(text(), /nothing is being saved/i);
});

test("a start that fails before a recording exists is told to the extension, so the reason is kept", async () => {
    const p = makePage({ begin: { ok: false, reason: "bad_code" } });
    await p.tick();
    const r = await p.message({ type: "start-now" });
    assert.equal(r.ok, false);
    assert.equal(r.message, "bad_code");
    assert.deepEqual(p.sentOf("start-failed"), [{ type: "start-failed", message: "bad_code" }]);
    assert.equal(p.sentOf("rec-failed").length, 0, "there was no recording to fail");
});

test("when Chrome withholds the server's address the recorder does not start, says why and what to press, and does not retry every 2 seconds", async () => {
    const p = makePage({ begin: { ok: false, reason: "server_blocked" }, decision: "approved" });
    const text = () => p.bar().map((e) => e._text).join(" ");
    await p.tick(); // approved for this meeting: it tries to start by itself
    assert.equal(p.sentOf("begin").length, 1);
    assert.match(text(), /Chrome is not letting this recorder reach SHINRAI/);
    assert.match(text(), /Allow/);
    assert.equal(p.s.recorders.length, 0, "nothing is recorded that could not be saved");
    await p.tick();
    await p.tick();
    assert.equal(p.sentOf("begin").length, 1, "said once, not asked again at every look");
    assert.equal(p.sentOf("start-failed").length, 0, "the worker already kept the reason");
    // the person asks again (after pressing Allow): it tries again
    const r = await p.message({ type: "start-now" });
    assert.equal(r.reason, "server_blocked");
    assert.equal(p.sentOf("begin").length, 2);
});

test("site access withdrawn while recording shows on the bar like any audio that is not arriving", async () => {
    const p = makePage();
    await p.tick();
    await p.message({ type: "start-now" });
    await p.message({ type: "rec-status", status: "upload", problem: "blocked" });
    await p.tick();
    assert.match(p.bar().map((e) => e._text).join(" "), /Chrome is not letting this recorder reach SHINRAI/);
});

test("without a microphone it records the others and says so; Meet's microphone track then stands in for the person", async () => {
    const p = makePage({ noMic: true, mediaEls: [media("audio", [track("remote-1", "x")]), media("video", [track("meet-mic", "Mic A")])] });
    await p.tick();
    assert.equal((await p.message({ type: "start-now" })).ok, true);
    assert.equal(p.sentOf("rec-started")[0].mic, false);
    assert.deepEqual(p.s.contexts[0].sources.map((n) => n.stream.tracks[0].id).sort(), ["meet-mic", "remote-1"]);
    assert.match(p.bar().map((e) => e._text).join(" "), /microphone is not available/);
});

test("when the browser wants a click first, nothing starts and the automatic start waits for the person's Record click", async () => {
    const p = makePage({ allowAudio: false, decision: "approved", mediaEls: [media("audio", [track("remote-1", "x")])] });
    await p.tick(); // approved (e.g. 'Record this Meet' on the SHINRAI page): tries to start
    await p.settle(1700);
    assert.equal(p.sentOf("begin").length, 0, "no session is opened for a recording that cannot run");
    const prompt = p.bar();
    assert.match(prompt.map((e) => e._text).join(" "), /needs one click/);
    await p.tick();
    await p.settle(1700);
    assert.equal(p.s.contexts.length, 1, "not retried every 2 seconds");
    // the person clicks Record on the bar
    p.s.allowAudio = true;
    const btn = prompt.find((e) => e.attrs["data-act"] === "approve");
    btn.listeners.click[0]({ currentTarget: btn });
    await p.settle(50);
    assert.equal(p.sentOf("begin").length, 1);
    assert.equal(p.s.recorders.length, 1);
});

test("leaving the call for 10 seconds ends the recording", async () => {
    const p = makePage({ mediaEls: [media("audio", [track("remote-1", "x")])] });
    await p.tick();
    await p.message({ type: "start-now" });
    p.s.inCall = false;
    await p.tick(); // gone: the clock starts
    p.s.clock.t += 11_000;
    await p.tick();
    await p.settle(30);
    assert.equal(p.sentOf("end").length, 1);
    assert.equal(p.s.recorders[0].state, "inactive");
});

test("after Stop the recording bar is gone and stays gone while the last piece is still being sent", async () => {
    const p = makePage({ mediaEls: [media("audio", [track("remote-1", "x")])] });
    await p.tick();
    await p.message({ type: "start-now" });
    assert.match(p.bar().map((e) => e._text).join(" "), /Recording by SHINRAI/);
    let release;
    p.s.pieceHold = new Promise((r) => (release = r)); // the server is slow to take the last piece
    const stopBtn = p.bar().find((e) => e.attrs["data-act"] === "stop");
    stopBtn.listeners.click[0]({ currentTarget: stopBtn });
    await p.settle();
    await p.tick(); // the page loop runs while the last piece is out
    await p.tick();
    assert.doesNotMatch(p.bar().map((e) => e._text).join(" "), /Recording by SHINRAI/, "no recording bar after Stop");
    assert.equal(p.sentOf("end").length, 0, "the meeting is not ended before its last piece arrived");
    release();
    p.s.pieceHold = null;
    await p.settle(50);
    assert.equal(p.sentOf("end").length, 1);
});

test("not in a call: a start from outside the page is refused instead of recording the lobby", async () => {
    const p = makePage();
    p.s.inCall = false;
    await p.tick();
    assert.deepEqual(await p.message({ type: "start-now" }), { ok: false, reason: "not_in_call" });
    assert.equal(p.sentOf("begin").length, 0);
});
