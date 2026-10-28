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
import { ImapFlow } from "imapflow";
import { simpleParser } from "mailparser";
import { signalsFromHeaders } from "../google/mailSignals.ts";
import type { Product } from "../product.ts";
import type { ImapAccountConfig } from "./imapConfig.ts";
import { htmlToPlainText } from "../htmlText.ts";
import { stripReplyPrefix } from "../mailSubject.ts";
import { catchUpEmailBrainIndex } from "../google/emailBrainIndex.ts";
import { ingestImapAttachments } from "../google/emailAttachmentIngest.ts";
import type { ImapAccountRow } from "../../types/shinraiDb.d.ts";
import { getDb } from "../../db/shinraiDb.ts";
import { openCredentialStore, openMirrorStore } from "../localFirst/index.ts";
import { decryptSecret } from "../google/tokenStore.ts";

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

export { stripReplyPrefix };

/** Subject-based v1 threading: replies and forwards share their original's key. */
function threadKey(subject: string): string {
    const norm = stripReplyPrefix(subject).toLowerCase();
    return norm.length > 0 ? `imap-subj:${norm}` : "";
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
            const messageId = parsed.messageId || `imap-uid:${uidValidity}:${uid}`;
            const subject = parsed.subject || "(no subject)";
            const fromAddr = parsed.from?.value?.[0]?.address || "";
            const to = addrList(parsed.to && "value" in parsed.to ? parsed.to.value : undefined);
            const cc = addrList(parsed.cc && "value" in parsed.cc ? parsed.cc.value : undefined);
            const sentAt = (parsed.date ?? new Date()).toISOString();
            const bodyHtml = typeof parsed.html === "string" ? parsed.html : "";
            // mailparser derives `text` from the HTML only when the HTML is the WHOLE message. Wrapped in
            // multipart/mixed (an HTML body plus an attachment) or multipart/related it leaves `text` undefined,
            // which stored an empty body: nothing for the snippet, the triage prompts or the Brain.
            const bodyText = parsed.text || (bodyHtml ? htmlToPlainText(bodyHtml) : "");
            const snippet = bodyText.replace(/\s+/g, " ").trim().slice(0, 120);
            const tid = threadKey(subject) || messageId;

            h.upsertInboxThread({
                thread_id: tid,
                account_id: account.address,
                subject,
                snippet,
                participants: JSON.stringify([fromAddr, ...to].filter(Boolean)),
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
            // Same fire-and-forget contract as the Gmail path (sync.ts): never awaited, never throws.
            void ingestImapAttachments(tenantId, product, messageId, parsed.attachments ?? []);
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
