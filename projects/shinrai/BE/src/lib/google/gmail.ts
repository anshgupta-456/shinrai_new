/**
 * gmail.ts — Gmail API adapter (read threads + send new/reply).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { SIGNAL_HEADER_NAMES, signalsFromHeaders, type MailSignals } from "./mailSignals.ts";
import { htmlToPlainText } from "../htmlText.ts";

export interface InboxThreadSummary {
    thread_id: string;
    subject: string;
    from: string;
    snippet: string;
    date: string;
    unread: boolean;
    label_ids: string[];
}

/** Gmail system label for each mailbox folder. */
export type GmailFolder = "inbox" | "sent" | "drafts" | "trash";

export const GMAIL_FOLDER_LABEL: Record<GmailFolder, string> = {
    inbox: "INBOX",
    sent: "SENT",
    drafts: "DRAFT",
    trash: "TRASH",
};

export function parseGmailFolder(raw: unknown): GmailFolder {
    if (raw === "sent" || raw === "drafts" || raw === "trash") return raw;
    return "inbox";
}

/**
 * A Gmail label. `type: "user"` are the mailbox owner's own labels (Finance,
 * Product, …) — those are the only ones we surface; Gmail's `system` labels
 * (INBOX/SENT/UNREAD/CATEGORY_*) are folder/state plumbing, not user taxonomy.
 */
export interface GmailLabel {
    id: string;
    name: string;
    type: "system" | "user";
    /** Gmail's own label colour, when the user set one. */
    color?: { background?: string; text?: string };
}

/** A Gmail label id is opaque; only accept the shape Gmail actually issues. */
export function isValidLabelId(raw: unknown): raw is string {
    return typeof raw === "string" && raw.length > 0 && raw.length <= 128 && /^[A-Za-z0-9_-]+$/.test(raw);
}

/** List the mailbox's labels (~1 quota unit). User labels only — system labels are folders. */
export async function listLabels(accessToken: string): Promise<GmailLabel[]> {
    const url = new URL(`${GMAIL_BASE}/gmail/v1/users/me/labels`);
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        throw new Error(`Gmail listLabels failed: ${res.status} ${detail.slice(0, 400)}`);
    }
    const data = (await res.json()) as { labels?: GmailLabel[] };
    return (data.labels ?? [])
        .filter((l) => l.type === "user" && typeof l.id === "string" && typeof l.name === "string")
        .map((l) => ({ id: l.id, name: l.name, type: "user" as const, ...(l.color ? { color: l.color } : {}) }))
        .sort((a, b) => a.name.localeCompare(b.name));
}

export interface InboxAttachment {
    attachment_id: string;
    filename: string;
    mime_type: string;
    size: number;
}

export interface InboxMessage {
    message_id: string;
    from: string;
    to: string;
    /** The Cc header as sent ('' when none). */
    cc?: string;
    subject: string;
    date: string;
    body_text: string;
    /** What the headers say about the sender (mailSignals.ts): list mail, auto-submitted, Reply-To. */
    signals?: MailSignals;
    /** Rich HTML body when the original message provided a text/html part (preferred for display). */
    body_html?: string;
    attachments?: InboxAttachment[];
    /**
     * This message's own Gmail labels (INBOX, SENT, SPAM, TRASH ...). Labels belong to messages, not threads: one thread can hold
     * an inbox message and a spam one. Gmail leaves the field out for a message with no label at all, so that reads as [].
     */
    label_ids?: string[];
}

/** Labels that mean a message has left the mailbox: what Gmail put in Spam, and what was thrown away. */
const LEFT_MAILBOX_LABELS = new Set(["SPAM", "TRASH"]);

/** True for a message in Spam or Trash: not stored, indexed or ingested, and never what an inbox thread is summed up by. */
export function inSpamOrTrash(m: Pick<InboxMessage, "label_ids">): boolean {
    return (m.label_ids ?? []).some((l) => LEFT_MAILBOX_LABELS.has(l));
}

export interface InboxThreadDetail {
    thread_id: string;
    subject: string;
    messages: InboxMessage[];
    unread: boolean;
    label_ids: string[];
}

