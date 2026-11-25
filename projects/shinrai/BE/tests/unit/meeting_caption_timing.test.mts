/**
 * meeting_caption_timing.test.mts — live captions, and the live transcript stored from them, keep the meeting's time.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The caption loop sends the recognizer its open window with where that window starts in the meeting, and the
 * recognizer answers in meeting time. After each final the next window used to be stamped as starting at the last word
 * heard, not where the audio kept from the old window starts, so every later caption and stored segment came out early:
 * a little more after every pause, and by the whole stretch dropped when a caption open while nothing was heard was
 * closed. And a caption's max length was counted from the last final, so the first words after a long silence were made
 * a final of their own at once. Pinned against a recognizer stand-in that reads the audio it is sent, one 30 ms chunk a
 * tick, with the loop's clock running on the audio fed.
 */
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import type { ShinraiEvent } from "../../../events/protocol.ts";
import {
    ingestChunk,
    resetAudioSessionsForTests,
    sessionStats,
    type AudioSessionKey,
} from "../../src/lib/meetingAudioSession.ts";
import { startCaptionLoop } from "../../src/lib/meetingCaptions.ts";
import { getDb } from "../../src/db/shinraiDb.ts";
import { openNs } from "../../src/lib/nsDb.ts";

// Final captions are stored as live transcript: into this test's own database (the store opens on first use).
const dir = mkdtempSync(join(tmpdir(), "shinrai-caption-timing-"));
process.env.SHINRAI_DB_PATH = join(dir, "c.db");
process.env.SHINRAI_ASR_URL = "http://asr.test:8211";
delete process.env.SHINRAI_SPARK_URL;
delete process.env.SHINRAI_ASR_ENGINE;
process.env.SHINRAI_CAPTION_TICK_MS = "1";
process.env.SHINRAI_CAPTION_SEGMENT_MAX_MS = "600"; // twenty chunks
process.env.SHINRAI_CAPTION_OVERLAP_MS = "60"; // a two-chunk tail
process.env.SHINRAI_CAPTION_VAD_SILENCE_S = "0.07"; // three chunks of silence end an utterance

const BPS = 32_000; // 16 kHz mono, 16-bit
const CHUNK = 960; // 30 ms
const CHUNK_S = 0.03;
const ON_TIME = 0.001; // seconds

/** What each chunk holds: S speech, _ silence; s speech and - silence while the recognizer is away; ~ silence while the
 *  VAD is away and the recognizer "hears" words in it. The stand-in reads these back from the audio it is sent. */
const BYTE: Record<string, number> = { S: 0x33, _: 0x00, s: 0x34, "-": 0x01, "~": 0x02 };
const isSpeech = (b: number) => b === BYTE.S || b === BYTE.s;

/** The recognizer stand-in. VAD: speech anywhere in the window, and the silence after it. Recognizer: one "hello" from
 *  the first to the last speech in the window, in meeting time (window_start_s plus the offset), as the sidecar answers.
 *  Whether a service is away is read from the newest audio in the window. */
function recognizer(onRequest: () => void): typeof fetch {
    return (async (input: RequestInfo | URL, init?: RequestInit) => {
        onRequest();
        const body = init?.body as FormData;
        const pcm = Buffer.from(await (body.get("file") as Blob).arrayBuffer()).subarray(44);
        let first = -1;
        let last = -1;
        for (let i = 0; i < pcm.length; i += 1) {
            if (isSpeech(pcm[i]!)) {
                if (first < 0) first = i;
                last = i;
            }
        }
        const newest = pcm[pcm.length - 1];
        if (String(input).includes("/vad")) {
            if (newest === BYTE["~"]) return new Response("vad away", { status: 500 });
            return Response.json({
                has_speech: first >= 0,
                duration_s: pcm.length / BPS,
                speech_s: first >= 0 ? (last - first + 1) / BPS : 0,
                speech_ratio: 0,
                trailing_silence_s: first >= 0 ? (pcm.length - last - 1) / BPS : pcm.length / BPS,
                segments: [],
            });
        }
        if (newest === BYTE.s || newest === BYTE["-"]) return new Response("busy", { status: 503 });
        const ws = Number(body.get("window_start_s") ?? 0);
        if (first < 0) {
            if (newest !== BYTE["~"]) return Response.json({ language: "en", model: "t", text: "", segments: [] });
            const end = ws + pcm.length / BPS;
            return Response.json({ language: "en", model: "t", text: "Thank you.", segments: [{ start: ws, end, text: "Thank you." }] });
        }
        const seg = { start: ws + first / BPS, end: ws + (last + 1) / BPS, text: "hello" };
        return Response.json({ language: "en", model: "t", text: "hello", segments: [seg] });
    }) as typeof fetch;
}

async function within(p: Promise<void>, what: string, ms = 5000): Promise<void> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error(`timed out: ${what}`)), ms);
    });
    try {
        await Promise.race([p, late]);
    } finally {
        clearTimeout(timer);
    }
}

type Caption = { text: string; start_time: number; end_time: number };
let sessions = 0;

