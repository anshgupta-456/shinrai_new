/**
 * logic.test.mjs — the Meet recorder's decisions and its audio uploader (no browser needed).
 * Run: node --test tests
 */
import assert from "node:assert/strict";
import test from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const L = require("../logic.js");

test("a Meet code comes only from a real meeting path", () => {
    assert.equal(L.meetCodeFromPath("/abc-mnop-xyz"), "abc-mnop-xyz");
    assert.equal(L.meetCodeFromPath("/ABC-MNOP-XYZ?authuser=0"), "abc-mnop-xyz");
    assert.equal(L.meetCodeFromPath("/abc-mnop-xyz/"), "abc-mnop-xyz");
    assert.equal(L.meetCodeFromPath("/"), "");
    assert.equal(L.meetCodeFromPath("/landing"), "");
    assert.equal(L.meetCodeFromPath("/new"), "");
    assert.equal(L.meetCodeFromPath("/lookup/abc123"), "");
    assert.equal(L.meetCodeFromPath("/abc-mnop-xyz-extra"), "");
    assert.equal(L.meetCodeFromPath(undefined), "");
});

test("Meet's own transcription notice is recognised in the languages it is used in", () => {
    for (const t of ["Transcription started", "Meet is transcribing this call", "文字起こしを開始しました", "文字起こし中", "Transkription gestartet", "Transcripción iniciada", "Transcrição iniciada", "转录已开始", "트랜스크립트가 시작되었습니다"]) {
        assert.equal(L.mentionsTranscription(t), true, t);
    }
    for (const t of ["Camera is on", "You are presenting", "", undefined, "Recording started"]) {
        assert.equal(L.mentionsTranscription(t), false, String(t));
    }
});

test("Gemini taking notes (a Workspace meeting) counts as Google keeping the record; its button alone does not", () => {
    for (const t of ["Gemini is taking notes", "Gemini taking notes", "Taking notes with Gemini", "Notes by Gemini", "Gemini がメモを取っています", "メモを作成しています"]) {
        assert.equal(L.mentionsTranscription(t), true, t);
    }
    for (const t of ["Take notes with Gemini", "Gemini でメモを取る", "Ask Gemini", "Notes"]) {
        assert.equal(L.mentionsTranscription(t), false, t);
    }
});

test("on a Workspace account (Google can transcribe it) the prompt waits longer, so Meet's transcript can be turned on first", () => {
    assert.equal(L.nextAction({ ...base, googleExpected: true }), "wait", "25 s in: still waiting");
    assert.equal(L.nextAction({ ...base, googleExpected: true, nowMs: 1000 + L.WORKSPACE_PROMPT_DELAY_MS }), "prompt");
    assert.equal(L.nextAction({ ...base, googleExpected: true, decision: "approved" }), "record", "an approval does not wait");
    assert.equal(L.nextAction({ ...base, googleExpected: true, googleTranscribing: true, nowMs: 1e9 }), "none", "Google is transcribing: never asks");
});

const base = { paired: true, inCall: true, googleTranscribing: false, decision: null, recording: false, joinedAtMs: 1000, nowMs: 1000 + 25_000 };

test("nextAction: asks once, only for a paired person in the call, after waiting to see whether Google transcribes", () => {
    assert.equal(L.nextAction({ ...base, paired: false, nowMs: 1000 + 5_000 }), "none", "not paired, just joined: wait first");
    assert.equal(L.nextAction({ ...base, paired: false }), "unpaired", "not paired: say so (once), never stay silently useless");
    assert.equal(L.nextAction({ ...base, paired: false, decision: "declined" }), "none", "...and not again after dismissing it");
    assert.equal(L.nextAction({ ...base, paired: false, googleTranscribing: true, googleExpected: true }), "none", "Google transcribes and SHINRAI imports it: nothing to say");
    assert.equal(L.nextAction({ ...base, paired: false, googleTranscribing: true }), "unpaired", "a transcript notice SHINRAI cannot import does not hide that it is not connected");
    assert.equal(L.nextAction({ ...base, paired: false, inCall: false }), "none");
    assert.equal(L.nextAction({ ...base, inCall: false }), "none", "in the lobby: nothing");
    assert.equal(L.nextAction({ ...base, nowMs: 1000 + 5_000 }), "wait", "just joined: give Google's notice time to appear");
    assert.equal(L.nextAction(base), "prompt");
    assert.equal(L.nextAction({ ...base, nowMs: 1000 + 25_000, promptDelayMs: 40_000 }), "wait", "the delay can be changed");
});

