// Display rules for an AI reply draft (Core BE lib/google/replyDraft.ts).
//
// The draft is written from the email thread AND the Brain — files, synced mail and its attachments, meeting
// transcripts — and it leaves a visible placeholder wherever a fact nobody wrote down belongs. These helpers decide
// what the compose form must not let through and where each cited source opens.
//
// Kept pure and dependency-light so the unit tests can import it without React or Next.

import { emailThreadHref, emailThreadIdFromDocumentId, EMAIL_THREAD_DOC_PREFIX } from "./emailCitation.ts";

/**
 * The placeholders the drafter is told to write (【要確認：…】, 【氏名】, [TBD: …], [Your name] …). MUST match
 * PLACEHOLDER_RE in BE/src/lib/google/replyDraft.ts — a unit test compares the two sources. Plain 【】 headings
 * (【重要】, 【お見積り】) are ordinary Japanese emphasis, not gaps.
 */
export const DRAFT_PLACEHOLDER_SOURCE =
    "【(?:要確認|氏名|お名前|会社名|署名|部署|役職|担当者)[^】]{0,80}】|\\[(?:TBD|To be confirmed|Your name|Your title|Your company|Company)[^\\]]{0,80}\\]";

/** The placeholders still in `body`, in order, each once. A reply with any left is not ready to send. */
export function draftPlaceholders(body: string): string[] {
    return [...new Set(body.match(new RegExp(DRAFT_PLACEHOLDER_SOURCE, "gi")) ?? [])];
}

/**
 * The flagged promises (BE `unsupported_commitments`) that are still in the text. The user may have edited or deleted
 * one, and a note about a sentence that is gone is noise. Matches on the sentence's words, ignoring spacing.
 */
export function promisesStillIn(body: string, flagged: readonly string[] | undefined): string[] {
    const squash = (t: string) => t.replace(/\s+/g, "");
    const text = squash(body);
    return (flagged ?? []).filter((sentence) => text.includes(squash(sentence.replace(/…$/, ""))));
}

/**
 * Where a draft's cited source opens: synced mail → its thread in the Inbox; a meeting transcript → Meetings;
 * anything else (an upload, an email attachment, an audio file) → that file in Files.
 */
export function draftSourceHref(product: string, documentId: string): string {
    const threadId = emailThreadIdFromDocumentId(documentId);
    if (threadId) return emailThreadHref(product, threadId);
    // A hashed thread id cannot be turned back into a thread: the Inbox is the closest honest destination.
    if (documentId.startsWith(EMAIL_THREAD_DOC_PREFIX)) return `/${product}/email`;
    if (documentId.startsWith("transcript_")) return `/${product}/meetings`;
    return `/${product}/files?file=${encodeURIComponent(documentId)}`;
}
