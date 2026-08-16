/**
 * asrClient.ts — the ONE transcription boundary for SHINRAI (spec §13/§14).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Meeting logic asks "what does this audio say"; it must never learn whether the
 * answer came from Spark (the centralized GPU model plane) or the ASR sidecar.
 * Every Whisper-specific detail — multipart shape, model names, beam size — stops
 * here, so swapping engines is a config change rather than a code change.
 *
 * Engine selection:
 *   SHINRAI_ASR_ENGINE = auto (default) | spark | sidecar
 *     auto    → Spark when SHINRAI_SPARK_URL is set, else the sidecar
 *     spark   → Spark only; a failure is an error (no silent downgrade)
 *     sidecar → the sidecar only
 *
 * In `auto`, a Spark failure falls back to the sidecar and says so in the log and
 * in `engine`. That is deliberate: a live meeting should degrade to a working
 * engine rather than lose captions, and the caller can still see which answered.
 */

const SIDECAR_TIMEOUT_MS = Number(process.env.SHINRAI_ASR_WINDOW_TIMEOUT_MS) || 60_000;

export type AsrEngine = "spark" | "sidecar";

/** One transcribed span. Times are ABSOLUTE within the meeting, never window-relative. */
export interface TranscribedSegment {
    start: number;
    end: number;
    text: string;
    /** Diarization label when the engine produced one; live windows leave it unset. */
    speaker?: string;
}

export interface WindowTranscript {
    language: string;
    model: string;
    /** Which engine actually answered — for observability, not for branching logic. */
    engine: AsrEngine;
    text: string;
    segments: TranscribedSegment[];
    /** Wall time the transcription leg cost, for the latency budget (§16). */
    latency_ms: number;
}

export interface TranscribeWindowOptions {
    tenant: string;
    product: string;
    audio: Buffer;
    /** Extension matters — the sidecar's allow-list keys off it. */
    filename?: string;
    language?: "ja" | "en";
    /** Offset of this window within the meeting, so segment times come back absolute. */
    windowStartS?: number;
    signal?: AbortSignal;
}

export class AsrUnavailable extends Error {
    constructor(message: string) {
        super(message);
        this.name = "AsrUnavailable";
    }
}

function sidecarUrl(): string {
    return (process.env.SHINRAI_ASR_URL || "http://asr:8211").replace(/\/+$/, "");
}

function configuredEngine(): "auto" | AsrEngine {
    const raw = (process.env.SHINRAI_ASR_ENGINE || "auto").trim().toLowerCase();
    return raw === "spark" || raw === "sidecar" ? raw : "auto";
}

function sparkConfigured(): boolean {
    return (process.env.SHINRAI_SPARK_URL || "").trim().length > 0;
}

interface RawWindowResponse {
    language?: string;
    model?: string;
    text?: string;
    segments?: Array<{ start?: number; end?: number; text?: string; speaker?: string }>;
}

/** Normalize whatever an engine returned into the one shape SHINRAI consumes. */
function normalize(body: RawWindowResponse, engine: AsrEngine, latencyMs: number): WindowTranscript {
    const segments: TranscribedSegment[] = (body.segments ?? [])
        .map((s) => ({
            start: Number(s.start) || 0,
            end: Number(s.end) || 0,
            text: typeof s.text === "string" ? s.text.trim() : "",
            ...(typeof s.speaker === "string" && s.speaker ? { speaker: s.speaker } : {}),
        }))
        .filter((s) => s.text.length > 0);
    return {
        language: body.language || "auto",
        model: body.model || "unknown",
        engine,
        text: typeof body.text === "string" ? body.text : segments.map((s) => s.text).join(" "),
        segments,
        latency_ms: latencyMs,
    };
}

async function viaSidecar(opts: TranscribeWindowOptions): Promise<WindowTranscript> {
    const form = new FormData();
    form.set("tenant_id", opts.tenant);
    form.set("product", opts.product);
    if (opts.language) form.set("language", opts.language);
    form.set("window_start_s", String(opts.windowStartS ?? 0));
    form.set("file", new Blob([new Uint8Array(opts.audio)]), opts.filename || "window.wav");

    const started = Date.now();
    let res: Response;
    try {
        res = await fetch(`${sidecarUrl()}/transcribe/window`, {
            method: "POST",
            body: form,
            signal: opts.signal ?? AbortSignal.timeout(SIDECAR_TIMEOUT_MS),
        });
    } catch (err) {
        throw new AsrUnavailable(
            `asr sidecar unreachable: ${err instanceof Error ? err.message : "unknown"}`,
        );
    }
    if (!res.ok) {
        // 503 is the sidecar's honest "saturated" answer — surface it as unavailable
        // so the caller can drop this window instead of stalling the meeting.
        const detail = (await res.text()).slice(0, 200);
        throw new AsrUnavailable(`asr sidecar ${res.status}: ${detail}`);
    }
    return normalize((await res.json()) as RawWindowResponse, "sidecar", Date.now() - started);
}