test("nextAction: Google's transcription means SHINRAI records nothing — only when SHINRAI can import it; a decision is final for the meeting", () => {
    assert.equal(L.nextAction({ ...base, googleTranscribing: true, googleExpected: true, nowMs: 1e9 }), "none", "a Workspace account: Google's transcript is brought in");
    // 2026-11-23: a personal Gmail account. Google's transcript can never reach SHINRAI, and a "Transcripts" menu item read as
    // a notice silenced the recorder for the whole meeting. It asks as usual.
    assert.equal(L.nextAction({ ...base, googleTranscribing: true }), "prompt", "a personal account: asks as usual");
    assert.equal(L.nextAction({ ...base, googleTranscribing: true, nowMs: 1000 + 5_000 }), "wait");
    assert.equal(L.nextAction({ ...base, googleTranscribing: true, googleExpected: false, decision: "approved" }), "record");
    assert.equal(L.nextAction({ ...base, decision: "declined" }), "none", "'Not now' is not asked again");
    assert.equal(L.nextAction({ ...base, decision: "approved" }), "record");
    assert.equal(L.nextAction({ ...base, decision: "approved", nowMs: 1001 }), "record", "approved: no waiting");
    assert.equal(L.nextAction({ ...base, recording: true, decision: "approved" }), "record-badge");
    assert.equal(L.nextAction({ ...base, recording: true, googleTranscribing: true }), "record-badge", "an approved recording keeps its badge");
});

test("in a call is decided from several signs, because Google's page markup changes", () => {
    const d = { code: "abc-mnop-xyz", leaveIcon: false, leaveLabel: false, hasMedia: false, openForMs: 0 };
    assert.deepEqual(L.detectInCall({ ...d, code: "" }), { inCall: false, how: "" }, "not a meeting page");
    assert.deepEqual(L.detectInCall({ ...d, leaveIcon: true }), { inCall: true, how: "button" });
    assert.deepEqual(L.detectInCall({ ...d, leaveLabel: true }), { inCall: true, how: "label" });
    assert.deepEqual(L.detectInCall({ ...d, hasMedia: true, openForMs: 30_000 }), { inCall: true, how: "page" }, "no button recognised, but a meeting page with video for 25 s+");
    assert.deepEqual(L.detectInCall({ ...d, hasMedia: true, openForMs: 5_000 }), { inCall: false, how: "" }, "too early to tell");
    assert.deepEqual(L.detectInCall({ ...d, hasMedia: false, openForMs: 120_000 }), { inCall: false, how: "" }, "an empty page is not a call");
    // the lobby shows the camera preview too: its join button says it is not the call, however long it is open
    assert.deepEqual(L.detectInCall({ ...d, hasMedia: true, lobby: true, openForMs: 600_000 }), { inCall: false, how: "lobby" });
    assert.deepEqual(L.detectInCall({ ...d, leaveIcon: true, lobby: true }), { inCall: true, how: "button" }, "the leave button wins");
});

test("the lobby's join buttons are recognised in the languages Meet is used in, and nothing else is", () => {
    for (const t of ["Join now", "  Ask to join ", "今すぐ参加", "参加をリクエスト", "Jetzt teilnehmen"]) assert.equal(L.isJoinButtonText(t), true, t);
    for (const t of ["Leave call", "Present now", "Join with Companion mode", "Rejoin", "", undefined]) assert.equal(L.isJoinButtonText(t), false, String(t));
});

test("session ids are ones the server accepts, and different every time", () => {
    const a = L.newSessionId();
    const b = L.newSessionId();
    assert.match(a, /^[A-Za-z0-9_-]{8,64}$/);
    assert.notEqual(a, b);
    assert.equal(L.newSessionId(new Uint8Array([1, 2, 255])), "rx-0102ff");
});

test("recorder URLs are built safely from the server address", () => {
    assert.equal(L.recorderUrl("http://127.0.0.1:3001/", "lookup", { code: "abc-mnop-xyz" }), "http://127.0.0.1:3001/agent/recorder/lookup?code=abc-mnop-xyz");
    assert.equal(L.recorderUrl("https://x.example", "chunk", { session: "s", seq: 0, meeting: "a b&c", empty: "", none: undefined }), "https://x.example/agent/recorder/chunk?session=s&seq=0&meeting=a%20b%26c");
});

