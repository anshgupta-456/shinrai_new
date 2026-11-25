/**
 * imapClient.ts — IMAP read/sync for the on-prem mail path (imapflow + mailparser).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The IMAP twin of google/sync.ts syncInboxOnce. It reads a namespace's own
 * IMAP mailbox and lands threads/messages into the SAME ns-gated inbox tables
 * the Gmail sync writes — so the inbox UI, triage cache, and read tools are
 * provider-agnostic downstream.
 *
 * On-prem + fail-closed:
 *   - credentials decrypted from the AES-256-GCM vault per ns (never the agent's).
 *   - bodies are stored verbatim; they are third-party bytes and are UNTRUSTED-
 *     fenced at the read-tool layer (same as Gmail bodies), never trusted here.
 *   - delta via the highest-seen UID cursor (UIDVALIDITY-guarded → full resync on
 *     mailbox reset). Bounded fetch per tick (quota/latency safety).
 */
import { createHash } from "node:crypto";
import { ImapFlow } from "imapflow";
import { simpleParser } from "mailparser";
import { signalsFromHeaders } from "../google/mailSignals.ts";
import type { Product } from "../product.ts";
import type { ImapAccountConfig } from "./imapConfig.ts";
import { htmlToPlainText } from "../htmlText.ts";
import { stripReplyPrefix } from "../mailSubject.ts";
import { catchUpEmailBrainIndex } from "../google/emailBrainIndex.ts";
import { ingestImapAttachments } from "../google/emailAttachmentIngest.ts";
import type { ImapAccountRow, InboxMessageRow, ShinraiHandle } from "../../types/shinraiDb.d.ts";
import { getDb } from "../../db/shinraiDb.ts";
import { openNs } from "../nsDb.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import { decryptSecret } from "../google/tokenStore.ts";
import { assertMailHostAllowed } from "./mailHostGuard.ts";

/** Newest messages fetched per sync tick (bounds latency + memory). */
const MAX_FETCH = 40;

function log(msg: string): void {
    // eslint-disable-next-line no-console
    console.log(`[imap] ${msg}`);
}

/** The options every IMAP connection is made with. Pure, so the TLS rule below can be pinned by a unit test. */
export function imapClientOptions(opts: { host: string; port: number; secure: boolean; user: string; pass: string }) {
    return {
        host: opts.host,
        port: opts.port,
        secure: opts.secure,
        auth: { user: opts.user, pass: opts.pass },
        logger: false as const,
        // STARTTLS upgrade is REQUIRED when not implicit-TLS (never plaintext auth). The option that does this in
        // imapflow is `doSTARTTLS: true`; this used to say `requireTLS: true`, which is nodemailer's name for it and
        // which imapflow silently ignores — a server that did not offer STARTTLS (or a man in the middle that
        // stripped the offer) was then sent the login in the clear. Proven on the wire by
        // tests/email-imap-wire.verify.mjs. (Setting it together with `secure: true` is invalid, hence the branch.)
        ...(opts.secure ? {} : { doSTARTTLS: true }),
    };
}

function clientFor(opts: { host: string; port: number; secure: boolean; user: string; pass: string }): ImapFlow {
    return new ImapFlow(imapClientOptions(opts));
}

/**
 * testImapConnection — validate IMAP creds by connecting + opening INBOX.
 * Throws on any failure (the connect route surfaces a clean error). Used BEFORE
 * the account is stored, so we never persist creds that don't work.
 */
export async function testImapConnection(config: ImapAccountConfig): Promise<void> {
    const client = clientFor({
        host: config.imapHost,
        port: config.imapPort,
        secure: config.imapSecure === 1,
        user: config.username,
        pass: config.password,
    });
    try {
        await client.connect();
        const lock = await client.getMailboxLock("INBOX");
        lock.release();
    } finally {
        await client.logout().catch(() => undefined);
    }
}

function addrList(list: { address?: string }[] | undefined): string[] {
    return (list || []).map((a) => a.address || "").filter(Boolean);
}

/** A From line as written, on one line and bounded: what the inbox list shows when it names no single sender. */
function oneLineFrom(text: string): string {
    return text.replace(/[\s\p{Cc}]+/gu, " ").trim().slice(0, 300);
}

export { stripReplyPrefix };

/** Message-IDs one message may name: more than any real chain, and a bound on the lookups one message can cause. */
const MAX_REFERENCES = 30;

