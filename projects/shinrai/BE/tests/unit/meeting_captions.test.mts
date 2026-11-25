/**
 * meeting_captions.test.mts — the partial/final caption contract (spec §18/§44).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * A caption line is only trustworthy if the identity rules hold, so:
 *   - a growing utterance keeps ONE segment_id (the UI replaces, never stacks);
 *   - a finalized segment emits exactly once and the NEXT utterance gets a new id;
 *   - only final text is eligible to become transcript/context;
 *   - an ASR outage degrades captions and the loop keeps running (§44);
 *   - stopping the loop never strands an open partial;
 *   - every frame emitted passes the fail-closed wire guard;
 *   - a final caption is stored in this test's own database, never the developer's.
 */
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { assertShinraiEvent, type ShinraiEvent } from "../../../events/protocol.ts";
import { ingestChunk, resetAudioSessionsForTests, type AudioSessionKey } from "../../src/lib/meetingAudioSession.ts";
import { startCaptionLoop } from "../../src/lib/meetingCaptions.ts";
import { getDb } from "../../src/db/shinraiDb.ts";
import { openNs } from "../../src/lib/nsDb.ts";

// A final caption is stored as live transcript: into this test's own database, never the developer's .dev-data one
// (the store opens on first use, after this runs). Every run used to add its finals to that one.
const dir = mkdtempSync(join(tmpdir(), "shinrai-captions-"));
process.env.SHINRAI_DB_PATH = join(dir, "c.db");

const KEY: AudioSessionKey = {
    tenant: "tenant-corp-0001",
    product: "corporate",
    meetingId: "meeting_cap",
    sessionId: "session-caption1",
};

/** A recording emitter that also enforces the real wire guard on every frame. */
function recorder() {
    const frames: ShinraiEvent[] = [];
    return {
        frames,
        emit(ev: ShinraiEvent) {
            assertShinraiEvent({ ...ev, seq: frames.length, ts: new Date().toISOString() });
            frames.push(ev);
        },
        onEmit() {},
        ping() {},
        close() {},
    };
}