test("only a SHINRAI page the person chose may pair the extension", () => {
    const allowed = ["http://localhost:3137", "https://shinrai.example.co.jp"];
    assert.equal(L.isAllowedPageOrigin("https://shinrai.example.co.jp", allowed), true);
    assert.equal(L.isAllowedPageOrigin("https://evil.example", allowed), false);
    assert.equal(L.isAllowedPageOrigin("https://shinrai.example.co.jp.evil.example", allowed), false);
    assert.equal(L.isAllowedPageOrigin("http://localhost:3137", undefined), false);
});

// ── the uploader ─────────────────────────────────────────────────────────────────────────────────────────────────────

const instant = () => Promise.resolve();
const bytes = (n) => new Uint8Array([n]);

test("pieces are sent in order, one at a time", async () => {
    const seen = [];
    let inFlight = 0;
    let maxInFlight = 0;
    const u = new L.PieceUploader({
        sleep: instant,
        send: async (seq) => {
            inFlight++;
            maxInFlight = Math.max(maxInFlight, inFlight);
            await new Promise((r) => setTimeout(r, 2));
            seen.push(seq);
            inFlight--;
            return { status: 202 };
        },
    });
    for (let i = 0; i < 6; i++) u.push(bytes(i));
    assert.equal(await u.flush(5000), true);
    assert.deepEqual(seen, [0, 1, 2, 3, 4, 5]);
    assert.equal(maxInFlight, 1);
    assert.equal(u.sent, 6);
});

test("a network or server failure is retried with a growing wait, and no piece is lost or reordered", async () => {
    const seen = [];
    const waits = [];
    let failures = 3;
    const u = new L.PieceUploader({
        sleep: (ms) => {
            waits.push(ms);
            return Promise.resolve();
        },
        send: async (seq) => {
            if (seq === 1 && failures > 0) {
                failures--;
                return failures === 2 ? { status: 0 } : { status: 503 };
            }
            seen.push(seq);
            return { status: 202 };
        },
    });
    for (let i = 0; i < 3; i++) u.push(bytes(i));
    await u.flush(5000);
    assert.deepEqual(seen, [0, 1, 2]);
    assert.deepEqual(waits.slice(0, 3), [1000, 2000, 4000]);
    // a thrown error (the browser's fetch failing) counts as no answer
    const seen2 = [];
    let boom = true;
    const v = new L.PieceUploader({ sleep: instant, send: async (s) => { if (boom) { boom = false; throw new Error("offline"); } seen2.push(s); return { status: 202 }; } });
    v.push(bytes(9));
    await v.flush(5000);
    assert.deepEqual(seen2, [0]);
});

test("a piece the server refuses for good is dropped so it cannot block the rest; a refused token pauses and keeps everything", async () => {
    const seen = [];
    const events = [];
    const u = new L.PieceUploader({
        sleep: instant,
        onState: (e) => events.push(e.type),
        send: async (seq) => {
            if (seq === 1) return { status: 413 };
            seen.push(seq);
            return { status: 202 };
        },
    });
    for (let i = 0; i < 3; i++) u.push(bytes(i));
    await u.flush(5000);
    assert.deepEqual(seen, [0, 2]);
    assert.equal(u.dropped, 1);

    let token = "bad";
    const sent = [];
    const p = new L.PieceUploader({ sleep: instant, onState: (e) => events.push(e.type), send: async (seq) => (token === "bad" ? { status: 401 } : (sent.push(seq), { status: 202 })) });
    p.push(bytes(0));
    p.push(bytes(1));
    assert.equal(await p.flush(300), false, "paused: not everything was sent");
    assert.ok(events.includes("needs_pairing"));
    assert.equal(p.queue.length, 2, "nothing was discarded");
    token = "good";
    p.resume();
    assert.equal(await p.flush(5000), true);
    assert.deepEqual(sent, [0, 1]);
});

test("a full queue gives up the oldest unsent piece, never the newest, and counts it", async () => {
    let release;
    const held = new Promise((r) => (release = r));
    const u = new L.PieceUploader({ sleep: instant, maxQueue: 3, send: async () => (await held, { status: 202 }) });
    for (let i = 0; i < 6; i++) u.push(bytes(i));
    assert.equal(u.dropped >= 2, true);
    assert.ok(u.queue.length <= 3);
    assert.equal(u.queue[u.queue.length - 1].seq, 5, "the newest piece is kept");
    release();
    await u.flush(2000);
});