// Test seam: the smoke points this at a local fake (never set in production).
const GMAIL_BASE = process.env.SHINRAI_GMAIL_API_BASE || "https://gmail.googleapis.com";

function header(headers: { name: string; value: string }[], name: string): string {
    return headers.find((h) => h.name.toLowerCase() === name.toLowerCase())?.value ?? "";
}

/** Gmail returns `text/html; charset=UTF-8` — compare the base MIME only. */
function mimeBase(mime?: string): string {
    return (mime || "").split(";")[0].trim().toLowerCase();
}

/** Extract the best text/plain body (for snippets, search, plain fallback). */
function decodeBody(part: GmailPart): string {
    const mt = mimeBase(part.mimeType);
    if (part.body?.data && mt === "text/plain") {
        return Buffer.from(part.body.data, "base64url").toString("utf8");
    }
    if (part.parts) {
        // Prefer an explicit text/plain sibling first
        for (const p of part.parts) {
            if (mimeBase(p.mimeType) === "text/plain") {
                const t = decodeBody(p);
                if (t) return t;
            }
        }
        for (const p of part.parts) {
            const t = decodeBody(p);
            if (t) return t;
        }
    }
    if (part.body?.data) {
        // last resort: whatever single-part body we got (may be html or other)
        const mt = mimeBase(part.mimeType);
        if (!mt || mt.startsWith("text")) {
            const raw = Buffer.from(part.body.data, "base64url").toString("utf8");
            // An HTML-only message has no text/plain part. Hand back its TEXT, never its markup (body_html keeps
            // the markup for the reader): raw HTML here became the inbox snippet, the triage prompt and the
            // text indexed into the Brain.
            return mt === "text/html" ? htmlToPlainText(raw) : raw;
        }
    }
    return "";
}

/** Extract text/html when present (for rich rendering in the reader). */
function decodeHtml(part: GmailPart): string {
    const mt = mimeBase(part.mimeType);
    if (mt === "text/html" && part.body?.data) {
        return Buffer.from(part.body.data, "base64url").toString("utf8");
    }
    if (part.parts) {
        for (const p of part.parts) {
            if (mimeBase(p.mimeType) === "text/html") {
                const h = decodeHtml(p);
                if (h) return h;
            }
        }
        for (const p of part.parts) {
            const h = decodeHtml(p);
            if (h) return h;
        }
    }
    return "";
}

interface GmailPart {
    mimeType?: string;
    filename?: string;
    body?: { data?: string; size?: number; attachmentId?: string };
    parts?: GmailPart[];
}

/** A forwarded message attached without a file name still needs one (emailAttachmentIngest.ts reads it). */
export const FORWARDED_MESSAGE_FILENAME = "forwarded-message.eml";

function collectAttachments(part: GmailPart, out: InboxAttachment[]): void {
    const forwarded = mimeBase(part.mimeType) === "message/rfc822";
    const filename = part.filename?.trim() || (forwarded ? FORWARDED_MESSAGE_FILENAME : "");
    if (filename && part.body?.attachmentId) {
        out.push({
            attachment_id: part.body.attachmentId,
            filename,
            mime_type: mimeBase(part.mimeType) || "application/octet-stream",
            size: part.body.size ?? 0,
        });
    }
    for (const child of part.parts ?? []) collectAttachments(child, out);
}

interface GmailMessage {
    id: string;
    threadId: string;
    labelIds?: string[];
    snippet?: string;
    internalDate?: string;
    payload?: {
        headers?: { name: string; value: string }[];
        mimeType?: string;
        body?: { data?: string };
        parts?: GmailPart[];
    };
}

interface GmailThread {
    id: string;
    messages?: GmailMessage[];
}

