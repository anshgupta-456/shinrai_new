// What a citation to a TRANSCRIPT shows, instead of "Page 1" and a preview that cannot load.
//
// The Core BE indexes two kinds of transcript into the Brain (BE/src/lib/transcriptBrainIndex.ts):
//   - a meeting recording's transcript, under its own row id `transcript_<hex>` — there is no file to preview, the
//     meeting is the original;
//   - an audio file uploaded to Files, under the audio file's own id — the recording is the original.
// Every chunk is a run of lines `[Speaker m:ss] words`, so the cited excerpt itself says who spoke and when.
//
// Kept pure so the unit tests can import it without React or Next.

import { EMAIL_THREAD_DOC_PREFIX } from "./emailCitation.ts";

export type TranscriptCitationKind = "meeting" | "audio";

/** Must match the transcript row ids the BE writes (routes/meetings.ts: `transcript_<hex>`). */
export const MEETING_TRANSCRIPT_DOC_PREFIX = "transcript_";

const AUDIO_TITLE = /\.(m4a|mp3|wav|webm|ogg|oga|opus|flac|aac|qta|mov|mp4|3gp|amr|wma)$/i;

/** Which kind of transcript a citation points at, or null when it cites a document. */
export function transcriptCitationKind(documentId: string, title: string): TranscriptCitationKind | null {
    if (documentId.startsWith(MEETING_TRANSCRIPT_DOC_PREFIX)) return "meeting";
    if (AUDIO_TITLE.test(title.trim())) return "audio";
    return null;
}

/** The audio file's extension, for the player (".m4a"), or null. */
export function audioExtOf(title: string): string | null {
    const m = AUDIO_TITLE.exec(title.trim());
    return m ? `.${m[1]!.toLowerCase()}` : null;
}

/** The first `[Speaker m:ss]` (or `h:mm:ss`) line of an excerpt: who spoke, and when, in seconds. */
export function transcriptQuoteStart(quote: string): { speaker: string; seconds: number; clock: string } | null {
    const m = /\[([^\]\n]+?)\s+(\d{1,4}):(\d{2})(?::(\d{2}))?\]/.exec(quote);
    if (!m) return null;
    const [a, b, c] = [Number(m[2]), Number(m[3]), m[4] === undefined ? null : Number(m[4])];
    const seconds = c === null ? a * 60 + b : a * 3600 + b * 60 + c;
    return { speaker: m[1]!.trim(), seconds, clock: c === null ? `${m[2]}:${m[3]}` : `${m[2]}:${m[3]}:${m[4]}` };
}

/**
 * Where in its source a citation sits, for every citation chip and panel: "Page 2–3" for a document, and for a
 * transcript "Transcript · 0:04 · Aiko Sato" (a transcript has no pages; the BE stamps every chunk page 1).
 */
export function citationWhereLabel(
    c: { document_id: string; title?: string; quote?: string; page_start: number; page_end: number },
    words: { page: string; transcript: string; email: string },
): string {
    // Synced mail is one message thread, not pages.
    if (c.document_id.startsWith(EMAIL_THREAD_DOC_PREFIX)) return words.email;
    if (transcriptCitationKind(c.document_id, c.title ?? "") !== null) {
        const spoken = transcriptQuoteStart(c.quote ?? "");
        return [words.transcript, spoken?.clock, spoken?.speaker].filter(Boolean).join(" · ");
    }
    return `${words.page} ${c.page_start}${c.page_end !== c.page_start ? `–${c.page_end}` : ""}`;
}
