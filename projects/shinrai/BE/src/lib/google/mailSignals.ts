/**
 * mailSignals.ts — what a message's HEADERS say about who sent it, and recipient lists split into addresses.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The strongest evidence that a mail was sent by a machine, not typed by a person, is in its headers, put there by the
 * sending system itself and standardised:
 *   List-Unsubscribe / List-Id (RFC 2369, 2919) — a mailing or a list post;
 *   Precedence: bulk | list | junk — bulk mail;
 *   Auto-Submitted: auto-generated | auto-replied (RFC 3834) — a system message or an out-of-office reply;
 *   X-Autoreply / X-Autorespond — older auto-responders;
 *   Feedback-ID — set by bulk sending services (a person's own mail never carries it);
 *   Reply-To — where an answer actually goes (a no-reply Reply-To means nobody reads replies).
 * Only these few headers are kept (as a small JSON object on the message row), never the whole header block.
 *
 * Recipient headers hold SEVERAL addresses ("Alice <a@x>, Bob <b@y>"). They used to be stored as one string, so only the
 * first address in a To line was ever compared with the owner's: mail sent to the owner second in line looked copied.
 */

/** The header names fetched and kept. Cc is kept separately (`cc_addrs`). */
export const SIGNAL_HEADER_NAMES = [
    "List-Unsubscribe",
    "List-Id",
    "Precedence",
    "Auto-Submitted",
    "X-Autoreply",
    "X-Autorespond",
    "Feedback-ID",
    "Reply-To",
] as const;

export interface MailSignals {
    list_unsubscribe?: boolean;
    list_id?: string;
    precedence?: string;
    auto_submitted?: string;
    auto_reply_header?: boolean;
    feedback_id?: boolean;
    reply_to?: string;
}

function headerValue(headers: readonly { name: string; value: string }[], name: string): string {
    return headers.find((h) => h.name.toLowerCase() === name.toLowerCase())?.value?.trim() ?? "";
}

/** The kept signals out of a message's headers. Empty values are left out, so a person's mail gives `{}`. */
export function signalsFromHeaders(headers: readonly { name: string; value: string }[]): MailSignals {
    const out: MailSignals = {};
    if (headerValue(headers, "List-Unsubscribe")) out.list_unsubscribe = true;
    const listId = headerValue(headers, "List-Id");
    if (listId) out.list_id = listId.slice(0, 200);
    const precedence = headerValue(headers, "Precedence");
    if (precedence) out.precedence = precedence.toLowerCase().slice(0, 40);
    const autoSubmitted = headerValue(headers, "Auto-Submitted");
    if (autoSubmitted) out.auto_submitted = autoSubmitted.toLowerCase().split(";")[0]!.trim().slice(0, 40);
    if (headerValue(headers, "X-Autoreply") || headerValue(headers, "X-Autorespond")) out.auto_reply_header = true;
    if (headerValue(headers, "Feedback-ID")) out.feedback_id = true;
    const replyTo = headerValue(headers, "Reply-To");
    if (replyTo) out.reply_to = replyTo.slice(0, 300);
    return out;
}

/** A stored signals column: `{}` when nothing was found, null when the message was stored before headers were kept (''). */
export function parseSignals(raw: string | null | undefined): MailSignals | null {
    if (!raw) return null;
    try {
        const v = JSON.parse(raw) as unknown;
        return v && typeof v === "object" && !Array.isArray(v) ? (v as MailSignals) : null;
    } catch {
        return null;
    }
}

/** Sent as a mailing or to a list (not a conversation with the reader). */
export function isListMail(s: MailSignals | null): boolean {
    if (!s) return false;
    return s.list_unsubscribe === true || !!s.list_id || /^(bulk|list|junk)$/.test(s.precedence ?? "");
}

/** Written by a system, not a person: Auto-Submitted other than "no", an auto-responder header, Precedence auto_reply. */
export function isAutoSubmitted(s: MailSignals | null): boolean {
    if (!s) return false;
    const auto = s.auto_submitted ?? "";
    return (auto !== "" && auto !== "no") || s.auto_reply_header === true || /^auto[_-]?reply$/.test(s.precedence ?? "");
}

/** An out-of-office / vacation reply by its header (RFC 3834 "auto-replied", or an auto-responder header). */
export function isAutoReplyHeader(s: MailSignals | null): boolean {
    if (!s) return false;
    return s.auto_submitted === "auto-replied" || s.auto_reply_header === true || /^auto[_-]?reply$/.test(s.precedence ?? "");
}

/**
 * Split one address header into its addresses: "Alice <a@x>, \"Sato, Taro\" <t@y>, c@z" → three entries. Commas inside
 * quotes, angle brackets or comments are not separators. Each entry is trimmed; empty entries are dropped.
 */
export function splitAddressList(raw: string): string[] {
    const out: string[] = [];
    let cur = "";
    let quoted = false;
    let angle = 0;
    let paren = 0;
    for (let i = 0; i < raw.length; i++) {
        const ch = raw[i]!;
        if (ch === "\\" && quoted && i + 1 < raw.length) {
            cur += ch + raw[++i];
            continue;
        }
        if (ch === '"') quoted = !quoted;
        else if (!quoted && ch === "<") angle += 1;
        else if (!quoted && ch === ">") angle = Math.max(0, angle - 1);
        else if (!quoted && ch === "(") paren += 1;
        else if (!quoted && ch === ")") paren = Math.max(0, paren - 1);
        if ((ch === "," || ch === ";") && !quoted && angle === 0 && paren === 0) {
            if (cur.trim()) out.push(cur.trim());
            cur = "";
            continue;
        }
        cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
}

/** A stored recipient column (a JSON array whose entries may each hold several addresses) → one entry per address. */
export function recipientsOf(json: string | null | undefined): string[] {
    let arr: unknown;
    try {
        arr = JSON.parse(json || "[]");
    } catch {
        return [];
    }
    if (!Array.isArray(arr)) return [];
    return arr.filter((x): x is string => typeof x === "string").flatMap(splitAddressList);
}
