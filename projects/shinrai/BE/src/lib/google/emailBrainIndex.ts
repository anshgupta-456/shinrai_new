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
import { index, brainBaseUrl, type IndexArgs } from "../gbrainClient.ts";
import type { Product } from "../product.ts";
import { openNs } from "../nsDb.ts";
import { stripReplyPrefix } from "../mailSubject.ts";
import { emailIngestEnabled } from "./emailAttachmentIngest.ts";

const EMAIL_INDEX_TIMEOUT_MS = 30_000;
const CHUNK_MAX_CHARS = 3000;
const MAX_CHUNKS_PER_THREAD = 40;
/** Threads indexed per catch-up run: a first connect, or a long outage, is worked off over several ticks. */
const CATCH_UP_BATCH = 25;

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

/** Build simple content chunks from a thread's messages (audio-lane style — no bbox), oldest first. */
function chunksFromMessages(messages: EmailIndexMessage[]): { index: number; content: string }[] {
    const chunks: { index: number; content: string }[] = [];
    let buf = "";
    const flush = () => {
        if (buf) chunks.push({ index: chunks.length, content: buf });
        buf = "";
    };
    for (const m of messages) {
        const text = (m.body_text || "").trim();
        if (!text) continue;
        const header = `From: ${m.from_addr || "unknown"}  Date: ${m.sent_at || "unknown"}`;
        let block = `${header}\n${text}`;
        if (buf.length + block.length > CHUNK_MAX_CHARS && buf) flush();
        // a single very long message still needs splitting on its own
        while (block.length > CHUNK_MAX_CHARS) {
            flush();
            chunks.push({ index: chunks.length, content: block.slice(0, CHUNK_MAX_CHARS) });
            block = block.slice(CHUNK_MAX_CHARS);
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
    const stamp = `[Email thread_id: ${threadId} | Subject: ${title}]`;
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

// Namespaces with a catch-up in flight. A request that arrives during a run is not dropped: it asks the run for
// another pass, because a sync writes threads one by one and each write asks — the first starts the run, and the
// threads written after it must not wait for the next tick.
const running = new Map<string, { again: boolean }>();

/**
 * Index the threads whose Brain entry is missing or behind their newest message: newest first, `batch` per pass,
 * each with every message the store holds, under its stable per-thread document id (a re-index REPLACES the
 * entry). Another pass runs only when a request arrived meanwhile, so a long backlog is worked off over ticks.
 * Stops at the first refusal — the Brain (or its embedder) is down and the next tick retries; nothing is marked
 * indexed that was not. A thread with no text is marked as it is (there is nothing to index), so it never holds a
 * batch slot again. One run per namespace at a time. Never throws: it runs off the sync path.
 */
export async function catchUpEmailBrainIndex(
    tenant: string,
    product: Product,
    opts: { batch?: number } = {},
): Promise<{ indexed: number; brain_down: boolean }> {
    const result = { indexed: 0, brain_down: false };
    if (!emailIngestEnabled(product)) return result; // Corporate only + SHINRAI_EMAIL_INGEST=0 kill switch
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
        while (run.again && !result.brain_down) {
            run.again = false;
            for (const t of h.listThreadsPendingBrainIndex(opts.batch ?? CATCH_UP_BATCH)) {
                const messages = h.listThreadMessages(t.thread_id).map((m) => ({
                    message_id: m.message_id,
                    from_addr: m.from_addr,
                    sent_at: m.sent_at,
                    body_text: m.body_text,
                }));
                const args = buildEmailIndexArgs(t.thread_id, stripReplyPrefix(t.subject) || t.subject, messages);
                if (args !== null) {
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
