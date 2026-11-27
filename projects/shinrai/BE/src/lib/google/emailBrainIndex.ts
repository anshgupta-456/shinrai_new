/**
 * emailBrainIndex.ts — index synced email content into GBrain automatically, so
 * the Assistant can retrieve and cite from mail the same way it already does
 * uploaded files. Fail-soft throughout: a Brain outage must never break mail
 * sync (same contract as gbrainClient.index() itself — see its isLocalFirst()
 * no-op and try/catch).
 *
 * ONE Brain document per thread, replaced on every re-index (GBrain's replace_document drops the old
 * rows and lands the new set). So every index carries EVERY message of the thread, not just the new one:
 * indexing a single reply under the thread's id would erase the message it replies to.
 *
 * DURABLE: GBrain refuses to index while its embedder is unreachable (503, nothing stored) and the model
 * tunnel drops often, so a one-shot index at sync time loses whatever arrives during an outage. The store
 * records which version of each thread the Brain holds (email_brain_index); catchUpEmailBrainIndex()
 * indexes every thread whose entry is missing or behind. Both sync paths call it after a sync and the
 * poller calls it every tick, so an outage, the kill switch or a mailbox connected before this existed
 * all heal by themselves.
 *
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { createHash } from "node:crypto";
import { index, brainBaseUrl, deleteDocument, deleteDocumentConfirmed, type IndexArgs } from "../gbrainClient.ts";
import type { Product } from "../product.ts";
import { openNs } from "../nsDb.ts";
import { openMirrorStore } from "../localFirst/index.ts";
import { stripReplyPrefix } from "../mailSubject.ts";
import { attachmentFileId, emailIngestEnabled } from "./emailAttachmentIngest.ts";
import { mailboxAddress } from "./mailbox.ts";
import { bareAddress, sameAddress } from "./triage.ts";
import { htmlToPlainText } from "../htmlText.ts";

const EMAIL_INDEX_TIMEOUT_MS = 30_000;
const CHUNK_MAX_CHARS = 3000;
const MAX_CHUNKS_PER_THREAD = 40;
/**
 * Threads per catch-up pass, and passes per run. A pass that took a full batch is followed by another at once, so a backlog
 * (a first connect, a long outage, a re-index of every thread) is worked off at the Brain's own speed — about 100 threads a
 * minute on the box — instead of one batch per ~3-minute poller tick: a 1,532-thread re-index took ~3 h at 25 a tick
 * (2026-11-26). The poller does not wait for it (sync.ts catchUpBrain), so mail keeps arriving meanwhile; Assistant searches
 * share the embedder with it until it is done. A run stops at the first refusal, and after the cap the next tick goes on.
 */
const CATCH_UP_BATCH = 100;
const CATCH_UP_MAX_PASSES = 50;
/**
 * Factory's backlog goes one batch a run: 100 threads every ~3-minute tick (4,772 threads ≈ 2.5 h), not all at once. Its
 * mailbox is the same Gmail account Corporate's index already holds (2026-11-27), and a full-speed backlog would hold the
 * box's one embedder for about half an hour, under every Corporate search. New mail is indexed first (newest first).
 */
const FACTORY_CATCH_UP_MAX_PASSES = 1;

/**
 * Brain document ids for synced mail are `email-thread-<thread_id>`. The frontend turns a citation back into an
 * Inbox link by stripping this prefix (frontend/src/lib/emailCitation.ts, and a test pins the two together).
 */
export const EMAIL_THREAD_DOC_PREFIX = "email-thread-";

// shinrai_gbrain/guards.py require_doc_id refuses an id over 256 code points or holding a C0/C1 control
// character. Stay well inside the limit: it is the hard edge, and a refused id means the thread is never indexed.
const DOC_ID_MAX_CODEPOINTS = 200;
const HAS_CONTROL_CHAR = /[\u0000-\u001f\u007f-\u009f]/;

/**
 * The Brain document id for a thread. Gmail ids (short hex) and ordinary IMAP ids pass through unchanged, so a
 * citation can still be turned back into an Inbox link. An id the Brain would REFUSE — over its length limit
 * (IMAP thread ids are derived from the subject) or holding a control character — becomes a stable hashed id
 * instead. The alternative was a thread that silently never reached the Brain.
 */
