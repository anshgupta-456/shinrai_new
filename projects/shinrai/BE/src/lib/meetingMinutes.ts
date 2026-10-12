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
import { MEETING_MINUTES_NOTES_SIG, MEETING_MINUTES_SIG, buildMessages, type Locale } from "./prompts.ts";

export interface TranscriptSegment {
    start: number;
    end: number;
    text: string;
    speaker: string;
}

export type MinutesMessage = { role: "system" | "user"; content: string };
export interface MinutesCallOpts {
    fast: boolean;
    maxTokens: number;
    temperature: number;
    timeoutMs: number;
}

/**
 * A transcript up to this long is minuted in ONE call, exactly as it always was. Longer than this it used to be CUT
 * here, which silently dropped the end of any meeting past ~22 minutes of English speech (the end is where the decisions
 * are); it is now read in parts of at most MINUTES_CHUNK_CAP characters and merged (see generateMeetingMinutes).
 */
export const MINUTES_SINGLE_CALL_CAP = 20_000;
/** One part of a long transcript: well inside the model's context together with its notes prompt and its answer. */
export const MINUTES_CHUNK_CAP = 16_000;
/** Safety stop for the merge rounds (each round at least halves the notes, so 8 rounds cover 256 parts). */
const MAX_REDUCE_ROUNDS = 8;
const GENIUS_TIMEOUT_MS = 180_000;

