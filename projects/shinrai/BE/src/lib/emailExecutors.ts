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
import { openCredentialStore } from "./localFirst/index.ts";
import { decryptSecret } from "./google/tokenStore.ts";
import { smtpSendNew, smtpSendReply } from "./imap/smtpSend.ts";
import { ExecutorPrecondition } from "./actionExecutors.ts";

type Provider = "google" | "imap";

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
        await smtpSendReply(account, decryptSecret(account.encrypted_password), {
            to: body.to ?? "",
            cc: body.cc,
            subject: body.subject ?? "",
            body_text: body.body_text ?? "",
            in_reply_to: body.in_reply_to,
            references: body.references,
            nonce,
        });
        return;
    }
    // Clean precondition: no provider resolved, so NOTHING was sent. Surface a
    // user-fixable reason code and let the route return the draft to 'pending' for
    // retry (the file header's documented intent) — never a stuck 'approving' / 502.
    throw new ExecutorPrecondition("no_email_account");
}
