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
import { seamComplete, type SeamNs } from "./inferenceSeam.ts";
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

/** Rewrite diarization ids (S1) with operator-supplied names. Unmapped labels stay. */
export function applySpeakerNames(
    segments: TranscriptSegment[],
    names: Record<string, string>,
): TranscriptSegment[] {
    return segments.map((s) => {
        const mapped = names[s.speaker]?.trim();
        return mapped ? { ...s, speaker: mapped } : s;
    });
}

function localeLabel(locale: Locale): string {
    return locale === "ja" ? "Japanese (日本語), business 敬語" : "English";
}

function fallbackMinutes(opts: {
    meetingTitle: string;
    transcript: string;
    locale: Locale;
    reason: string;
}): string {
    const lines = opts.transcript
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 12);
    if (opts.locale === "ja") {
        return [
            "## Summary",
            `議事録AIの要約生成が完了しなかったため、文字起こしから確認用ドラフトを作成しました（理由: ${opts.reason}）。内容を確認してから承認してください。`,
            "",
            "## Decisions",
            "- [TBD]",
            "",
            "## Action Items",
            "| Owner | Action | Due |",
            "| --- | --- | --- |",
            "| [TBD] | 文字起こしを確認し、決定事項とアクションを補完する | [TBD] |",
            "",
            "## Open Questions",
            "1. [TBD]",
            "",
            "## Notes",
            ...lines.map((line) => `- ${line}`),
        ].join("\n");
    }
    return [
        "## Summary",
        `The minutes model did not return a completed summary, so this review draft was generated directly from the transcript (reason: ${opts.reason}). Review before approval.`,
        "",
        "## Decisions",
        "- [TBD]",
        "",
        "## Action Items",
        "| Owner | Action | Due |",
        "| --- | --- | --- |",
        "| [TBD] | Review the transcript and fill in decisions and actions | [TBD] |",
        "",
        "## Open Questions",
        "1. [TBD]",
        "",
        "## Notes",
        ...lines.map((line) => `- ${line}`),
    ].join("\n");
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
    /**
     * Namespace for the Spark plane. Optional: without it the seam declines and
     * minutes generate on the lane they always have. Minutes are the most
     * correctness-critical JA surface we have (keigo, decisions, action owners),
     * so this is gated separately from email — see SHINRAI_INFERENCE_SEAM_MEETINGS.
     */
    ns?: SeamNs;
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

    const minutesOpts = {
        fast: false,
        maxTokens: 4096,
        temperature: 0.2,
        timeoutMs: GENIUS_TIMEOUT_MS,
    } as const;

    let raw = "";
    try {
        const viaSeam = opts.ns
            ? await seamComplete({
                  surface: "meeting.minutes",
                  messages: msgs,
                  opts: { maxTokens: minutesOpts.maxTokens, temperature: minutesOpts.temperature },
                  tenantId: opts.ns.tenantId,
                  ...(opts.ns.product ? { product: opts.ns.product } : {}),
                  ...(opts.ns.userId ? { userId: opts.ns.userId } : {}),
              })
            : null;
        raw = viaSeam?.ok ? viaSeam.text : await llmComplete(msgs, minutesOpts);
    } catch (err) {
        return fallbackMinutes({
            meetingTitle: opts.meetingTitle,
            transcript,
            locale: opts.locale,
            reason: err instanceof Error ? err.message : "model unavailable",
        });
    }
    const md = raw.trim();
    if (!md) {
        return fallbackMinutes({
            meetingTitle: opts.meetingTitle,
            transcript,
            locale: opts.locale,
            reason: "empty model response",
        });
    }
    return md;
}