function mapMessage(msg: GmailMessage): InboxMessage {
    const headers = msg.payload?.headers ?? [];
    const payload = msg.payload ?? {};
    const bodyText = decodeBody(payload);
    const bodyHtml = decodeHtml(payload) || undefined;
    const attachments: InboxAttachment[] = [];
    collectAttachments(payload, attachments);

    return {
        message_id: msg.id,
        from: header(headers, "From"),
        to: header(headers, "To"),
        cc: header(headers, "Cc"),
        subject: header(headers, "Subject"),
        date: new Date(Number(msg.internalDate ?? 0)).toISOString(),
        body_text: bodyText,
        signals: signalsFromHeaders(headers),
        ...(bodyHtml ? { body_html: bodyHtml } : {}),
        ...(attachments.length > 0 ? { attachments } : {}),
        label_ids: msg.labelIds ?? [],
    };
}

export async function listThreads(
    accessToken: string,
    maxResults = 15,
    folder: GmailFolder = "inbox",
    /** Optional user-label filter (E2): AND-ed with the folder label by Gmail. */
    labelId?: string,
): Promise<InboxThreadSummary[]> {
    // QUOTA DOCTRINE (2026-06-11, learned at 429): listing uses metadata-format
    // thread fetches (1-2 quota units) — full bodies load only on thread open.
    const folderLabel = GMAIL_FOLDER_LABEL[folder];
    const url = new URL(`${GMAIL_BASE}/gmail/v1/users/me/threads`);
    url.searchParams.set("maxResults", String(Math.min(maxResults, 25)));
    // Repeated labelIds are AND-ed by Gmail — folder ∧ user label.
    url.searchParams.append("labelIds", folderLabel);
    if (labelId && isValidLabelId(labelId) && labelId !== folderLabel) {
        url.searchParams.append("labelIds", labelId);
    }
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        throw new Error(`Gmail listThreads failed: ${res.status} ${detail.slice(0, 400)}`);
    }
    const data = (await res.json()) as { threads?: { id: string }[] };
    const threads = data.threads ?? [];
    const out: InboxThreadSummary[] = [];
    for (const t of threads.slice(0, maxResults)) {
        const detail = await getThreadMeta(accessToken, t.id);
        // Outside the Trash a thread is summed up by its messages outside Spam and Trash: a stranger's reply that Gmail put in
        // Spam must not stand for the thread with its sender, snippet and unread mark (the first sync stores this summary).
        const shown = folder === "trash" ? detail.messages : detail.messages.filter((m) => !inSpamOrTrash(m));
        const last = shown.at(-1);
        if (!last) continue;
        out.push({
            thread_id: detail.thread_id,
            subject: last.subject || shown[0]?.subject || "(no subject)",
            from: last.from,
            snippet: last.body_text.slice(0, 120),
            date: last.date,
            unread: shown.some((m) => m.label_ids?.includes("UNREAD")),
            label_ids: last === detail.messages.at(-1) ? detail.label_ids : (last.label_ids ?? []),
        });
    }
    return out;
}

/**
 * One page of INBOX thread ids from the last `days` days, newest first (the backfill walk). Ids only: one list call is
 * 10 quota units for up to 100 threads, and the full fetch is made later, a few at a time.
 */
export async function listThreadIdsPage(
    accessToken: string,
    opts: { days: number; pageToken?: string; pageSize?: number },
): Promise<{ ids: string[]; next?: string }> {
    const url = new URL(`${GMAIL_BASE}/gmail/v1/users/me/threads`);
    url.searchParams.set("maxResults", String(Math.min(Math.max(opts.pageSize ?? 100, 1), 100)));
    url.searchParams.append("labelIds", GMAIL_FOLDER_LABEL.inbox);
    url.searchParams.set("q", `newer_than:${Math.max(1, Math.floor(opts.days))}d`);
    if (opts.pageToken) url.searchParams.set("pageToken", opts.pageToken);
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        throw new Error(`Gmail listThreadIdsPage failed: ${res.status} ${detail.slice(0, 300)}`);
    }
    const data = (await res.json()) as { threads?: { id: string }[]; nextPageToken?: string };
    return { ids: (data.threads ?? []).map((t) => t.id), ...(data.nextPageToken ? { next: data.nextPageToken } : {}) };
}

