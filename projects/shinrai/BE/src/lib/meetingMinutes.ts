/**
 * meetingMinutes.ts — hybrid meetings: CPU ASR transcript → Gemma 4 genius minutes.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * Layer 1 (verbatim backbone): kotoba / faster-whisper + sherpa-onnx diarization on CPU.
 * Layer 2 (this module): Gemma 4 26B genius synthesises structured minutes from the
 * diarized transcript. Future: when the genius stack exposes native audio-in (Gemma 4
 * mmproj audio), an optional polish pass can ground names/decisions from the recording
 * alongside the transcript — eval-gated, same on-prem invariant.
 *
 * Moat commit still flows through meeting_minutes_writeback (agent mint → approve).
 */
import { llmComplete } from "./llm.ts";
import { MEETING_MINUTES_SIG, buildMessages, type Locale } from "./prompts.ts";

export interface TranscriptSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

const TRANSCRIPT_CAP = 20_000;
const GENIUS_TIMEOUT_MS = 180_000;

function ts(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

/** Format diarized segments for the genius prompt (speaker + timestamp preserved). */
export function formatTranscriptForMinutes(segments: TranscriptSegment[]): string {
    return segments
        .map((s) => `[${s.speaker} ${ts(s.start)}] ${s.text}`)
        .join("\n")
        .slice(0, TRANSCRIPT_CAP);
}

function localeLabel(locale: Locale): string {
    return locale === "ja" ? "Japanese (日本語), business 敬語" : "English";
}

/**
 * Generate structured meeting minutes from a diarized transcript via the genius lane.
 * THROWS on genius failure — callers should map to 503.
 */
export async function generateMeetingMinutes(opts: {
    meetingTitle: string;
    segments: TranscriptSegment[];
    locale: Locale;
    template?: string;
    notes?: string;
}): Promise<string> {
    let transcript = formatTranscriptForMinutes(opts.segments);
    if (opts.notes?.trim()) {
        transcript = `[Meeting notes taken during the call]\n${opts.notes.trim()}\n\n[Transcript]\n${transcript}`;
    }
    if (!transcript.trim()) throw new Error("empty transcript");

    const templateHint =
        opts.template && opts.template !== "standard"
            ? `\nUse the "${opts.template}" minutes template structure.`
            : "";

    const msgs = buildMessages(
        MEETING_MINUTES_SIG,
        {
            meeting_title: opts.meetingTitle,
            output_language: localeLabel(opts.locale),
            transcript: transcript + templateHint,
        },
        opts.locale,
    );

    const raw = await llmComplete(msgs, {
        fast: false,
        maxTokens: 4096,
        temperature: 0.2,
        timeoutMs: GENIUS_TIMEOUT_MS,
    });
    const md = raw.trim();
    if (!md) throw new Error("genius returned empty minutes");
    return md;
}