/** Stub the ASR boundary by stubbing fetch — asrClient is exercised for real. */
function withAsr(texts: string[], run: () => Promise<void>, failWith?: number): Promise<void> {
    const real = globalThis.fetch;
    let i = 0;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_ASR_ENGINE;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        if (failWith) return new Response("nope", { status: failWith });
        // The loop calls /vad before /transcribe/window — answer each honestly.
        if (String(input).includes("/vad")) {
            return new Response(
                JSON.stringify({
                    has_speech: true,
                    duration_s: 1.5,
                    speech_s: 1.4,
                    speech_ratio: 0.93,
                    trailing_silence_s: 0.1,
                    segments: [{ start: 0, end: 1.4 }],
                }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        const text = texts[Math.min(i++, texts.length - 1)];
        return new Response(
            JSON.stringify({
                language: "en",
                model: "test",
                text,
                segments: text ? [{ start: 0, end: 1 + i, text }] : [],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
        );
    }) as typeof fetch;
    return run().finally(() => {
        globalThis.fetch = real;
    });
}

const tick = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Sequence numbers must keep climbing — reusing them is (correctly) deduped. */
let seqCounter = 0;
function feed(n = 3): void {
    for (let i = 0; i < n; i += 1) ingestChunk(KEY, seqCounter++, Buffer.alloc(320, 3));
}

test("a growing utterance keeps ONE segment_id", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(
        ["I think we should", "I think we should change", "I think we should change the architecture."],
        async () => {
            const loop = startCaptionLoop({ key: KEY, emitter: em as never });
            for (let i = 0; i < 3; i += 1) {
                feed();
                await tick(60);
            }
            await loop.stop();
        },
    );
    const partials = em.frames.filter((f) => f.type === "caption_partial");
    assert.ok(partials.length >= 2, `expected several partials, got ${partials.length}`);
    const ids = new Set(partials.map((p) => (p as { segment_id: string }).segment_id));
    assert.equal(ids.size, 1, "a growing utterance must not create multiple caption lines");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("stopping finalizes the open segment exactly once", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(["hello world"], async () => {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        feed();
        await tick(80);
        await loop.stop();
    });
    const finals = em.frames.filter((f) => f.type === "caption_final");
    assert.equal(finals.length, 1, "exactly one final per closed segment");
    assert.equal((finals[0] as { text: string }).text, "hello world");
    const partialId = (em.frames.find((f) => f.type === "caption_partial") as { segment_id: string })
        .segment_id;
    assert.equal(
        (finals[0] as { segment_id: string }).segment_id,
        partialId,
        "the final must close the SAME segment the partials built",
    );
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("stopping transcribes the audio that arrived after the last tick, and the final carries it", async () => {
    // The last words of a meeting arrive after the last tick. stop() used to mark the loop stopped BEFORE its
    // "final drain", and tick() returns at once when stopped, so they were never transcribed: the final held
    // the text of the previous tick.
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "5000";
    const em = recorder();
    await withAsr(["hello world", "hello world and goodbye"], async () => {
        feed();
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        await tick(80); // the first tick has captioned "hello world"; the next one is 5 s away
        feed(); // "…and goodbye", spoken just before the meeting ends
        await loop.stop();
    });
    const finals = em.frames.filter((f) => f.type === "caption_final");
    assert.equal(finals.length, 1, "exactly one final");
    assert.equal((finals[0] as { text: string }).text, "hello world and goodbye", "the final must include the last words");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("stopping while a tick is still transcribing waits for it, so nothing lands after the final", async () => {
    // A final drain run BESIDE an unfinished tick races it: the older answer comes back after the final and
    // opens a stray caption that is never closed.
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "5000";
    const em = recorder();
    const real = globalThis.fetch;
    let calls = 0;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_ASR_ENGINE;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        if (String(input).includes("/vad")) {
            return new Response(
                JSON.stringify({ has_speech: true, duration_s: 1, speech_s: 1, speech_ratio: 1, trailing_silence_s: 0.1, segments: [] }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        const n = calls++;
        const text = n === 0 ? "hello world" : "hello world and goodbye";
        if (n === 0) await tick(150); // the first transcription is still running when stop() is called
        return new Response(JSON.stringify({ language: "en", model: "test", text, segments: [{ start: 0, end: 1 + n, text }] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
        });
    }) as typeof fetch;
    try {
        feed();
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        await tick(30); // inside the first transcription
        feed();
        await loop.stop();
        await tick(250); // long enough for a raced answer to land, if one were still out
    } finally {
        globalThis.fetch = real;
    }
    const caps = em.frames.filter((f) => f.type === "caption_partial" || f.type === "caption_final");
    const finals = caps.filter((f) => f.type === "caption_final");
    assert.equal(finals.length, 1, "exactly one final");
    assert.equal((finals[0] as { text: string }).text, "hello world and goodbye");
    assert.equal(caps[caps.length - 1].type, "caption_final", "no caption may arrive after the final");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("an ASR outage degrades captions but the loop keeps running (§44)", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(
        [],
        async () => {
            const loop = startCaptionLoop({ key: KEY, emitter: em as never });
            feed();
            await tick(120);
            await loop.stop();
        },
        503,
    );
    const status = em.frames.filter((f) => f.type === "caption_status");
    assert.ok(status.length >= 1, "a degrade must be announced");
    assert.equal((status[0] as { status: string }).status, "degraded");
    assert.equal((status[0] as { code?: string }).code, "asr_unavailable");
    // The important half: no crash, and no fabricated caption text.
    assert.equal(em.frames.filter((f) => f.type === "caption_partial").length, 0);
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("silence alone never emits a caption", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(["should not appear"], async () => {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        await tick(120); // no audio fed at all
        await loop.stop();
    });
    assert.equal(em.frames.length, 0, "no audio must produce no captions");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("empty transcription text is not emitted as a caption", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(["   "], async () => {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        feed();
        await tick(80);
        await loop.stop();
    });
    assert.equal(
        em.frames.filter((f) => f.type === "caption_partial").length,
        0,
        "whitespace is not speech",
    );
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("caption frames pass the fail-closed wire guard", () => {
    // The guard is what stops a malformed caption from ever reaching the FE.
    assert.throws(
        () =>
            assertShinraiEvent({
                type: "caption_partial",
                meeting_id: "m",
                text: "hi",
                start_time: 0,
                end_time: 1,
            }),
        /segment_id/,
        "a caption without segment_id must be refused — the UI would stack lines",
    );
    assertShinraiEvent({
        type: "caption_final",
        meeting_id: "m",
        segment_id: "seg_1",
        text: "hi",
        start_time: 0,
        end_time: 1,
    });
});

test("a broken VAD response does not silently disable captions", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    const real = globalThis.fetch;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_ASR_ENGINE;
    // VAD answers with garbage; transcription still works. Captions MUST continue —
    // VAD is an optimization, never a gate.
    globalThis.fetch = (async (input: RequestInfo | URL) => {
        if (String(input).includes("/vad")) {
            return new Response(JSON.stringify({ unexpected: true }), {
                status: 200,
                headers: { "Content-Type": "application/json" },
            });
        }
        return new Response(
            JSON.stringify({ language: "en", model: "t", text: "still captioning", segments: [{ start: 0, end: 1, text: "still captioning" }] }),
            { status: 200, headers: { "Content-Type": "application/json" } },
        );
    }) as typeof fetch;
    try {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        feed();
        await tick(90);
        await loop.stop();
    } finally {
        globalThis.fetch = real;
    }
    assert.ok(
        em.frames.some((f) => f.type === "caption_partial"),
        "a useless VAD verdict must not stop transcription",
    );
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("an unchanged partial is not re-emitted", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    // The engine returns the SAME text every tick (a speaker pausing mid-sentence).
    await withAsr(["I think we should"], async () => {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        for (let i = 0; i < 4; i += 1) {
            feed();
            await tick(55);
        }
        await loop.stop();
    });
    const partials = em.frames.filter((f) => f.type === "caption_partial");
    assert.equal(partials.length, 1, `identical text must be sent once, got ${partials.length}`);
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("audio spanning a segment boundary is carried into the next segment", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS = "1"; // force a finalize every tick
    process.env.SHINRAI_CAPTION_OVERLAP_MS = "600";
    const em = recorder();
    const sizes: number[] = [];
    const real = globalThis.fetch;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_ASR_ENGINE;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).includes("/vad")) {
            return new Response(
                JSON.stringify({ has_speech: true, duration_s: 1, speech_s: 1, speech_ratio: 1, trailing_silence_s: 0, segments: [] }),
                { status: 200, headers: { "Content-Type": "application/json" } },
            );
        }
        // Record how much audio each window carried — after a finalize it must not
        // restart from zero, or words spoken across the cut are lost.
        const file = (init?.body as FormData).get("file") as Blob;
        sizes.push(file.size);
        return new Response(
            JSON.stringify({ language: "en", model: "t", text: `w${sizes.length}`, segments: [{ start: 0, end: 1, text: `w${sizes.length}` }] }),
            { status: 200, headers: { "Content-Type": "application/json" } },
        );
    }) as typeof fetch;
    try {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        for (let i = 0; i < 3; i += 1) {
            feed(2);
            await tick(55);
        }
        await loop.stop();
    } finally {
        globalThis.fetch = real;
    }
    assert.ok(sizes.length >= 2, "expected several windows");
    // Window 2 follows a finalize; with overlap it must still carry prior audio
    // (WAV header is 44 bytes, so anything above that is retained PCM).
    assert.ok(sizes[1] > 44, `window after a boundary must retain overlap audio, got ${sizes[1]}`);
    delete process.env.SHINRAI_CAPTION_TICK_MS;
    delete process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS;
    delete process.env.SHINRAI_CAPTION_OVERLAP_MS;
});

test("sourceSpeaker is the caption identity for this client's microphone", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(["hello from the mic"], async () => {
        const loop = startCaptionLoop({
            key: KEY,
            emitter: em as never,
            sourceSpeaker: "Akaksha",
        });
        feed();
        await tick(80);
        await loop.stop();
    });
    const partial = em.frames.find((f) => f.type === "caption_partial") as { speaker?: string };
    const final = em.frames.find((f) => f.type === "caption_final") as { speaker?: string };
    assert.equal(partial?.speaker, "Akaksha");
    assert.equal(final?.speaker, "Akaksha");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test("a final caption is stored in this test's own database, never the developer's", async () => {
    resetAudioSessionsForTests();
    process.env.SHINRAI_CAPTION_TICK_MS = "40";
    const em = recorder();
    await withAsr(["stored in the test database"], async () => {
        const loop = startCaptionLoop({ key: KEY, emitter: em as never });
        feed();
        await tick(80);
        await loop.stop();
    });
    assert.ok(em.frames.some((f) => f.type === "caption_final"), "a final was made");
    assert.ok(existsSync(join(dir, "c.db")), "the store opened this test's database");
    const stored = openNs(KEY.tenant, "corporate").listTranscriptSegments(KEY.meetingId);
    assert.ok(stored.some((s) => s.text === "stored in the test database"), "and the final is in it");
    delete process.env.SHINRAI_CAPTION_TICK_MS;
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
