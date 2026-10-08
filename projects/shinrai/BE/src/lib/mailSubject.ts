/**
 * mailSubject.ts — subject normalisation shared by the IMAP threading and the email Brain index.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

/** "Re: Fwd: Quasar terms" -> "Quasar terms" (EN + JA reply/forward prefixes). */
export function stripReplyPrefix(subject: string): string {
    return subject.replace(/^((re|fwd|fw)\s*:\s*|返信\s*:\s*|転送\s*:\s*)+/i, "").trim();
}