/** Metadata-only thread fetch — headers + snippet, ~1-2 quota units. */
async function getThreadMeta(accessToken: string, threadId: string): Promise<InboxThreadDetail> {
    const wanted = ["From", "To", "Cc", "Subject", "Date", ...SIGNAL_HEADER_NAMES];
    const url =
        `${GMAIL_BASE}/gmail/v1/users/me/threads/${encodeURIComponent(threadId)}` +
        `?format=metadata&${wanted.map((n) => `metadataHeaders=${encodeURIComponent(n)}`).join("&")}`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        const err = new Error(`Gmail getThreadMeta failed: ${res.status} ${gmailReason(detail)}`.trim()) as Error & {
            status?: number;
            rateLimited?: boolean;
        };
        err.status = res.status;
        err.rateLimited = isRateLimited(res.status, detail);
        throw err;
    }
    const data = (await res.json()) as GmailThread;
    const rawMsgs = data.messages ?? [];
    const messages = rawMsgs.map(mapMessage);
    const subject = messages[0]?.subject ?? "";
    const unread = rawMsgs.some((m) => m.labelIds?.includes("UNREAD"));
    const label_ids = rawMsgs.at(-1)?.labelIds ?? rawMsgs[0]?.labelIds ?? [];
    return { thread_id: data.id, subject, messages, unread, label_ids };
}

/**
 * The headers of every message in a thread, without the bodies (the header backfill: mail stored before Cc and the signal
 * headers were kept). One metadata call per thread.
 */
export async function getThreadHeaders(
    accessToken: string,
    threadId: string,
): Promise<{ message_id: string; cc: string; signals: MailSignals }[]> {
    const detail = await getThreadMeta(accessToken, threadId);
    return detail.messages.map((m) => ({ message_id: m.message_id, cc: m.cc ?? "", signals: m.signals ?? {} }));
}

/** The short reason out of a Google error body (`reason` of the first error, else the message), for logs. */
export function gmailReason(body: string): string {
    try {
        const e = JSON.parse(body)?.error;
        const reason = e?.errors?.[0]?.reason ?? e?.status ?? "";
        return `${reason}${e?.message ? ` — ${String(e.message).slice(0, 320)}` : ""}`.trim();
    } catch {
        return body.replace(/\s+/g, " ").slice(0, 120);
    }
}

/** A refusal that is only "too fast": 429, or 403 carrying a rate-limit reason. A plain 403 (API off, scope missing) is not. */
export function isRateLimited(status: number, body: string): boolean {
    if (status === 429) return true;
    return status === 403 && /rateLimitExceeded|userRateLimitExceeded|RATE_LIMIT_EXCEEDED|Too many concurrent|quotaExceeded/i.test(body);
}

export async function getThread(accessToken: string, threadId: string): Promise<InboxThreadDetail> {
    const url = `${GMAIL_BASE}/gmail/v1/users/me/threads/${encodeURIComponent(threadId)}?format=full`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        const err = new Error(`Gmail getThread failed: ${res.status} ${gmailReason(detail)}`.trim()) as Error & {
            status?: number;
            rateLimited?: boolean;
        };
        err.status = res.status;
        // Gmail answers a burst with 429 or with 403 + a rate-limit reason — a pause cures it, a retry-for-ever does not.
        err.rateLimited = isRateLimited(res.status, detail);
        throw err;
    }
    const data = (await res.json()) as GmailThread;
    const rawMsgs = data.messages ?? [];
    const messages = rawMsgs.map(mapMessage);
    const subject = messages[0]?.subject ?? "";
    const unread = rawMsgs.some((m) => m.labelIds?.includes("UNREAD"));
    const label_ids = rawMsgs.at(-1)?.labelIds ?? rawMsgs[0]?.labelIds ?? [];
    return { thread_id: data.id, subject, messages, unread, label_ids };
}

/**
 * Raw bytes of one attachment (Gmail returns base64url). Null on ANY failure — callers
 * are best-effort and must never let a bad attachment break mail sync. 5 quota units per
 * call, so callers cap how many they ask for (see emailAttachmentIngest.ts).
 */
