/**
 * liveCaptions.ts — browser side of live meeting captions.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Two halves, matching the server contract:
 *   UP    microphone → PCM 16k mono 16-bit → POST /audio/chunk?session=&seq=
 *   DOWN  EventSource-style SSE → partial/final captions keyed by segment_id
 *
 * The captions map is keyed by `segment_id` precisely so a growing utterance
 * REPLACES one line instead of stacking three (spec §18). Callers render the map.
 *
 * Audio is downsampled here rather than server-side: sending 16 kHz mono is ~5x
 * less data than the browser's native 48 kHz stereo, which matters on a
 * conference-room uplink.
 */

export interface LiveCaption {
    segment_id: string;
    text: string;
    status: "partial" | "final";
    start_time: number;
    end_time: number;
    speaker?: string;
}

export type CaptionStatus = "idle" | "connecting" | "live" | "degraded" | "error";

export interface CaptionSessionOptions {
    apiBase: string;
    token: string;
    product: string;
    meetingId: string;
    locale?: "ja" | "en";
    onCaption: (captions: LiveCaption[]) => void;
    onStatus: (status: CaptionStatus, detail?: string) => void;
}

const TARGET_RATE = 16_000;
/** ~250 ms per chunk — inside the 100-500 ms the server expects. */
const CHUNK_MS = 250;

function randomSessionId(): string {
    const bytes = new Uint8Array(12);
    crypto.getRandomValues(bytes);
    return `session-${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`.slice(0, 40);
}

/** Linear-interpolation downsample to 16 kHz mono, then to 16-bit PCM. */
function toPcm16(input: Float32Array, inputRate: number): ArrayBuffer {
    const ratio = inputRate / TARGET_RATE;
    const outLength = Math.floor(input.length / ratio);
    const out = new DataView(new ArrayBuffer(outLength * 2));
    for (let i = 0; i < outLength; i += 1) {
        const src = i * ratio;
        const i0 = Math.floor(src);
        const i1 = Math.min(i0 + 1, input.length - 1);
        const sample = input[i0] + (input[i1] - input[i0]) * (src - i0);
        // Clamp before scaling: a value outside [-1,1] wraps to the opposite sign
        // as int16 and is audible as a loud click.
        const clamped = Math.max(-1, Math.min(1, sample));
        out.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    }
    return out.buffer;
}

export interface CaptionSession {
    sessionId: string;
    stop: () => Promise<void>;
}

/**
 * Start capturing the microphone and streaming captions for a meeting.
 * Throws if microphone permission is refused — the caller surfaces that; every
 * other failure degrades (captions stop, the meeting continues).
 */