/**
 * Pure: the Message-IDs a message answers, nearest first — In-Reply-To, then References from the newest end — without its own
 * id. Threading follows these and nothing else: a subject line is the sender's to write, so "Re: <subject>" from a stranger used
 * to land inside an internal thread (its Brain entry, its reply drafts).
 */
export function referencedMessageIds(parsed: { messageId?: string; inReplyTo?: string; references?: string | string[] }): string[] {
    // mailparser hands In-Reply-To back as one string, which may name more than one id.
    const inReplyTo = String(parsed.inReplyTo ?? "").split(/\s+/);
    const references = [parsed.references ?? []].flat().flatMap((r) => String(r).split(/\s+/)).reverse();
    const out: string[] = [];
    for (const raw of [...inReplyTo, ...references]) {
        const id = raw.trim();
        if (id !== "" && id !== parsed.messageId && !out.includes(id)) out.push(id);
        if (out.length >= MAX_REFERENCES) break;
    }
    return out;
}

/**
 * The message the store holds under `id`, or null — read through the store's declared by-id read. The local-first catalog had
 * none, and a lookup that answered "not held" for it let a second mail under a stored one's Message-ID rewrite it, and no reply
 * find its parent. A store that still cannot read by id answers undefined, which the sync takes as held (fail-closed): the
 * message is stored under a key of its own, and joins no thread.
 */
function storedMessage(h: Pick<ShinraiHandle, "getInboxMessage">, id: string): InboxMessageRow | null | undefined {
    return typeof h.getInboxMessage === "function" ? h.getInboxMessage(id) : undefined;
}

/**
 * Whether the store still keeps something about a message once stored under `id` and since forgotten (an archive or a trash in
 * SHINRAI deletes its rows, not these): the record that its thread was forgotten (sync.ts forgetInboxThread), its cached triage,
 * the model's opinion, a reply draft — all keyed by message id. A new mail under that id would take them over (a "not spam,
 * urgent" verdict that skips triage and lets the Brain index it, a draft written for someone else), and with the id itself the
 * thread key a conversation's first message gives (`imap-msg:<id>`) and the place of the parent later replies join. So the id is
 * still held. Triage, opinions and drafts exist only for a thread's newest message; the record covers every message, the root
 * of a thread included. Reply drafts are kept in the Core store in either mode (replyDraft.ts).
 */
function leftTraces(
    h: Pick<ShinraiHandle, "isForgottenMessage" | "getEmailAiCache" | "getEmailOpinions">,
    drafts: Pick<ShinraiHandle, "getEmailReplyDraft">,
    id: string,
): boolean {
    return (
        h.isForgottenMessage(id) ||
        h.getEmailAiCache(id) !== null ||
        h.getEmailOpinions([id]).size > 0 ||
        drafts.getEmailReplyDraft(id) !== null
    );
}

/** Pure: `stored` is this very message again (a reset mailbox hands everything back; one mail can be delivered twice). */
export function isSameMessage(
    stored: Pick<InboxMessageRow, "from_addr" | "sent_at" | "body_text">,
    m: { from_addr: string; sent_at: string; body_text: string },
): boolean {
    return stored.from_addr === m.from_addr && stored.sent_at === m.sent_at && stored.body_text === m.body_text;
}

/**
 * Pure: the key for a message whose Message-ID the store already holds for ANOTHER message. Made from its content, not its UID, so
 * the same message fetched again after a mailbox reset finds its row instead of becoming a copy.
 */
export function collisionKey(parts: readonly string[]): string {
    return `imap-dup:${createHash("sha256").update(parts.join("\u0000")).digest("hex").slice(0, 32)}`;
}

/**
 * syncImapInboxOnce — one IMAP read cycle for a namespace. Opens the ns handle,
 * decrypts the vault password, fetches the newest messages since the last-seen
 * UID, and upserts threads + messages. Returns the count synced.
 */
