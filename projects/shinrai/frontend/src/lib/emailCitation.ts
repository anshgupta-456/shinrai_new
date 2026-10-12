// Where a citation to synced mail should lead.
//
// The Core BE indexes each synced thread into the Brain under the document id
// `email-thread-<thread_id>` (BE/src/lib/google/emailBrainIndex.ts). Unlike an uploaded file there
// is nothing to preview, so the "original" of such a citation is the thread itself, in the Inbox.
//
// Kept pure and dependency-free so the unit tests can import it without React or Next.

/** Must match the document id prefix written by the BE (a unit test pins the two together). */
export const EMAIL_THREAD_DOC_PREFIX = "email-thread-";

// A thread whose own id the Brain would refuse (over its length limit, or holding a control character) is indexed
// under `email-thread-h-<sha1 of the id>` (BE emailThreadDocumentId). The thread id cannot be recovered from a hash.
const HASHED_THREAD_ID = /^h-[0-9a-f]{40}$/;

/**
 * The Inbox thread id behind a citation's document id, or null when the document is not synced mail — or is
 * synced mail whose thread id cannot be recovered (hashed), where a link would only lead nowhere.
 */
export function emailThreadIdFromDocumentId(documentId: string): string | null {
    if (!documentId.startsWith(EMAIL_THREAD_DOC_PREFIX)) return null;
    const threadId = documentId.slice(EMAIL_THREAD_DOC_PREFIX.length);
    if (threadId.length === 0 || HASHED_THREAD_ID.test(threadId)) return null;
    return threadId;
}

/**
 * The BE stamps every indexed chunk of a mail thread `[Email thread_id: … | Subject: …]` so the Assistant can draft a
 * reply (BE emailBrainIndex.ts buildEmailIndexArgs). It is for the model: a person reading the cited excerpt must not
 * see it. Removes that leading stamp, and only that.
 */
export function stripEmailStamp(quote: string): string {
    return quote.replace(/^\s*\[Email thread_id: [^\n]*?\]\s*(?=\n|From:|$)/, "").replace(/^\s*\n+/, "");
}

/** The Inbox URL with that thread preselected. Thread ids can hold colons and spaces (IMAP subject ids). */
export function emailThreadHref(product: string, threadId: string): string {
    return `/${product}/email?thread=${encodeURIComponent(threadId)}`;
}