test("flush gives up after its time limit instead of hanging when the server never answers", async () => {
    const u = new L.PieceUploader({ sleep: (ms) => new Promise((r) => setTimeout(r, Math.min(ms, 5))), send: async () => ({ status: 503 }) });
    u.push(bytes(1));
    const t0 = Date.now();
    assert.equal(await u.flush(150), false);
    assert.ok(Date.now() - t0 < 2000);
    u.stop();
    await new Promise((r) => setTimeout(r, 30));
    assert.equal(u.pumping, null, "stopped: the sending loop ended");
});

test("a piece numbered by the recorder keeps its number: a restarted sender never numbers the meeting again from 0", async () => {
    const sent = [];
    const u = new L.PieceUploader({ sleep: instant, send: async (seq) => (sent.push(seq), { status: 202 }) });
    u.push(bytes(1), 7);
    u.push(bytes(2), 8);
    u.push(bytes(3)); // unnumbered: after the highest seen
    assert.equal(await u.flush(2000), true);
    assert.deepEqual(sent, [7, 8, 9]);
});

test("the in-page Record button is the only step: no shortcut or icon click is asked for, in both languages", () => {
    assert.equal(L.shortcutLabel(false), "Alt+Shift+R");
    assert.equal(L.shortcutLabel(true), "⌥⇧R");
    for (const lang of ["en", "ja"]) {
        const t = L.textFor(lang, false);
        assert.doesNotMatch(t.ask, /Alt\+Shift\+R|⌥⇧R|icon|アイコン/, "the prompt asks for nothing but the button");
        assert.equal(t.invoke, undefined, "no 'Chrome needs one action from you' message any more");
        for (const v of Object.values(t)) assert.doesNotMatch(v, /\{key\}/);
    }
    assert.match(L.textFor("en").askWorkspace, /Gemini/);
    assert.match(L.textFor("ja").askWorkspace, /Gemini/);
});

test("messages exist in English and Japanese; anything that is not Japanese gets English", () => {
    assert.match(L.textFor("ja-JP").ask, /録音/);
    assert.match(L.textFor("en-US").ask, /Record this meeting/);
    assert.match(L.textFor("de").ask, /Record this meeting/);
    assert.match(L.textFor(undefined).approve, /Record/);
    for (const k of Object.keys(L.textFor("en"))) assert.ok(L.textFor("ja")[k], `ja has ${k}`);
});

test("the recording format is the first the browser can make", () => {
    assert.equal(L.pickMime((m) => m !== "audio/webm;codecs=opus"), "audio/webm");
    assert.equal(L.pickMime(() => true), "audio/webm;codecs=opus");
    assert.equal(L.pickMime(() => false), "");
    assert.equal(L.pickMime(() => { throw new Error("no"); }), "");
});

test("the tracks added to the recording: live ones, each once, never Meet's copy of the microphone when SHINRAI has its own", () => {
    const tracks = [
        { id: "r1", label: "f3a9-remote", live: true },
        { id: "r2", label: "", live: true },
        { id: "r1", label: "f3a9-remote", live: true }, // the same track in two elements
        { id: "dead", label: "x", live: false },
        { id: "mic", label: "Microphone (Realtek Audio)", live: true },
    ];
    const inputs = ["Microphone (Realtek Audio)"];
    assert.deepEqual(L.tracksToAdd(tracks, {}, inputs, true), ["r1", "r2"]);
    assert.deepEqual(L.tracksToAdd(tracks, { r1: true }, inputs, true), ["r2"], "already in the recording");
    assert.deepEqual(L.tracksToAdd(tracks, {}, inputs, false), ["r1", "r2", "mic"], "no microphone of our own: Meet's is the person's voice");
});

test("Meet's microphone button decides whether the person's voice is in the recording", () => {
    assert.equal(L.meetMicMuted([{ label: "Turn on microphone (ctrl + d)", muted: "true" }]), true);
    assert.equal(L.meetMicMuted([{ label: "Turn off microphone (ctrl + d)", muted: "false" }]), false);
    assert.equal(L.meetMicMuted([{ label: "マイクをオンにする", muted: "true" }]), true);
    assert.equal(L.meetMicMuted([{ label: "Turn off camera", muted: "true" }]), false, "the camera button is not the microphone");
    assert.equal(L.meetMicMuted([]), false, "unknown: recorded");
});

