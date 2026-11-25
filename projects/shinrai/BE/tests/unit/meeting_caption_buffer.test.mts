/**
 * meeting_caption_buffer.test.mts — the live-caption window stays bounded while nothing is heard.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The caption loop re-transcribes its whole open window every tick. While the recognizer was away, or heard no words,
 * nothing ever trimmed that window, so it — and every tick's upload — grew for the whole meeting. Pinned: in both cases
 * only the overlap tail is kept, the window's start moves on by what was dropped, and an open caption still finalizes.
 * Silence the VAD hears no speech in, dropped at the window's max length, moves the start on too — captions and the
 * stored live transcript after it were stamped early by the length of every such silence.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import type { ShinraiEvent } from "../../../events/protocol.ts";
import { ingestChunk, resetAudioSessionsForTests, type AudioSessionKey } from "../../src/lib/meetingAudioSession.ts";
import { startCaptionLoop } from "../../src/lib/meetingCaptions.ts";
import { getDb } from "../../src/db/shinraiDb.ts";
import { openNs } from "../../src/lib/nsDb.ts";

// A final caption is stored as live transcript: into this test's own database, never the developer's .dev-data one
// (the store opens on first use, after this runs).
const dir = mkdtempSync(join(tmpdir(), "shinrai-caption-buffer-"));
process.env.SHINRAI_DB_PATH = join(dir, "c.db");

const KEY: AudioSessionKey = {
    tenant: "tenant-corp-0001",
    product: "corporate",
    meetingId: "meeting_buffer",
    sessionId: "session-buffer01",
};

function recorder() {
    const frames: ShinraiEvent[] = [];
    return { frames, emit: (ev: ShinraiEvent) => void frames.push(ev), onEmit() {}, ping() {}, close() {} };
}

/** A recognizer stub: VAD hears speech unless `hears(n)` says not (n = VAD call number); the window answer comes from
 *  `answer(n)` (n = window call number). */
function withAsr(
    answer: (n: number) => { status: number; text?: string },
    run: (uploads: number[]) => Promise<void>,
    hears: (n: number) => boolean = () => true,
): Promise<void> {
    const real = globalThis.fetch;
    const uploads: number[] = [];
    let vadCalls = 0;
    process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
    delete process.env.SHINRAI_SPARK_URL;
    delete process.env.SHINRAI_ASR_ENGINE;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/vad")) {
            const speech = hears(++vadCalls);
            return Response.json({ has_speech: speech, duration_s: 1, speech_s: speech ? 1 : 0, speech_ratio: speech ? 1 : 0, trailing_silence_s: 0, segments: [] });
        }
        const file = (init?.body as FormData | undefined)?.get("file");
        uploads.push(file instanceof Blob ? file.size : -1);
        const a = answer(uploads.length);
        if (a.status !== 200) return new Response("busy", { status: a.status });
        const text = a.text ?? "";
        return Response.json({ language: "en", model: "t", text, segments: text ? [{ start: 0, end: 1, text }] : [] });
    }) as typeof fetch;
    return run(uploads).finally(() => {
        globalThis.fetch = real;
    });
}

const tick = (ms: number) => new Promise((r) => setTimeout(r, ms));
let seq = 0;
const CHUNK = 960; // 30 ms of 16 kHz mono PCM

async function feedTicks(n: number, key: AudioSessionKey = KEY): Promise<void> {
    for (let i = 0; i < n; i += 1) {
        ingestChunk(key, seq++, Buffer.alloc(CHUNK, 3));
        await tick(30);
    }
}

function setTimings() {
    process.env.SHINRAI_CAPTION_TICK_MS = "20";
    process.env.SHINRAI_CAPTION_OVERLAP_MS = "10"; // a 320-byte tail
}
function clearTimings() {
    delete process.env.SHINRAI_CAPTION_TICK_MS;
    delete process.env.SHINRAI_CAPTION_OVERLAP_MS;
}

test("while the recognizer hears no words, each upload stays the size of the tail plus the new audio", async () => {
    resetAudioSessionsForTests();
    setTimings();
    const em = recorder();
    try {
        await withAsr(
            () => ({ status: 200, text: "" }),
            async (uploads) => {
                const loop = startCaptionLoop({ key: KEY, emitter: em as never });
                await feedTicks(20);
                await loop.stop();
                assert.ok(uploads.length >= 5, `expected several window uploads, got ${uploads.length}`);
                const max = Math.max(...uploads);
                // 20 chunks = 19,200 bytes in all; an unbounded window reaches most of it.
                assert.ok(max < 6000, `the window grew without bound: largest upload ${max} bytes (${uploads.join(",")})`);
            },
        );
    } finally {
        clearTimings();
    }
});

test("while the recognizer is away, the window is bounded too, and the loop keeps running", async () => {
    resetAudioSessionsForTests();
    setTimings();
    const em = recorder();
    try {
        await withAsr(
            () => ({ status: 503 }),
            async (uploads) => {
                const loop = startCaptionLoop({ key: KEY, emitter: em as never });
                await feedTicks(20);
                await loop.stop();
                assert.ok(uploads.length >= 5, `expected several window uploads, got ${uploads.length}`);
                const max = Math.max(...uploads);
                assert.ok(max < 6000, `the window grew without bound: largest upload ${max} bytes (${uploads.join(",")})`);
            },
        );
    } finally {
        clearTimings();
    }
    assert.ok(em.frames.some((f) => f.type === "caption_status"), "the outage is announced");
});

test("audio dropped while nothing was heard moves the caption's start time along with it", async () => {
    resetAudioSessionsForTests();
    setTimings();
    const em = recorder();
    try {
        await withAsr(
            (n) => ({ status: 200, text: n > 8 ? "hello there" : "" }),
            async () => {
                const loop = startCaptionLoop({ key: KEY, emitter: em as never });
                await feedTicks(16);
                await loop.stop();
            },
        );
    } finally {
        clearTimings();
    }
    const first = em.frames.find((f) => f.type === "caption_partial") as { start_time: number } | undefined;
    assert.ok(first, "the words were captioned");
    assert.ok(first.start_time > 0, `the caption starts after the dropped audio, not at 0 (got ${first.start_time})`);
});

test("silence the VAD hears no speech in, dropped at the max length, moves the start on too — and so does what is stored", async () => {
    resetAudioSessionsForTests();
    setTimings();
    process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS = "100"; // ~3 chunks: the silence below is dropped more than once
    const key: AudioSessionKey = { ...KEY, meetingId: "meeting_vad_silence", sessionId: "session-vadsilence1" };
    const em = recorder();
    try {
        await withAsr(
            () => ({ status: 200, text: "hello there" }),
            async () => {
                const loop = startCaptionLoop({ key, emitter: em as never });
                await feedTicks(16, key);
                await loop.stop();
            },
            (n) => n > 8, // the first eight windows hold no speech
        );
    } finally {
        clearTimings();
        delete process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS;
    }
    const first = em.frames.find((f) => f.type === "caption_partial") as { start_time: number } | undefined;
    assert.ok(first, "the words were captioned");
    assert.ok(first.start_time > 0, `the caption starts after the silence that was dropped, not at 0 (got ${first.start_time})`);
    assert.ok(first.start_time < 16 * 0.03, `and no later than the audio sent (got ${first.start_time})`);
    const stored = openNs(key.tenant, "corporate").listTranscriptSegments(key.meetingId);
    assert.ok(stored.length > 0, "the final caption was stored");
    assert.ok(stored[0]!.start_time > 0, `stored with that start too, not at 0 (got ${stored[0]!.start_time})`);
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