export async function getAttachmentBytes(
    accessToken: string,
    messageId: string,
    attachmentId: string,
): Promise<Buffer | null> {
    try {
        const url = `${GMAIL_BASE}/gmail/v1/users/me/messages/${encodeURIComponent(messageId)}/attachments/${encodeURIComponent(attachmentId)}`;
        const res = await fetch(url, {
            headers: { Authorization: `Bearer ${accessToken}` },
            signal: AbortSignal.timeout(30_000),
        });
        if (!res.ok) return null;
        const data = (await res.json()) as { data?: string };
        return data.data ? Buffer.from(data.data, "base64url") : null;
    } catch {
        return null;
    }
}

export function buildRawMessage(opts: {
    to: string;
    cc?: string;
    subject: string;
    body: string;
    inReplyTo?: string;
    references?: string;
    messageId?: string;
}): string {
    // SECURITY (header/CRLF injection): every header-bound field is interpolated into a
    // \r\n-joined header block. A CR/LF in any of them would let a draft smuggle extra
    // headers (a hidden Bcc, a split message) PAST what the human approved — defeating the
    // approve-then-send moat's intent. A legitimate recipient/subject never contains a line
    // break, so reject fail-closed. (The body, after the blank-line separator, is exempt.)
    const headerFields: Record<string, string | undefined> = {
        To: opts.to, Cc: opts.cc, Subject: opts.subject,
        "In-Reply-To": opts.inReplyTo, References: opts.references, "Message-ID": opts.messageId,
    };
    for (const [name, val] of Object.entries(headerFields)) {
        if (val && /[\r\n]/.test(val)) {
            throw new Error(`invalid ${name} header: line break not allowed (CRLF injection blocked)`);
        }
    }
    // Filter ONLY the optional header lines (absent cc/threading → null). The blank-line
    // separator + body are appended AFTER the filter — the previous `.filter(Boolean)` over
    // the whole array silently dropped the "" separator, producing a malformed message with
    // NO blank line between headers and body (the body ran into the header block).
    const headerLines = [
        `To: ${opts.to}`,
        opts.cc ? `Cc: ${opts.cc}` : null,
        `Subject: ${opts.subject}`,
        opts.inReplyTo ? `In-Reply-To: ${opts.inReplyTo}` : null,
        opts.references ? `References: ${opts.references}` : null,
        opts.messageId ? `Message-ID: ${opts.messageId}` : null,
        "MIME-Version: 1.0",
        'Content-Type: text/plain; charset="UTF-8"',
    ].filter(Boolean) as string[];
    return [...headerLines, "", opts.body].join("\r\n");
}

async function sendRaw(accessToken: string, raw: string, threadId?: string): Promise<{ id: string }> {
    const body: { raw: string; threadId?: string } = {
        raw: Buffer.from(raw).toString("base64url"),
    };
    if (threadId) body.threadId = threadId;
    const res = await fetch("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {
        method: "POST",
        headers: {
            Authorization: `Bearer ${accessToken}`,
            "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
    });
    if (!res.ok) {
        const text = await res.text();
        throw new Error(`Gmail send failed: ${res.status} ${text.slice(0, 200)}`);
    }
    return (await res.json()) as { id: string };
}

export async function sendNew(
    accessToken: string,
    args: { to: string; cc?: string; subject: string; body_text: string; nonce?: string },
): Promise<{ message_id: string }> {
    const msgId = args.nonce
        ? `<shinrai-${args.nonce}@shinrai.local>`
        : undefined;
    const raw = buildRawMessage({
        to: args.to,
        cc: args.cc,
        subject: args.subject,
        body: args.body_text,
        messageId: msgId,
    });
    const sent = await sendRaw(accessToken, raw);
    return { message_id: sent.id };
}

export async function sendReply(
    accessToken: string,
    args: {
        thread_id: string;
        to: string;
        cc?: string;
        subject: string;
        body_text: string;
        nonce?: string;
    },
): Promise<{ message_id: string }> {
    const thread = await getThread(accessToken, args.thread_id);
    const last = thread.messages.at(-1);
    const inReplyTo = last ? `<${last.message_id}@mail.gmail.com>` : undefined;
    const msgId = args.nonce
        ? `<shinrai-reply-${args.nonce}@shinrai.local>`
        : undefined;
    const raw = buildRawMessage({
        to: args.to,
        cc: args.cc,
        subject: args.subject,
        body: args.body_text,
        inReplyTo,
        references: inReplyTo,
        messageId: msgId,
    });
    const sent = await sendRaw(accessToken, raw, args.thread_id);
    return { message_id: sent.id };
}