test("audio bytes survive the trip as text, whatever their size", () => {
    for (const n of [0, 1, 2, 3, 100, 70000]) {
        const u8 = new Uint8Array(n).map((_, i) => (i * 37) & 255);
        assert.deepEqual(L.base64ToBytes(L.bytesToBase64(u8)), u8);
    }
});

test("what the sender's events say about the upload: fine, refused, not answering, or a part lost for good", () => {
    let h = L.uploadHealth(null, { type: "sent", seq: 0 });
    assert.equal(h.problem, "");
    // one or two tries without an answer are a blip; the third in a row is a problem
    h = L.uploadHealth(h, { type: "retry", status: 0 });
    h = L.uploadHealth(h, { type: "retry", status: 0 });
    assert.equal(h.problem, "");
    h = L.uploadHealth(h, { type: "retry", status: 503 });
    assert.equal(h.problem, "unreachable");
    assert.equal(h.status, 503);
    // the next piece that gets through calls it off
    h = L.uploadHealth(h, { type: "sent", seq: 1 });
    assert.equal(h.problem, "");
    assert.equal(L.uploadHealth(h, { type: "retry", status: 0 }).problem, "", "counted from the start again");
    // the server refuses the token; pairing again and sending calls it off
    h = L.uploadHealth(h, { type: "needs_pairing", status: 401 });
    assert.equal(h.problem, "refused");
    assert.equal(h.status, 401);
    assert.equal(L.uploadHealth(h, { type: "sent", seq: 2 }).problem, "");
    // a piece the server will never take leaves a gap for good, but a refusal or silence on top of it is said first
    h = L.uploadHealth(null, { type: "dropped", seq: 3, status: 400 });
    assert.equal(h.problem, "dropped");
    assert.equal(L.uploadHealth(h, { type: "sent", seq: 4 }).problem, "dropped", "the gap stays in the recording");
    assert.equal(L.uploadHealth(h, { type: "needs_pairing", status: 401 }).problem, "refused");
});

test("the sender says which answer made it wait or stop", async () => {
    const states = [];
    const answers = [{ status: 503 }, { status: 401 }];
    const up = new L.PieceUploader({ send: async () => answers.shift() || { status: 202 }, sleep: async () => {}, onState: (e) => states.push(e) });
    up.push(new Uint8Array([1]), 0);
    await up.flush(500);
    assert.deepEqual(states.map((e) => [e.type, e.status]), [["retry", 503], ["needs_pairing", 401]]);
});

test("the person is told, in their language, when a recording is not reaching SHINRAI", () => {
    for (const lang of ["en", "ja"]) {
        const T = L.textFor(lang, false);
        for (const k of ["problemRefused", "problemUnreachable", "problemDropped", "problemBlocked"]) assert.ok(T[k] && T[k].length > 20, `${lang}.${k}`);
    }
    assert.match(L.textFor("en", false).problemBlocked, /Chrome is not letting this recorder reach SHINRAI/);
    assert.match(L.textFor("en", false).problemBlocked, /Allow/);
    assert.match(L.textFor("en", false).problemRefused, /nothing is being saved/i);
    assert.match(L.textFor("en", false).problemRefused, /Connect the Meet recorder/);
    assert.match(L.textFor("en", false).problemUnreachable, /cannot be reached/i);
});

test("the address Chrome must allow for a server is its origin with every path", () => {
    assert.equal(L.hostPattern("http://127.0.0.1:3001"), "http://127.0.0.1:3001/*");
    assert.equal(L.hostPattern("https://shinrai-api.example.co.jp/"), "https://shinrai-api.example.co.jp/*");
    assert.equal(L.hostPattern("http://localhost:3001/agent/recorder"), "http://localhost:3001/*");
    assert.equal(L.hostPattern("not an address"), "");
    assert.equal(L.hostPattern(""), "");
});

test("a worker that answers without this build (or with another one) is an older copy Chrome kept running", () => {
    assert.match(L.BUILD, /^\d+\.\d+\.\d+$/);
    assert.equal(L.workerIsStale({ paired: true, build: L.BUILD }, L.BUILD), false);
    // 0.1.0 never said which build it was
    assert.equal(L.workerIsStale({ paired: true }, L.BUILD), true);
    assert.equal(L.workerIsStale({ paired: true, build: "0.1.0" }, L.BUILD), true);
    // no answer at all is a different problem, not an old copy
    assert.equal(L.workerIsStale(null, L.BUILD), false);
    assert.equal(L.workerIsStale(undefined, L.BUILD), false);
});
