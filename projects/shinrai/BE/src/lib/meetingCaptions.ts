/**
 * meetingCaptions.ts — turns a live audio session into partial/final captions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * THE ONE IDEA: a growing utterance is ONE caption. The loop drains the session's
 * rolling window, transcribes it, and emits `caption_partial` under a STABLE
 * `segment_id` so the UI replaces a line instead of stacking three of them. When
 * the speech segment closes, the same id is emitted once as `caption_final` — and
 * only that final text is allowed to become transcript or context (§18/§23).
 *
 * What this module deliberately does NOT do:
 *   - own audio state (meetingAudioSession does);
 *   - know which ASR engine answered (asrClient does);
 *   - persist anything (Phase 5 does);
 *   - orchestrate. It is a loop over two existing services, not a pipeline stage.
 *
 * Degradation (§44): when the engine refuses or is unreachable the loop emits
 * `caption_status: degraded` and KEEPS RUNNING. Captions are a feature of the
 * meeting, never a preconditionic for it.
 */
import { randomUUID } from "node:crypto";
import type { SseEmitter } from "../events/emitter.ts";
import { AsrUnavailable, detectSpeech, transcribeWindow } from "./asrClient.ts";
import { PCM_BYTES_PER_SEC, pcmDurationSeconds, pcmFromMaybeWav, wavFromPcm } from "./pcmAudio.ts";
import { drainSession, sessionStats, type AudioSessionKey } from "./meetingAudioSession.ts";
import { openNs } from "./nsDb.ts";
import type { Product } from "./product.ts";

/** Timings are read PER LOOP, never captured at module load: an appliance must be
 *  able to retune without a restart, and a module-level snapshot is untestable. */
function timings() {
    const num = (name: string, fallback: number) => {
        const raw = Number(process.env[name]);
        return Number.isFinite(raw) && raw > 0 ? raw : fallback;
    };
    return {
        /** How often the loop transcribes the rolling window. */
        tickMs: num("SHINRAI_CAPTION_TICK_MS", 1200),
        /** Silence after which an open segment is finalized (a crude end-of-speech
         *  until Phase 4 brings real VAD; conservative so we never cut a sentence). */
        idleMs: num("SHINRAI_CAPTION_SEGMENT_IDLE_MS", 2500),
        /** Hard ceiling on one segment, so a monologue still produces finals. */
        maxMs: num("SHINRAI_CAPTION_SEGMENT_MAX_MS", 15_000),
        /** Trailing silence that ends an utterance. Mirrors the sidecar VAD default. */
        vadSilenceS: num("SHINRAI_CAPTION_VAD_SILENCE_S", 0.7),
        /** Audio carried past a segment boundary so words spanning the cut survive. */
        overlapMs: num("SHINRAI_CAPTION_OVERLAP_MS", 600),
    };
}

export interface CaptionLoopOptions {
    key: AudioSessionKey;
    emitter: SseEmitter;
    language?: "ja" | "en";
    /** Authenticated name for THIS client's microphone — never a guessed identity. */
    sourceSpeaker?: string;
    /** Test seam — defaults to real timers. */
    now?: () => number;
}

export interface CaptionLoopHandle {
    stop: () => Promise<void>;
}

/** The last `ms` of PCM from a buffer, for boundary overlap. */
function tailPcm(pcm: Buffer, ms: number): Buffer {
    const bytes = Math.min(pcm.length, Math.floor((PCM_BYTES_PER_SEC * ms) / 1000));
    return bytes > 0 ? Buffer.from(pcm.subarray(pcm.length - bytes)) : Buffer.alloc(0);
}

function newSegmentId(): string {
    return `seg_${randomUUID().replace(/-/g, "").slice(0, 16)}`;
}

/**
 * Run one captioning loop for one audio session. Returns a handle whose `stop()`
 * finalizes any open segment — so ending a meeting never strands a partial.
 */
