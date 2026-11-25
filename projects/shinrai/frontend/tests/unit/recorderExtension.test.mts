import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { createRecorderBridge, joinPlan, meetCodeOf, meetRecordPlan, type BridgeWindow } from "../../src/lib/recorderExtension.ts";

const here = dirname(fileURLToPath(import.meta.url));

/** A fake window with an optional fake extension that answers the page's messages. */
function fakeWindow(extension?: (msg: Record<string, unknown>) => Record<string, unknown> | null) {
    const listeners = new Set<(e: MessageEvent) => void>();
    const sent: Record<string, unknown>[] = [];
    const win: BridgeWindow & { deliver(data: unknown, from?: unknown, origin?: string): void } = {
        location: { origin: "https://shinrai.example.co.jp" },
        addEventListener: (_t, fn) => void listeners.add(fn),
        removeEventListener: (_t, fn) => void listeners.delete(fn),
        postMessage(message) {
            const m = message as Record<string, unknown>;
            sent.push(m);
            if (m.source !== "shinrai-page" || !extension) return;
            const reply = extension(m);
            if (reply) queueMicrotask(() => win.deliver({ source: "shinrai-recorder", type: `${m.type}-reply`, id: m.id, ...reply }));
        },
        deliver(data, from = win, origin = "https://shinrai.example.co.jp") {
            for (const fn of [...listeners]) fn({ data, source: from, origin } as unknown as MessageEvent);
        },
    };
    return { win, sent, listeners };
}

test("a Meet code comes only from a real Google Meet link", () => {
    assert.equal(meetCodeOf("https://meet.google.com/abc-mnop-xyz"), "abc-mnop-xyz");
    assert.equal(meetCodeOf("https://meet.google.com/ABC-MNOP-XYZ?authuser=1"), "abc-mnop-xyz");
    assert.equal(meetCodeOf("http://meet.google.com/abc-mnop-xyz"), "", "https only");
    assert.equal(meetCodeOf("https://meet.google.com.evil.example/abc-mnop-xyz"), "");
    assert.equal(meetCodeOf("https://zoom.us/j/123"), "");
    assert.equal(meetCodeOf("not a url"), "");
    assert.equal(meetCodeOf("https://meet.google.com/landing"), "");
});

test("no extension: ping gets no answer and reports not installed (after the timeout)", async () => {
    const { win } = fakeWindow();
    const bridge = createRecorderBridge(win, { timeoutMs: 20 });
    assert.equal(await bridge.ping(), null);
    bridge.dispose();
});

test("an installed extension answers: paired or not, with its version", async () => {
    let paired = false;
    const { win, sent } = fakeWindow((m) => (m.type === "ping" ? { ok: true, paired, email: paired ? "me@example.co.jp" : "", version: "0.1.0" } : null));
    const bridge = createRecorderBridge(win, { timeoutMs: 200 });
    assert.deepEqual(await bridge.ping(), { installed: true, paired: false, email: "", version: "0.1.0" });
    paired = true;
    assert.deepEqual(await bridge.ping(), { installed: true, paired: true, email: "me@example.co.jp", version: "0.1.0" });
    assert.equal(sent[0]!.source, "shinrai-page");
    bridge.dispose();
});

test("pairing and expecting send exactly the fields the extension accepts; an extension that is gone reads as not installed", async () => {
    const { win, sent } = fakeWindow((m) => (m.type === "ping" ? { ok: false, error: "extension_unavailable" } : { ok: true }));
    const bridge = createRecorderBridge(win, { timeoutMs: 200 });
    assert.equal(await bridge.ping(), null, "a reloaded extension answers 'unavailable': treated as not installed");
    assert.deepEqual(await bridge.pair({ token: "tok-123", apiBase: "http://127.0.0.1:3001", email: "me@x" }), { source: "shinrai-recorder", type: "pair-reply", id: sent[1]!.id, ok: true });
    await bridge.expect({ code: "abc-mnop-xyz", meetingId: "ev-1", title: "Weekly" });
    assert.deepEqual(Object.keys(sent[1]!).sort(), ["apiBase", "email", "id", "source", "token", "type"]);
    assert.deepEqual(Object.keys(sent[2]!).sort(), ["code", "id", "meetingId", "source", "title", "type"]);
    bridge.dispose();
});