/** Modify thread labels (archive, trash, read/unread). */
export async function modifyThread(
    accessToken: string,
    threadId: string,
    opts: { addLabelIds?: string[]; removeLabelIds?: string[] },
): Promise<void> {
    const res = await fetch(
        `${GMAIL_BASE}/gmail/v1/users/me/threads/${encodeURIComponent(threadId)}/modify`,
        {
            method: "POST",
            headers: {
                Authorization: `Bearer ${accessToken}`,
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                addLabelIds: opts.addLabelIds ?? [],
                removeLabelIds: opts.removeLabelIds ?? [],
            }),
        },
    );
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        throw new Error(`Gmail modifyThread failed: ${res.status} ${detail.slice(0, 300)}`);
    }
}

export async function archiveThread(accessToken: string, threadId: string): Promise<void> {
    await modifyThread(accessToken, threadId, { removeLabelIds: ["INBOX"] });
}

export async function trashThread(accessToken: string, threadId: string): Promise<void> {
    await modifyThread(accessToken, threadId, { addLabelIds: ["TRASH"] });
}

export async function markThreadRead(accessToken: string, threadId: string): Promise<void> {
    await modifyThread(accessToken, threadId, { removeLabelIds: ["UNREAD"] });
}

export async function markThreadUnread(accessToken: string, threadId: string): Promise<void> {
    await modifyThread(accessToken, threadId, { addLabelIds: ["UNREAD"] });
}

/** users.getProfile — the current mailbox historyId (1 quota unit). */
export async function getProfile(accessToken: string): Promise<{ history_id: string }> {
    const res = await fetch(`${GMAIL_BASE}/gmail/v1/users/me/profile`, {
        headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!res.ok) throw new Error(`Gmail getProfile failed: ${res.status}`);
    const data = (await res.json()) as { historyId?: string };
    return { history_id: String(data.historyId ?? "") };
}

/** history.list delta — thread ids touched since startHistoryId (2 quota units).
 *  A 404 means the cursor expired: the caller must full-resync. */
/** Pages read per call: 100 records each, so 2,000 changes — beyond that a full resync is cheaper than paging on. */
const HISTORY_MAX_PAGES = 20;

export async function listHistory(
    accessToken: string,
    startHistoryId: string,
): Promise<{ history_id: string; changed_thread_ids: string[] }> {
    const ids = new Set<string>();
    let historyId = startHistoryId;
    let pageToken: string | undefined;
    for (let page = 0; page < HISTORY_MAX_PAGES; page++) {
        const url = new URL(`${GMAIL_BASE}/gmail/v1/users/me/history`);
        url.searchParams.set("startHistoryId", startHistoryId);
        url.searchParams.set("maxResults", "100");
        if (pageToken) url.searchParams.set("pageToken", pageToken);
        const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
        if (res.status === 404) {
            const err = new Error("history cursor expired") as Error & { code?: string };
            err.code = "HISTORY_EXPIRED";
            throw err;
        }
        if (!res.ok) throw new Error(`Gmail listHistory failed: ${res.status}`);
        const data = (await res.json()) as {
            historyId?: string;
            nextPageToken?: string;
            history?: { messages?: { threadId?: string }[] }[];
        };
        for (const h of data.history ?? []) {
            for (const m of h.messages ?? []) if (m.threadId) ids.add(m.threadId);
        }
        historyId = String(data.historyId ?? historyId);
        pageToken = data.nextPageToken;
        if (!pageToken) break;
    }
    // Stopped by the page cap with more to read. A response's historyId is the mailbox's CURRENT id, not the end of
    // the page, so there is no honest place to resume from: say the cursor is stale and let the caller resync.
    if (pageToken) {
        const err = new Error("history too long to page") as Error & { code?: string };
        err.code = "HISTORY_EXPIRED";
        throw err;
    }
    return { history_id: historyId, changed_thread_ids: [...ids] };
}