export function startCaptionLoop(opts: CaptionLoopOptions): CaptionLoopHandle {
    const { key, emitter } = opts;
    const sourceSpeaker = opts.sourceSpeaker?.trim() || "";
    const now = opts.now ?? (() => Date.now());
    const { tickMs, idleMs, maxMs, vadSilenceS, overlapMs } = timings();

    let stopped = false;
    let segmentId = newSegmentId();
    let segmentStartS = 0;
    let segmentOpenedAt = now();
    let lastText = "";
    /** The open segment's cumulative PCM — reset only on finalize. */
    let segmentPcm: Buffer = Buffer.alloc(0);
    let lastAudioAt = now();
    let degraded = false;
    let elapsedS = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    /** Close the current segment (if it has text) and start a fresh id.
     *
     *  PERSISTENCE HAPPENS HERE AND ONLY HERE: a final segment is the canonical
     *  meeting record (§23), while partials are ephemeral UI state that must never
     *  reach the store. Persist BEFORE emitting so a client that acts on the final
     *  frame can never observe a segment the database does not have.
     *
     *  A store failure must not kill captioning (§44) — the meeting keeps running
     *  and the frame is still delivered; the loss is logged, not swallowed silently. */
    function speakerLabel(asr?: string): string | undefined {
        return sourceSpeaker || asr || undefined;
    }

    function finalize(engine?: string): void {
        if (!lastText) return;
        // The next window starts where the tail kept from this one does, not at the last word heard: starting it there
        // stamped every later caption (and stored segment) early by the silence after each final, adding up all meeting.
        const windowEndS = segmentStartS + pcmDurationSeconds(segmentPcm);
        try {
            openNs(key.tenant, key.product as Product).insertTranscriptSegment({
                meeting_id: key.meetingId,
                segment_id: segmentId,
                text: lastText,
                start_time: segmentStartS,
                end_time: elapsedS,
                // This client's microphone is the signed-in principal when known.
                speaker_id: speakerLabel() ?? null,
                participant_id: key.sessionId,
                engine: engine ?? "",
            });
        } catch (err) {
            // eslint-disable-next-line no-console
            console.error(`[captions] persist failed (${key.meetingId}/${segmentId}):`, err);
        }
        const speaker = speakerLabel();
        emitter.emit({
            type: "caption_final",
            meeting_id: key.meetingId,
            segment_id: segmentId,
            text: lastText,
            start_time: segmentStartS,
            end_time: elapsedS,
            ...(speaker ? { speaker } : {}),
            ...(engine ? { engine } : {}),
        });
        segmentId = newSegmentId();
        segmentOpenedAt = now();
        lastText = "";
        // Carry a short tail of audio into the NEXT segment. Speech that straddles
        // the cut was being dropped ("We need to | finish the backend"), because a
        // hard reset discards the words already spoken but not yet transcribed.
        segmentPcm = overlapMs > 0 ? tailPcm(segmentPcm, overlapMs) : Buffer.alloc(0);
        segmentStartS = windowEndS - pcmDurationSeconds(segmentPcm);
    }

    /** Nothing has been heard in the open window (the engine is away, or heard no words): keep only its overlap tail,
     *  moving the window's start along by what was dropped. The window — and every tick's upload — used to grow for as
     *  long as nothing was heard. An open caption is left alone until its max length, which finalizes it as usual. */
    function boundUnheardWindow(engine?: string): void {
        if (lastText) {
            if (now() - segmentOpenedAt > maxMs) finalize(engine);
            return;
        }
        const before = pcmDurationSeconds(segmentPcm);
        segmentPcm = overlapMs > 0 ? tailPcm(segmentPcm, overlapMs) : Buffer.alloc(0);
        segmentStartS += before - pcmDurationSeconds(segmentPcm);
    }

    /** The tick the loop is running right now, if any — stop() waits for it before its own last drain. */
    let inFlight: Promise<void> | null = null;

    /** `finalDrain` is stop()'s one last pass: it runs although the loop is stopped (the old early return made the
     *  "final drain" a no-op, so the last words of every caption session were never transcribed). */
    async function tick(finalDrain = false): Promise<void> {
        if (stopped && !finalDrain) return;
        try {
            const fresh = pcmFromMaybeWav(drainSession(key));
            if (fresh.length === 0) {
                // Silence. Close an open segment once it has been quiet long enough —
                // a caption that never finalizes never becomes transcript.
                if (lastText && now() - lastAudioAt > idleMs) finalize();
                return;
            }
            lastAudioAt = now();

            // CUMULATIVE, not delta. A caption's text has to GROW across ticks
            // ("I think we should" → "I think we should change"), which is only
            // possible if each tick re-transcribes the whole open segment. Draining
            // into disjoint windows produced replacing fragments instead.
            segmentPcm = segmentPcm.length ? Buffer.concat([segmentPcm, fresh]) : fresh;
            const window = wavFromPcm(segmentPcm);

            // VAD first: silence must not reach the GPU (§17), and its
            // trailing-silence reading is a real end-of-utterance signal.
            let speech: Awaited<ReturnType<typeof detectSpeech>> | null = null;
            try {
                speech = await detectSpeech({
                    tenant: key.tenant,
                    product: key.product,
                    audio: window,
                    filename: "window.wav",
                });
            } catch {
                // VAD is an optimization, never a gate — if it is unavailable we
                // simply transcribe, exactly as before.
            }
            if (speech && !speech.has_speech) {
                // No speech anywhere in the open segment — nothing to caption, and
                // no reason to spend an ASR call. Past the max length the window is
                // cut back like any other unheard one, its start moved on by what was
                // dropped: clearing it alone stamped every later caption (and stored
                // segment) early by the length of each silence.
                if (pcmDurationSeconds(segmentPcm) > maxMs / 1000) boundUnheardWindow();
                return;
            }

            const out = await transcribeWindow({
                tenant: key.tenant,
                product: key.product,
                audio: window,
                filename: "window.wav",
                language: opts.language,
                windowStartS: segmentStartS,
            });

            if (degraded) {
                degraded = false;
                emitter.emit({ type: "caption_status", meeting_id: key.meetingId, status: "live" });
            }

            const text = out.text.trim();
            if (!text) {
                boundUnheardWindow(out.engine);
                return;
            }
            elapsedS = out.segments.length
                ? out.segments[out.segments.length - 1].end
                : elapsedS;
            // Re-transcribing a growing window re-produces identical text while a
            // speaker pauses. Emitting that again costs a frame and tells the UI
            // nothing, so only a CHANGED partial goes on the wire.
            const changed = text !== lastText;
            // A caption's max length runs from when it opens. Counted from the last final, a silence longer than the max
            // made the first words after it a final of their own at once, and their tail was transcribed again.
            if (!lastText) segmentOpenedAt = now();
            lastText = text;
            if (!changed) {
                if (speech !== null && speech.trailing_silence_s >= vadSilenceS) finalize(out.engine);
                else if (now() - segmentOpenedAt > maxMs) finalize(out.engine);
                return;
            }

            const speaker = speakerLabel(out.segments[0]?.speaker);
            emitter.emit({
                type: "caption_partial",
                meeting_id: key.meetingId,
                segment_id: segmentId,
                text,
                start_time: segmentStartS,
                end_time: elapsedS,
                ...(speaker ? { speaker } : {}),
            });

            // End of utterance, decided by VAD when we have it: enough trailing
            // silence means the speaker stopped, which is a far better boundary
            // than a wall-clock timer. The max-length ceiling still applies so a
            // monologue produces finals rather than one unbounded caption.
            const silenceEnded =
                speech !== null && speech.trailing_silence_s >= vadSilenceS && Boolean(lastText);
            if (silenceEnded || now() - segmentOpenedAt > maxMs) finalize(out.engine);
        } catch (err) {
            if (err instanceof AsrUnavailable) {
                if (!degraded) {
                    degraded = true;
                    // The meeting continues; only captioning degrades (§44).
                    emitter.emit({
                        type: "caption_status",
                        meeting_id: key.meetingId,
                        status: "degraded",
                        code: "asr_unavailable",
                    });
                    // eslint-disable-next-line no-console
                    console.warn(`[captions] degraded (${key.meetingId}): ${err.message}`);
                }
                boundUnheardWindow();
                return;
            }
            // eslint-disable-next-line no-console
            console.error("[captions] tick failed:", err);
        }
    }

    async function loop(): Promise<void> {
        while (!stopped) {
            inFlight = tick();
            await inFlight;
            inFlight = null;
            if (stopped) break;
            await new Promise<void>((resolve) => {
                timer = setTimeout(resolve, tickMs);
            });
        }
    }

    void loop();

    return {
        async stop() {
            stopped = true;
            if (timer) clearTimeout(timer);
            // Drain whatever is left so the last words of a meeting are not lost,
            // then close the open segment. A tick still transcribing is let finish
            // first: a drain run beside it raced it, and the older answer landed
            // after the final as a caption nobody closes.
            try {
                if (inFlight) await inFlight;
                if (sessionStats(key)) await tick(true);
            } catch {
                /* a failed final drain must not break meeting teardown */
            }
            finalize();
        },
    };
}
