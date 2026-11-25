/**
 * emailExecutors.ts — provider-aware email-send routing for the moat.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * The frozen ApprovalActionKind union (invariant #2) carries ONE pair of email
 * send kinds: email_send_new_draft + email_send_reply_draft. A given namespace
 * sends through EITHER Google OAuth (gmail.ts) OR an on-prem IMAP/SMTP account
 * (smtpSend.ts) — never a new action kind. This router resolves the provider for
 * the landing's (tenant, product) and dispatches to the right executor.
 *
 * Resolution + fail-closed:
 *   - IMAP account connected in the ns → SMTP path (decrypt the vault password
 *     here in Core; the agent never holds it).
 *   - else Google account connected → the existing Gmail executor.
 *   - else throw (no connected email account) → the landing fails closed (the
 *     approval returns to pending; nothing is sent).
 * Google takes precedence if BOTH are somehow connected (back-compat).
 *
 * Reached EXCLUSIVELY from routes/approvals.ts after the one-shot CAS claim +
 * byte-intact HMAC verify + tenant/product cross-check (same as every executor).
 */
import type { VerifiedApprovalPayload } from "./actionExecutors.ts";
import {
    ctx,
    parseBody,
    executeEmailSendNew as gmailSendNew,
    executeEmailSendReply as gmailSendReply,
} from "./googleExecutors.ts";
import { getDb } from "../db/shinraiDb.ts";
import { openCredentialStore, openMirrorStore } from "./localFirst/index.ts";
import { decryptSecret } from "./google/tokenStore.ts";
import { smtpSendNew, smtpSendReply } from "./imap/smtpSend.ts";
import { ExecutorPrecondition } from "./actionExecutors.ts";
import { assertMailHostAllowed, MailHostRefused } from "./imap/mailHostGuard.ts";
import { replyThreading } from "../routes/composeIntent.ts";
import type { Product } from "./product.ts";

type Provider = "google" | "imap";

/**
 * The In-Reply-To / References an IMAP reply threads on. A reply made in the compose form carries them signed in its
 * body (routes/composeIntent.ts); one the agent mints (agents/shinrai/tools/email_send_reply_draft.py) carries only the
 * thread id, so they are read here, at send time, from the thread this namespace's inbox holds, the way Gmail threads
 * by the thread id. Only these two headers can come from here, and only as strict Message-IDs (replyThreading): never a
 * recipient, a subject or a word of the body. Best effort: a thread that cannot be read sends the reply unthreaded.
 */
function smtpReplyThreading(
    tenantId: string,
    product: Product,
    body: Record<string, string>,
): { in_reply_to?: string; references?: string } {
    if (body.in_reply_to) return { in_reply_to: body.in_reply_to, references: body.references };
    if (!body.thread_id) return {};
    try {
        return replyThreading(openMirrorStore(tenantId, product).listThreadMessagesLite(body.thread_id)) ?? {};
    } catch (err) {
        // eslint-disable-next-line no-console
        console.error("[email-executor] thread read failed; the reply is sent without threading headers:", err);
        return {};
    }
}

/**
 * The SMTP server's name is resolved again right before a send: one that re-pointed to loopback or link-local after it
 * was connected (DNS rebinding) is refused. Nothing was sent, so the draft goes back to pending with a reason.
 */
async function assertSmtpHostStillAllowed(host: string): Promise<void> {
    try {
        await assertMailHostAllowed(host, "smtpHost");
    } catch (err) {
        if (err instanceof MailHostRefused) throw new ExecutorPrecondition("mail_host_refused");
        throw err;
    }
}

/** Decide which connected provider sends for this landing's namespace. */
function resolveProvider(tenantId: string, product: "corporate" | "education" | "factory"): Provider | null {
    const h = openCredentialStore(tenantId, product);
    if (h.getGoogleAccount()) return "google"; // back-compat precedence
    if (h.getImapAccount()) return "imap";
    return null;
}

export async function executeEmailSendNew(payload: VerifiedApprovalPayload): Promise<void> {
    const { tenantId, product, nonce } = ctx(payload);
    const provider = resolveProvider(tenantId, product);
    if (provider === "google") {
        await gmailSendNew(payload);
        return;
    }
    if (provider === "imap") {
        const account = openCredentialStore(tenantId, product).getImapAccount();
        if (!account) throw new Error("imap account vanished (fail-closed)");
        const body = parseBody(payload);
        await assertSmtpHostStillAllowed(account.smtp_host);
        await smtpSendNew(account, decryptSecret(account.encrypted_password), {
            to: body.to ?? "",
            cc: body.cc,
            subject: body.subject ?? "",
            body_text: body.body_text ?? "",
            nonce,
        });
        return;
    }
    // Clean precondition: no provider resolved, so NOTHING was sent. Surface a
    // user-fixable reason code and let the route return the draft to 'pending' for
    // retry (the file header's documented intent) — never a stuck 'approving' / 502.
    throw new ExecutorPrecondition("no_email_account");
}

export async function executeEmailSendReply(payload: VerifiedApprovalPayload): Promise<void> {
    const { tenantId, product, nonce } = ctx(payload);
    const provider = resolveProvider(tenantId, product);
    if (provider === "google") {
        await gmailSendReply(payload);
        return;
    }
    if (provider === "imap") {
        const account = openCredentialStore(tenantId, product).getImapAccount();
        if (!account) throw new Error("imap account vanished (fail-closed)");
        const body = parseBody(payload);
        await assertSmtpHostStillAllowed(account.smtp_host);
        const threading = smtpReplyThreading(tenantId, product, body);
        await smtpSendReply(account, decryptSecret(account.encrypted_password), {
            to: body.to ?? "",
            cc: body.cc,
            subject: body.subject ?? "",
            body_text: body.body_text ?? "",
            in_reply_to: threading.in_reply_to,
            references: threading.references,
            nonce,
        });
        return;
    }
    // Clean precondition: no provider resolved, so NOTHING was sent. Surface a
    // user-fixable reason code and let the route return the draft to 'pending' for
    // retry (the file header's documented intent) — never a stuck 'approving' / 502.
    throw new ExecutorPrecondition("no_email_account");
}