test("answers from another window, another origin, the wrong source or an unknown id are ignored", async () => {
    const { win } = fakeWindow();
    const bridge = createRecorderBridge(win, { timeoutMs: 60 });
    const p = bridge.ping();
    win.deliver({ source: "shinrai-recorder", type: "ping-reply", id: 1, ok: true, paired: true }, {} /* another window */);
    win.deliver({ source: "shinrai-recorder", type: "ping-reply", id: 1, ok: true, paired: true }, win, "https://evil.example");
    win.deliver({ source: "something-else", type: "ping-reply", id: 1, ok: true, paired: true });
    win.deliver({ source: "shinrai-recorder", type: "ping-reply", id: 99, ok: true, paired: true });
    assert.equal(await p, null, "none of those counted as the extension's answer");
    bridge.dispose();
});

test("dispose removes the listener and releases anything still waiting", async () => {
    const { win, listeners } = fakeWindow();
    const bridge = createRecorderBridge(win, { timeoutMs: 5000 });
    const p = bridge.ping();
    bridge.dispose();
    assert.equal(listeners.size, 0);
    assert.equal(await p, null);
});

test("Join never opens a capture dialog: it announces the meeting to the extension (pairing it first) or just opens Meet", () => {
    const url = "https://meet.google.com/abc-mnop-xyz";
    assert.equal(joinPlan({ installed: true, paired: true, url }), "announce");
    assert.equal(joinPlan({ installed: true, paired: false, url }), "pair_then_announce", "installed but not paired: paired on the way");
    assert.equal(joinPlan({ installed: false, paired: false, url }), "open_only", "no extension: Meet opens, nothing is captured");
    assert.equal(joinPlan({ installed: null, paired: false, url }), "open_only", "still checking: nothing is captured either");
    assert.equal(joinPlan({ installed: true, paired: true, url: "https://zoom.us/j/1" }), "none");
    assert.equal(joinPlan({ installed: true, paired: true, url: "https://meet.google.com/landing" }), "none");
});

test("'Record this Meet' uses the extension whenever it is installed; the share dialog only without it", () => {
    const url = "https://meet.google.com/abc-mnop-xyz";
    assert.equal(meetRecordPlan({ installed: true, url }), "extension");
    assert.equal(meetRecordPlan({ installed: false, url }), "screen_share");
    assert.equal(meetRecordPlan({ installed: true, url: "" }), "none", "installed, but no Meet link to name: the in-Meet prompt covers it");
});

test("the Meetings page opens no screen-share dialog by itself: Join does not capture, and only an explicit click without the extension does", () => {
    const view = readFileSync(join(here, "../../src/components/meetings/MeetingsView.tsx"), "utf8");
    const join_ = view.slice(view.indexOf("const joinGoogleMeet"), view.indexOf("const recordMeetWithExtension"));
    assert.ok(join_.length > 0);
    assert.doesNotMatch(join_, /startMeetRecording|getDisplayMedia|setPendingAudioAction/, "Join captures nothing");
    assert.doesNotMatch(view, /setPendingAudioAction\("meet"\)/);
    const audio = readFileSync(join(here, "../../src/components/meetings/MeetingAudio.tsx"), "utf8");
    // the only call sites of the share-dialog capture are the explicit fallback button and its retry, both shown only without the extension
    const calls = [...audio.matchAll(/onClick=\{\(\) => void startMeetRecording\(\)\}/g)].length;
    assert.equal(calls, 2);
    assert.match(audio, /recordPlan === "screen_share" && extension\?\.installed === false/);
    assert.doesNotMatch(audio, /pendingAction === "meet"/);
});