export function emailThreadDocumentId(threadId: string): string {
    const plain = `${EMAIL_THREAD_DOC_PREFIX}${threadId}`;
    if (Array.from(plain).length <= DOC_ID_MAX_CODEPOINTS && !HAS_CONTROL_CHAR.test(plain)) return plain;
    return `${EMAIL_THREAD_DOC_PREFIX}h-${createHash("sha1").update(threadId).digest("hex")}`;
}

export interface EmailIndexMessage {
    message_id: string;
    from_addr: string;
    sent_at: string;
    body_text: string;
}

// A body line that reads like the header, the separator or the stamp written here would let a sender forge another
// message in the thread: "From: ceo@acme.co.jp" inside an email must not read as the CEO writing. Invisible format
// characters (a zero-width space) in front of it hide nothing from the model, so they count as leading space. Decided on
// the line's NFKC form: the full-width "Ｆｒｏｍ：", "－－－" and "［Ｅｍａｉｌ" common in Japanese mail read the same to it.
const FORGEABLE_LINE = /^[\s\p{Cf}]*(?:from:|---|\[email\b)/iu;
// Every character that starts a new line for the model, or for a regex's ^ (CR, U+2028, U+2029): split on "\n" alone, a
// body "Noted.<CR>From: ceo@acme.co.jp" was one line that did not start with "From:", and still forged a header.
const LINE_BREAK = /\r\n?|[\p{Zl}\p{Zp}\u0085\v\f]/gu;

/** `text` with every kind of line break (CR, CRLF, U+2028, U+2029, NEL, VT, FF) written as "\n". */
export function normaliseLineBreaks(text: string): string {
    return text.replace(LINE_BREAK, "\n");
}

/** The body with every line that could pass for a header, separator or stamp quoted ("> "). */
function neutralised(text: string): string {
    return normaliseLineBreaks(text)
        .split("\n")
        .map((line) => (FORGEABLE_LINE.test(line.normalize("NFKC")) ? `> ${line}` : line))
        .join("\n");
}

/** A "plain text" body that is really an HTML page: some mailers (Reddit's digests, for one) put their HTML in the text part. */
const HTML_DOCUMENT_START = /^\s*<(?:!doctype\s+html|html|head|body|table|div|meta|style)\b/i;

/**
 * The body as text. A text part that is really HTML went into the Brain tag for tag (`<!DOCTYPE html PUBLIC …`), so its
 * excerpts — what the Assistant reads and the Brain page shows — were markup, and its words were buried under it.
 */
function readableBody(body: string): string {
    return HTML_DOCUMENT_START.test(body) ? htmlToPlainText(body) : body;
}

/** Build simple content chunks from a thread's messages (audio-lane style — no bbox), oldest first. */
function chunksFromMessages(messages: EmailIndexMessage[]): { index: number; content: string }[] {
    const chunks: { index: number; content: string }[] = [];
    let buf = "";
    const flush = () => {
        if (buf) chunks.push({ index: chunks.length, content: buf });
        buf = "";
    };
    for (const m of messages) {
        const text = neutralised(readableBody(m.body_text || "").trim());
        if (!text) continue;
        // The bare address only: the display name is the sender's to choose, and can name someone else.
        const from = bareAddress(m.from_addr || "").replace(/[\s\p{Cc}]+/gu, "").slice(0, 200) || "unknown";
        const header = `From: ${from}  Date: ${(m.sent_at || "unknown").slice(0, 64)}`;
        let block = `${header}\n${text}`;
        if (buf.length + block.length > CHUNK_MAX_CHARS && buf) flush();
        // a single very long message still needs splitting on its own
        while (block.length > CHUNK_MAX_CHARS) {
            flush();
            chunks.push({ index: chunks.length, content: block.slice(0, CHUNK_MAX_CHARS) });
            // The rest starts again under the message's header, so every excerpt still says who wrote it. The cut can
            // land anywhere — just before a "From:" in mid-line, or just after the "> " that quoted one — so the line
            // it opens is checked again like any other.
            block = `From: ${from} (continued)  Date: ${(m.sent_at || "unknown").slice(0, 64)}\n${neutralised(block.slice(CHUNK_MAX_CHARS))}`;
        }
        buf += (buf ? "\n\n---\n\n" : "") + block;
    }
    flush();
    // A thread longer than the cap loses its OLD end: what people ask about is the latest state of the thread.
    const kept = chunks.length > MAX_CHUNKS_PER_THREAD ? chunks.slice(-MAX_CHUNKS_PER_THREAD) : chunks;
    return kept.map((c, i) => ({ index: i, content: c.content }));
}

/**
 * The Brain write for one thread, or null when there is nothing to index. Pure: no gate, no network — so the
 * stamp, the id and the cap can be tested directly.
 *
 * Every chunk carries the thread id + subject: the Assistant's reply tool (email_send_reply_draft) needs
 * `thread_id`, which otherwise lives only in the document id the model never sees — without it a reply cannot
 * be drafted.
 */
export function buildEmailIndexArgs(
    threadId: string,
    subject: string,
    messages: EmailIndexMessage[],
): IndexArgs | null {
    const title = subject && subject.trim() ? subject.trim() : "(no subject)";
    // One line: a subject (or an IMAP thread id, which is made from the subject) holding a line break would otherwise
    // start a forged header line of its own. U+2028/U+2029 are line breaks too; NEL (U+0085) is not whitespace to \s.
    const stamp =
        `[Email thread_id: ${threadId.replace(/[\u0000-\u001f\u007f-\u009f\p{Zl}\p{Zp}]+/gu, " ")} | ` +
        `Subject: ${title.replace(/[\s\u0085]+/g, " ")}]`;
    const chunks = chunksFromMessages(messages).map((c) => ({
        index: c.index,
        content: `${stamp}\n${c.content}`,
    }));
    if (chunks.length === 0) return null;
    return {
        document_id: emailThreadDocumentId(threadId),
        title,
        source_kind: "email",
        chunks,
    };
}

// At the start of the content or after a real "\n" only, never the m flag's other line starts (CR, U+2028, U+2029): a
// document indexed before every line break was written as "\n" still holds them unquoted, and one of them followed by a
// "From: ceo@…  Date: " in a body read as a sender of its own.
const HEADER_LINE = /(?:^|\n)From: (\S{1,200}?)(?: \(continued\))?  Date: /g;

/**
 * The senders an indexed email excerpt names, in order, each once: read from the header lines written above. Only
 * those can start a line with "From: " — a body line that did is quoted, and a long message resumes under its own
 * header — so what this returns is what the mail system recorded, never what a body claims.
 */
export function emailExcerptSenders(content: string): string[] {
    const out: string[] = [];
    for (const m of content.matchAll(HEADER_LINE)) {
        const addr = m[1]!;
        if (addr !== "unknown" && !out.includes(addr)) out.push(addr);
    }
    return out;
}

type SpamReadHandle = { getEmailAiCache(messageId: string): { is_spam: number } | null };

/** True when the newest message from the other side of the thread (not the owner's) was judged spam by triage. */
export function newestInboundIsSpam(
    h: SpamReadHandle,
    messages: ReadonlyArray<{ message_id: string; from_addr: string }>,
    myAddress: string,
): boolean {
    const inbound = [...messages].reverse().find((m) => !(myAddress !== "" && sameAddress(m.from_addr, myAddress)));
    return inbound !== undefined && h.getEmailAiCache(inbound.message_id)?.is_spam === 1;
}

function attachmentOfMessage(f: { file_id: string; name: string; size_bytes: number; meta: string }, messageId: string): boolean {
    if (f.file_id === attachmentFileId(messageId, f.name, f.size_bytes)) return true;
    try {
        const meta = JSON.parse(f.meta || "{}") as { origin?: unknown; origin_message?: unknown };
        return meta.origin === "email_attachment" && meta.origin_message === messageId;
    } catch {
        return false;
    }
}

/** What spam brought into the Brain: its thread's entry, and the attachments of each message judged spam. */
function spamDocumentIds(
    tenant: string,
    product: Product,
    threadId: string,
    spamMessageIds: readonly string[],
): string[] {
    const ids = [emailThreadDocumentId(threadId)];
    // An attachment row names the message it came with (routes/ingest.ts `origin_message`); an older row is matched by
    // its file id, which is made from its message, name and size (attachmentFileId).
    for (const f of openMirrorStore(tenant, product).listFiles()) {
        if (spamMessageIds.some((id) => attachmentOfMessage(f, id))) ids.push(f.file_id);
    }
    return ids;
}

/**
 * Take documents out of the Brain and say whether it confirmed every one (gbrainClient.deleteDocumentConfirmed).
 * gbrainClient.deleteDocument fires and forgets, which suits a file the user deletes: spam must not be marked handled on
 * a delete that never arrived, and the Brain is often away when triage judges a message.
 */
async function deletedFromBrain(tenant: string, product: Product, documentIds: readonly string[]): Promise<boolean> {
    for (const documentId of documentIds) {
        if (!(await deleteDocumentConfirmed(tenant, product, documentId))) return false;
    }
    return true;
}

/** When a delete the Brain did not confirm is tried again by the sync poller (google/sync.ts retryBrainForgets). */
const FORGET_RETRY_MS = 60_000;

// A mark no message date can equal (listThreadsPendingBrainIndex compares for equality): the thread is pending again.
const MARK_PENDING = "pending";

/**
 * Take a message triage has just judged spam back out of the Brain: its thread's entry and the attachments it brought.
 * Mail is indexed as it syncs and triage reads it afterwards, so spam is usually in the Brain by the time it is
 * recognised. The thread is indexed again, whole, once a message that is not spam arrives (catchUpEmailBrainIndex).
 * The deletes here fire and forget, so the thread is also made pending again: the catch-up deletes once more, and marks
 * it handled only when the Brain confirms. Never throws.
 */
export function dropSpamFromBrain(
    tenant: string,
    product: Product,
    threadId: string,
    message: { message_id: string; from_addr: string },
): void {
    try {
        if (!emailIngestEnabled(product) || brainBaseUrl(product) === null) return;
        const h = openNs(tenant, product);
        const me = mailboxAddress(h);
        if (me !== "" && sameAddress(message.from_addr, me)) return; // the owner's own mail is never the spam
        for (const id of spamDocumentIds(tenant, product, threadId, [message.message_id])) {
            deleteDocument(tenant, product, id);
        }
        h.markThreadBrainIndexed(threadId, MARK_PENDING);
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] could not take spam out of the Brain for ${tenant}/${product}:`, err);
    }
}

// Namespaces with a catch-up in flight. A request that arrives during a run is not dropped: it asks the run for
// another pass, because a sync writes threads one by one and each write asks — the first starts the run, and the
// threads written after it must not wait for the next tick.
const running = new Map<string, { again: boolean }>();

/**
 * Index the threads whose Brain entry is missing or behind their newest message: newest first, `batch` per pass,
 * each with every message the store holds, under its stable per-thread document id (a re-index REPLACES the
 * entry). Another pass runs when a request arrived meanwhile or the pass took a full batch (a backlog), up to
 * CATCH_UP_MAX_PASSES; what is left then is the next tick's.
 * Stops at the first refusal — the Brain (or its embedder) is down and the next tick retries; nothing is marked
 * indexed that was not. A thread with no text is marked as it is (there is nothing to index), so it never holds a
 * batch slot again. A thread the store forgot, rewrote or saw judged spam while its index was in flight is not marked
 * with the version read before it: its delete may have reached the Brain first, so it is deleted again, and a rewrite
 * is indexed again. One run per namespace at a time. Never throws: it runs off the sync path.
 */
export async function catchUpEmailBrainIndex(
    tenant: string,
    product: Product,
    opts: { batch?: number; maxPasses?: number } = {},
): Promise<{ indexed: number; brain_down: boolean }> {
    const result = { indexed: 0, brain_down: false };
    if (!emailIngestEnabled(product)) return result; // Corporate and Factory + SHINRAI_EMAIL_INGEST=0 kill switch
    if (brainBaseUrl(product) === null) return result; // grounding off — skip the wasted work
    const key = `${tenant}\u0000${product}`;
    const inFlight = running.get(key);
    if (inFlight) {
        inFlight.again = true;
        return result;
    }
    const run = { again: true };
    running.set(key, run);
    try {
        const h = openNs(tenant, product);
        const me = mailboxAddress(h);
        const ownerWrote = (m: { from_addr: string }) => me !== "" && sameAddress(m.from_addr, me);
        const ids = (ms: { message_id: string }[]) => ms.map((m) => m.message_id).join("\u0000");
        const batch = opts.batch ?? CATCH_UP_BATCH;
        const maxPasses = opts.maxPasses ?? (product === "factory" ? FACTORY_CATCH_UP_MAX_PASSES : CATCH_UP_MAX_PASSES);
        let passes = 0;
        while (run.again && !result.brain_down && passes < maxPasses) {
            run.again = false;
            passes += 1;
            const pending = h.listThreadsPendingBrainIndex(batch);
            // A full batch means a backlog: the run keeps going now instead of one batch per tick (see CATCH_UP_BATCH).
            if (pending.length === batch) run.again = true;
            for (const t of pending) {
                const rows = h.listThreadMessages(t.thread_id);
                // Spam is nobody's knowledge: a thread whose newest message from the other side is spam stays out of
                // the Brain (and leaves it, if an earlier version was indexed), with the attachments its spam brought.
                // Marked only once the Brain confirms: an unconfirmed delete is retried on the next run.
                if (newestInboundIsSpam(h, rows, me)) {
                    const spam = rows
                        .filter((m) => !ownerWrote(m) && h.getEmailAiCache(m.message_id)?.is_spam === 1)
                        .map((m) => m.message_id);
                    const brought = spamDocumentIds(tenant, product, t.thread_id, spam);
                    if (!(await deletedFromBrain(tenant, product, brought))) {
                        result.brain_down = true;
                        break;
                    }
                    h.markThreadBrainIndexed(t.thread_id, t.last_message_at);
                    continue;
                }
                const messages = rows.map((m) => ({
                    message_id: m.message_id,
                    from_addr: m.from_addr,
                    sent_at: m.sent_at,
                    body_text: m.body_text,
                }));
                const args = buildEmailIndexArgs(t.thread_id, stripReplyPrefix(t.subject) || t.subject, messages);
                if (args === null) {
                    // Nothing to index, and nothing of an earlier version (a message with text that left) stays: marked
                    // only once the Brain confirms the delete, like a refused index otherwise.
                    if (!(await deleteDocumentConfirmed(tenant, product, emailThreadDocumentId(t.thread_id)))) {
                        result.brain_down = true;
                        break;
                    }
                } else {
                    const done = await index(tenant, product, args, {
                        warnTag: "ingest-email",
                        keptNoun: "thread kept",
                        timeoutMs: EMAIL_INDEX_TIMEOUT_MS,
                    });
                    if (done === null) {
                        result.brain_down = true;
                        break;
                    }
                    result.indexed += 1;
                    // The store may have moved on while the Brain was writing. Archived, trashed or judged spam
                    // meanwhile: that delete may have arrived before this index, so delete again, and a thread with no
                    // row gets no mark (it would count as indexed if it came back). Rewritten: pending, indexed again.
                    if (h.getInboxThread(t.thread_id) === null) {
                        // No row: nothing here would ever try again, and the forget's own tombstone may already be
                        // cleared. A delete the Brain does not confirm leaves one for the sync poller to retry.
                        const docId = emailThreadDocumentId(t.thread_id);
                        if (!(await deleteDocumentConfirmed(tenant, product, docId))) {
                            h.queueBrainForget(t.thread_id, docId, new Date(Date.now() + FORGET_RETRY_MS).toISOString());
                        }
                        continue;
                    }
                    const now = h.listThreadMessages(t.thread_id);
                    if (newestInboundIsSpam(h, now, me)) {
                        deleteDocument(tenant, product, emailThreadDocumentId(t.thread_id));
                        continue;
                    }
                    if (ids(now) !== ids(rows)) continue;
                }
                h.markThreadBrainIndexed(t.thread_id, t.last_message_at);
            }
        }
    } catch (err) {
        // eslint-disable-next-line no-console
        console.warn(`[ingest-email] brain catch-up failed for ${tenant}/${product}:`, err);
    } finally {
        running.delete(key);
    }
    return result;
}