export async function syncImapInboxOnce(
    tenantId: string,
    product: Product,
): Promise<{ mode: "bootstrap" | "delta"; messages_synced: number }> {
    const vault = openCredentialStore(tenantId, product);
    const h = openMirrorStore(tenantId, product);
    const drafts = openNs(tenantId, product);
    const account: ImapAccountRow | null = vault.getImapAccount();
    if (!account) return { mode: "bootstrap", messages_synced: 0 };

    const state = (() => {
        try {
            return JSON.parse(account.sync_state || "{}") as {
                uid_validity?: number;
                last_uid?: number;
            };
        } catch {
            return {};
        }
    })();

    const client = clientFor({
        host: account.imap_host,
        port: account.imap_port,
        secure: account.imap_secure === 1,
        user: account.username,
        pass: decryptSecret(account.encrypted_password),
    });

    let synced = 0;
    let mode: "bootstrap" | "delta" = "bootstrap";
    let maxUid = 0;

    // Checked again on every sync, not only at connect: a name that re-points to loopback or link-local later (DNS
    // rebinding) must not turn the sync loop into a way to reach this machine's own ports.
    await assertMailHostAllowed(account.imap_host, "imapHost");
    await client.connect();
    try {
        const mailbox = await client.mailboxOpen("INBOX");
        const uidValidity = Number(mailbox.uidValidity);
        // UIDVALIDITY change (mailbox reset/migrated) invalidates the cursor.
        const cursorValid = state.uid_validity === uidValidity && (state.last_uid ?? 0) > 0;
        mode = cursorValid ? "delta" : "bootstrap";
        // A reset mailbox renumbers from 1. Carrying the old high-water mark forward would make every new message
        // with a lower UID look "already seen" — and be skipped — until the counter caught up with the old one.
        const lastSeenUid = cursorValid ? (state.last_uid ?? 0) : 0;
        maxUid = lastSeenUid;

        // Delta: messages with UID strictly greater than the cursor. Bootstrap:
        // the newest MAX_FETCH by sequence. Both bounded.
        const range = cursorValid ? `${(state.last_uid ?? 0) + 1}:*` : undefined;
        const seqRange = cursorValid
            ? undefined
            : `${Math.max(1, mailbox.exists - MAX_FETCH + 1)}:*`;

        const iterator = cursorValid
            ? client.fetch({ uid: range! }, { uid: true, source: true }, { uid: true })
            : client.fetch(seqRange!, { uid: true, source: true });

        let count = 0;
        for await (const msg of iterator) {
            const uid = Number(msg.uid);
            // `UID n:*` always matches the highest UID, even when n is above it (RFC 3501): with no new mail the
            // server hands back the newest message we already hold. That is not new work. Skip it, or every tick
            // re-parses, re-stores and re-indexes it.
            if (cursorValid && uid <= lastSeenUid) continue;
            // Checked BEFORE the cursor moves: a message we stop in front of must be fetched again next tick.
            if (count >= MAX_FETCH) break;
            count += 1;
            if (uid > maxUid) maxUid = uid;
            if (!msg.source) continue;
            // One message the parser cannot read must not stop the mailbox: the cursor is already past it (above),
            // so it would otherwise fail the same way on every tick and hold back all the mail behind it.
            let parsed: Awaited<ReturnType<typeof simpleParser>>;
            try {
                parsed = await simpleParser(msg.source);
            } catch (err) {
                log(`${tenantId}/${product}: uid ${uid} could not be parsed — skipped (${(err as Error).message?.slice(0, 120)})`);
                continue;
            }
            const subject = parsed.subject || "(no subject)";
            // The sender is the From line's address only when it names one mailbox. A From list is the sender's to write, and
            // its first entry may be anyone (the owner, a colleague): it never reads as one of its addresses, as on the Gmail path.
            // Everything below that knows the sender (the stored row, the owner and spam checks, the attachments' label) uses this.
            const fromList = parsed.from?.value ?? [];
            const fromAddr = fromList.length === 1 ? fromList[0]?.address || "" : "";
            const to = addrList(parsed.to && "value" in parsed.to ? parsed.to.value : undefined);
            const cc = addrList(parsed.cc && "value" in parsed.cc ? parsed.cc.value : undefined);
            const sentAt = (parsed.date ?? new Date()).toISOString();
            const bodyHtml = typeof parsed.html === "string" ? parsed.html : "";
            // mailparser derives `text` from the HTML only when the HTML is the WHOLE message. Wrapped in
            // multipart/mixed (an HTML body plus an attachment) or multipart/related it leaves `text` undefined,
            // which stored an empty body: nothing for the snippet, the triage prompts or the Brain.
            const bodyText = parsed.text || (bodyHtml ? htmlToPlainText(bodyHtml) : "");
            const snippet = bodyText.replace(/\s+/g, " ").trim().slice(0, 120);
            // A Message-ID is the sender's to choose, and anyone who saw a message (a co-recipient, a References line) knows
            // its id. A second arrival under an id the store holds must never rewrite the first (its sender, body, date and
            // thread, then re-indexed), nor take over what was kept about it once it was forgotten: the same message again is
            // skipped, any other one is stored under a key of its own — and so is any message a store cannot look up.
            let messageId = parsed.messageId || `imap-uid:${uidValidity}:${uid}`;
            if (parsed.messageId) {
                const held = storedMessage(h, parsed.messageId);
                if (held && isSameMessage(held, { from_addr: fromAddr, sent_at: sentAt, body_text: bodyText })) continue;
                if (held !== null || leftTraces(h, drafts, parsed.messageId)) {
                    messageId = collisionKey([parsed.messageId, fromAddr, sentAt, subject, bodyText, bodyHtml]);
                    if (storedMessage(h, messageId)) continue; // that same message, handed back again by a reset mailbox
                }
            }
            // A thread is joined only by naming a message the store holds; a new conversation is a thread of its own, under its
            // own id — never under its subject, a key an archive frees for anyone who writes that subject next. Thread ids keep the
            // `imap-` prefix: the inbox actions tell IMAP threads by it.
            let tid = "";
            for (const ref of referencedMessageIds(parsed)) {
                const parent = storedMessage(h, ref);
                if (parent) {
                    tid = parent.thread_id;
                    break;
                }
            }
            const joined = tid !== "" ? h.getInboxThread(tid) : null;
            if (tid === "") tid = messageId.startsWith("imap-") ? messageId : `imap-msg:${messageId}`;

            h.upsertInboxThread({
                thread_id: tid,
                account_id: account.address,
                // A reply keeps the thread's subject: its reference let it in, but its subject line is still the sender's to write.
                subject: joined?.subject || subject,
                snippet,
                // The inbox list shows participants[0] as the sender. With no single sender, a recipient (most often the
                // owner) must not take that place: the From line goes there as written, the way the Gmail path keeps raw
                // From headers, so the list shows every address it names and bareAddress reads it as nobody.
                participants: JSON.stringify(
                    [fromAddr || oneLineFrom(parsed.from?.text ?? "") || "(unknown sender)", ...to].filter(Boolean),
                ),
                labels: JSON.stringify([]),
                last_message_at: sentAt,
            });
            h.upsertInboxMessage({
                message_id: messageId,
                thread_id: tid,
                from_addr: fromAddr,
                to_addrs: JSON.stringify(to),
                cc_addrs: JSON.stringify(cc),
                sent_at: sentAt,
                snippet,
                body_text: bodyText,
                body_html: bodyHtml,
                labels: JSON.stringify([]),
                // The sender's signal headers (List-Unsubscribe, Auto-Submitted, Reply-To ...), as the Gmail path keeps them.
                headers: JSON.stringify(
                    signalsFromHeaders(
                        (parsed.headerLines ?? []).map((l) => {
                            const i = l.line.indexOf(":");
                            return { name: i < 0 ? l.key : l.line.slice(0, i), value: i < 0 ? "" : l.line.slice(i + 1).replace(/\r?\n[ \t]+/g, " ").trim() };
                        }),
                    ),
                ),
            });
            // Same fire-and-forget contract as the Gmail path (sync.ts): never awaited, never throws. The sender goes with them,
            // so each document is labelled as mail from that sender, never as an unknown one's.
            void ingestImapAttachments(tenantId, product, messageId, parsed.attachments ?? [], fromAddr);
            synced += 1;
        }

        vault.setImapSyncState(
            JSON.stringify({ uid_validity: uidValidity, last_uid: maxUid, synced_at: new Date().toISOString() }),
        );
    } finally {
        await client.logout().catch(() => undefined);
    }
    // Every thread just touched is now pending for the Brain (its newest message moved). The catch-up indexes each
    // one ONCE with all of its messages — a Brain document is replaced on every index, so a per-message write would
    // erase the messages before it — and whatever an outage left behind on an earlier tick. Never awaited here.
    void catchUpEmailBrainIndex(tenantId, product);

    log(`${tenantId}/${product}: ${mode} ${synced} messages (last_uid ${maxUid})`);
    return { mode, messages_synced: synced };
}