export async function startCaptionSession(opts: CaptionSessionOptions): Promise<CaptionSession> {
    const sessionId = randomSessionId();
    const captions = new Map<string, LiveCaption>();
    const headers = {
        Authorization: `Bearer ${opts.token}`,
        "X-Shinrai-Product": opts.product,
    };
    const base = opts.apiBase.replace(/\/+$/, "");
    const meetingUrl = `${base}/agent/meetings/${encodeURIComponent(opts.meetingId)}`;

    opts.onStatus("connecting");

    // ── microphone ──────────────────────────────────────────────────────────
    const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    const ctx = new AudioContext();
    const source = ctx.createMediaStreamSource(stream);
    const frame = Math.max(256, 2 ** Math.round(Math.log2((ctx.sampleRate * CHUNK_MS) / 1000)));
    // ScriptProcessor is deprecated but is the only node available without
    // shipping a separate AudioWorklet module; the buffer sizes here are small
    // enough that the main-thread cost is negligible.
    const node = ctx.createScriptProcessor(frame, 1, 1);

    let seq = 0;
    let stopped = false;
    let inflight = 0;

    node.onaudioprocess = (ev) => {
        if (stopped) return;
        // Never let upload backpressure grow without bound: drop rather than queue,
        // and let the server's sequence gaps record it honestly.
        if (inflight > 4) return;
        const pcm = toPcm16(ev.inputBuffer.getChannelData(0), ctx.sampleRate);
        inflight += 1;
        void fetch(`${meetingUrl}/audio/chunk?session=${sessionId}&seq=${seq++}`, {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/octet-stream" },
            body: pcm,
        })
            .catch(() => {
                /* a dropped chunk is visible to the server as a gap */
            })
            .finally(() => {
                inflight -= 1;
            });
    };
    source.connect(node);
    node.connect(ctx.destination);

    // ── captions (SSE over fetch so the auth header can be sent) ────────────
    const ctrl = new AbortController();
    void (async () => {
        try {
            const q = opts.locale ? `&lang=${opts.locale}` : "";
            const res = await fetch(`${meetingUrl}/captions?session=${sessionId}${q}`, {
                headers,
                signal: ctrl.signal,
            });
            if (!res.ok || !res.body) {
                opts.onStatus("error", `captions ${res.status}`);
                return;
            }
            opts.onStatus("live");
            const reader = res.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";
            for (;;) {
                const { done, value } = await reader.read();
                if (done) {
                    // The server ended the stream (it restarted, or the session was closed elsewhere): say so.
                    if (!stopped) opts.onStatus("error", "caption stream ended");
                    break;
                }
                buffer += decoder.decode(value, { stream: true });
                let cut: number;
                while ((cut = buffer.indexOf("\n\n")) !== -1) {
                    const frameText = buffer.slice(0, cut);
                    buffer = buffer.slice(cut + 2);
                    const line = frameText.split("\n").find((l) => l.startsWith("data: "));
                    if (!line) continue;
                    let ev: Record<string, unknown>;
                    try {
                        ev = JSON.parse(line.slice(6)) as Record<string, unknown>;
                    } catch {
                        continue;
                    }
                    if (ev.type === "caption_partial" || ev.type === "caption_final") {
                        const id = String(ev.segment_id);
                        // Keyed by segment_id: this is what makes a growing
                        // utterance replace its line instead of adding one.
                        captions.set(id, {
                            segment_id: id,
                            text: String(ev.text ?? ""),
                            status: ev.type === "caption_final" ? "final" : "partial",
                            start_time: Number(ev.start_time) || 0,
                            end_time: Number(ev.end_time) || 0,
                            speaker: typeof ev.speaker === "string" ? ev.speaker : undefined,
                        });
                        opts.onCaption(
                            [...captions.values()].sort((a, b) => a.start_time - b.start_time),
                        );
                    } else if (ev.type === "caption_status") {
                        opts.onStatus(ev.status === "degraded" ? "degraded" : "live", String(ev.code ?? ""));
                    }
                }
            }
        } catch {
            if (!stopped) opts.onStatus("error", "caption stream ended");
        }
    })();

    let stopping: Promise<void> | null = null;
    return {
        sessionId,
        stop() {
            // In this order, so the last words are not lost: the microphone stops; the pieces already on their way
            // arrive; the server transcribes what is left and sends the last caption on the stream, still open, before it
            // answers (and keeps the captions as the meeting's transcript); only then is the stream closed. Closing the
            // stream first, and releasing the audio while the last window was still being transcribed, lost them.
            stopping ??= (async () => {
                stopped = true;
                node.disconnect();
                source.disconnect();
                stream.getTracks().forEach((t) => t.stop());
                await ctx.close().catch(() => {});
                const t0 = Date.now();
                while (inflight > 0 && Date.now() - t0 < 3000) await new Promise((r) => setTimeout(r, 50));
                const lang = opts.locale ? `&lang=${opts.locale}` : "";
                await fetch(`${meetingUrl}/audio/session?session=${sessionId}${lang}`, {
                    method: "DELETE",
                    headers,
                    signal: AbortSignal.timeout(90_000),
                }).catch(() => {});
                // let the last caption frame be read before the stream goes
                await new Promise((r) => setTimeout(r, 300));
                ctrl.abort();
                opts.onStatus("idle");
            })();
            return stopping;
        },
    };
}