/**
 * Spark path — the centralized model plane owns admission, residency and VRAM
 * accounting, so this is where transcription belongs once the gateway exposes it.
 * Spark's runner ABI already declares ExecuteKind.TRANSCRIBE; the HTTP route does
 * not exist yet, so today this reliably fails and `auto` falls back to the sidecar.
 */
async function viaSpark(opts: TranscribeWindowOptions): Promise<WindowTranscript> {
    const base = (process.env.SHINRAI_SPARK_URL || "").trim().replace(/\/+$/, "");
    if (!base) throw new AsrUnavailable("SHINRAI_SPARK_URL not configured");

    const form = new FormData();
    form.set("window_start_s", String(opts.windowStartS ?? 0));
    if (opts.language) form.set("language", opts.language);
    form.set("file", new Blob([new Uint8Array(opts.audio)]), opts.filename || "window.wav");

    const token = (process.env.SHINRAI_SPARK_TOKEN || "").trim();
    const started = Date.now();
    let res: Response;
    try {
        res = await fetch(`${base}/v1/transcribe`, {
            method: "POST",
            body: form,
            headers: token ? { Authorization: `Bearer ${token}` } : undefined,
            signal: opts.signal ?? AbortSignal.timeout(SIDECAR_TIMEOUT_MS),
        });
    } catch (err) {
        throw new AsrUnavailable(
            `spark unreachable: ${err instanceof Error ? err.message : "unknown"}`,
        );
    }
    if (!res.ok) {
        throw new AsrUnavailable(`spark ${res.status}: ${(await res.text()).slice(0, 200)}`);
    }
    return normalize((await res.json()) as RawWindowResponse, "spark", Date.now() - started);
}

/**
 * transcribeWindow — transcribe one rolling window of meeting audio.
 *
 * Throws `AsrUnavailable` when no engine could answer. Callers treat that as
 * "captions are degraded", never as "the meeting failed" (§44).
 */
export async function transcribeWindow(opts: TranscribeWindowOptions): Promise<WindowTranscript> {
    const choice = configuredEngine();

    if (choice === "sidecar") return viaSidecar(opts);
    if (choice === "spark") return viaSpark(opts);

    // auto
    if (sparkConfigured()) {
        try {
            return await viaSpark(opts);
        } catch (err) {
            // eslint-disable-next-line no-console
            console.warn(
                `[asr] spark unavailable, falling back to sidecar: ${
                    err instanceof Error ? err.message : "unknown"
                }`,
            );
        }
    }
    return viaSidecar(opts);
}

export interface SpeechDetection {
    has_speech: boolean;
    duration_s: number;
    speech_s: number;
    speech_ratio: number;
    /** Silence after the last speech span — the end-of-utterance signal. */
    trailing_silence_s: number;
    segments: Array<{ start: number; end: number }>;
}

/**
 * detectSpeech — VAD over one audio window (§17).
 *
 * Deliberately part of THIS boundary rather than a separate client: VAD and ASR
 * are the same engine concern from the caller's point of view, and routing them
 * through one module keeps "which engine answered" in a single place. Silence
 * must never reach the transcriber — that is the whole point.
 */
export async function detectSpeech(opts: TranscribeWindowOptions): Promise<SpeechDetection> {
    const form = new FormData();
    form.set("tenant_id", opts.tenant);
    form.set("product", opts.product);
    form.set("file", new Blob([new Uint8Array(opts.audio)]), opts.filename || "window.wav");

    let res: Response;
    try {
        res = await fetch(`${sidecarUrl()}/vad`, {
            method: "POST",
            body: form,
            signal: opts.signal ?? AbortSignal.timeout(SIDECAR_TIMEOUT_MS),
        });
    } catch (err) {
        throw new AsrUnavailable(`vad unreachable: ${err instanceof Error ? err.message : "unknown"}`);
    }
    if (!res.ok) throw new AsrUnavailable(`vad ${res.status}: ${(await res.text()).slice(0, 200)}`);

    const body = (await res.json()) as Partial<SpeechDetection>;
    // A response that is not recognisably a VAD verdict must NOT be read as
    // "no speech" — that would silently switch captioning off. VAD is an
    // optimization; when it cannot answer, the caller transcribes anyway.
    if (typeof body.has_speech !== "boolean" || typeof body.duration_s !== "number") {
        throw new AsrUnavailable("vad returned an unrecognized payload");
    }
    return {
        has_speech: body.has_speech,
        duration_s: Number(body.duration_s) || 0,
        speech_s: Number(body.speech_s) || 0,
        speech_ratio: Number(body.speech_ratio) || 0,
        trailing_silence_s: Number(body.trailing_silence_s) || 0,
        segments: Array.isArray(body.segments) ? body.segments : [],
    };
}

/** Which engine `auto` would choose right now — for /health and diagnostics. */
export function activeAsrEngine(): AsrEngine {
    const choice = configuredEngine();
    if (choice !== "auto") return choice;
    return sparkConfigured() ? "spark" : "sidecar";
}