function ts(sec: number): string {
    return `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
}

function segmentHeader(s: TranscriptSegment): string {
    return `[${s.speaker} ${ts(s.start)}] `;
}

function segmentLine(s: TranscriptSegment): string {
    return `${segmentHeader(s)}${s.text}`;
}

/** Format diarized segments for the genius prompt (speaker + timestamp preserved). Capped: ONE call's worth. */
export function formatTranscriptForMinutes(segments: TranscriptSegment[]): string {
    return segments.map(segmentLine).join("\n").slice(0, MINUTES_SINGLE_CALL_CAP);
}

/**
 * The transcript cut into parts of at most MINUTES_CHUNK_CAP characters, always BETWEEN segments (a speaker's
 * turn is never split) — except a single turn longer than a part, which is cut into pieces that each keep their
 * speaker label. Together the parts hold every character of the transcript exactly once.
 */
export function planMinutesParts(segments: TranscriptSegment[]): string[] {
    const lines: string[] = [];
    for (const s of segments) {
        const line = segmentLine(s);
        if (line.length <= MINUTES_CHUNK_CAP) {
            lines.push(line);
            continue;
        }
        const header = segmentHeader(s);
        const room = MINUTES_CHUNK_CAP - header.length;
        for (let at = 0; at < s.text.length; at += room) lines.push(`${header}${s.text.slice(at, at + room)}`);
    }
    const parts: string[] = [];
    let cur: string[] = [];
    let len = 0;
    for (const line of lines) {
        const add = line.length + (cur.length ? 1 : 0);
        if (cur.length && len + add > MINUTES_CHUNK_CAP) {
            parts.push(cur.join("\n"));
            cur = [];
            len = 0;
        }
        len += line.length + (cur.length ? 1 : 0);
        cur.push(line);
    }
    if (cur.length) parts.push(cur.join("\n"));
    return parts;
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
    /**
     * The model call. Defaults to the Spark seam (when enabled for this namespace) and then the genius lane; tests
     * inject a fake so the multi-part flow can be exercised without a model.
     */
    complete?: (messages: MinutesMessage[], opts: MinutesCallOpts) => Promise<string>;
}): Promise<string> {
    const segmentsText = opts.segments.map(segmentLine).join("\n");
    const hasNotes = Boolean(opts.notes?.trim());
    if (!segmentsText.trim() && !hasNotes) throw new Error("empty transcript");

    const templateHint =
        opts.template && opts.template !== "standard"
            ? `\nUse the "${opts.template}" minutes template structure.`
            : "";

    const minutesOpts: MinutesCallOpts = {
        fast: false,
        maxTokens: 4096,
        temperature: 0.2,
        timeoutMs: GENIUS_TIMEOUT_MS,
    };

    const ask = async (msgs: MinutesMessage[]): Promise<string> => {
        if (opts.complete) return opts.complete(msgs, minutesOpts);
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
        return viaSeam?.ok ? viaSeam.text : await llmComplete(msgs, minutesOpts);
    };

    const notesBlock = hasNotes ? `[Meeting notes taken during the call]\n${opts.notes!.trim()}\n\n` : "";
    const review = (transcript: string, reason: string): string =>
        fallbackMinutes({ meetingTitle: opts.meetingTitle, transcript, locale: opts.locale, reason });

    /** The minutes themselves, written from `body` (the transcript, or the merged notes of a long one). */
    const writeMinutes = async (body: string, forReview: string): Promise<string> => {
        const msgs = buildMessages(
            MEETING_MINUTES_SIG,
            {
                meeting_title: opts.meetingTitle,
                output_language: localeLabel(opts.locale),
                transcript: body + templateHint,
            },
            opts.locale,
        );
        let raw = "";
        try {
            raw = await ask(msgs);
        } catch (err) {
            return review(forReview, err instanceof Error ? err.message : "model unavailable");
        }
        const md = raw.trim();
        return md || review(forReview, "empty model response");
    };

    // One call's worth: exactly the prompt it has always been.
    if (segmentsText.length <= MINUTES_SINGLE_CALL_CAP) {
        const transcript = `${notesBlock}${segmentsText ? (notesBlock ? "[Transcript]\n" : "") + segmentsText : ""}`;
        return writeMinutes(transcript, transcript);
    }

    // A long meeting: read it in parts, merge what each part held, write the minutes from ALL of it. Anything that
    // cannot be read makes a loud review draft (it names the part) — never minutes with a quiet hole in the middle.
    const parts = planMinutesParts(opts.segments);
    const n = parts.length;
    const common = { meeting_title: opts.meetingTitle, output_language: localeLabel(opts.locale) };
    const notesPass = async (inputs: Record<string, string>, label: string): Promise<string | { failed: string }> => {
        try {
            const text = (await ask(buildMessages(MEETING_MINUTES_NOTES_SIG, { ...common, ...inputs }, opts.locale))).trim();
            return text || { failed: `${label}: empty model response` };
        } catch (err) {
            return { failed: `${label}: ${err instanceof Error ? err.message : "model unavailable"}` };
        }
    };

    let level: Array<{ text: string; from: number; to: number }> = [];
    for (let i = 0; i < n; i += 1) {
        const r = await notesPass({ part: `${i + 1} of ${n}`, transcript: parts[i]! }, `part ${i + 1} of ${n}`);
        if (typeof r !== "string") return review(segmentsText, r.failed);
        level.push({ text: r, from: i + 1, to: i + 1 });
    }

    // The notes of all the parts must fit the final call with room for the meeting notes and the prompt. If they do
    // not, merge consecutive notes in groups (at least two at a time, so every round shrinks the list) and go again.
    const room = MINUTES_SINGLE_CALL_CAP - 3_000 - notesBlock.length;
    const size = (items: typeof level) => items.reduce((sum, it) => sum + it.text.length + 2, 0);
    for (let round = 1; size(level) > room && level.length > 1; round += 1) {
        if (round > MAX_REDUCE_ROUNDS) return review(segmentsText, "the meeting is too long to merge");
        const groups: Array<typeof level> = [];
        let cur: typeof level = [];
        for (const it of level) {
            if (cur.length >= 2 && size(cur) + it.text.length > MINUTES_CHUNK_CAP) {
                groups.push(cur);
                cur = [];
            }
            cur.push(it);
        }
        if (cur.length) groups.push(cur);
        const next: typeof level = [];
        for (const g of groups) {
            const from = g[0]!.from;
            const to = g[g.length - 1]!.to;
            if (g.length === 1) {
                next.push(g[0]!);
                continue;
            }
            const r = await notesPass(
                { merging: `the notes of parts ${from}–${to} of ${n}`, transcript: g.map((it) => it.text).join("\n\n---\n\n") },
                `merging parts ${from}–${to} of ${n}`,
            );
            if (typeof r !== "string") return review(segmentsText, r.failed);
            next.push({ text: r, from, to });
        }
        level = next;
    }

    // The notes already hold every action item and dated fact, from the start of the meeting to its end. Left to its
    // own judgement (and the 600-word limit) the writing pass favours the LAST parts — live, a 54,000-character meeting
    // lost an early "Sato sends the signed contract to legal by Monday" that the notes had — so say it plainly.
    const header =
        `[These are the ordered working notes of ${n} consecutive parts of the FULL meeting transcript — not the ` +
        `transcript itself. Every decision, action item and fact in them was stated in the meeting. This is a long ` +
        `meeting: the word limit is raised to ~900 words. Carry EVERY action item that names an owner or a due date ` +
        `into the Action Items table, and every decision into Decisions, whichever part of the meeting it came from — ` +
        `early parts count exactly as much as late ones. Drop only repeats and routine discussion.]`;
    return writeMinutes(`${notesBlock}${header}\n\n${level.map((it) => it.text).join("\n\n")}`, segmentsText);
}
