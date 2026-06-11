/**
 * gmail.ts — Gmail API adapter (read threads + send new/reply).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

export interface InboxThreadSummary {
    thread_id: string;
    subject: string;
    from: string;
    snippet: string;
    date: string;
    unread: boolean;
    label_ids: string[];
}

export interface InboxMessage {
    message_id: string;
    from: string;
    to: string;
    subject: string;
    date: string;
    body_text: string;
}

export interface InboxThreadDetail {
    thread_id: string;
    subject: string;
    messages: InboxMessage[];
}

function header(headers: { name: string; value: string }[], name: string): string {
    return headers.find((h) => h.name.toLowerCase() === name.toLowerCase())?.value ?? "";
}

function decodeBody(part: GmailPart): string {
    if (part.body?.data) {
        return Buffer.from(part.body.data, "base64url").toString("utf8");
    }
    if (part.parts) {
        for (const p of part.parts) {
            if (p.mimeType === "text/plain") {
                const t = decodeBody(p);
                if (t) return t;
            }
        }
        for (const p of part.parts) {
            const t = decodeBody(p);
            if (t) return t;
        }
    }
    return "";
}

interface GmailPart {
    mimeType?: string;
    body?: { data?: string; size?: number };
    parts?: GmailPart[];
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
    return {
        message_id: msg.id,
        from: header(headers, "From"),
        to: header(headers, "To"),
        subject: header(headers, "Subject"),
        date: new Date(Number(msg.internalDate ?? 0)).toISOString(),
        body_text: decodeBody(msg.payload ?? {}),
    };
}

export async function listThreads(
    accessToken: string,
    maxResults = 15,
): Promise<InboxThreadSummary[]> {
    // QUOTA DOCTRINE (2026-06-11, learned at 429): listing uses metadata-format
    // thread fetches (1-2 quota units) — full bodies load only on thread open.
    // 50×full-format burned ~500 units per refresh and exhausted the
    // unverified-app Gmail quota; app verification is the GA-side fix.
    const url = new URL("https://gmail.googleapis.com/gmail/v1/users/me/threads");
    url.searchParams.set("maxResults", String(Math.min(maxResults, 25)));
    url.searchParams.set("labelIds", "INBOX");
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
        const last = detail.messages.at(-1);
        if (!last) continue;
        const unread = detail.messages.some((m) =>
            // re-fetch raw for labels — use thread list metadata shortcut
            false,
        );
        out.push({
            thread_id: detail.thread_id,
            subject: last.subject || detail.messages[0]?.subject || "(no subject)",
            from: last.from,
            snippet: last.body_text.slice(0, 120),
            date: last.date,
            unread,
            label_ids: [],
        });
    }
    return out;
}

/** Metadata-only thread fetch — headers + snippet, ~1-2 quota units. */
async function getThreadMeta(accessToken: string, threadId: string): Promise<InboxThreadDetail> {
    const url =
        `https://gmail.googleapis.com/gmail/v1/users/me/threads/${encodeURIComponent(threadId)}` +
        `?format=metadata&metadataHeaders=From&metadataHeaders=To&metadataHeaders=Subject&metadataHeaders=Date`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) {
        const detail = await res.text().catch(() => "");
        throw new Error(`Gmail getThreadMeta failed: ${res.status} ${detail.slice(0, 300)}`);
    }
    const data = (await res.json()) as GmailThread;
    const messages = (data.messages ?? []).map(mapMessage);
    const subject = messages[0]?.subject ?? "";
    return { thread_id: data.id, subject, messages };
}

export async function getThread(accessToken: string, threadId: string): Promise<InboxThreadDetail> {
    const url = `https://gmail.googleapis.com/gmail/v1/users/me/threads/${encodeURIComponent(threadId)}?format=full`;
    const res = await fetch(url, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!res.ok) throw new Error(`Gmail getThread failed: ${res.status}`);
    const data = (await res.json()) as GmailThread;
    const messages = (data.messages ?? []).map(mapMessage);
    const subject = messages[0]?.subject ?? "";
    return { thread_id: data.id, subject, messages };
}

function buildRawMessage(opts: {
    to: string;
    cc?: string;
    subject: string;
    body: string;
    inReplyTo?: string;
    references?: string;
    messageId?: string;
}): string {
    const lines = [
        `To: ${opts.to}`,
        opts.cc ? `Cc: ${opts.cc}` : null,
        `Subject: ${opts.subject}`,
        opts.inReplyTo ? `In-Reply-To: ${opts.inReplyTo}` : null,
        opts.references ? `References: ${opts.references}` : null,
        opts.messageId ? `Message-ID: ${opts.messageId}` : null,
        "MIME-Version: 1.0",
        'Content-Type: text/plain; charset="UTF-8"',
        "",
        opts.body,
    ].filter(Boolean) as string[];
    return lines.join("\r\n");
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