/** One caption loop over `plan`, one chunk a tick: each chunk is fed once the loop has taken the one before. */
async function run(meetingId: string, plan: string) {
    resetAudioSessionsForTests();
    const key: AudioSessionKey = {
        tenant: "tenant-corp-0001",
        product: "corporate",
        meetingId,
        sessionId: `session-timing-${++sessions}`,
    };
    const frames: ShinraiEvent[] = [];
    const emitter = { emit: (ev: ShinraiEvent) => void frames.push(ev), onEmit() {}, ping() {}, close() {} };
    let taken: (() => void) | null = null;
    const real = globalThis.fetch;
    globalThis.fetch = recognizer(() => {
        // A tick asks only once it has drained the session: the chunk just fed is in this window.
        if (taken && (sessionStats(key)?.buffered_bytes ?? 0) === 0) {
            taken();
            taken = null;
        }
    });
    let clockMs = 0;
    try {
        const loop = startCaptionLoop({ key, emitter: emitter as never, now: () => clockMs });
        for (let i = 0; i < plan.length; i += 1) {
            const took = new Promise<void>((r) => {
                taken = r;
            });
            clockMs += CHUNK_S * 1000;
            ingestChunk(key, i, Buffer.alloc(CHUNK, BYTE[plan[i]!]!));
            await within(took, `the loop never took chunk ${i}`);
        }
        await new Promise((r) => setTimeout(r, 50)); // the last tick finishes
        await loop.stop();
    } finally {
        globalThis.fetch = real;
    }
    const finals = frames.filter((f) => f.type === "caption_final") as unknown as Caption[];
    return { finals, frames };
}

/** Where each run of speech in `plan` starts and ends, in seconds. */
function speechRuns(plan: string): { start: number; end: number }[] {
    const runs: { start: number; end: number }[] = [];
    for (let i = 0; i < plan.length; i += 1) {
        if (!isSpeech(BYTE[plan[i]!]!)) continue;
        if (i === 0 || !isSpeech(BYTE[plan[i - 1]!]!)) runs.push({ start: i * CHUNK_S, end: 0 });
        runs[runs.length - 1]!.end = (i + 1) * CHUNK_S;
    }
    return runs;
}

const show = (finals: Caption[]) => finals.map((f) => `"${f.text}" ${f.start_time.toFixed(2)}-${f.end_time.toFixed(2)}`).join(" | ");

test("ten utterances with ordinary pauses: every caption, and every stored segment, ends where its speech does", async () => {
    const plan = "SSSSSS______".repeat(10);
    const { finals } = await run("meeting_timing_drift", plan);
    const truth = speechRuns(plan);
    assert.equal(finals.length, truth.length, `one final per utterance: ${show(finals)}`);
    finals.forEach((f, u) => {
        assert.ok(Math.abs(f.end_time - truth[u]!.end) < ON_TIME, `caption ${u + 1} ends at ${f.end_time}, its speech at ${truth[u]!.end}`);
        assert.ok(f.start_time <= truth[u]!.start + ON_TIME, `caption ${u + 1} starts no later than its speech (${show(finals)})`);
        if (u > 0) {
            assert.ok(f.start_time >= truth[u - 1]!.end - ON_TIME, `and not inside the utterance before it (${show(finals)})`);
        }
    });
    const stored = openNs("tenant-corp-0001", "corporate").listTranscriptSegments("meeting_timing_drift");
    assert.deepEqual(
        stored.map((s) => [s.start_time, s.end_time]),
        finals.map((f) => [f.start_time, f.end_time]),
        "the stored live transcript carries the same times",
    );
});

test("after a silence longer than a caption's max length, the next words are one caption, on time", async () => {
    const plan = `SSSSSS${"_".repeat(30)}SSSSSS____`;
    const { finals } = await run("meeting_timing_long_silence", plan);
    const truth = speechRuns(plan);
    assert.equal(finals.length, 2, `one final per utterance, no fragment: ${show(finals)}`);
    assert.ok(Math.abs(finals[1]!.end_time - truth[1]!.end) < ON_TIME, `on time: ${show(finals)}, speech ends ${truth[1]!.end}`);
    assert.ok(finals[1]!.start_time <= truth[1]!.start + ON_TIME, show(finals));
});

test("the recognizer away while a caption is open: the caption after it is still on time", async () => {
    // Heard for 90 ms, then away for the rest of that speech and a silence; back before the next words.
    const plan = `SSS${"s".repeat(5)}${"-".repeat(20)}______SSSSSS____`;
    const { finals, frames } = await run("meeting_timing_outage", plan);
    const truth = speechRuns(plan);
    assert.ok(frames.some((f) => f.type === "caption_status" && f.status === "degraded"), "the outage is announced");
    assert.equal(finals.length, 2, show(finals));
    assert.ok(Math.abs(finals[0]!.end_time - 3 * CHUNK_S) < ON_TIME, `the first ends at the last word heard: ${show(finals)}`);
    assert.ok(Math.abs(finals[1]!.end_time - truth[1]!.end) < ON_TIME, `on time: ${show(finals)}, speech ends ${truth[1]!.end}`);
    assert.ok(finals[1]!.start_time <= truth[1]!.start + ON_TIME, show(finals));
});

test("words heard in silence, then silence the VAD hears none in: the caption of the real speech after it is on time", async () => {
    // The VAD away and the recognizer "hearing" words in silence; the VAD back, hearing none, until the caption's max
    // length closes it; then real speech.
    const plan = `${"~".repeat(8)}${"_".repeat(24)}SSSSSS____`;
    const { finals } = await run("meeting_timing_vad_silence", plan);
    const truth = speechRuns(plan);
    const heard = finals.filter((f) => f.text === "hello");
    assert.equal(heard.length, 1, show(finals));
    assert.ok(Math.abs(heard[0]!.end_time - truth[0]!.end) < ON_TIME, `on time: ${show(finals)}, speech ends ${truth[0]!.end}`);
    assert.ok(heard[0]!.start_time <= truth[0]!.start + ON_TIME, show(finals));
});

test.after(() => {
    getDb().close();
    rmSync(dir, { recursive: true, force: true });
});
