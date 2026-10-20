/**
 * meetingCapture.test.mts — recording a Google Meet that runs in another tab: the tab's audio (the other
 * people) and the microphone (this person) are mixed into ONE stream for the recorder. A browser microphone alone
 * never hears the other participants.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { CaptureError, openMeetCapture } from "../../src/lib/meetingCapture.ts";

function track(kind: "audio" | "video") {
    const t = { kind, stopped: false, onended: null as null | (() => void), stop() { t.stopped = true; } };
    return t;
}
function stream(...tracks: Array<ReturnType<typeof track>>) {
    return {
        tracks,
        getTracks: () => tracks,
        getAudioTracks: () => tracks.filter((t) => t.kind === "audio"),
    };
}
function fakeAudioContext() {
    const log = { sources: 0, closed: false, connected: 0 };
    const out = stream(track("audio"));
    class Ctx {
        createMediaStreamSource() { log.sources++; return { connect() { log.connected++; } }; }
        createMediaStreamDestination() { return { stream: out }; }
        async close() { log.closed = true; }
    }
    return { Ctx: Ctx as never, log, out };
}
const deps = (over: Record<string, unknown> = {}) => {
    const ac = fakeAudioContext();
    const display = stream(track("video"), track("audio"));
    const mic = stream(track("audio"));
    return {
        ac, display, mic,
        d: {
            mediaDevices: { getDisplayMedia: async () => display, getUserMedia: async () => mic },
            AudioContext: ac.Ctx,
            ...over,
        } as never,
    };
};

test("tab audio and the microphone are mixed into one stream", async () => {
    const { d, ac, display, mic } = deps();
    const cap = await openMeetCapture(d);
    assert.equal(cap.micIncluded, true);
    assert.equal(cap.stream, ac.out);
    assert.equal(ac.log.sources, 2);
    assert.equal(ac.log.connected, 2);
    cap.dispose();
    assert.ok(display.tracks.every((t) => t.stopped), "the shared tab is released");
    assert.ok(mic.tracks.every((t) => t.stopped), "the microphone is released");
    assert.equal(ac.log.closed, true);
});

test("a browser without screen capture says so", async () => {
    const { d } = deps({ mediaDevices: {} });
    await assert.rejects(() => openMeetCapture(d), (e: CaptureError) => e.code === "unsupported");
});

test("cancelling the picker is 'denied'", async () => {
    const { d } = deps({ mediaDevices: { getDisplayMedia: async () => { throw Object.assign(new Error("x"), { name: "NotAllowedError" }); } } });
    await assert.rejects(() => openMeetCapture(d), (e: CaptureError) => e.code === "denied");
});

test("sharing without 'share tab audio' is refused and releases what it took", async () => {
    const silent = stream(track("video"));
    const { d } = deps({ mediaDevices: { getDisplayMedia: async () => silent, getUserMedia: async () => stream(track("audio")) } });
    await assert.rejects(() => openMeetCapture(d), (e: CaptureError) => e.code === "no_tab_audio");
    assert.ok(silent.tracks.every((t) => t.stopped));
});

test("a denied microphone still records the tab, and says the voice is not included", async () => {
    const { d, display } = deps();
    (d as { mediaDevices: { getUserMedia: () => Promise<never> } }).mediaDevices.getUserMedia = async () => {
        throw Object.assign(new Error("x"), { name: "NotAllowedError" });
    };
    const cap = await openMeetCapture(d);
    assert.equal(cap.micIncluded, false);
    cap.dispose();
    assert.ok(display.tracks.every((t) => t.stopped));
});

test("when the person stops sharing the tab, the caller is told", async () => {
    const { d, display } = deps();
    const cap = await openMeetCapture(d);
    let ended = 0;
    cap.onTabEnded(() => { ended++; });
    display.tracks.find((t) => t.kind === "audio")!.onended?.();
    assert.equal(ended, 1);
});
