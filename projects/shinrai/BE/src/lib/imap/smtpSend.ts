/**
 * smtpSend.ts — SMTP send for the on-prem IMAP path (nodemailer).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * This is the SMTP twin of google/gmail.ts sendNew/sendReply. It is reached ONLY
 * from the moat executor AFTER an HMAC approve-then-send landing — the agent
 * process never holds the SMTP password (Core decrypts it here, per ns).
 *
 * SECURITY:
 * - Header fields (To/Cc/Subject/In-Reply-To/References/Message-ID) reject CR/LF
 *   fail-closed — a draft must not smuggle a hidden Bcc or split the message PAST
 *   what the human approved (the same hardening as gmail.buildRawMessage).
 * - The transport uses the per-account TLS settings; credentials are decrypted
 *   from the AES-256-GCM vault by the caller and passed in plaintext only here.
 */
import nodemailer from "nodemailer";
import type { ImapAccountRow } from "../../types/shinraiDb.d.ts";

/** Reject CR/LF in any header-bound field (CRLF/header injection, fail-closed). */
function assertNoCrlf(fields: Record<string, string | undefined>): void {
    for (const [name, val] of Object.entries(fields)) {
        if (val && /[\r\n]/.test(val)) {
            throw new Error(`invalid ${name} header: line break not allowed (CRLF injection blocked)`);
        }
    }
}

// nodemailer 10 no longer exposes a `nodemailer.Transporter` namespace type to our typings: take the type from the factory itself.
type Transporter = ReturnType<typeof nodemailer.createTransport>;

function transportFor(account: ImapAccountRow, password: string): Transporter {
    return nodemailer.createTransport({
        host: account.smtp_host,
        port: account.smtp_port,
        secure: account.smtp_secure === 1, // true = implicit TLS (465); false = STARTTLS (587)
        auth: { user: account.username, pass: password },
        // STARTTLS is required when not implicit-TLS — never silently downgrade to plaintext.
        requireTLS: account.smtp_secure !== 1,
        // SHINRAI SMTP sends are text-only moat-approved actions; never fetch local/remote content.
        disableFileAccess: true,
        disableUrlAccess: true,
    });
}

/** Deterministic Message-ID from the moat nonce (idempotency + threading). */
function messageIdFor(nonce: string | undefined, address: string): string | undefined {
    if (!nonce) return undefined;
    const domain = address.includes("@") ? address.slice(address.lastIndexOf("@") + 1) : "shinrai.local";
    return `<shinrai-${nonce}@${domain}>`;
}

export async function smtpSendNew(
    account: ImapAccountRow,
    password: string,
    args: { to: string; cc?: string; subject: string; body_text: string; nonce?: string },
): Promise<{ message_id: string }> {
    assertNoCrlf({ To: args.to, Cc: args.cc, Subject: args.subject });
    const transporter = transportFor(account, password);
    try {
        const info = await transporter.sendMail({
            from: account.address,
            to: args.to,
            cc: args.cc || undefined,
            subject: args.subject,
            text: args.body_text,
            messageId: messageIdFor(args.nonce, account.address),
        });
        return { message_id: info.messageId };
    } finally {
        transporter.close();
    }
}

export async function smtpSendReply(
    account: ImapAccountRow,
    password: string,
    args: {
        to: string;
        cc?: string;
        subject: string;
        body_text: string;
        nonce?: string;
        in_reply_to?: string;
        references?: string;
    },
): Promise<{ message_id: string }> {
    assertNoCrlf({
        To: args.to,
        Cc: args.cc,
        Subject: args.subject,
        "In-Reply-To": args.in_reply_to,
        References: args.references,
    });
    const transporter = transportFor(account, password);
    try {
        const info = await transporter.sendMail({
            from: account.address,
            to: args.to,
            cc: args.cc || undefined,
            subject: args.subject,
            text: args.body_text,
            inReplyTo: args.in_reply_to || undefined,
            references: args.references || undefined,
            messageId: messageIdFor(args.nonce, account.address),
        });
        return { message_id: info.messageId };
    } finally {
        transporter.close();
    }
}
